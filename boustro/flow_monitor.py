"""A transport-synchronised map of boustro's timed flows."""
import math
import tkinter as tk
from tkinter import ttk

from .core import EMPTY
from .flow_view import draw_flows, flow_cells, flow_fill, preview_launch
from .notation import ARROWS, notation, part_colour
from .panels import Panel
from .syntax import base_instruction, source


class FlowMonitor(ttk.Frame):
    def __init__(self, parent, editor):
        super().__init__(parent, padding=5)
        self.editor = editor
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        chart = Panel(self, "Flow map")
        chart.grid(row=0, column=0, sticky="nsew")
        self.heading = chart.heading
        ttk.Label(chart.body, text="◆  Entry       ━  Travelled path       ▶  Current cell",
                  padding=(8, 4)).pack(side="bottom", fill="x")
        self.canvas = tk.Canvas(chart.body, width=200, height=140, background="#121719",
                                highlightthickness=0, takefocus=True)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.pick_call)
        self.canvas.bind("<space>", lambda _: editor.guard(editor.pause if editor.t.playing else editor.play))

        side = ttk.Frame(self)
        side.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        preview = Panel(side, "Grid launch", inspector=True, padding=7)
        preview.pack(fill="x")
        self.picker = ttk.Combobox(preview.body, state="readonly", width=23)
        self.picker.pack(fill="x")
        self.picker.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.code = ttk.Label(preview.body, wraplength=218, justify="left", font=("Menlo", -12), padding=(0, 6))
        self.code.pack(anchor="w")

        live = Panel(side, "Active flows", inspector=True)
        live.pack(fill="both", expand=True, pady=(5, 0))
        self.routes = ttk.Treeview(live.body, columns=("part", "cell", "ends"),
                                   show="headings", selectmode="none", height=4)
        for key, title, width in (("part", "Playhead", 100), ("cell", "Cell", 75), ("ends", "End beat", 63)):
            self.routes.heading(key, text=title, anchor="w")
            self.routes.column(key, width=width, minwidth=35, anchor="w")
        scroll = ttk.Scrollbar(live.body, command=self.routes.yview)
        self.routes.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.routes.pack(fill="both", expand=True)
        self.calls = []
        self.map_key = self.signature = None
        self.live_rows = None

    def box(self, pos):
        x = self.ox + pos[0] * self.cw
        y = self.oy + pos[1] * self.ch
        return x, y, x + self.cw, y + self.ch

    def pick_call(self, event):
        if self.map_key is None:
            return
        cell = (math.floor((event.x-self.ox)/self.cw), math.floor((event.y-self.oy)/self.ch))
        if cell in self.calls:
            self.picker.current(self.calls.index(cell))
            self.draw()
        self.canvas.focus_set()

    def draw_map(self, e, width, height, future, selection):
        c = self.canvas
        c.delete("all")
        self.cw = max(1, width-42) / e.w
        self.ch = min(128, max(1, height-40) / e.h)
        self.ox, self.oy = 32, 26 + (max(1, height-40) - self.ch * e.h) / 2
        right, bottom = self.box((e.w-1, e.h-1))[2:]
        c.create_rectangle(self.ox, self.oy, right, bottom, fill="#1c2426", outline="#465457", tags="map")
        for x in range(0, e.w, max(1, math.ceil(24/self.cw))):
            l = self.ox + x*self.cw
            c.create_line(l, self.oy, l, bottom, fill="#313d40", tags="map")
            c.create_text(l+self.cw/2, self.oy-12, text=x, fill="#afbfbb", tags="map")
        for y in range(0, e.h, max(1, math.ceil(18/self.ch))):
            t = self.oy + y*self.ch
            c.create_line(self.ox, t, right, t, fill="#313d40", tags="map")
            c.create_text(self.ox-6, t+self.ch/2, text=y, anchor="e", fill="#afbfbb", tags="map")

        calls = {}
        for pos, scheduled in e.grid.copy().items():
            instr = future.get(pos, scheduled)
            if instr == EMPTY:
                continue
            l, t, r, b = self.box(pos)
            base = base_instruction(instr)
            if base.op == "call" and base.args[0] == "flow":
                label = notation(instr)[0]
                calls[pos] = f"({pos[0]}, {pos[1]})   {label}"
                c.create_rectangle(l+1, t+1, max(l+2,r-1), max(t+2,b-1),
                                   fill="#244640", outline="", tags="map")
                if self.cw >= 30 and self.ch >= 16:
                    arrow = next((a for a in ARROWS.values() if a in label), "◆")
                    c.create_text((l+r)/2, (t+b)/2, text=arrow, fill="#9ce7d0",
                                  font=("Helvetica", -16, "bold"), tags="map")
            elif min(self.cw, self.ch) >= 12:
                x, y = (l+r)/2, (t+b)/2
                c.create_oval(x-2, y-2, x+2, y+2, fill="#788d8b", outline="", tags="map")

        self.calls = sorted(calls, key=lambda p: (p[1], p[0]))
        self.picker.configure(values=[calls[p] for p in self.calls],
                              state="readonly" if calls else "disabled")
        if calls:
            self.picker.current(self.calls.index(selection) if selection in calls else 0)
        else:
            self.picker.set("No grid launches")
        self.heading.configure(text=f"Flow map   ·   {e.w} × {e.h}   ·   {len(calls)} grid launch{'es' if len(calls) != 1 else ''}")

    def draw(self):
        graphics = getattr(self.editor, "graphics", None)
        if graphics and hasattr(graphics, "draw_flows"):
            if graphics.active == "flows":
                graphics.draw_flows()
            return
        ui, c = self.editor, self.canvas
        e, beat = ui.e, ui.t.audible
        width, height = c.winfo_width(), c.winfo_height()
        if min(width, height) < 2:
            return
        focus = int(ui.selected.get()) if ui.selected.get() else None
        index = self.picker.current()
        head = e.heads.get(focus)
        frame = e.frames[head.sequence] if head else None
        state = (e, e.grid_revision, e.w, e.h, width, height, beat, e.now, e.serial, e.counter,
                 ui.t.playing, ui.t.count_number, focus, frame, index, tuple(h.status for h in e.heads.values()))
        if state == self.signature:
            return
        self.signature = state

        # Only undo writes that the scheduler has performed ahead of the audible beat.
        future = {}
        for when, _, kind, data in reversed(tuple(e.trace)):
            if float(when) <= beat:
                break
            if kind == "write":
                future.update(data)
        key = (e, e.grid_revision, e.w, e.h, width, height, tuple(future.items()))
        if key != self.map_key:
            same_project = self.map_key and self.map_key[0] is e
            selection = self.calls[index] if same_project and index >= 0 else ui.sel
            self.draw_map(e, width, height, future, selection)
            self.map_key = key
            index = self.picker.current()
        c.delete("!map")
        stacks, trails = ui.audible_routes(tuple(e.trace))
        live = any(stacks.values())
        cell = self.calls[index] if index >= 0 else None
        launch = None
        if cell is not None:
            instr = future.get(cell, e.grid.get(cell, EMPTY))
            launch = preview_launch(instr, cell, frame, (e.w, e.h))
            program = source(instr)
            self.code.configure(text=program if len(program) <= 144 else program[:143] + "…")
            if not live:
                c.create_rectangle(*self.box(cell), outline="#dcf69b", width=2)
        else:
            self.code.configure(text="No flow commands on this grid. Try Compass Rose in Examples → Routing and flows.")
        for pos, (part, current) in flow_cells(stacks, trails, focus).items():
            l, t, r, b = self.box(pos)
            c.create_rectangle(l, t, r, b, outline="#c8d7d2", fill=flow_fill("#ffffff", part, current))
            if self.cw >= 45 and self.ch >= 28:
                label = notation(future.get(pos, e.grid.get(pos, EMPTY)))[0]
                if label:
                    label, font = ui.fit_label(label, int(self.cw-20), 14, "bold")
                    c.create_text((l+r)/2, (t+b)/2, text=label, font=font, fill="#203b42")
        draw_flows(c, self.box, (e.w, e.h), cell, None if live else launch, stacks, trails, beat, focus)

        rows = []
        for i, stack in stacks.items():
            if not stack:
                continue
            route = stack[-1]
            path = trails[id(route)]
            position = "—"
            if path:
                x, y, direction = path[-1]
                position = f"{ARROWS[direction]} ({x}, {y})"
            rows.append((i, f"{i}  {e.heads[i].sequence}", position, str(route.end)))
        if rows != self.live_rows:
            self.live_rows = rows
            visible = {str(row[0]) for row in rows} if rows else {"empty"}
            for old in self.routes.get_children():
                if old not in visible:
                    self.routes.delete(old)
            for i, name, position, end in rows:
                values = (name, position, end)
                if self.routes.exists(str(i)):
                    self.routes.item(str(i), values=values)
                else:
                    tag = f"part{i}"
                    self.routes.tag_configure(tag, foreground=part_colour(i))
                    self.routes.insert("", "end", iid=str(i), values=values, tags=(tag,))
            if not rows and not self.routes.exists("empty"):
                self.routes.insert("", "end", iid="empty", values=("None active", "", ""))
