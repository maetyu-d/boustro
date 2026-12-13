"""Edit scene membership and the ordered song sections."""

import json
from fractions import Fraction
import tkinter as tk
from tkinter import ttk, simpledialog

from .song import Song, entry_instruction
from .syntax import bind, require, source
from .notation import ARROWS, SELECTION, ink, notation, part_colour, short


def entry_caption(text):
    if not text:
        return ""
    instr = entry_instruction(text)
    if instr.op == "call" and instr.args[0] == "set":
        fields = bind(*instr.args)
        label = " · ".join(f"{k[:1].upper()}{k[1:]} {short(v)}" for k, v in fields.items())
    elif instr.op == "transpose" or (instr.op == "call" and instr.args[0] in ("flow", "ramp", "gain")):
        title, detail = notation(instr)[:2]
        label = f"{title} · {detail}" if detail else title
    else:
        label = notation(instr)[0] if instr.op == "dir" else source(instr)
    return label


def rows(text):
    for line in text.splitlines():
        if line.strip():
            name, sep, value = line.partition("=")
            require(sep and name.strip(), "Use Scene name = value on each line")
            yield name.strip(), value.strip()


def arrangement(meter, scene_text, timeline_text, heads):
    if not scene_text.strip() and not timeline_text.strip():
        return None
    meter = int(meter)
    scenes = {}
    for name, values in rows(scene_text):
        require(name not in scenes, f"Duplicate scene {name}")
        scenes[name] = [int(value) for value in values.split()]
    timeline = []
    for name, value in rows(timeline_text):
        bars, separator, overrides = value.partition("|")
        section = dict(scene=name, beats=str(Fraction(bars.strip()) * meter))
        if separator:
            section["overrides"] = json.loads(overrides)
        timeline.append(section)
    result = dict(beatsPerBar=meter, scenes=scenes, timeline=timeline)
    Song(result, heads)
    return result


class SongDialog(simpledialog.Dialog):
    def __init__(self, parent, engine):
        self.engine = engine
        super().__init__(parent, "Song arranger")

    def body(self, parent):
        song = self.engine.song
        meter = song.meter if song else 4
        ttk.Label(parent, text="Beats per bar").grid(row=0, column=0, sticky="w")
        self.meter = ttk.Entry(parent, width=5)
        self.meter.insert(0, str(meter))
        self.meter.grid(row=0, column=1, sticky="w")
        parts = "    ".join(
            f"{h['id']} {h['instrument']}" for h in self.engine.project["playheads"]
        )
        ttk.Label(parent, text="Playheads   " + parts, wraplength=520).grid(
            row=1, column=0, columnspan=2, sticky="w"
        )
        self.boxes = []
        for row, label in enumerate(
            (
                "Scenes — name = playhead IDs",
                "Timeline — scene = bars, in playback order",
            )
        ):
            ttk.Label(parent, text=label).grid(
                row=row * 2 + 2, column=0, columnspan=2, sticky="w", pady=(8, 0)
            )
            box = tk.Text(parent, width=57, height=6, wrap="none", undo=True)
            box.grid(row=row * 2 + 3, column=0, columnspan=2)
            self.boxes.append(box)
        scenes = song.scenes if song else {"Main": list(self.engine.heads)}
        self.boxes[0].insert(
            "1.0",
            "\n".join(
                f"{name} = " + " ".join(map(str, ids)) for name, ids in scenes.items()
            ),
        )
        timeline = (
            self.engine.project["song"]["timeline"]
            if song
            else [{"scene": "Main", "beats": meter * 4}]
        )
        self.boxes[1].insert(
            "1.0",
            "\n".join(
                f"{s['scene']} = {Fraction(str(s['beats'])) / meter}"
                + (" | " + json.dumps(s["overrides"]) if s.get("overrides") else "")
                for s in timeline
            ),
        )
        self.feedback = ttk.Label(
            parent,
            text="Applying changes resets playback to beat zero. Clear both lists to remove the song.",
        )
        self.feedback.grid(row=6, column=0, columnspan=2, sticky="w")
        return self.boxes[0]

    def validate(self):
        try:
            self.value = arrangement(
                self.meter.get(),
                *(box.get("1.0", "end-1c") for box in self.boxes),
                self.engine.heads,
            )
            if self.value and self.engine.song:
                entries = self.engine.project["song"].get("entryCells", {})
                kept = {k: v for k, v in entries.items() if k in self.value["scenes"]}
                if kept:
                    self.value["entryCells"] = kept
        except (ValueError, ZeroDivisionError) as exc:
            self.feedback.configure(text=str(exc))
            return False
        return True

    def apply(self):
        self.result = (self.value,)


from .panels import Panel


class EntryCellDialog(simpledialog.Dialog):
    def __init__(self, parent, scene, part, shared, override):
        self.active = "occurrence" if override else "scene"
        self.scope = tk.StringVar(parent, value=self.active)
        self.enabled = tk.BooleanVar(parent)
        self.drafts = {"scene": shared, "occurrence": override or shared}
        self.has_override = override is not None
        super().__init__(parent, f"{scene} · Playhead {part}")

    def switch_scope(self):
        self.drafts[self.active] = self.enabled.get(), self.box.get("1.0", "end-1c")
        self.active = self.scope.get()
        self.load_scope()

    def load_scope(self):
        enabled, text = self.drafts[self.active]
        self.enabled.set(enabled)
        self.box.delete("1.0", "end")
        self.box.insert("1.0", text)
        self.box.edit_reset()

    def revert(self):
        self.result = ("revert", False, "")
        self.cancel()

    def body(self, parent):
        for key, title in (("occurrence", "This occurrence"), ("scene", "All occurrences of this scene")):
            ttk.Radiobutton(parent, text=title, variable=self.scope, value=key,
                            command=self.switch_scope).pack(anchor="w")
        ttk.Checkbutton(parent, text="Play this part", variable=self.enabled).pack(anchor="w", pady=(6, 0))
        ttk.Label(parent, text="Run once on section entry").pack(anchor="w", pady=(8, 2))
        self.box = tk.Text(parent, height=3, width=45, font="TkFixedFont", undo=True)
        self.load_scope()
        self.box.pack(fill="x")
        self.feedback = ttk.Label(parent, text="Example: set(step: 1/2)   ·   Leave blank for ordinary playback.")
        self.feedback.pack(anchor="w", pady=4)
        if self.has_override:
            ttk.Button(parent, text="Revert to scene", command=self.revert).pack(anchor="w")
        return self.box

    def validate(self):
        try:
            entry_instruction(self.box.get("1.0", "end-1c"))
        except ValueError as exc:
            self.feedback.configure(text=str(exc))
            return False
        return True

    def apply(self):
        self.result = self.scope.get(), self.enabled.get(), self.box.get("1.0", "end-1c").strip()


class ArrangementView(ttk.Frame):
    """Beat-scaled section timeline with a fixed part list and shared transport."""

    def __init__(self, parent, editor):
        super().__init__(parent, padding=5)
        self.editor = editor
        self.index = 0
        self.part = None
        self.signature = None
        self.heading = tk.StringVar()
        timeline = Panel(self, "Song timeline")
        timeline.pack(fill="both", expand=True)
        bar = ttk.Frame(timeline.body, padding=(5, 3))
        bar.pack(fill="x")
        info = timeline.header
        tk.Label(info, textvariable=self.heading, bg=info.cget("background"), fg="#395553").pack(side="left", padx=4)
        timeline.heading.pack_configure(expand=False)
        self.zoom = tk.StringVar(value="Fit song")
        zoom = ttk.Combobox(
            info,
            textvariable=self.zoom,
            values=("Fit song", "2×", "4×"),
            state="readonly",
            width=9,
        )
        zoom.pack(side="right")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.invalidate())
        self.follow = tk.BooleanVar(value=True)
        ttk.Checkbutton(info, text="Follow playback", variable=self.follow).pack(
            side="right", padx=8
        )
        ttk.Button(
            bar, text="Add Section…", command=lambda: editor.guard(self.add_section)
        ).pack(side="left")
        self.actions = []
        for title, fn in (
            ("Edit Section…", self.edit_section),
            ("Duplicate", self.duplicate),
            ("Move Left", lambda: self.move(-1)),
            ("Move Right", lambda: self.move(1)),
            ("Remove", self.remove),
        ):
            button = ttk.Button(bar, text=title, command=lambda f=fn: editor.guard(f))
            button.pack(side="left")
            self.actions.append(button)
        ttk.Button(
            bar, text="Edit Song…", command=lambda: editor.guard(editor.edit_song)
        ).pack(side="right")

        footer = ttk.Frame(timeline.body, padding=(5, 3))
        footer.pack(side="bottom", fill="x")
        self.play_section = ttk.Button(
            footer, text="Play from Selected Section", command=lambda: editor.guard(editor.play_from_section)
        )
        self.play_section.pack(side="left")
        self.cell_info = tk.StringVar()
        ttk.Label(footer, textvariable=self.cell_info, anchor="w", padding=(7, 3)).pack(
            side="left", fill="x", expand=True)
        layout = ttk.Frame(timeline.body)
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(1, weight=1)
        layout.rowconfigure(0, weight=1)
        self.labels = tk.Canvas(layout, width=158, bg="#e4ebeb", highlightthickness=0)
        self.chart = tk.Canvas(layout, bg="white", highlightthickness=0, takefocus=True)
        self.labels.grid(row=0, column=0, sticky="nsew")
        self.chart.grid(row=0, column=1, sticky="nsew", padx=(1, 0))
        horizontal = ttk.Scrollbar(
            layout, orient="horizontal", command=self.chart.xview
        )
        vertical = ttk.Scrollbar(layout, orient="vertical", command=self.scroll_rows)
        horizontal.grid(row=1, column=1, sticky="ew")
        vertical.grid(row=0, column=2, sticky="ns")
        self.chart.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.chart.bind("<Configure>", lambda _: self.invalidate())
        self.chart.bind("<Button-1>", self.click)
        self.chart.bind("<Double-Button-1>", self.open_cell)
        self.chart.bind("<Return>", lambda _: editor.guard(
            self.edit_section if self.part is None else self.edit_cell))
        self.chart.bind("<Down>", lambda _: self.select_part(1))
        self.chart.bind("<Up>", lambda _: self.select_part(-1))
        self.chart.bind("<Left>", lambda _: self.select(self.index - 1))
        self.chart.bind("<Right>", lambda _: self.select(self.index + 1))
        self.chart.bind(
            "<space>",
            lambda _: editor.guard(
                lambda: editor.pause() if editor.t.playing else editor.play()
            ),
        )

    def zoom_factor(self):
        value = self.zoom.get()
        levels = {"Fit song":1, "2×":2, "4×":4}
        return levels[value] if value in levels else float(value.rstrip("%")) / 100

    def zoom_at(self, factor, x):
        if not self.editor.e.song or not hasattr(self,"scale"):
            return
        beat = self.chart.canvasx(x) / self.scale
        percent = round(100 * max(1,min(16,self.zoom_factor()*factor)))
        self.zoom.set({100:"Fit song",200:"2×",400:"4×"}.get(percent,f"{percent}%"))
        self.invalidate()
        self.draw()
        self.chart.xview_moveto(max(0,beat*self.scale-x) / (self.edges[-1]+1))
        self.draw()

    def scroll_rows(self, *args):
        self.chart.yview(*args)
        self.labels.yview(*args)

    def invalidate(self):
        self.signature = None

    def select(self, index):
        song = self.editor.e.song
        if song and 0 <= index < len(song.names):
            self.index = index
            self.invalidate()
            self.draw()
            left, right = self.edges[index : index + 2]
            visible = self.chart.canvasx(0)
            width = self.chart.winfo_width()
            if left < visible or right > visible + width:
                self.chart.xview_moveto(
                    (left if left < visible else max(left, right - width))
                    / self.edges[-1]
                )

    def click(self, event):
        from bisect import bisect_right

        if not self.editor.e.song:
            return
        self.chart.focus_set()
        i = bisect_right(self.edges, self.chart.canvasx(event.x)) - 1
        if not 0 <= i < len(self.edges) - 1:
            return
        self.index = i
        row = int((self.chart.canvasy(event.y) - 58) // 30)
        if 0 <= row < len(self.parts):
            self.part = self.parts[row]["id"]
            if event.state & 1:
                self.editor.guard(lambda: self.toggle(self.part))
        else:
            self.part = None
        self.invalidate()
        self.draw()

    def select_part(self, delta):
        if self.editor.e.song:
            ids = [p["id"] for p in self.parts]
            index = ids.index(self.part) if self.part in ids else -1
            index = max(-1, min(len(ids) - 1, index + delta))
            self.part = ids[index] if index >= 0 else None
            self.draw()
            if self.part is not None:
                top = 58 + 30 * index
                visible = self.chart.canvasy(0)
                height = self.chart.winfo_height()
                if top < visible or top + 30 > visible + height:
                    offset = top if top < visible else top + 30 - height
                    self.scroll_rows("moveto", offset / (60 + 30 * len(ids)))

    def open_cell(self, event):
        self.click(event)
        if self.part is not None:
            self.editor.guard(self.edit_cell)

    def edit_cell(self):
        data = self.data()
        scene = data["timeline"][self.index]["scene"]
        members = data["scenes"][scene]
        key = str(self.part)
        section = data["timeline"][self.index]
        override = section.get("overrides", {}).get(key)
        shared = self.part in members, data.get("entryCells", {}).get(scene, {}).get(key, "")
        result = EntryCellDialog(self, scene, self.part, shared,
                                 (override["enabled"], override["source"]) if override else None).result
        if result is None:
            return
        scope, enabled, text = result
        if scope == "revert":
            del section["overrides"][key]
            if not section["overrides"]:
                del section["overrides"]
        elif scope == "occurrence":
            section.setdefault("overrides", {})[key] = {"enabled": enabled, "source": text}
        else:
            self.set_scene_cell(data, scene, key, enabled, text)
        self.editor.apply_song(data)

    def set_scene_cell(self, data, scene, key, enabled, text):
        cells = data.setdefault("entryCells", {}).setdefault(scene, {})
        members = data["scenes"][scene]
        if text:
            cells[key] = text
        else:
            cells.pop(key, None)
        if not cells:
            del data["entryCells"][scene]
        if not data["entryCells"]:
            del data["entryCells"]
        if enabled and self.part not in members:
            members.append(self.part)
        if not enabled and self.part in members:
            members.remove(self.part)

    def data(self):
        import copy

        return copy.deepcopy(self.editor.e.project["song"])

    def toggle(self, part):
        data = self.data()
        scene = data["timeline"][self.index]["scene"]
        members = data["scenes"][scene]
        override = data["timeline"][self.index].get("overrides", {}).get(str(part))
        if override:
            override["enabled"] = not override["enabled"]
        elif part in members:
            members.remove(part)
        else:
            members.append(part)
        self.editor.apply_song(data)

    def add_section(self):
        from .dialogs import fields

        song = self.editor.e.song
        data = self.data() if song else {"beatsPerBar": 4, "scenes": {}, "timeline": []}
        form = fields(
            self,
            "Add section",
            ("Scene name (new or existing)", "", None),
            ("Bars", 4, None),
        )
        if not form:
            return
        name = form["Scene name (new or existing)"]
        data["scenes"].setdefault(name, list(self.editor.e.heads))
        index = self.index + 1 if song else 0
        data["timeline"].insert(
            index,
            dict(scene=name, beats=str(Fraction(form["Bars"]) * data["beatsPerBar"])),
        )
        self.editor.apply_song(data)
        self.select(index)

    def edit_section(self):
        from .dialogs import fields

        if not self.editor.e.song:
            return self.add_section()
        data = self.data()
        section = data["timeline"][self.index]
        meter = data["beatsPerBar"]
        form = fields(
            self,
            "Edit section",
            ("Scene", section["scene"], tuple(data["scenes"])),
            ("Bars", Fraction(str(section["beats"])) / meter, None),
        )
        if form:
            section.update(
                scene=form["Scene"], beats=str(Fraction(form["Bars"]) * meter)
            )
            self.editor.apply_song(data)

    def duplicate(self):
        data = self.data()
        sections = data["timeline"]
        sections.insert(self.index + 1, sections[self.index].copy())
        self.editor.apply_song(data)
        self.select(self.index + 1)

    def move(self, delta):
        data = self.data()
        sections = data["timeline"]
        other = self.index + delta
        if 0 <= other < len(sections):
            sections[self.index], sections[other] = (
                sections[other],
                sections[self.index],
            )
            self.editor.apply_song(data)
            self.select(other)

    def remove(self):
        data = self.data()
        if len(data["timeline"]) > 1:
            del data["timeline"][self.index]
            self.editor.apply_song(data)

    def draw(self):
        e = self.editor.e
        song = e.song
        parts = e.project["playheads"]
        graphics = getattr(self.editor,"graphics",None)
        native = graphics and graphics.active == "song"
        key = (
            id(e),
            self.index,
            bool(native),
            self.part,
            self.chart.winfo_width(),
            tuple((p["id"], p["instrument"], p["sequence"]) for p in parts),
        )
        if self.signature != key:
            self.signature = key
            c = self.chart
            c.delete("all")
            self.labels.delete("all")
            n = len(song.names) if song else 0
            self.play_section.state(["!disabled" if n else "disabled"])
            self.index = min(self.index, max(0, n - 1))
            for b, enabled in zip(
                self.actions, (n, n, self.index > 0, self.index + 1 < n, n > 1)
            ):
                b.state(["!disabled" if enabled else "disabled"])
            if not song:
                self.part = None
                self.cell_info.set("")
                self.heading.set("No arrangement")
                c.configure(scrollregion=(0, 0, 1, 1))
                self.labels.configure(scrollregion=(0, 0, 158, 1))
                c.create_text(
                    20,
                    24,
                    text="Choose Add Section… to start arranging this grid.",
                    anchor="nw",
                )
                if native:
                    graphics.draw_song(self)
                return
            self.parts = parts
            if self.part not in e.heads:
                self.part = None
            bars = song.end / song.meter
            length = (
                song.starts[self.index + 1] - song.starts[self.index]
            ) / song.meter
            self.heading.set(
                f"{song.names[self.index]} · {length} bars    /    {bars} bars total"
            )
            self.cell_info.set("Double-click to edit · Shift-click to toggle · Gold corner = occurrence override · Edits reset playback")
            factor = self.zoom_factor()
            self.scale = max(1, c.winfo_width() - 2) * factor / float(song.end)
            self.edges = [float(v) * self.scale for v in song.starts]
            bottom = 58 + 30 * len(parts)
            c.configure(scrollregion=(0, 0, self.edges[-1] + 1, bottom + 2))
            self.labels.configure(scrollregion=(0, 0, 158, bottom + 2))
            if native:
                if self.part is not None:
                    name = song.names[self.index]
                    data = e.project["song"]
                    k = str(self.part)
                    override = data["timeline"][self.index].get("overrides",{}).get(k)
                    on = override["enabled"] if override else self.part in song.scenes[name]
                    text = override["source"] if override else data.get("entryCells",{}).get(name,{}).get(k,"")
                    scope = "This occurrence" if override else "Scene"
                    self.cell_info.set(f"{name} · {e.heads[self.part].sequence} · {scope}    {text or ('Play' if on else 'Off')}")
            else:
                self.labels.create_text(
                    12, 39, text="Playhead / part", anchor="w", font="TkHeadingFont", fill="#395553"
                )
                for j, p in enumerate(parts):
                    y = 58 + j * 30
                    label = p["sequence"] if p["sequence"] != "main" else p["instrument"]
                    self.labels.create_rectangle(5, y + 5, 38, y + 25,
                                                 fill=part_colour(p["id"]), outline="")
                    self.labels.create_text(21, y + 15, text=f"{p['id']}{ARROWS[p['direction']]}", font=("Menlo", -10, "bold"), fill=ink(part_colour(p["id"])))
                    self.labels.create_text(44, y + 15, text=label, anchor="w", width=112, fill="#192f36")
                    self.labels.create_line(0, y + 30, 158, y + 30, fill="#d6ddda")
                for i, name in enumerate(song.names):
                    x, r = self.edges[i : i + 2]
                    active = i == self.index
                    c.create_rectangle(
                        x,
                        0,
                        r,
                        58,
                        fill="#c8e3de" if active else "#eef3f3",
                        outline="white",
                    )
                    fg = "#193c3a"
                    if r - x >= 32:
                        c.create_text(
                            x + 5,
                            12,
                            text=str(1 + song.starts[i] / song.meter),
                            anchor="w",
                            fill=fg,
                        )
                        title, font = self.editor.fit_label(name, int(r-x-8), 13, "bold")
                        c.create_text(x + 4, 37, text=title, anchor="w", font=font, fill=fg)
                    for j, p in enumerate(parts):
                        y = 58 + j * 30
                        override = e.project["song"]["timeline"][i].get("overrides", {}).get(str(p["id"]))
                        on = override["enabled"] if override else p["id"] in song.scenes[name]
                        c.create_rectangle(
                            x,
                            y,
                            r,
                            y + 30,
                            fill="#f0f6f3" if active else "white",
                            outline="#dbe2de",
                        )
                        if on:
                            c.create_rectangle(
                                x + 1,
                                y + 5,
                                max(x + 2, r - 1),
                                y + 25,
                                fill=part_colour(p["id"]),
                                outline="",
                            )
                        text = e.project["song"].get("entryCells", {}).get(name, {}).get(str(p["id"]), "")
                        if override:
                            text = override["source"]
                            corner = min(9, r - x)
                            c.create_polygon(r-corner, y+1, r-1, y+1, r-1, y+corner,
                                             fill="#e5a21e", outline="#745418", tags="occurrence_override")
                        if text and r - x >= 20:
                            label = entry_caption(text)
                            summary, font = self.editor.fit_label(label, int(r-x-10), 12, "normal")
                            c.create_text(x + 4, y + 15, anchor="w", font=font, text=summary,
                                          fill=ink(part_colour(p["id"])) if on else "#172e35", tags="entry_summary")
                        if active and self.part == p["id"]:
                            scope = "This occurrence" if override else "Scene"
                            self.cell_info.set(f"{name} · {p['sequence']} · {scope}    "
                                               + (text or ("Play" if on else "Off")))
                            c.create_rectangle(x + 1, y + 1, r - 1, y + 29,
                                               outline=SELECTION, width=2)
                    if active:
                        c.create_line(x, 56, r, 56, fill=SELECTION, width=3)
                self.cursor = c.create_line(0, 0, 0, bottom, fill="#c73c3c", width=2)
        if song:
            x = min(float(song.end), self.editor.t.audible) * self.scale
            if not native:
                self.chart.coords(self.cursor, x, 0, x, 58 + 30 * len(parts))
            if self.follow.get() and self.editor.t.playing:
                left = self.chart.canvasx(0)
                if x < left or x > left + self.chart.winfo_width() - 2:
                    self.chart.xview_moveto(x / self.edges[-1])
        if native:
            graphics.draw_song(self)
