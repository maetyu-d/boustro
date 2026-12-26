"""Edit scene membership and the ordered song sections."""

import json
from fractions import Fraction
import tkinter as tk
from tkinter import ttk, simpledialog

from .song import Song, entry_instruction
from .syntax import bind, require, source, token
from .layout import load_code_side, save_code_side
from .notation import ARROWS, SELECTION, ink, notation, part_colour, short


def entry_caption(text):
    if not text:
        return ""
    instr = entry_instruction(text)
    if instr.op == "entry_list":
        # Name what the part plays. Its settings are in the code panel.
        playing = [n for n in instr.args if n.op == "call" and n.args[0] in ("play", "flow")]
        if playing:
            instr = playing[0]
    if instr.op == "call" and instr.args[0] == "set":
        fields = bind(*instr.args)
        label = " · ".join(f"{k[:1].upper()}{k[1:]} {short(v)}" for k, v in fields.items())
    elif instr.op == "transpose" or (instr.op == "call" and instr.args[0] in ("flow", "play", "ramp", "gain")):
        title, detail = notation(instr)[:2]
        label = f"{title} · {detail}" if detail else title
    else:
        label = notation(instr)[0] if instr.op == "dir" else source(instr)
    return label


def entry_actions(text):
    """Split entry code at the breaks between instructions, given as ; or a new line."""
    actions, current, depth, end = [], "", 0, 0
    for match in token.finditer(text):
        if match.start() != end:
            break
        end = match.end()
        word = match[0]
        if word == ";" and depth <= 0 or word.isspace() and "\n" in word and depth <= 0:
            actions.append(current)
            current = ""
            continue
        depth += (word in ("(", "[", "{")) - (word in (")", "]", "}"))
        current += " " if word.isspace() and "\n" in word else word
    # Keep anything unreadable, so checking the code reports it.
    actions.append(current + text[end:])
    return [action.strip() for action in actions if action.strip()]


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


from .panels import CodeBox, Panel


class ArrangementView(ttk.Frame):
    """Beat-scaled section timeline with a fixed part list and shared transport."""

    def __init__(self, parent, editor):
        super().__init__(parent, padding=5)
        self.editor = editor
        self.index = 0
        self.part = None
        self.signature = None
        self.ruler, self.lane = 58, 30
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
        self.make_song = ttk.Button(bar, text="Make Song from Grid…", command=lambda: editor.guard(editor.make_song))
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

        split = tk.PanedWindow(timeline.body, orient="vertical", sashwidth=7, sashrelief="flat",
                               opaqueresize=True, borderwidth=0, background="#d4dddd")
        split.pack(fill="both", expand=True)
        layout = ttk.Frame(split)
        split.add(layout, stretch="always")
        cell = ttk.Frame(split, padding=(5, 3))
        split.add(cell, stretch="never")
        self.split, self.timeline_pane, self.code_pane = split, layout, cell
        self.build_cell_editor(cell)
        self.place_code(load_code_side())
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
        def show_horizontal(first, last):
            horizontal.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                horizontal.grid_remove()
            else:
                horizontal.grid()

        self.chart.configure(xscrollcommand=show_horizontal, yscrollcommand=vertical.set)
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

    def build_cell_editor(self, parent):
        editor = self.editor
        self.loaded = None
        self.stored = {}
        self.code_state = None
        self.scope = tk.StringVar(self, value="scene")
        self.enabled = tk.BooleanVar(self)
        top = ttk.Frame(parent)
        top.pack(fill="x")
        self.cell_info = tk.StringVar()
        self.cell_title = ttk.Label(top, textvariable=self.cell_info, anchor="w", font=("Helvetica Neue", -12, "bold"))
        self.cell_options = [
            *(ttk.Radiobutton(top, text=title, variable=self.scope, value=value, command=self.change_scope)
              for value, title in (("scene", "Every use of this scene"), ("occurrence", "This section only"))),
            ttk.Checkbutton(top, text="Play this part", variable=self.enabled)]
        bottom = ttk.Frame(parent)
        bottom.pack(side="bottom", fill="x")
        def button(text, command, **options):
            return ttk.Button(bottom, text=text, command=lambda: editor.guard(command), **options)

        self.play_section = button("Play from Selected Section", editor.play_from_section)
        self.side_button = button("", self.swap_code)
        self.override_button = button("Remove Override", self.remove_override)
        self.revert_button = button("Revert", self.discard, width=7)
        self.apply_button = button("Apply", self.apply_cell, width=7)
        self.code_status = ttk.Label(bottom, anchor="w", padding=(7, 3), width=1)
        self.code_status.bind("<Configure>", lambda event: self.code_status.configure(
            wraplength=max(1, event.width - 16)))
        self.code_rows = top, bottom
        self.code = CodeBox(parent, height=5, wrap="word")
        scroll = ttk.Scrollbar(parent, orient="vertical", command=self.code.yview)
        self.code.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", pady=3)
        self.code.pack(fill="both", expand=True, pady=3)
        for key in ("Command-Return", "Control-Return") if self.tk.call("tk", "windowingsystem") == "aqua" else ("Control-Return",):
            self.code.bind(f"<{key}>", lambda _: editor.guard(self.apply_cell) or "break")

    def swap_code(self):
        self.place_code("below" if self.code_side == "right" else "right")
        save_code_side(self.code_side)

    def place_code(self, side):
        """Put the code under the timeline or beside it, stacking its controls to fit."""
        self.code_side = side
        right = side == "right"
        self.side_button.configure(text="Move Below" if right else "Move to Right")
        self.split.configure(orient="horizontal" if right else "vertical")
        self.split.paneconfigure(self.timeline_pane, minsize=300 if right else 120)
        self.split.paneconfigure(self.code_pane, minsize=250 if right else 130,
                                 width=300 if right else "", height="" if right else 155)
        top, bottom = self.code_rows
        for frame, stretch in ((top, 0), (bottom, 0 if right else 1)):
            for column in range(5):
                frame.columnconfigure(column, weight=int(column == stretch or right and frame is bottom and column < 2))
        self.cell_title.grid(row=0, column=0, sticky="ew")
        for i, option in enumerate(self.cell_options):
            option.grid(row=i + 1 if right else 0, column=0 if right else i + 1, sticky="w", padx=(0 if right else 10, 0))
        layout = ((self.code_status, 0, 0, 2), (self.revert_button, 1, 0, 1), (self.apply_button, 1, 1, 1),
                  (self.override_button, 2, 0, 1), (self.side_button, 2, 1, 1), (self.play_section, 3, 0, 2)) if right else (
                 (self.play_section, 0, 0, 1), (self.code_status, 0, 1, 1), (self.side_button, 0, 2, 1),
                 (self.override_button, 1, 2, 1), (self.revert_button, 0, 3, 1), (self.apply_button, 0, 4, 1))
        for widget, row, column, span in layout:
            widget.grid(row=row, column=column, columnspan=span, sticky="ew")
        self.show_override_button()
        self.invalidate()

    def show_override_button(self):
        if self.loaded and self.loaded[1] is not None and self.overridden:
            self.override_button.grid()
        else:
            self.override_button.grid_remove()

    def draft(self):
        return self.enabled.get(), "; ".join(entry_actions(self.code.text()))

    def dirty(self):
        if self.loaded is None or self.loaded[1] is None:
            return False
        enabled, text = self.stored[self.scope.get()]
        return self.draft() != (enabled, "; ".join(entry_actions(text)))

    def blocks(self, index, part):
        """Keep the selection on a cell whose code has not been applied."""
        if (index, part) != (self.index, self.part) and self.dirty():
            self.editor.message.set("Apply or revert this cell's code before moving to another.")
            return True
        return False

    def require_applied(self):
        require(not self.dirty(), "Apply or revert this cell's code first")

    def show_code(self):
        enabled, text = self.stored[self.scope.get()]
        self.shown = self.scope.get()
        self.enabled.set(enabled)
        cursor = self.code.index("insert")
        self.code.configure(state="normal")
        self.code.replace("1.0", "end-1c", "\n".join(entry_actions(text)))
        self.code.mark_set("insert", cursor)
        self.code.edit_reset()
        self.code_state = None

    def change_scope(self):
        # Edited code moves to the chosen scope. Untouched code is replaced by that scope's own.
        enabled, text = self.stored[self.shown]
        if self.draft() == (enabled, "; ".join(entry_actions(text))):
            self.show_code()
        self.shown = self.scope.get()
        self.code_state = None

    def discard(self):
        if self.loaded is not None and self.loaded[1] is not None:
            self.show_code()

    def load_cell(self):
        """Show the selected cell's code, keeping a draft while its cell stays selected."""
        song = self.editor.e.song
        name = song.names[self.index] if song else ""
        if not song or self.part is None:
            self.loaded = (self.index, None)
            self.cell_info.set(name)
            self.enabled.set(False)
            self.code.configure(state="normal")
            self.code.delete("1.0", "end")
            self.code.configure(state="disabled")
            self.code_state = None
            return
        data = self.editor.e.project["song"]
        key = str(self.part)
        override = data["timeline"][self.index].get("overrides", {}).get(key)
        shared = self.part in data["scenes"][name], data.get("entryCells", {}).get(name, {}).get(key, "")
        stored = {"scene": shared, "occurrence": (override["enabled"], override["source"]) if override else shared}
        target = self.index, self.part
        same = self.loaded == target
        if same and (self.dirty() or stored == self.stored and self.overridden == bool(override)):
            return
        self.loaded, self.stored, self.overridden = target, stored, bool(override)
        self.cell_info.set(f"{name} · {self.editor.e.heads[self.part].sequence}")
        self.scope.set("occurrence" if override else "scene")
        self.show_code()
        if not same:
            self.code.mark_set("insert", "1.0")
            self.code.yview_moveto(0)

    def update_code(self):
        """Colour the code and report mistakes as it is typed."""
        active = self.loaded is not None and self.loaded[1] is not None
        state = active, self.code.text(), self.enabled.get(), self.scope.get()
        if state == self.code_state:
            return
        self.code_state = state
        self.code.colour()
        dirty, valid = self.dirty(), True
        status = "One instruction per line, run once when the section starts"
        if not active:
            status = "Select a part's cell to edit its code" if self.editor.e.song else ""
        elif dirty:
            shortcut = "⌘↩" if self.tk.call("tk", "windowingsystem") == "aqua" else "Ctrl+Enter"
            status = f"Not applied yet · {shortcut} to apply"
            try:
                entry_instruction(self.draft()[1])
            except ValueError as exc:
                valid, status = False, str(exc)
        self.code_status.configure(text=status)
        self.show_override_button()
        for button, on in ((self.apply_button, dirty and valid), (self.revert_button, dirty),
                           (self.override_button, active and self.overridden and not dirty),
                           *((b, active) for b in self.cell_options)):
            button.state(["!disabled" if on else "disabled"])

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
        if song and 0 <= index < len(song.names) and not self.blocks(index, self.part):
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
        row = int((self.chart.canvasy(event.y) - self.ruler) // self.lane)
        part = self.parts[row]["id"] if 0 <= row < len(self.parts) else None
        if self.blocks(i, part):
            return
        self.index = i
        self.part = part
        if part is not None:
            if event.state & 1:
                self.editor.guard(lambda: self.toggle(self.part))
        self.invalidate()
        self.draw()

    def select_part(self, delta):
        if self.editor.e.song:
            ids = [p["id"] for p in self.parts]
            index = ids.index(self.part) if self.part in ids else -1
            index = max(-1, min(len(ids) - 1, index + delta))
            part = ids[index] if index >= 0 else None
            if self.blocks(self.index, part):
                return
            self.part = part
            self.draw()
            if self.part is not None:
                top = self.ruler + self.lane * index
                visible = self.chart.canvasy(0)
                height = self.chart.winfo_height()
                if top < visible or top + self.lane > visible + height:
                    offset = top if top < visible else top + self.lane - height
                    self.scroll_rows("moveto", offset / (self.ruler + 2 + self.lane * len(ids)))

    def open_cell(self, event):
        self.click(event)
        if self.part is not None:
            self.editor.guard(self.edit_cell)

    def edit_cell(self):
        self.draw()
        self.code.focus_set()

    def apply_cell(self):
        if not self.dirty():
            return
        enabled, text = self.draft()
        entry_instruction(text)
        data = self.song_copy()
        section = data["timeline"][self.index]
        key = str(self.part)
        if self.scope.get() == "occurrence":
            section.setdefault("overrides", {})[key] = {"enabled": enabled, "source": text}
        else:
            self.set_scene_cell(data, section["scene"], key, enabled, text)
        self.finish_cell(data)

    def remove_override(self):
        data = self.data()
        section = data["timeline"][self.index]
        del section["overrides"][str(self.part)]
        if not section["overrides"]:
            del section["overrides"]
        self.finish_cell(data)

    def finish_cell(self, data):
        # Let the applied code replace the draft. Put the draft back if the song is refused.
        loaded, self.loaded = self.loaded, None
        try:
            self.editor.apply_song(data)
        except Exception:
            self.loaded = loaded
            raise
        self.invalidate()
        self.draw()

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
        self.require_applied()
        return self.song_copy()

    def song_copy(self):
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
            if song:
                self.make_song.pack_forget()
            elif not self.make_song.winfo_manager():
                self.make_song.pack(side="left", before=self.actions[0])
            if not song:
                self.part = None
                self.load_cell()
                self.update_code()
                self.heading.set("No arrangement")
                c.configure(scrollregion=(0, 0, 1, 1))
                self.labels.configure(scrollregion=(0, 0, 158, 1))
                c.create_text(
                    20,
                    24,
                    text="Choose Make Song from Grid… for a first arrangement, or Add Section… to build your own.",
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
                f"{song.names[self.index]} · from bar {1 + song.starts[self.index] / song.meter} · {length} bars"
                f"    /    {bars} bars total"
            )
            self.load_cell()
            factor = self.zoom_factor()
            self.scale = max(1, c.winfo_width() - 2) * factor / float(song.end)
            self.edges = [float(v) * self.scale for v in song.starts]
            # Turn the names of narrow sections upright, and shrink the rows to show more parts.
            narrow = min(b - a for a, b in zip(self.edges, self.edges[1:])) < 62
            self.ruler = 96 if narrow else 58
            self.lane = max(20, min(30, (c.winfo_height() - self.ruler - 2) // max(1, len(parts))))
            ruler, lane = self.ruler, self.lane
            bottom = ruler + lane * len(parts)
            c.configure(scrollregion=(0, 0, self.edges[-1] + 1, bottom + 2))
            self.labels.configure(scrollregion=(0, 0, 158, bottom + 2))
            if not native:
                self.labels.create_text(
                    12, 39, text="Playhead / part", anchor="w", font="TkHeadingFont", fill="#395553"
                )
                for j, p in enumerate(parts):
                    y = ruler + j * lane
                    label = p["sequence"] if p["sequence"] != "main" else p["instrument"]
                    self.labels.create_rectangle(5, y + 2, 38, y + lane - 2,
                                                 fill=part_colour(p["id"]), outline="")
                    self.labels.create_text(21, y + lane / 2, text=f"{p['id']}{ARROWS[p['direction']]}", font=("Menlo", -10, "bold"), fill=ink(part_colour(p["id"])))
                    self.labels.create_text(44, y + lane / 2, text=label, anchor="w", width=112, fill="#192f36")
                    self.labels.create_line(0, y + lane, 158, y + lane, fill="#d6ddda")
                for i, name in enumerate(song.names):
                    x, r = self.edges[i : i + 2]
                    active = i == self.index
                    c.create_rectangle(
                        x,
                        0,
                        r,
                        ruler,
                        fill="#c8e3de" if active else "#eef3f3",
                        outline="white",
                    )
                    fg = "#193c3a"
                    if 8 <= r - x < 62:
                        title, font = self.editor.fit_label(name, ruler - 12, min(11, int(r - x)), "bold")
                        c.create_text((x + r) / 2, ruler - 6, text=title, anchor="w", angle=90, font=font, fill=fg,
                                      tags="section_name")
                    elif r - x >= 62:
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
                        y = ruler + j * lane
                        override = e.project["song"]["timeline"][i].get("overrides", {}).get(str(p["id"]))
                        on = override["enabled"] if override else p["id"] in song.scenes[name]
                        c.create_rectangle(
                            x,
                            y,
                            r,
                            y + lane,
                            fill="#f0f6f3" if active else "white",
                            outline="#dbe2de",
                        )
                        if on:
                            c.create_rectangle(
                                x + 1,
                                y + 3,
                                max(x + 2, r - 1),
                                y + lane - 3,
                                fill=part_colour(p["id"]),
                                outline="",
                            )
                        text = e.project["song"].get("entryCells", {}).get(name, {}).get(str(p["id"]), "")
                        if override:
                            text = override["source"]
                            corner = min(9, r - x)
                            c.create_polygon(r-corner, y+1, r-1, y+1, r-1, y+corner,
                                             fill="#e5a21e", outline="#745418", tags="occurrence_override")
                        if text and r - x >= 44:
                            label = entry_caption(text)
                            summary, font = self.editor.fit_label(label, int(r-x-10), 12, "normal")
                            c.create_text(x + 4, y + lane / 2, anchor="w", font=font, text=summary,
                                          fill=ink(part_colour(p["id"])) if on else "#172e35", tags="entry_summary")
                        if active and self.part == p["id"]:
                            c.create_rectangle(x + 1, y + 1, r - 1, y + lane - 1,
                                               outline=SELECTION, width=2)
                    if active:
                        c.create_line(x, ruler - 2, r, ruler - 2, fill=SELECTION, width=3)
                self.cursor = c.create_line(0, 0, 0, bottom, fill="#c73c3c", width=2)
        self.update_code()
        if song:
            x = min(float(song.end), self.editor.t.audible) * self.scale
            if not native:
                self.chart.coords(self.cursor, x, 0, x, self.ruler + self.lane * len(parts))
            if self.follow.get() and self.editor.t.playing:
                left = self.chart.canvasx(0)
                if x < left or x > left + self.chart.winfo_width() - 2:
                    self.chart.xview_moveto(x / self.edges[-1])
        if native:
            graphics.draw_song(self)
