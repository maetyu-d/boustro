import re
import math
import shutil
import heapq
import copy
import reprlib
from collections import deque
from functools import lru_cache
from tkinter.scrolledtext import ScrolledText
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
from pathlib import Path
from .core import DIR, Engine, EMPTY, F, require, source, parse, parse_cell, positive, ramp_control, ramp_level
from .catalogue import GROUPS
from .files import (
    EXAMPLES,
    authored_for_save,
    engine_at_section,
    captured_project,
    load,
    new_project,
    save_project_folder,
    write,
    snapshot,
    restart,
    store_instrument,
)
from .audio_settings import load_blocks, save_blocks
from .server import playback_block, AUTO_LIVE_BLOCK, BLOCK_SIZES, Server
from .editor_transport import EditorTransport
from .material import transformed
from .history import EditHistory, ScoreEdit, carry_change
from .places import addresses, check_rename, count, followed, marked, mentions, names_in, pasted, rewritten
from .syntax import base_instruction, bind
from .load_meter import LoadMeter
from .panels import CodeBox, Panel
from .layout import GridLayout, INSPECTOR_WIDTH
from .flow_view import audible_flows, draw_flows, flow_cells, flow_fill, preview_launch
from .flow_monitor import FlowMonitor
from .notation import ARROWS, PITCH_NAMES, SELECTION, WHEEL, ink, notation, overview_label, part_colour, pitch_paper, pitch_colours, in_scale, row_scales, written_interval
from .arranger import ArrangementView, SongDialog
from .dialogs import fields, show_phrase_events
from .render import Exporter
from .instruments import controls, standard_banks
from .phrases import cell_phrase, converted_row, needs_step, unused_name
from .audition import Audition, capture_head, phrase_events, vary_phrase
from .form import FORM, song_from_grid
from .parts import add_part, shared_harmony, starter_cells, unused
from .starters import STARTERS
from .voice_browser import Voice, VoiceBrowser

class Editor:
    def __init__(self, root, path, *, block_size=None):
        self.root = root

        @lru_cache(maxsize=2048)
        def fit_label(text, width, size, weight):
            for px in range(size, 9, -1):
                font = ("Helvetica", -px, weight)
                if root.tk.call("font", "measure", font, text) <= width:
                    return text, font
            font = ("Helvetica", -10, weight)
            prefix = text[:max(0, width // 2)]
            while prefix and root.tk.call("font", "measure", font, prefix + "…") > width:
                prefix = prefix[:-1]
            return prefix + "…", font

        self.fit_label = fit_label
        self.path = Path(path)
        self.e = load(path)
        self.asset_dir = self.path.parent
        self.saved_project = copy.deepcopy(self.e.project)
        self.server = None
        self.osc_output = None
        from .osc_output import load_settings
        self.osc_destination, self.osc_routes = load_settings()
        self.audition = Audition()
        self.exporter = Exporter()
        self.silent = tk.BooleanVar(value=False)
        self.count_in = tk.BooleanVar(value=True)
        self.saved_playback_block, wav_block = load_blocks()
        self.active_playback_block = self.saved_playback_block if block_size is None else block_size
        self.block_size = tk.IntVar(value=self.active_playback_block)
        self.wav_block_size = tk.IntVar(value=wav_block)
        self.fit_grid = True
        self.zoom = 1.0
        self.row_scale = 60
        self.scroll = [0, 0]
        self.sel = (0, 0)
        self.anchor = self.sel
        self.copied = None
        self.copied_names = {}
        self.follow = tk.BooleanVar()
        self.show_flows = tk.BooleanVar(value=True)
        self.selected = tk.StringVar(value=str(min(self.e.heads, default="")))
        self.message = tk.StringVar()
        self.beat = tk.StringVar()
        self.detail_text = None
        root.title("boustro · " + self.path.name)
        root.geometry("1080x640")
        root.minsize(800, 460)
        menu = tk.Menu(root)
        root.config(menu=menu)

        def submenu(parent, title):
            child = tk.Menu(parent, tearoff=0)
            parent.add_cascade(label=title, menu=child)
            return child

        def command(parent, label, callback):
            parent.add_command(label=label, command=lambda: self.guard(callback))

        file_menu = submenu(menu, "File")
        command(file_menu, "New Project", self.new)
        starters = submenu(file_menu, "New from Starter")
        for starter in STARTERS:
            command(starters, starter.label, lambda item=starter: self.new(item))
        command(file_menu, "Open…", self.open)
        command(file_menu, "Open Project Folder…", self.open_folder)
        examples_menu = submenu(file_menu, "Examples")
        def open_example(example):
            view = {"grid": self.grid_view, "flows": self.flows, "arrangement": self.arrangement}
            self.open_path(EXAMPLES / example.path, view=view[example.view])

        for label, scores in GROUPS:
            if label == "Full pieces":
                examples_menu.add_separator()
            group = submenu(examples_menu, label)
            for example in scores:
                command(group, example.label, lambda item=example: open_example(item))
        file_menu.add_separator()
        command(file_menu, "Save", self.save)
        command(file_menu, "Save As…", self.save_as)
        command(file_menu, "Save Evolved Snapshot…", self.save_snapshot)
        command(file_menu, "Move Project…", self.move_project)
        file_menu.add_separator()
        command(file_menu, "Export Stereo WAV…", self.export_wav)

        self.edit_menu = submenu(menu, "Edit")
        command(self.edit_menu, "Undo Grid Edit", lambda: self.reverse(False))
        command(self.edit_menu, "Redo Grid Edit", lambda: self.reverse(True))
        self.edit_menu.add_separator()
        command(self.edit_menu, "Cut Rectangle", self.cut_rectangle)
        command(self.edit_menu, "Copy Rectangle", self.copy)
        command(self.edit_menu, "Paste Rectangle", self.paste)
        command(self.edit_menu, "Paste at Active Cell", self.paste_at_cell)
        command(self.edit_menu, "Clear Rectangle", self.clear_rectangle)
        self.edit_menu.add_separator()
        command(self.edit_menu, "Select Entire Grid", self.select_grid)
        command(self.edit_menu, "Mirror Columns", lambda: self.mirror_rectangle("x"))
        command(self.edit_menu, "Mirror Rows", lambda: self.mirror_rectangle("y"))
        command(
            self.edit_menu,
            "Transform Selection…",
            lambda: self.transform(
                simpledialog.askstring(
                    "Transform", "Material method, e.g. repeat(x: 2)"
                )
            ),
        )

        score_menu = submenu(menu, "Score")
        command(score_menu, "Add Part…", lambda: VoiceBrowser(self))
        command(score_menu, "Make Song from Grid…", self.make_song)
        score_menu.add_separator()
        command(score_menu, "Set Tempo…", self.tempo)
        command(score_menu, "Resize Grid…", self.resize_grid)
        score_menu.add_separator()
        playheads_menu = submenu(score_menu, "Playheads")
        command(playheads_menu, "Add Playhead…", self.add_head)
        command(
            playheads_menu, "Edit Selected Playhead…", lambda: self.add_head(edit=True)
        )
        command(playheads_menu, "Assign to Sequence…", self.assign)
        command(playheads_menu, "Duplicate Selected Playhead", self.duplicate_head)
        playheads_menu.add_separator()
        command(playheads_menu, "Remove Selected Playhead…", self.remove_head)
        sequences_menu = submenu(score_menu, "Sequences")
        command(sequences_menu, "Create Sequence from Selection…", self.create_sequence)
        command(sequences_menu, "Select Sequence…", self.select_sequence)
        command(
            sequences_menu, "Redefine Sequence from Selection…", self.redefine_sequence
        )
        command(sequences_menu, "Copy Sequence to Cell…", self.instance)
        regions_menu = submenu(score_menu, "Regions")
        command(regions_menu, "Name Selected Region…", self.name_region)
        command(regions_menu, "Select Named Region…", self.select_region)
        command(regions_menu, "Redefine Region from Selection…", self.redefine_region)

        places_menu = submenu(score_menu, "Places")
        command(places_menu, "Name This Place…", self.name_place)
        command(places_menu, "Rename Place…", self.rename_place)

        phrase_menu = submenu(menu, "Phrase")
        command(phrase_menu, "Convert Row to Phrase…", self.convert_row)
        phrase_menu.add_separator()
        command(phrase_menu, "Capture Phrase…", self.capture_phrase)
        command(phrase_menu, "Inspect Phrase Events…", self.inspect_phrase)
        command(phrase_menu, "Edit Captured Phrase…", self.edit_phrase)
        phrase_menu.add_separator()
        command(phrase_menu, "Undo Phrase Edit", lambda: self.reverse_phrase(False))
        command(phrase_menu, "Redo Phrase Edit", lambda: self.reverse_phrase(True))
        command(phrase_menu, "Restore Original Capture", self.restore_phrase)
        phrase_menu.add_separator()
        command(
            phrase_menu, "Audition Phrase", lambda: self.preview_phrase(False)
        )
        command(
            phrase_menu, "Audition Mirrored Phrase", lambda: self.preview_phrase(True)
        )
        phrase_menu.add_separator()
        command(phrase_menu, "Save Phrase as Project…", self.save_phrase)
        command(phrase_menu, "Export Phrase as WAV…", self.export_phrase_wav)

        instruments = submenu(menu, "Instruments")
        command(instruments, "Browse and Audition…", self.audition_instrument)
        command(instruments, "Import SynthDefs…", self.import_instrument)
        effects = submenu(menu, "Effects")
        from .effects import STOCK_RETURNS
        for preset, (title, _, _) in STOCK_RETURNS.items():
            command(effects, f"Add {title}…", lambda key=preset: self.import_effect(key))
        command(effects, "Import Effect SynthDef…", lambda: self.import_effect(None))
        returns = submenu(effects, "Insert Send in Cell Editor")
        def list_returns():
            returns.delete(0, "end")
            for alias in self.e.effects:
                command(returns, alias, lambda name=alias: self.use_template(f"send(\\{name}, 0.3)"))
            if not self.e.effects:
                returns.add_command(label="No returns in this project", state="disabled")
        returns.configure(postcommand=list_returns)

        instruments.add_separator()
        for family, bank in standard_banks(EXAMPLES).items():
            presets = submenu(instruments, f"{family} presets")
            for key in sorted(bank, key=str.casefold):
                title = key
                if family == "Galdr":
                    title = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key[len("galdr"):]) or "Init"
                command(presets, title, lambda group=family, name=key: VoiceBrowser(self, preset=(group, name)))

        playback = submenu(menu, "Playback")
        command(playback, "External OSC Output…", self.configure_osc)
        playback.add_separator()
        command(playback, "Play", self.play)
        command(playback, "Pause", self.pause)
        command(playback, "Stop", self.stop)
        command(playback, "All Sound Off", self.all_sound_off)
        playback.entryconfigure("All Sound Off", accelerator="Esc")
        playback.add_separator()
        playback.add_checkbutton(label="One-bar count-in", variable=self.count_in)
        playback.add_checkbutton(label="Silent playback", variable=self.silent,
                                 command=lambda: self.guard(self.change_silent))
        playback.add_separator()
        command(playback, "Restart on Current Grid", lambda: self.reset(False))
        command(playback, "Restore Authored Grid", lambda: self.reset(True))
        playback.add_separator()
        server_menu = submenu(playback, "Audio server")
        command(server_menu, "Start private scsynth", lambda: self.audio(True))
        command(server_menu, "Connect to localhost", lambda: self.audio(False))
        command(server_menu, "Disconnect", self.disconnect)
        server_menu.add_separator()
        blocks = submenu(playback, "Processing block size")
        timing_menu = submenu(blocks, "Private playback")
        wav_menu = submenu(blocks, "WAV export")
        timing_menu.add_radiobutton(label="Automatic (by project)", value=AUTO_LIVE_BLOCK,
                                    variable=self.block_size, command=lambda: self.guard(self.change_block_size))
        timing_menu.add_separator()
        for size in BLOCK_SIZES:
            label = "1 sample" if size == 1 else f"{size} samples"
            timing_menu.add_radiobutton(label=label, value=size, variable=self.block_size,
                                        command=lambda: self.guard(self.change_block_size))
            wav_menu.add_radiobutton(label=label, value=size, variable=self.wav_block_size,
                                     command=self.remember_blocks)

        view_menu = submenu(menu, "View")
        command(view_menu, "Grid", lambda: self.views.select(self.grid_view))
        command(view_menu, "Arrangement", self.arrange_song)
        command(view_menu, "Flows", lambda: self.views.select(self.flows))
        view_menu.add_separator()
        command(view_menu, "Reset Grid Layout", lambda: self.grid_layout.reset())

        bar = ttk.Frame(root, padding=(8, 5))
        bar.pack(fill="x")
        for label, fn in [
            ("Play", self.play),
            ("Pause", self.pause),
            ("Stop", self.stop),
            ("All Sound Off", self.all_sound_off),
        ]:
            if label == "All Sound Off":
                ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=9)
            ttk.Button(
                bar,
                text=label,
                width=len(label) if label != "All Sound Off" else 10,
                command=lambda f=fn: self.guard(f),
            ).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=9)
        self.load_meter = LoadMeter(bar)
        self.load_meter.pack(side="left")
        ttk.Label(bar, textvariable=self.beat, font=("Helvetica Neue", -13, "bold"), anchor="e", width=1).pack(side="right", padx=8, fill="x", expand=True)
        ttk.Separator(root).pack(fill="x")
        # Reserve the status line before the expanding notebook claims the window.
        ttk.Label(root, padding=(9, 3), textvariable=self.message, anchor="w").pack(side="bottom", fill="x")
        ttk.Separator(root).pack(side="bottom", fill="x")
        self.views = ttk.Notebook(root)
        self.views.pack(fill="both", expand=True)
        body = ttk.Frame(self.views, padding=5)
        self.grid_view = body
        self.arrangement = ArrangementView(self.views, self)
        self.flows = FlowMonitor(self.views, self)
        self.views.add(body, text="Grid")
        self.views.add(self.arrangement, text="Arrangement")
        self.views.add(self.flows, text="Flows")
        self.views.bind("<<NotebookTabChanged>>", self.change_view)
        split = tk.PanedWindow(
            body, orient="horizontal", sashwidth=7, sashrelief="flat",
            opaqueresize=True, borderwidth=0, background="#d4dddd",
        )
        split.pack(fill="both", expand=True)
        score = Panel(split, "Score grid")
        workspace = score.body
        split.add(score, minsize=300, stretch="always")
        self.grid_tools = tk.Frame(score.header, background=score.header.cget("background"))
        self.grid_tools.pack(side="right", padx=6, pady=2, before=score.heading)
        self.grid_caption = score.heading
        for label, factor in (("−", 0.8), ("+", 1.25)):
            ttk.Button(
                self.grid_tools,
                text=label,
                width=2,
                command=lambda f=factor: self.scale(f),
            ).pack(side="left")
        ttk.Button(self.grid_tools, text="Fit", width=3, command=self.fit_view).pack(side="left")
        ttk.Checkbutton(self.grid_tools, text="Flows", variable=self.show_flows,
                        command=self.draw).pack(side="left")
        ttk.Checkbutton(self.grid_tools, text="Follow", variable=self.follow).pack(
            side="left"
        )
        self.flow_key = ttk.Label(workspace, anchor="w", padding=(7, 2))
        self.canvas = tk.Canvas(workspace, bg="#e4eaed", highlightthickness=0, takefocus=True)
        self.canvas.pack(side="left", fill="both", expand=True)
        side = tk.PanedWindow(
            split, orient="vertical", sashwidth=7, sashrelief="flat",
            opaqueresize=True, borderwidth=0, background="#d4dddd",
        )
        split.add(side, width=INSPECTOR_WIDTH, minsize=242, stretch="never")
        cell = Panel(side, "Cell", inspector=True, padding=6)
        side.add(cell, minsize=178, stretch="never")
        self.coord = cell.heading
        template_button = ttk.Menubutton(cell.body, text="Use template…")
        template_button.pack(anchor="w", pady=(0, 4))
        templates = tk.Menu(template_button, tearoff=False)
        template_button.configure(menu=templates)
        def template(group, title, instruction):
            command(group, title, lambda: self.use_template(instruction))

        group = submenu(templates, "Notes and rhythm")
        for title, instruction in (
            ("Note", "note(0, step: 1/4)"),
            ("Rest", "rest(1/4)"),
            ("Chord", "note([0, 2, 4])"),
            ("Transposed note", "transpose(7, { note(0, step: 1/4) })"),
            ("Ratchet", "note(0, step: 1/4, hits: 3)"),
            ("Rhythmic mask", "mask([1, 0, 1, 1], { note(0, step: 1/4) }, rotate: 0)"),
            ("Emit", "emit(0)"),
        ):
            template(group, title, instruction)
        group = submenu(templates, "Harmony")
        template(group, "Set shared harmony", r"harmony(\band, root:D3, mode:\dorian)")
        template(group, "Follow shared harmony", r"followHarmony(\band)")
        template(group, "Local scale", r"scale(\major, root:C4)")
        template(group, "Diatonic seventh", "chord(0, voices:4, step:2, hold:1)")
        template(group, "Inverted chord", "chord(0, inversion:1)")
        template(group, "Spread chord", "chord(0, voices:4, spread:1)")
        template(group, "Drop 2", "chord(0, voices:4, drop:2)")
        template(group, "Voice-led seventh", "chord(3, voices:4, voiceLead:true)")
        template(group, "Restore instrument tuning", r"followHarmony(\off)")
        group = submenu(templates, "Audio sampling")
        template(group, "Record the mix", r"recordAudio(\take, beats: 4)")
        template(group, "Replay a sample", r"replayAudio(\take, duration: 1)")
        template(group, "Replay at a chosen speed", r"replayAudio(\take, speed: 1.5)")
        template(group, "Reverse a slice", r"replayAudio(\take, slice:2, slices:8, reverse:true)")
        template(group, "Reorder slices", r"chop(\take, 8, [0,2,3,6,1,4,5,7], 1/4)")
        group = submenu(templates, "Composition")
        for title, instruction in (
            ("Define swing", r"groove(\tilt, swing:0.57, division:1/4)"),
            ("Apply groove", r"useGroove(\tilt, amount:0.8)"),
            ("Define pattern", r"p = pattern([0,2,4,7]).every(2,\reverse)"),
            ("Next pattern note", "note(p.next())"),
            ("Define modulator", r"mod(\glow, sine(8))"),
            ("Modulate cutoff", r"modulate(\cutoff, \glow, 450, 3600)"),
            ("Roman chord", r"chord(\Imaj7, common:true)"),
            ("Answer an onset", r"when(0, \onset, { note(triggerDegree+7) })"),
            ("Path flow", r"flow(path:[\right,\right,\down,\left], cells:4, beats:1)"),
            ("Split and merge", r"splitFlow([\left,\right], beats:2, collision:\merge)"),
            ("Evolve a variable", "evolve(over:8, intensity:[0,1])"),
            ("Write a phrase", "def riff = phrase([0, 0], [1, 4], [3/2, 7], beats:2)"),
            ("Write a step pattern", "def pulse = steps([0, _, 0, 4], step:1/2, amp:[0.1, 0.06])"),
            ("Play a phrase", "play(riff)"),
            ("Name a variation", "def fill = riff.with([3/2, hits:2])"),
            ("Change notes in a phrase", "play(riff.without(1).with([3/2, hits:2]))"),
            ("Define a function", "def bell(n) { note(n, step:1/4, hold:1/5) }"),
            ("Weighted choice", "note(choose([0,2,4,7], weights:[4,2,2,1]))"),
            ("Random walk", "note(walk(min:0,max:7,step:1))"),
            ("Markov chain", r"note(markov(\tune, [[0,2,4],[2,0,4],[4,0]]))"),
        ):
            template(group, title, instruction)
        group = submenu(templates, "Control and state")
        for title, instruction in (
            ("Set defaults", "set(step: 1/4, hold: 1/8)"),
            ("Set part gain", "gain(-6)"),
            ("Fade part gain", "gain(to: 0, beats: 8)"),
            ("Ramp a control", r"ramp(\cutoff, to: 3200, beats: 8)"),
            ("Local variable", "pitch = (t * 3) % 7"),
        ):
            template(group, title, instruction)
        group = submenu(templates, "Vocoder")
        for title, instruction in (
            ("Classic bands", r"vocode(\classic, source: 0, bands: 16, amount: 0.7)"),
            ("Alternate two sources", r"vocode(\classic, source: 0, alternate: 1, bands: 32)"),
            ("Reverse bands", r"vocode(\classic, source: 0, mapping: \reverse)"),
            ("FFT", r"vocode(\fft, source: 0, size: 1024, smear: 4, amount: 0.6)"),
            ("Freeze FFT envelope", r"vocode(\fft, source: 0, freeze: 1/4)"),
            ("Bypass vocoder", r"vocode(\off)"),
        ):
            template(group, title, instruction)
        group = submenu(templates, "Spectral processing")
        for title, instruction in (
            ("Transfer envelope", r"spectral(\envelope, source: 0, amount: 0.7)"),
            ("Morph spectrum", r"spectral(\morph, source: 0, amount: 0.5)"),
            ("Freeze spectrum", r"spectral(\freeze, after: 1/12)"),
            ("Spectral memory", r"spectral(\memory, decay: 4, amount: 0.5)"),
            ("Bypass", r"spectral(\off)"),
        ):
            template(group, title, instruction)
        group = submenu(templates, "Routing")
        for title, instruction in (
            ("Branch", r"branch(t % 8 == 0, \down, \right)"),
            ("Stop", "stop()"),
            ("Flow-step melody", "note([0, 2, 4, 2][flowStep % 4], amp: 0.1 + 0.1 * flowProgress)"),
        ):
            template(group, title, instruction)
        group.add_separator()
        for title, curve in (("Timed flow", None), ("Accelerating flow", "accelerate"),
                             ("Decelerating flow", "decelerate")):
            headings = submenu(group, title)
            for direction, arrow in ARROWS.items():
                command(headings, f"{arrow}  {direction.title()}",
                        lambda d=direction, c=curve: self.use_flow_template(d, c))
        templates.add_separator()
        template(templates, "Empty cell", "")
        self.input = CodeBox(cell.body, height=4, wrap="char")
        self.draft_state = None
        self.draft_status = ttk.Label(cell.body, wraplength=222)
        self.draft_status.bind("<Configure>", lambda event:
                               self.draft_status.configure(wraplength=max(1, event.width - 4)))
        actions = ttk.Frame(cell.body)
        actions.pack(side="bottom", fill="x", pady=(4, 0))
        self.draft_status.pack(side="bottom", fill="x", pady=(3, 0))
        self.input.pack(fill="both", expand=True)
        self.commit_cell = ttk.Button(actions, text="Commit", width=7,
                                      command=lambda: self.guard(self.edit))
        self.commit_cell.pack(side="left")
        self.revert_cell = ttk.Button(actions, text="Revert", width=7, command=self.refresh)
        self.revert_cell.pack(side="left")
        playhead = Panel(side, "Playhead inspector", inspector=True, padding=6)
        side.add(playhead, minsize=104, stretch="always")
        head_row = ttk.Frame(playhead.body)
        head_row.pack(fill="x")
        self.playhead_heading = playhead.heading
        self.head_badge = tk.Label(head_row, font=("Menlo", -11, "bold"), fg="white", padx=4)
        self.head_badge.pack(side="left", padx=(0, 5))
        self.picker = ttk.Combobox(
            head_row, textvariable=self.selected, state="readonly", width=4
        )
        self.picker.pack(side="left")
        self.head_name = ttk.Label(head_row)
        self.head_name.pack(side="left", fill="x", expand=True, padx=5)
        control_row = ttk.Frame(playhead.body)
        control_row.pack(fill="x", pady=(4, 0))
        self.control_name = tk.StringVar()
        self.control_picker = ttk.Combobox(control_row, textvariable=self.control_name,
                                          state="readonly", width=5)
        self.control_picker.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        control_row.columnconfigure(0, weight=1)
        self.control_picker.bind("<<ComboboxSelected>>", lambda _: self.update_control_actions())
        self.control_set = ttk.Button(control_row, text="Set…", width=3,
                                     command=lambda: self.guard(lambda: self.control_draft(False)))
        self.control_ramp = ttk.Button(control_row, text="Ramp…", width=5,
                                      command=lambda: self.guard(lambda: self.control_draft(True)))
        self.control_set.grid(row=0, column=1)
        self.control_ramp.grid(row=0, column=2)
        self.control_binding = None
        self.details = ScrolledText(
            playhead.body,
            wrap="word",
            borderwidth=0,
            highlightthickness=0,
            font="TkDefaultFont",
            padx=7, pady=7,
            state="disabled",
        )
        self.details.pack(fill="both", expand=True, pady=8)
        self.grid_layout = GridLayout(split, side, cell)
        c = self.canvas
        c.bind("<Button-1>", lambda ev: self.select(ev, False))
        c.bind("<Shift-Button-1>", lambda ev: self.select(ev, True))
        c.bind("<B1-Motion>", lambda ev: self.select(ev, True))
        c.bind("<ButtonPress-2>", self.panstart)
        c.bind("<B2-Motion>", self.pan)
        c.bind("<ButtonPress-3>", self.panstart)
        c.bind("<B3-Motion>", self.pan)
        c.bind("<MouseWheel>", lambda ev: self.scale(1.1 if ev.delta > 0 else 1 / 1.1))
        for key, delta in [
            ("Left", (-1, 0)),
            ("Right", (1, 0)),
            ("Up", (0, -1)),
            ("Down", (0, 1)),
        ]:
            c.bind(
                "<" + key + ">", lambda ev, d=delta: self.move(d, bool(ev.state & 1))
            )
        for key, fn in [
            ("space", lambda: self.pause() if self.t.playing else self.play()),
            ("plus", lambda: self.scale(1.25)),
            ("minus", lambda: self.scale(0.8)),
            ("Return", self.input.focus_set),
            ("Control-c", self.copy),
            ("Control-v", self.paste),
        ]:
            c.bind("<" + key + ">", lambda ev, f=fn: self.guard(f))
        mac = root.tk.call("tk", "windowingsystem") == "aqua"
        modifier = "Command" if mac else "Control"
        for number, name in enumerate(("Grid", "Arrangement", "Flows"), 1):
            view_menu.entryconfigure(name, accelerator=f"{'Cmd' if mac else 'Ctrl'}+{number}")
        for redo, name, key, hint in [
            (False, "Undo Grid Edit", "z", "Z"),
            (True, "Redo Grid Edit", "Shift-Z", "Shift+Z"),
        ]:
            self.edit_menu.entryconfigure(
                name, accelerator=("Cmd+" if mac else "Ctrl+") + hint
            )
            c.bind(f"<{modifier}-{key}>", lambda event, r=redo: self.history_key(r))
            self.input.bind(
                f"<{modifier}-{key}>",
                lambda event, r=redo: self.history_key(r, draft=True),
            )
        if mac:
            self.input.bind("<Command-Return>", lambda ev: self.guard(self.edit) or "break")
        self.input.bind("<Control-Return>", lambda ev: self.guard(self.edit) or "break")
        for key, dx, dy in [
            ("Left", -1, 0),
            ("Right", 1, 0),
            ("Up", 0, -1),
            ("Down", 0, 1),
        ]:
            c.bind("<Alt-" + key + ">", lambda ev, x=dx, y=dy: self.scroll_by(x, y))
        root.bind("<Escape>", lambda event: self.guard(self.all_sound_off))
        root.protocol("WM_DELETE_WINDOW", self.close)
        if root.tk.call("tk", "windowingsystem") == "aqua":
            root.createcommand("tk::mac::Quit", self.close)
        self.graphics = None
        self.install(self.e)
        if mac:
            try:
                from .graphics.native import Graphics
            except ModuleNotFoundError as exc:
                if exc.name != "PySide6":
                    raise
            else:
                root.update_idletasks()
                self.graphics = Graphics(self)
        root.bind(f"<{modifier}-1>", lambda _: self.views.select(self.grid_view))
        root.bind(f"<{modifier}-2>", lambda _: self.arrange_song())
        root.bind(f"<{modifier}-3>", lambda _: self.views.select(self.flows))
        self.views.select(self.arrangement if self.e.song else self.grid_view)
        c.focus_set()
        self.tick()

    def guard(self, fn):
        try:
            fn()
        except Exception as exc:
            self.message.set(str(exc))

    def install(self, e):
        self.phrase_undo = deque(maxlen=16)
        self.phrase_redo = deque(maxlen=16)
        self.original_phrase = None
        self.phrase = None
        self.e = e
        self.history = EditHistory(e)
        self.update_history_menu()
        self.t = EditorTransport(e, self.server)
        self.t.osc_output = self.osc_output
        self.t.audible = float(e.now)
        self.picker["values"] = list(sorted(e.heads))
        if self.selected.get() not in [str(i) for i in e.heads]:
            self.selected.set(str(min(e.heads, default="")))
        self.sel = (min(self.sel[0], e.w - 1), min(self.sel[1], e.h - 1))
        self.anchor = self.sel
        self.refresh()
        self.message.set(
            "Ready · "
            + (
                "scsynth"
                if self.server
                else "silent playback"
                if self.silent.get()
                else "audio starts on Play"
            )
        )

    def refresh(self):
        n = self.e.grid.get(self.sel, EMPTY)
        self.input.delete("1.0", "end")
        self.input.insert("1.0", self.e.cell_text(self.sel))
        self.displayed = n
        self.input.edit_reset()
        self.input.edit_modified(False)
        self.draft_state = None
        self.coord.config(text="Cell editor   ·   (%d, %d)" % self.sel)
        self.update_draft()

    def use_template(self, instruction):
        self.input.edit_separator()
        self.input.replace("1.0", "end-1c", instruction)
        self.input.edit_separator()
        self.input.focus_set()
        self.update_draft()

    def use_flow_template(self, direction, curve):
        dx, dy = DIR[direction]
        col, row = self.sel
        x, y = (col + dx) % self.e.w, (row + dy) % self.e.h
        if (x, y) == self.sel:
            # On a one-row or one-column world, start off the caller if possible.
            x, y = (col + 1) % self.e.w, (row + 1) % self.e.h
        timing = rf", curve: \{curve}" if curve else ""
        name = names_in(self.e.places, self.e.rect(x, y, 1, 1)).get((0, 0))
        self.use_template(rf"flow(from: {name or f'world.cell({x}, {y})'}, direction: \{direction}, beats: 4{timing})")

    def update_draft(self):
        dirty = bool(self.input.edit_modified())
        if not dirty and self.draft_state and not self.draft_state[1]:
            return
        text = self.input.get("1.0", "end-1c")
        state = text, dirty
        if state == self.draft_state:
            return
        self.draft_state = state
        self.input.colour()
        valid = True
        status = "No draft changes"
        if dirty:
            try:
                node = parse_cell(text,custom=self.e.definitions)[1]
                status = "Draft · empty cell" if node == EMPTY else "Draft · syntax OK"
            except ValueError as exc:
                valid = False
                status = f"Syntax · {exc}"
        self.draft_status.configure(text=status)
        self.commit_cell.state(["!disabled" if valid and dirty else "disabled"])
        self.revert_cell.state(["!disabled" if dirty else "disabled"])

    def draft_blocks_navigation(self):
        if self.input.edit_modified():
            self.message.set("Commit or revert this cell before moving to another.")
            return True
        return False

    def rect(self):
        x, y = map(min, zip(self.anchor, self.sel))
        return self.e.rect(
            x,
            y,
            abs(self.anchor[0] - self.sel[0]) + 1,
            abs(self.anchor[1] - self.sel[1]) + 1,
        )

    def select(self, ev, extend):
        self.canvas.focus_set()
        w, h = self.size()
        ox, oy = self.origin()
        x, y = int((ev.x - ox) // w), int((ev.y - oy) // h)
        if not (0 <= x < self.e.w and 0 <= y < self.e.h):
            return
        if self.draft_blocks_navigation():
            return
        self.sel = (x, y)
        if not extend:
            self.anchor = self.sel
        self.refresh()

    def move(self, d, extend):
        if self.draft_blocks_navigation():
            return
        x, y = self.sel
        self.sel = (
            max(0, min(self.e.w - 1, x + d[0])),
            max(0, min(self.e.h - 1, y + d[1])),
        )
        if not extend:
            self.anchor = self.sel
        self.refresh()
        if self.graphics and self.graphics.active == "grid":
            self.graphics.grid.follow(*self.sel)

    def size(self):
        return 190 * self.zoom, self.row_scale * self.zoom

    def origin(self):
        w, h = self.size()
        return (
            max(8, (self.canvas.winfo_width() - self.e.w * w) / 2) - self.scroll[0],
            max(8, (self.canvas.winfo_height() - self.e.h * h) / 2) - self.scroll[1],
        )

    def fit_view(self):
        if self.graphics and self.graphics.active == "grid":
            self.graphics.grid.fit()
        self.fit_grid = True
        self.draw()

    def scale(self, f):
        if self.graphics and self.graphics.active == "grid":
            self.graphics.grid.zoomCentre(f)
            return
        self.fit_grid = False
        old = self.zoom
        self.zoom = min(max(3, old), max(min(old, 0.02), old * f))
        self.scroll = [v * self.zoom / old for v in self.scroll]

    def scroll_by(self, x, y):
        if self.graphics and self.graphics.active == "grid":
            self.graphics.grid.scroll(x,y)
            return
        self.fit_grid = False
        w, h = self.size()
        self.scroll = [max(0, self.scroll[0] + x * w), max(0, self.scroll[1] + y * h)]

    def panstart(self, ev):
        self.drag = (ev.x, ev.y, *self.scroll)

    def pan(self, ev):
        self.fit_grid = False
        x, y, s, t = self.drag
        self.scroll = [max(0, s + x - ev.x), max(0, t + y - ev.y)]

    def edit_beat(self):
        if not self.t.playing:
            return self.e.now
        return (
            max(self.e.now, F(str(self.t.audible + self.t.lookahead / self.t.spb)))
            // self.e.tick
            + 1
        ) * self.e.tick

    def update_history_menu(self):
        for name, stack in [
            ("Undo Grid Edit", self.history.undo),
            ("Redo Grid Edit", self.history.redo),
        ]:
            self.edit_menu.entryconfigure(name, state="normal" if stack else "disabled")

    def finish_edit(self, label):
        if not self.t.playing:
            while self.e.edits and self.e.edits[0][0] <= self.e.now:
                self.e.apply_editor(*heapq.heappop(self.e.edits)[2:])
        self.update_history_menu()
        self.last_draw = None
        self.message.set(label)

    def submit(self, changes, *, prior_work=0, note=""):
        """Queue a grid edit. Returns anything the user should know about it."""
        with self.t.state_lock:
            due = self.history.ordered_beat(self.edit_beat())
            before = self.e.coming_places()
            self.history.submit(changes, due, prior_work=prior_work)
            lost = sorted(before.keys() - self.e.coming_places().keys())
            waiting = self.t.playing or due > self.e.now
            if lost:
                project = authored_for_save(self.e)
                uses = {name: count(project, lambda text: mentions(text, name)) for name in lost}
                note = "; ".join([*([note] if note else []), *(
                    f"{name} is still used by {n} cell{'s' * (n != 1)}" for name, n in uses.items() if n)])
        label = "Edit queued for beat " + str(due) if waiting else "Edit committed"
        self.finish_edit(label + (f" · {note}" if note else ""))
        return note

    def reverse(self, redo):
        stack = self.history.redo if redo else self.history.undo
        if stack and isinstance(stack[-1], ScoreEdit):
            return self.reverse_score(redo)
        with self.t.state_lock:
            self.history.reverse(redo, self.edit_beat())
        self.finish_edit("Redo grid edit" if redo else "Undo grid edit")
        if not self.input.edit_modified():
            self.refresh()

    def reverse_score(self, redo):
        self.arrangement.require_applied()
        history = self.history
        origin, destination = (history.redo, history.undo) if redo else (history.undo, history.redo)
        edit = origin[-1]
        versions = (edit.source, edit.target) if redo else (edit.target, edit.source)
        self.replace_score(carry_change(authored_for_save(self.e), *versions))
        destination.append(origin.pop())
        for action in (*history.undo, *history.redo):
            action.pending_id = None
        history.engine = self.e
        self.history = history
        self.update_history_menu()
        self.message.set(f"{'Redo' if redo else 'Undo'} · {edit.label}")

    def replace_score(self, project):
        """Open a changed version of this score, at beat zero."""
        for binding in project["bindings"]:
            if self.is_project_folder() and Path(binding["file"]).is_absolute():
                binding["file"] = store_instrument(Path(binding["file"]), self.asset_dir)
        engine = Engine(project)
        self.disconnect()
        self.install(engine)
        self.arrangement.discard()
        self.arrangement.index = 0
        self.arrangement.part = None
        self.arrangement.invalidate()
        self.arrangement.draw()

    def change_score(self, label, change):
        """Make one undoable step from change(project), which returns the new project and a result."""
        self.arrangement.require_applied()
        if self.input.edit_modified():
            self.edit()
        source = copy.deepcopy(authored_for_save(self.e))
        project, result = change(source)
        target = copy.deepcopy(project)
        previous = self.history
        self.replace_score(project)
        self.history.follow(previous, ScoreEdit(label, source, target))
        self.update_history_menu()
        return result

    def add_part(self, binding, directory):
        """Add an instrument, its playhead and a starter pattern. Returns a short report."""
        binding = dict(binding, file=str((directory / binding["file"]).resolve()))
        voice = Voice("", binding, directory)
        while binding["id"] in self.e.bindings and not voice.matches(
                self.e.bindings[binding["id"]], self.asset_dir):
            binding["id"] = unused(binding["id"], self.e.bindings)

        def change(project):
            cells = starter_cells(binding, directory, shared_harmony(project))
            changed, head, row = add_part(project, binding, cells)
            return changed, (head, row)

        head, row = self.change_score(f"add {binding['id']} part", change)
        self.selected.set(str(head))
        self.sel = self.anchor = (0, row)
        self.refresh()
        if self.graphics and self.graphics.active == "grid":
            self.graphics.grid.follow(*self.sel)
        where = ", in every section" if self.e.song else ""
        report = f"Added {binding['id']} on row {row}{where} · press Play to hear it"
        self.message.set(report)
        return report

    def make_song(self):
        require(not self.e.song, "This score already has an arrangement. Use Add Section to extend it")
        require(self.e.project["playheads"], "Add a part first")
        form = fields(self.root, "Make song from grid", ("Beats per bar", 4, None),
                      *((f"{name} (bars)", bars, None) for name, bars in FORM))
        if not form:
            return
        meter = int(form.pop("Beats per bar"))
        bars = [F(value or 0) for value in form.values()]
        self.change_score("make song from grid", lambda project: (song_from_grid(project, meter, bars), None))
        self.arrange_song()
        self.message.set("Made a song from the grid · click a part's block to turn it on or off in a section")

    def history_key(self, redo, draft=False):
        if draft and (redo or self.input.edit_modified()):
            try:
                self.input.edit_redo() if redo else self.input.edit_undo()
                return "break"
            except tk.TclError:
                if self.input.edit_modified():
                    return "break"
        self.guard(lambda: self.reverse(redo))
        return "break"

    def show_controls(self, binding):
        if self.control_binding is binding and binding is not None:
            return
        self.control_binding = binding
        names = sorted(binding.get("controls", {})) if binding else []
        self.control_picker.configure(values=names)
        if self.control_name.get() not in names:
            self.control_name.set(names[0] if names else "")
        self.update_control_actions()

    def update_control_actions(self):
        key = self.control_name.get()
        self.control_set.state(["!disabled" if key else "disabled"])
        try:
            if not key:
                raise ValueError()
            ramp_control(self.control_binding, key)
        except ValueError:
            self.control_ramp.state(["disabled"])
        else:
            self.control_ramp.state(["!disabled"])

    def control_draft(self, ramp):
        if self.input.edit_modified():
            self.message.set("Commit or revert the current draft before writing a control.")
            return
        key = self.control_name.get()
        head = self.selected_head()
        binding = self.e.bindings[head.binding]
        spec = ramp_control(binding, key) if ramp else binding["controls"][key]
        native = spec.get("control", key)
        local = head.defaults.get(head.binding, {})
        value = local.get("params", {}).get(key, local.get(key, binding.get("defaults", {}).get(key)))
        if value is None:
            _, parameters = controls(self.asset_dir / binding["file"])
            value = format(parameters[native][0], ".7g")
        value = F(str(value))
        value = min(max(value, F(str(spec.get("min", value)))), F(str(spec.get("max", value))))
        label = f"{key} · {binding['id']} · cell {self.sel}"
        bounds = f"{spec.get('min', '−∞')} … {spec.get('max', '∞')}"
        target = f"Value ({bounds})"
        rows = [("From", value, None)] if ramp else []
        rows.append((target, value, None))
        if ramp:
            rows.append(("Duration (beats)", "1", None))
        form = fields(self.root, label, *rows)
        if not form:
            return
        level = ramp_level(spec, F(form[target]))
        if ramp:
            start = ramp_level(spec, F(form["From"]))
            beats = positive(F(form["Duration (beats)"]))
            text = f"ramp(\\{key}, from: {start}, to: {level}, beats: {beats})"
        else:
            text = f"set({key}: {level})"
        parse(text)
        self.use_template(text)

    def edit(self):
        self.submit([(*self.sel, self.input.get("1.0", "end-1c"))])
        self.input.edit_reset()
        self.input.edit_modified(False)

    def select_grid(self):
        self.select_rectangle("entire grid", self.e.rect(0, 0, self.e.w, self.e.h))

    def edit_context(self):
        # A grid transform has its own work budget and reads one grid revision.
        with self.t.state_lock:
            draft = copy.copy(self.e)
            draft.grid = self.e.grid.copy()
        return draft

    def edit_head_copy(self):
        with self.t.state_lock:
            return copy.deepcopy(self.selected_head())

    def copy(self):
        draft = self.edit_context()
        draft.work = 0
        self.copied = draft.material(self.rect())
        self.copied_names = names_in(draft.coming_places(), self.rect())

    def cut_rectangle(self):
        draft = self.edit_context()
        draft.work = 0
        material = draft.material(self.rect())
        names = names_in(draft.coming_places(), self.rect())
        self.clear_rectangle(prior_work=draft.work)
        self.copied, self.copied_names = material, names

    def clear_rectangle(self, *, prior_work=0):
        if self.input.edit_modified():
            raise ValueError(
                "Commit or discard the current cell draft before clearing the rectangle"
            )
        r = self.rect()
        draft = self.edit_context()
        draft.work = prior_work
        draft.charge(r.w * r.h)
        self.submit(
            [
                (x, y, None)
                for y in range(r.y, r.y + r.h)
                for x in range(r.x, r.x + r.w)
            ],
            prior_work=draft.work,
        )

    def paste(self):
        if self.copied:
            self.place(self.copied, names=self.copied_names)

    def paste_at_cell(self):
        if not self.copied:
            self.message.set("Copy or cut a rectangle first")
            return
        if self.input.edit_modified():
            raise ValueError(
                "Commit or discard the current cell draft before pasting here"
            )
        target = self.e.rect(*self.sel, self.copied.w, self.copied.h)
        self.place(self.copied, target, names=self.copied_names)

    def place(self, m, target=None, *, prior_work=0, names=()):
        draft = self.edit_context()
        draft.work = prior_work
        target = target or self.rect()
        changes = draft.plan(m, target)
        texts, left = pasted(changes, (target.x, target.y), dict(names), draft.coming_places())
        self.submit(texts, prior_work=draft.work,
                    note=f"The original keeps the name{'s' * (len(left) != 1)} {', '.join(left)}" if left else "")

    def mirror_rectangle(self, axis):
        draft = self.edit_context()
        draft.work = 0
        material = draft.material(self.rect())
        result = transformed("mirror", [material], {"axis": axis}, None, draft.charge)
        work = draft.work
        draft.grid = marked(draft.grid, draft.places)
        names = followed(transformed("mirror", [draft.material(self.rect())], {"axis": axis}, None, draft.charge))
        self.place(result, prior_work=work, names=names)

    def transform(self, method):
        if not method:
            return
        r = self.rect()
        n = parse(f"world.region({r.x},{r.y},{r.w},{r.h})." + method)
        if n.op != "method" or n.args[1] not in (
            "duplicate",
            "mirror",
            "sliceX",
            "sliceY",
            "repeat",
            "randomise",
        ):
            raise ValueError("expected a material method")
        draft = self.edit_context()
        draft.work = 0

        m = draft.eval(n, self.edit_head_copy())
        work = draft.work
        target = bind(*n.args[1:], True).get("target")
        if target and target.args[0] in ("numeric", "direction"):
            names = names_in(draft.places, r)  # Only values inside the cells change.
        else:
            draft.work = 0
            draft.grid = marked(draft.grid, draft.places)
            draft.check_instruction = lambda *_: None  # The marks are not instructions.
            names = followed(draft.eval(n, self.edit_head_copy()))
        self.place(m, prior_work=work, names=names)

    def write_place(self, find, name, message, **options):
        """Change a place name in the grid and the arrangement together."""
        project = authored_for_save(self.e)
        edits, song, uses = rewritten(project, find, name, **options)
        message = message + (f" · {uses} cell{'s' * (uses != 1)} use{'s' * (uses == 1)} it" if uses else "")
        if song is None:
            note = self.submit(edits)
            self.refresh()
            self.message.set(message + (f" · {note}" if note else ""))
            return
        cells = {(c["x"], c["y"]): c for c in project["cells"]}
        cells.update({(x, y): dict(x=x, y=y, source=text) for x, y, text in edits})
        self.apply_project(dict(project, cells=list(cells.values()), song=song), message)

    def ready_for_place(self):
        if self.input.edit_modified():
            raise ValueError("Commit or revert the current cell draft first")
        self.arrangement.require_applied()

    def name_place(self):
        self.ready_for_place()
        pos = self.sel
        old = names_in(self.e.coming_places(), self.e.rect(*pos, 1, 1)).get((0, 0))
        if old:
            raise ValueError(f"This place is called {old}. Use Rename Place… to change it")
        uses = count(authored_for_save(self.e), lambda text: addresses(text, pos))
        label = f"Replace world.cell({pos[0]}, {pos[1]}) in {uses} cell{'s' * (uses != 1)}"
        form = fields(self.root, f"Name the place at {pos}", ("Name", "", None),
                      *([(label, "Yes", ("Yes", "No"))] if uses else []))
        if not form:
            return
        name = form["Name"].strip()
        parse_cell(f"{name}: {source(self.e.grid.get(pos, EMPTY))}", custom=self.e.definitions)
        if name in self.e.coming_places():
            raise ValueError(f"{name} already names the cell at {self.e.coming_places()[name]}")
        swap = form.get(label) == "Yes"
        self.write_place(lambda text: addresses(text, pos) if swap else [], name, f"Named {pos} {name}", at=pos)

    def rename_place(self):
        self.ready_for_place()
        places = self.e.coming_places()
        if not places:
            raise ValueError("This score has no named places")
        here = names_in(places, self.e.rect(*self.sel, 1, 1)).get((0, 0), min(places))
        form = fields(self.root, "Rename place", ("Place", here, tuple(sorted(places))), ("New name", "", None))
        if not form:
            return
        old, new = form["Place"], form["New name"].strip()
        if new in places:
            raise ValueError(f"{new} already names the cell at {places[new]}")
        check_rename(authored_for_save(self.e), old, new)
        parse_cell(f"{new}: note(0)")
        self.write_place(lambda text: mentions(text, old), new, f"Renamed {old} to {new}", at=places[old])

    def change_view(self, event=None):
        if getattr(self,"graphics",None):
            self.graphics.place()
        if self.views.select() == str(self.arrangement):
            self.arrangement.invalidate()
            self.arrangement.draw()
            self.arrangement.chart.focus_set()
        elif self.views.select() == str(self.flows):
            self.flows.draw()
            self.flows.canvas.focus_set()
        else:
            self.canvas.focus_set()
            self.last_draw = None

    def arrange_song(self):
        self.views.select(self.arrangement)

    def edit_song(self):
        self.arrangement.require_applied()
        result = SongDialog(self.root, self.e).result
        if result is not None:
            self.apply_song(result[0])

    def apply_song(self, song):
        if song == self.e.project.get("song"):
            return
        if self.input.edit_modified():
            self.edit()
        project = dict(authored_for_save(self.e))
        if song is None:
            project.pop("song", None)
        else:
            project["song"] = song
        self.apply_project(project, "Arrangement updated")

    def apply_project(self, project, message):
        engine = Engine(project)
        self.pause()
        self.install(engine)
        self.arrangement.invalidate()
        self.arrangement.draw()
        self.message.set(f"{message} · transport reset to beat zero")

    def resize_grid(self):
        form = fields(
            self.root,
            "Resize grid",
            ("Columns", self.e.w, None),
            ("Rows", self.e.h, None),
        )
        if not form:
            return
        w, h = int(form["Columns"]), int(form["Rows"])
        if (w, h) == (self.e.w, self.e.h):
            return
        x, y = self.sel
        if self.input.edit_modified() and (x >= w or y >= h):
            raise ValueError(
                f"Commit or discard the draft at ({x}, {y}) before removing its cell"
            )
        with self.t.state_lock:
            self.e.resize_grid(w, h)
        self.sel = (min(x, w - 1), min(y, h - 1))
        self.anchor = (min(self.anchor[0], w - 1), min(self.anchor[1], h - 1))
        cw, ch = self.size()
        self.scroll = [
            min(self.scroll[0], max(0, w * cw - self.canvas.winfo_width())),
            min(self.scroll[1], max(0, h * ch - self.canvas.winfo_height())),
        ]
        if self.sel != (x, y):
            self.refresh()
        invalid_history = any(
            cx >= w or cy >= h
            for stack in (self.history.undo, self.history.redo)
            for action in stack
            for cx, cy in action.after
        )
        if invalid_history:
            self.history = EditHistory(self.e)
            self.update_history_menu()
        self.last_draw = None
        self.message.set(
            f"Grid resized to {w} × {h}"
            + (" · grid edit history cleared" if invalid_history else "")
        )

    def add_head(self, edit=False):
        current = (
            self.e.heads.get(int(self.selected.get())) if self.selected.get() else None
        )
        authored = next(
            (
                h
                for h in self.e.project["playheads"]
                if edit and current and h["id"] == current.id
            ),
            {},
        )
        if edit and not authored:
            raise ValueError("Select a playhead to edit")
        form = fields(
            self.root,
            "Edit selected playhead" if edit else "Add playhead",
            ("Start X", authored.get("x", self.sel[0]), None),
            ("Start Y", authored.get("y", self.sel[1]), None),
            (
                "Direction",
                authored.get("direction", "right"),
                ("right", "left", "up", "down"),
            ),
            (
                "Sequence",
                authored.get(
                    "sequence",
                    current.sequence if current else next(iter(self.e.frames)),
                ),
                tuple(self.e.frames),
            ),
            (
                "Instrument",
                authored.get(
                    "instrument",
                    current.binding if current else next(iter(self.e.bindings)),
                ),
                tuple(self.e.bindings),
            ),
            (
                "Output",
                "Audible" if authored.get("audible", True) else "Silent",
                ("Audible", "Silent"),
            ),
        )
        if form:
            self.pause()
            args = (
                int(form["Start X"]),
                int(form["Start Y"]),
                form["Direction"],
                form["Sequence"],
                form["Instrument"],
                form["Output"] == "Audible",
            )
            head = (
                self.e.edit_head(current.id, *args) if edit else self.e.add_head(*args)
            )
            self.picker["values"] = sorted(self.e.heads)
            self.selected.set(str(head.id))
            self.message.set(f"{'Edited' if edit else 'Added'} playhead {head.id}")

    def duplicate_head(self):
        source_id = self.selected_head().id
        with self.t.state_lock:
            head = self.e.duplicate_head(source_id)
        self.pause()
        self.picker["values"] = sorted(self.e.heads)
        self.selected.set(str(head.id))
        self.message.set(f"Duplicated playhead {source_id} as {head.id}")

    def selected_head(self):
        if not self.selected.get():
            raise ValueError("Add a playhead first")
        return self.e.heads[int(self.selected.get())]

    def remove_head(self):
        head = self.selected_head()
        if not messagebox.askyesno(
            "Remove playhead",
            f"Remove playhead {head.id} from the score?",
            parent=self.root,
        ):
            return
        self.pause()
        self.e.remove_head(head.id)
        remaining = sorted(self.e.heads)
        self.picker["values"] = remaining
        self.selected.set(str(remaining[0]) if remaining else "")
        self.message.set(f"Removed playhead {head.id}")

    def create_sequence(self):
        r = self.rect()
        name = simpledialog.askstring(
            "Create sequence",
            f"Sequence name for {r.w} × {r.h} cells at ({r.x}, {r.y})",
            parent=self.root,
        )
        if name is not None:
            with self.t.state_lock:
                self.e.create_sequence(name.strip(), r)
            self.message.set(f"Created sequence {name.strip()}")

    def name_region(self):
        r = self.rect()
        name = simpledialog.askstring(
            "Name selected region",
            f"Name for {r.w} × {r.h} cells at ({r.x}, {r.y})",
            parent=self.root,
        )
        if name is not None:
            with self.t.state_lock:
                self.e.name_region(name.strip(), r)
            self.message.set(f"Named region {name.strip()}")

    def choose_region(self, title):
        names = sorted(self.e.regions)
        if not names:
            self.message.set(
                "Name a region first with Score → Regions → Name Selected Region…"
            )
            return
        form = fields(self.root, title, ("Region", names[0], names))
        return form["Region"] if form else None

    def redefine_region(self):
        r = self.rect()
        name = self.choose_region(f"Redefine region as {r.w} × {r.h} at ({r.x}, {r.y})")
        if name is not None:
            with self.t.state_lock:
                self.e.redefine_region(name, r)
            self.message.set(f"Redefined {name} · {r.w} × {r.h} at ({r.x}, {r.y})")

    def select_region(self):
        name = self.choose_region("Select named region")
        if name is None:
            return
        self.select_rectangle(name, self.e.regions[name])

    def choose_sequence(self, title):
        sequences = sorted(self.e.frames)
        current = self.selected_head().sequence if self.selected.get() else sequences[0]
        form = fields(self.root, title, ("Sequence", current, sequences))
        return form["Sequence"] if form else None

    def redefine_sequence(self):
        r = self.rect()
        name = self.choose_sequence(
            f"Redefine sequence as {r.w} × {r.h} at ({r.x}, {r.y})"
        )
        if name is not None:
            with self.t.state_lock:
                self.e.redefine_sequence(name, r)
            self.message.set(f"Redefined {name} · {r.w} × {r.h} at ({r.x}, {r.y})")

    def select_sequence(self):
        name = self.choose_sequence("Select sequence")
        if name is not None:
            self.select_rectangle(name, self.e.frames[name])

    def select_rectangle(self, name, region):
        origin = (region.x, region.y)
        if self.sel != origin and self.input.edit_modified():
            raise ValueError(
                "Commit or discard the current cell draft before selecting another rectangle"
            )
        self.anchor = (region.x + region.w - 1, region.y + region.h - 1)
        if self.sel != origin:
            self.sel = origin
            self.refresh()
        self.follow.set(False)
        w, h = self.size()
        self.scroll = [
            min(region.x * w, max(0, self.e.w * w - self.canvas.winfo_width())),
            min(region.y * h, max(0, self.e.h * h - self.canvas.winfo_height())),
        ]
        if self.graphics and self.graphics.active == "grid":
            self.graphics.grid.follow(*origin)
        self.canvas.focus_set()
        self.message.set(f"Selected {name} · {region.w} × {region.h} cells")

    def instance(self):
        sequences = sorted(self.e.frames)
        original = (
            self.selected_head().sequence if self.selected.get() else sequences[0]
        )
        form = fields(
            self.root,
            "Instantiate sequence",
            ("Source sequence", original, sequences),
            ("New name", "", None),
            ("Destination X", self.sel[0], None),
            ("Destination Y", self.sel[1], None),
        )
        if not form:
            return
        name = form["New name"].strip()
        x, y = int(form["Destination X"]), int(form["Destination Y"])
        with self.t.state_lock:
            self.e.instantiate(name, form["Source sequence"], x, y)
        self.pause()
        self.history = EditHistory(self.e)
        self.update_history_menu()
        self.message.set(f"Created sequence {name} at ({x}, {y})")

    def assign(self):
        head = self.selected_head()
        form = fields(
            self.root,
            f"Assign playhead {head.id}",
            ("Sequence", head.sequence, sorted(self.e.frames)),
        )
        if not form or form["Sequence"] == head.sequence:
            return
        self.pause()
        self.e.assign_head(head.id, form["Sequence"])
        self.message.set(f"Assigned playhead {head.id} to {head.sequence}")

    def tempo(self):
        bpm = simpledialog.askfloat(
            "Tempo", "Beats per minute for restart", minvalue=1, maxvalue=999
        )
        if bpm is not None:
            self.pause()
            self.e.project["tempo"] = bpm
            self.install(restart(self.e))

    def can_leave(self):
        if (
            not self.input.edit_modified()
            and not self.arrangement.dirty()
            and authored_for_save(self.e) == self.saved_project
        ):
            return True
        answer = messagebox.askyesnocancel(
            "Unsaved project",
            "Save your authored changes before leaving this project?",
            parent=self.root,
        )
        if answer is None:
            return False
        return self.save() if answer else True

    def switch_project(self, engine, path):
        self.disconnect()
        self.path = path
        self.asset_dir = path.parent if path else EXAMPLES
        self.sel = self.anchor = (0, 0)
        self.scroll = [0, 0]
        self.fit_grid = True
        self.zoom = 1.0
        self.row_scale = 60
        self.follow.set(False)
        self.saved_project = copy.deepcopy(engine.project)
        self.arrangement.discard()
        self.arrangement.index = 0
        self.install(engine)
        self.views.select(self.arrangement if engine.song else self.grid_view)
        self.update_title()

    def update_title(self):
        name = self.path.name if self.path else "Untitled"
        if self.path and self.path.name == "project.json":
            name = self.path.parent.name
        self.root.title("boustro · " + name)

    def new(self, starter=None):
        if self.can_leave():
            self.switch_project(starter.build() if starter else new_project(), None)
            if starter:
                self.message.set(f"{starter.label} · press Play, then change any cell")
                return
            self.input.focus_set()
            self.input.tag_add("sel", "1.0", "end-1c")

    def is_project_folder(self):
        return (
            self.path is not None
            and self.path.name == "project.json"
            and self.path.parent.suffix.lower() in (".boustro", ".wend")
        )

    def save(self):
        if not self.is_project_folder():
            return self.save_as()
        self.arrangement.apply_cell()
        if self.input.edit_modified():
            self.edit()
        document = authored_for_save(self.e)
        write(self.path, document)
        self.saved_project = copy.deepcopy(document)
        self.message.set(f"Saved {self.path.parent.name}")
        return True

    def save_as(self):
        name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save As — name a new project folder",
            defaultextension=".boustro",
            initialfile="Untitled.boustro" if not self.path else None,
        )
        if not name:
            return False
        self.arrangement.apply_cell()
        if self.input.edit_modified():
            self.edit()
        folder = Path(name)
        if folder.suffix.lower() != ".boustro":
            folder = folder.with_name(folder.name + ".boustro")
        document = save_project_folder(
            folder, authored_for_save(self.e), self.asset_dir
        )
        for binding, saved in zip(self.e.project["bindings"], document["bindings"]):
            binding["file"] = saved["file"]
            self.e.bindings[binding["id"]]["file"] = saved["file"]
        for binding, saved in zip(self.e.effects.values(), document.get("effects", [])):
            binding["file"] = saved["file"]
        self.saved_project = document
        self.path = folder / "project.json"
        self.asset_dir = folder
        self.update_title()
        self.message.set(f"Saved {folder.name}")
        return True

    def start_wav_export(self, filename, form, tail, project, start, end):
        size = int(form.get("Processing block (samples)", self.wav_block_size.get()))
        self.exporter.start(project, self.asset_dir, Path(filename), start, end, tail,
                            int(form["Sample rate"]), block_size=size)
        self.message.set(f"Rendering {Path(filename).name} · block size {size}")
        if size != self.wav_block_size.get():
            self.wav_block_size.set(size)
            self.remember_blocks()

    def export_wav(self):
        form = fields(
            self.root,
            "Export authored performance",
            ("Start beat", 0, None),
            ("End beat (exclusive)", self.e.song.end if self.e.song else 4, None),
            ("Release tail (seconds)", 1, None),
            ("Sample rate", 48000, (44100, 48000, 96000)),
            ("Processing block (samples)", self.wav_block_size.get(), BLOCK_SIZES),
        )
        if not form:
            return
        start, end, tail = map(
            F,
            (
                form["Start beat"],
                form["End beat (exclusive)"],
                form["Release tail (seconds)"],
            ),
        )
        if start < 0 or end <= start or tail < 0:
            raise ValueError("Invalid beat range or tail")
        filename = filedialog.asksaveasfilename(
            title="Export stereo WAV",
            parent=self.root,
            defaultextension=".wav",
            filetypes=[("Stereo WAV", "*.wav")],
        )
        if filename:
            if self.input.edit_modified():
                self.edit()
            self.start_wav_export(filename, form, tail, copy.deepcopy(authored_for_save(self.e)), start, end)

    def save_snapshot(self):
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json")
        if name:
            import os

            with self.t.state_lock:
                data = copy.deepcopy(snapshot(self.e))
            for binding in data["project"]["bindings"] + data["project"].get("effects", []):
                binding["file"] = os.path.relpath(
                    (self.asset_dir / binding["file"]).resolve(), Path(name).parent
                )
            write(name, data)

    def move_project(self):
        if not self.is_project_folder():
            self.message.set("Use Save As to create a portable .boustro folder first.")
            return
        parent = filedialog.askdirectory(
            parent=self.root, title="Move project to folder", mustexist=True
        )
        if not parent:
            return
        folder = self.path.parent.resolve()
        target = Path(parent).resolve() / folder.name
        if target == folder:
            return
        if target.exists() or folder in target.parents:
            raise ValueError(
                "Choose a destination outside the project with no folder of the same name."
            )
        self.save()
        shutil.move(str(folder), str(target))
        self.path = target / "project.json"
        self.asset_dir = target
        self.message.set(f"Moved project to {target}")

    def open_path(self, path, *, view=None):
        if path and self.can_leave():
            path = Path(path)
            if path.is_dir():
                path = path / "project.json"
            self.switch_project(load(path), path)
            if view is not None:
                self.views.select(view)

    def open(self):
        self.open_path(filedialog.askopenfilename(parent=self.root))

    def open_folder(self):
        self.open_path(
            filedialog.askdirectory(
                parent=self.root, title="Open boustro project folder", mustexist=True
            )
        )

    def capture_phrase(self):
        self.selected_head()
        end = max(4, 4 * (self.e.now // 4))
        form = fields(
            self.root,
            "Capture completed beats",
            ("Playhead", self.selected.get(), tuple(self.e.heads)),
            ("Start beat", end - 4, None),
            ("End beat (exclusive)", end, None),
            ("Column span", self.e.tick, None),
        )
        if form:
            with self.t.state_lock:
                phrase = capture_head(
                    self.e,
                    int(form["Playhead"]),
                    F(form["Start beat"]),
                    F(form["End beat (exclusive)"]),
                    F(form["Column span"]),
                )
            self.phrase_undo.clear()
            self.phrase_redo.clear()
            self.original_phrase = self.phrase = phrase
            self.message.set(
                f"Captured {phrase.w * phrase.span} beats · choose an audition from Phrase"
            )

    def current_phrase(self):
        """The phrase in the selected cell, voiced by the selected playhead, else the latest capture."""
        draft = self.edit_context()
        found = cell_phrase(draft, self.edit_head_copy(), draft.grid.get(self.sel, EMPTY)) if self.selected.get() else None
        if found:
            name, phrase = found
            return f"{name} on playhead {self.selected.get()}", phrase
        if self.phrase is None:
            raise ValueError("Select a phrase cell, or capture a completed phrase first")
        return "captured phrase", self.phrase

    def convert_row(self):
        if self.input.edit_modified():
            raise ValueError("Commit or revert the current cell draft before converting a row")
        r = self.rect()
        if r.h != 1 or r.w < 2:
            raise ValueError("Select at least two cells of one row")
        draft = self.edit_context()
        draft.work = 0
        cells = [((x, r.y), draft.grid.get((x, r.y), EMPTY)) for x in range(r.x, r.x + r.w)]
        if self.selected.get() and self.selected_head().direction == "left":
            cells.reverse()  # Keep the order in which this playhead reads the row.
        rows = [("Name", unused_name(draft), None)]
        if needs_step(cells):
            step = self.selected_head().step if self.selected.get() else 1
            rows.append(("Default step (beats)", step, None))
        # Report a cell that cannot be converted before asking for a name.
        converted_row(draft, cells, unused_name(draft), F(1))
        form = fields(self.root, "Convert row to phrase", *rows)
        if not form:
            return
        step = positive(F(form.get("Default step (beats)", "1")))
        changes = converted_row(draft, cells, form["Name"], step)
        first = names_in(draft.places, draft.rect(*cells[0][0], 1, 1)).get((0, 0))
        if first:  # The first cell now plays the whole row, so it keeps its name.
            changes[0] = (*changes[0][:2], f"{first}: {changes[0][2]}")
        note = self.submit(changes)
        self.sel = self.anchor = cells[0][0]
        self.refresh()
        self.message.set(f"Converted {r.w} cells to {form['Name']} · Undo Grid Edit restores them" + (f" · {note}" if note else ""))

    def inspect_phrase(self):
        show_phrase_events(self.root, self.current_phrase()[1])

    def edit_phrase(self):
        if self.phrase is None:
            raise ValueError("Capture a completed phrase first")
        form = fields(
            self.root,
            "Edit captured phrase",
            ("First column (zero-based)", 0, None),
            ("End column (exclusive)", self.phrase.w, None),
            ("Column order", "Forward", ("Forward", "Reverse")),
            ("Copies", 1, None),
        )
        if form:
            with self.t.state_lock:
                phrase = vary_phrase(
                    self.e,
                    self.phrase,
                    int(form["First column (zero-based)"]),
                    int(form["End column (exclusive)"]),
                    form["Column order"] == "Reverse",
                    int(form["Copies"]),
                )
            self.apply_phrase_edit(phrase)
            self.message.set(
                f"Edited phrase · {self.phrase.w} columns · {self.phrase.w * self.phrase.span} beats"
            )

    def apply_phrase_edit(self, phrase):
        if phrase != self.phrase:
            self.phrase_undo.append(self.phrase)
            self.phrase_redo.clear()
            self.phrase = phrase

    def reverse_phrase(self, redo):
        origin, destination = (
            (self.phrase_redo, self.phrase_undo)
            if redo
            else (self.phrase_undo, self.phrase_redo)
        )
        if not origin:
            self.message.set(
                "No phrase edit to redo" if redo else "No phrase edit to undo"
            )
            return
        destination.append(self.phrase)
        self.phrase = origin.pop()
        self.message.set(
            f"Current phrase · {self.phrase.w} columns · {self.phrase.w * self.phrase.span} beats"
        )

    def restore_phrase(self):
        if self.original_phrase is None:
            raise ValueError("Capture a completed phrase first")
        self.apply_phrase_edit(self.original_phrase)
        self.message.set("Restored original capture")

    def export_phrase_wav(self):
        name, phrase = self.current_phrase()
        form = fields(
            self.root,
            f"Export {name}",
            ("Release tail (seconds)", 1, None),
            ("Sample rate", 48000, (44100, 48000, 96000)),
            ("Processing block (samples)", self.wav_block_size.get(), BLOCK_SIZES),
        )
        if not form:
            return
        tail = F(form["Release tail (seconds)"])
        if tail < 0:
            raise ValueError("Release tail must be nonnegative")
        filename = filedialog.asksaveasfilename(
            parent=self.root,
            title=f"Export {name}",
            defaultextension=".wav",
            filetypes=[("Stereo WAV", "*.wav")],
        )
        if filename:
            project = captured_project(self.e, phrase)
            self.start_wav_export(filename, form, tail, project, 0, phrase.w * phrase.span)

    def save_phrase(self):
        name, phrase = self.current_phrase()
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title=f"Save {name} as a new project",
            initialfile="Phrase.boustro",
            defaultextension=".boustro",
        )
        if path:
            folder = Path(path)
            if folder.suffix.lower() != ".boustro":
                folder = folder.with_name(folder.name + ".boustro")
            save_project_folder(
                folder, captured_project(self.e, phrase), self.asset_dir
            )
            self.message.set(f"Saved {name} to {folder.name}")

    def preview_phrase(self, mirror):
        name, phrase = self.current_phrase()
        self.audition.start(
            self.e.bindings,
            self.asset_dir,
            self.e.tempo,
            phrase_events(phrase, mirror),
            phrase.span * phrase.w,
            port=self.server.port if self.server else None,
            block_size=self.block_size.get(),
        )
        self.message.set(
            f"Auditioning {name}" + (" · mirrored" if mirror else "")
        )

    def import_effect(self, stock):
        from .instruments import definition_controls
        from .effects import effect_bindings, stock_return
        from .files import store_instrument
        preset = stock_return(stock) if stock else None
        path = EXAMPLES / preset["file"] if stock else filedialog.askopenfilename(
            parent=self.root, title="Import stereo effect SynthDef", filetypes=[("SynthDef", "*.scsyndef")])
        if not path:
            return
        path = Path(path).resolve()
        synth, ports = definition_controls(path.read_bytes())
        names = {}
        for role, default in (("input", "inBus"), ("output", "outBus")):
            port = default if default in ports else simpledialog.askstring(
                "Effect routing", f"Stereo {role} bus control in {synth}", parent=self.root)
            if not port:
                return
            if port not in ports:
                raise ValueError(f"{synth} has no {port} control")
            names[role] = port
        base = stock if stock else re.sub(r"\W+", "_", synth)
        suggestion, suffix = base, 2
        while suggestion in self.e.effects:
            suggestion = f"{base}{suffix}"
            suffix += 1
        alias = simpledialog.askstring("Add effect return", "Name used in send and fx cells",
                                       initialvalue=suggestion, parent=self.root)
        if not alias:
            return
        controls = {k: {} for k, (_, initial) in ports.items() if k not in names.values() and not initial}
        b = dict(id=alias, synthDef=synth, file=str(path), controls=controls, **names)
        if stock:
            b = dict(preset, id=alias, file=str(path))
        effect_bindings([*self.e.effects.values(), b])
        self.disconnect()
        if self.is_project_folder():
            b["file"] = store_instrument(path, self.asset_dir)
        self.e.project.setdefault("effects", []).append(b)
        self.e.effects[alias] = b
        self.message.set(f"Added {alias} · send(\\{alias}, 0.3)")

    def import_instrument(self):
        paths = VoiceBrowser.choose_files(self.root)
        if paths:
            VoiceBrowser(self, paths)

    def install_instrument(self, b, path):
        if b["id"] in self.e.bindings:
            raise ValueError("Choose an unused instrument identifier")
        self.disconnect()
        if self.is_project_folder():
            from .files import store_instrument

            b["file"] = store_instrument(Path(path), self.asset_dir)
        self.e.project["bindings"].append(b)
        self.e.bindings[b["id"]] = b
        self.message.set(
            "Imported " + b["id"] + " · choose Audio → Audition Instrument"
        )

    def audition_instrument(self):
        VoiceBrowser(self)

    def configure_osc(self):
        from .osc_dialog import OSCDialog
        from .osc_output import OSCOutput, save_settings

        result = OSCDialog(self.root, self.osc_destination, self.osc_routes, self.osc_output).result
        if result is None:
            return
        enabled, destination, routes = result
        changed = (destination, routes) != (self.osc_destination, self.osc_routes)
        if not changed and enabled == bool(self.osc_output):
            return
        output = OSCOutput(*destination, routes) if enabled else None
        try:
            if changed:
                save_settings(destination, routes)
            if self.osc_output or output:
                self.pause()
        except Exception:
            if output:
                output.close(notify=False)
            raise
        if self.osc_output:
            self.osc_output.close()
        self.osc_destination, self.osc_routes = destination, routes
        self.osc_output = self.t.osc_output = output
        self.message.set(f"OSC output to {destination[0]}:{destination[1]}" if enabled else "OSC output off")

    def remember_blocks(self):
        # An explicit command-line playback override lasts for this launch only.
        try:
            save_blocks(self.saved_playback_block, self.wav_block_size.get())
        except OSError as exc:
            self.message.set(f"Block sizes apply this session only · {exc}")

    def change_block_size(self):
        size = self.block_size.get()
        changed = size != self.active_playback_block
        self.saved_playback_block = self.active_playback_block = size
        if changed and self.server and self.server.process:
            self.disconnect()
            self.message.set("Private server timing changed · press Play to resume")
        self.remember_blocks()

    def audio(self, managed):
        self.disconnect()
        self.silent.set(False)
        self.message.set("Starting audio…" if managed else "Connecting to scsynth…")
        self.root.update_idletasks()
        self.server = Server(self.e.bindings, self.asset_dir, effects=self.e.effects, managed=managed, block_size=playback_block(self.e, self.block_size.get()))
        self.server.seconds_per_beat = self.t.spb
        self.t.server = self.server
        self.message.set(f"Ready · scsynth · {self.server.processing_block}-sample blocks")

    def change_silent(self):
        if self.silent.get():
            self.disconnect()
            self.message.set("Ready · silent playback")
        else:
            self.pause()
            self.message.set("Ready · audio starts on Play")

    def disconnect(self):
        try:
            self.audition.stop_playback()
            self.pause()
        finally:
            server, self.server = self.server, None
            self.t.server = None
            if server:
                server.close()

    def release_exited_audio(self):
        server = self.server
        if server is not None and server.exited:
            self.t.stop_worker()
            self.server = self.t.server = None
            self.t.pause()
            server.close()
            self.message.set("Audio server stopped · press Play to reconnect")

    def play_from_section(self):
        index = self.arrangement.index
        if not self.e.song or not 0 <= index < len(self.e.song.names):
            raise ValueError("Select a song section first")
        self.arrangement.apply_cell()
        if self.input.edit_modified():
            self.edit()
        self.release_exited_audio()
        self.pause()
        self.message.set(f"Preparing {self.e.song.names[index]}…")
        self.root.update_idletasks()
        fresh = engine_at_section(self.e, index)
        if self.server is None and not self.silent.get():
            self.audio(True)
        self.e = fresh
        self.t = EditorTransport(fresh, self.server)
        self.t.osc_output = self.osc_output
        # Queued manual edits are now part of the authored score. Their old
        # scheduler IDs no longer identify transactions in the new performance.
        self.history.engine = fresh
        for action in (*self.history.undo, *self.history.redo):
            action.pending_id = None
        self.refresh()
        self.start_transport(fresh.song.meter)
        self.update_beat_display()
        self.arrangement.draw()

    def start_transport(self, count_in):
        self.t.start(count_in if self.count_in.get() else 0)
        self.message.set("Playing · silent playback" if self.silent.get() else "Playing · scsynth")

    def play(self):
        self.release_exited_audio()
        if not self.e.heads:
            raise ValueError("Add a playhead first")
        if self.input.edit_modified():
            self.edit()
        if self.e.song:
            finished = self.e.song_index == len(self.e.song.starts)
        else:
            finished = all(h.status == "stopped" for h in self.e.heads.values()) and not self.e.queue
        if finished:
            fresh = Engine(authored_for_save(self.e))
            self.t.pause()
            self.install(fresh)
        if self.server is None and not self.silent.get():
            self.audio(True)
        with self.t.state_lock:
            for h in self.e.heads.values():
                if h.status == "paused":
                    h.status = "running"
                    boundary = (
                        (
                            max(
                                F(str(self.t.audible + self.t.lookahead / self.t.spb)),
                                self.e.now,
                            )
                            // self.e.tick
                            + 1
                        )
                        * self.e.tick
                        if self.t.playing
                        else self.e.now
                    )
                    h.due = max(h.due, boundary)
                    h.error = ""
        if not self.t.playing:
            beats = self.e.song.meter if self.e.song else 4
            from_start = self.t.audible == 0 and self.e.now == 0 and not self.e.voices
            self.start_transport(beats if from_start else 0)

    def pause(self):
        self.t.stop_worker()
        if self.t.playing:
            self.t.pause()

    def stop(self):
        self.pause()
        self.e.end_arrangement()
        self.e.queue.clear()
        self.e.forks.clear()
        self.e.automation.clear()
        self.e.voices.clear()
        for h in self.e.heads.values():
            h.status = "stopped"

    def all_sound_off(self):
        self.t.stop_worker()
        if self.osc_output:
            self.osc_output.silence()
        self.e.end_arrangement()
        self.t.playing = False
        self.t.count_length = self.t.count_number = 0
        self.audition.stop.set()
        server, self.server = self.server, None
        self.t.server = None
        self.e.queue.clear()
        self.e.forks.clear()
        self.e.automation.clear()
        self.e.voices.clear()
        for head in self.e.heads.values():
            head.status = "stopped"
        try:
            if server:
                server.panic()
        finally:
            self.audition.stop_playback()
        self.message.set("All sound off · press Play to start again")

    def reset(self, original):
        self.pause()
        self.install(Engine(self.e.project) if original else restart(self.e))

    def close(self):
        if not self.can_leave():
            return
        try:
            self.grid_layout.save()
        except OSError as exc:
            messagebox.showwarning("Grid layout", f"Could not save the grid layout.\n{exc}", parent=self.root)
        try:
            self.disconnect()
        finally:
            if self.osc_output:
                self.osc_output.close()
            self.exporter.close()
            self.audition.close()
            if self.graphics:
                self.graphics.close()
            self.root.destroy()

    def tick(self):
        try:
            if self.exporter.future and self.exporter.future.done():
                future, self.exporter.future = self.exporter.future, None
                try:
                    self.message.set("Exported " + str(future.result()))
                except Exception as exc:
                    self.message.set(str(exc))
            if self.audition.future and self.audition.future.done():
                future, self.audition.future = self.audition.future, None
                try:
                    future.result()
                except Exception as exc:
                    self.message.set(str(exc))
            self.release_exited_audio()
            self.t.pump()
            self.load_meter.show(self.server if self.t.playing else None)
            if self.server and self.server.notices:
                self.message.set(self.server.notices.pop(0))
            if self.graphics:
                self.graphics.pump()
            if self.views.select() == str(self.arrangement):
                self.update_beat_display()
                self.arrangement.draw()
            elif self.views.select() == str(self.flows):
                self.update_beat_display()
                self.flows.draw()
            else:
                self.update_draft()
                self.draw()
        except Exception as exc:
            self.message.set(str(exc))
        self.root.after(25, self.tick)

    def update_beat_display(self):
        if self.t.playing and self.t.count_number:
            position = f"Count-in  {self.t.count_number} / {self.t.count_length}"
        elif self.e.song and self.t.audible >= self.e.song.end:
            bars = self.e.song.end / self.e.song.meter
            position = f"End · {bars} {'bar' if bars == 1 else 'bars'}"
        else:
            meter = self.e.song.meter if self.e.song else 4
            bar, beat = divmod(int(self.t.audible), meter)
            position = f"Bar {bar + 1} · Beat {beat + 1}"
            if self.e.song:
                position += f"    {self.e.song.label(self.t.audible)}"
        self.beat.set(f"{float(self.e.tempo):g} BPM    {position}")

    def audible_routes(self, traces):
        if self.t.count_number or (not self.t.playing and all(
                h.status == "stopped" for h in self.e.heads.values())):
            return {}, {}
        return audible_flows(self.e.heads, traces, self.t.audible)

    def draw(self):
        c = self.canvas
        show_flows = self.show_flows.get()
        if self.fit_grid and c.winfo_width() > 16 and c.winfo_height() > 16:
            self.zoom = min(1.4, (c.winfo_width() - 16) / (190 * self.e.w))
            row_height = min(72, (c.winfo_height() - 16) / self.e.h)
            self.row_scale = row_height / self.zoom
            self.scroll = [0, 0]
        state = (
            self.fit_grid,
            id(self.e),
            self.t.audible,
            self.t.playing,
            self.t.count_number,
            self.sel,
            self.anchor,
            self.zoom,
            tuple(self.scroll),
            self.follow.get(),
            show_flows,
            self.selected.get(),
            c.winfo_width(),
            c.winfo_height(),
            self.e.serial,
            self.e.counter,
            len(self.e.trace),
            self.e.work,
            tuple(h.status for h in self.e.heads.values()),
        )
        if state == getattr(self, "last_draw", None):
            return
        self.last_draw = state
        passage = self.graphics.passage(self.sel) if self.graphics else None
        self.grid_caption.configure(
            text=f"{passage['part']}   ·   {passage['section']}" if passage
            else f"Score grid   ·   {self.e.w} × {self.e.h}")
        w, h = self.size()
        sx, sy = self.scroll
        audible = self.t.audible
        self.update_beat_display()
        traces = list(self.e.trace)
        positions = {}
        directions = {}
        flashes = {}
        trail = []
        markers = []
        future = {}
        for beat, i, kind, data in traces:
            if float(beat) > audible:
                if kind == "write":
                    for p, old in data.items():
                        future.setdefault(p, old)
                continue
            age = audible - float(beat)
            if kind in ("visit", "event") and i not in self.e.heads:
                continue
            if kind == "visit":
                positions[i] = data[:2]
                directions[i] = data[2]
                if age < 0.3:
                    trail.append((i, data[:2]))
            elif kind == "event":
                if age < 0.25:
                    markers.append((i, data))
            elif kind == "write" and age < 0.4:
                for p in data:
                    flashes[p] = i
        head = (
            self.e.heads.get(int(self.selected.get())) if self.selected.get() else None
        )
        stacks, flow_trails = self.audible_routes(traces) if show_flows else ({}, {})
        if self.graphics and self.graphics.active == "grid":
            self.graphics.draw_grid(traces, future, positions)
            self.draw_inspector(head, directions, traces, audible, stacks)
            return
        c.delete("all")
        if not self.fit_grid and self.follow.get() and head and head.id in positions:
            x, y = positions[head.id]
            sx = max(0, x * w - c.winfo_width() / 2)
            sy = max(0, y * h - c.winfo_height() / 2)
            self.scroll = [sx, sy]

        ox, oy = self.origin()

        def box(p):
            x = p[0] * w + ox
            y = p[1] * h + oy
            return x, y, x + w, y + h

        c.create_rectangle(ox, oy, ox + self.e.w * w, oy + self.e.h * h,
                           fill="#f4f7f8", outline="#839698", width=1, tags="grid_area")
        compact = w < 28 or h < 12
        overview = w < 58 or h < 22
        if compact:
            cells = self.e.grid.keys() | future.keys() | flashes.keys()
        else:
            rows = range(max(0, math.floor(-oy / h)),
                         min(self.e.h, math.ceil((c.winfo_height() - oy) / h)))
            cols = range(max(0, math.floor(-ox / w)),
                         min(self.e.w, math.ceil((c.winfo_width() - ox) / w)))
            cells = ((x, y) for y in rows for x in cols)
        occupied = {positions.get(i, (hd.x, hd.y)) for i, hd in self.e.heads.items()}
        declarations = self.e.project["playheads"]

        def binding_at(pos, explicit):
            if explicit is not None:
                return self.e.bindings.get(explicit)
            x, y = pos
            candidates = []
            for decl in declarations:
                frame = self.e.frames[decl["sequence"]]
                if frame.x <= x < frame.x + frame.w and frame.y <= y < frame.y + frame.h:
                    candidates.append(decl)
            if len(candidates) > 1:
                aligned = [d for d in candidates if
                           (y == d["y"] if d["direction"] in ("left", "right") else x == d["x"])]
                candidates = aligned or candidates
            instruments = {d["instrument"] for d in candidates}
            if len(instruments) == 1:
                return self.e.bindings[next(iter(instruments))]
            return None

        focus = head.id if head else None
        lit_cells = flow_cells(stacks, flow_trails, focus) if show_flows else {}
        if compact:
            cells |= lit_cells.keys()
        has_flow = False
        named = {pos: name for name, pos in self.e.places.items()}
        scales = row_scales(self.e)
        canvas_width, canvas_height = c.winfo_width(), c.winfo_height()
        for p in cells:
            left, t, r, b = box(p)
            if r <= 0 or b <= 0 or left >= canvas_width or t >= canvas_height:
                continue
            n = future.get(p, self.e.grid.get(p, EMPTY))
            label, detail, degrees, explicit, arrow = notation(n)
            place = named.get(p, "")
            base = base_instruction(n)
            shift = written_interval(n)
            binding = binding_at(p, explicit) if degrees else None
            degrees, binding = in_scale(degrees, binding, scales.get(p[1]))
            colours = pitch_colours(degrees, binding, shift)
            raw = binding and binding["pitch"]["mode"] in ("raw", "variant")
            flow_cell = base.op == "call" and base.args[0] == "flow"
            has_flow = has_flow or flow_cell
            pitch_name = None
            if len(colours) == len(degrees) == 1 and binding["pitch"]["mode"] == "midi":
                degree = degrees[0] + shift
                if degree.denominator == 1:
                    pitch_name = f"{PITCH_NAMES[WHEEL.index(colours[0])]}{int(degree)//12-1}"
                    label = pitch_name
            elif binding and len(degrees) == 1 and degrees[0] is not None and binding["pitch"]["mode"] == "scaleDegree":
                label = str(degrees[0])
                detail = "Scale degree" + (" · " + detail if detail else "")
            elif raw and len(degrees) == 1 and degrees[0] is not None:
                label = binding["id"]
                value = format(float(degrees[0]), ".6g")
                detail = f"{detail} · {value}" if " hits" in detail or "Mask " in detail else value
            if colours:
                fill = colours[0] if overview else pitch_paper(colours[0])
            elif flow_cell:
                fill = "#18756c"
            elif n == EMPTY:
                fill = "#f4f7f8"
            elif raw:
                fill = "#b6d8dc"
            elif base.op == "call" and base.args[0] in ("rest", "wait"):
                fill = "#dce9ef"
            else:
                fill = "#e0e5ed"
            if p in lit_cells and not colours:
                fill = flow_fill(fill, *lit_cells[p])
            if compact and p in flashes:
                fill = part_colour(flashes[p])
            foreground = ink(fill)
            c.create_rectangle(left, t, r, b, fill=fill, outline="" if compact else "#d9e1e2")
            if place and (not label or (overview and w >= 34)):
                label, detail, place, pitch_name = place, "", "", None  # The name stands alone.
                named_only = True
            else:
                named_only = False
            if colours and (len(colours) > 1 or not compact):
                stripe = (w - 2) / len(colours)
                for j, colour in enumerate(colours):
                    c.create_rectangle(left + 1 + j * stripe, b - 4, left + 1 + (j + 1) * stripe,
                                       b - 1, fill=colour, outline="", tags="pitch_colour")
            if overview:
                if label and min(w, h) >= 5:
                    if named_only:
                        compact_label = label
                    elif raw:
                        compact_label = label if w >= 32 else "●"
                    elif degrees:
                        compact_label = pitch_name or "♪"
                    else:
                        compact_label = overview_label(base, label, arrow)
                    badge_room = 9 if p in occupied and w >= 20 and h >= 19 else 0
                    size = min(12, int((h - badge_room) * .8), int(w - 1))
                    if size >= 10 and w >= 14:
                        text, font = self.fit_label(compact_label, int(w - 3), size, "bold")
                        if text.endswith("…"):
                            text = "♪" if pitch_name else compact_label[0]
                            if pitch_name:
                                pc = PITCH_NAMES[WHEEL.index(colours[0])]
                                if self.fit_label(pc, int(w - 3), size, "bold")[0] == pc:
                                    text = pc
                    else:
                        text = "♪" if pitch_name else compact_label[0]
                        font = ("Helvetica", -size, "bold")
                    c.create_text((left + r) / 2, (t + badge_room + b) / 2, text=text, font=font,
                                  fill=foreground, tags="score_label")
                continue
            if label:
                top = t + (13 if p in occupied and h >= 32 else 1)
                if place and b - top >= 34:
                    text, font = self.fit_label(place, max(1, int(w - 8)), 10, "bold")
                    c.create_text((left + r) / 2, top + 7, text=text, font=font, fill=foreground, tags="place_name")
                    top += 11
                elif place:
                    label, detail = place, ""
                room = b - top - 4
                two_lines = detail and room >= 26
                size = max(10, min(19 if arrow else 16, int(room * .65)))
                width = max(1, int(w - 8))
                text, font = self.fit_label(label, width, size, "bold")
                c.create_text((left + r) / 2, top + room / 2 - (6 if two_lines else 0),
                              text=text, font=font, fill=foreground, tags="score_label")
                if two_lines:
                    text, font = self.fit_label(detail, width, 12, "normal")
                    if text.endswith("…"):
                        text, font = self.fit_label(detail.split(" · ")[0], width, 12, "normal")
                    if not text.endswith("…"):
                        c.create_text((left + r) / 2, top + room / 2 + 8,
                                      text=text, font=font, fill=foreground, tags="score_detail")
            if p in flashes:
                c.create_rectangle(
                    left + 3,
                    t + 3,
                    r - 3,
                    b - 3,
                    outline=part_colour(flashes[p]),
                    width=2,
                )
        if compact:
            # Sparse overviews need boundaries even through runs of empty cells.
            # Skip subpixel-scale divisions and limit lines to the viewport.
            if w >= 6:
                for x in range(max(1, math.ceil(-ox / w)),
                               min(self.e.w, math.ceil((c.winfo_width() - ox) / w))):
                    c.create_line(ox + x*w, oy, ox + x*w, oy + self.e.h*h,
                                  fill="#c4cfd1", tags="grid_division")
            if h >= 6:
                for y in range(max(1, math.ceil(-oy / h)),
                               min(self.e.h, math.ceil((c.winfo_height() - oy) / h))):
                    c.create_line(ox, oy + y*h, ox + self.e.w*w, oy + y*h,
                                  fill="#c4cfd1", tags="grid_division")
        for i, p in trail[-64:]:
            if show_flows and stacks.get(i):
                continue
            left, t, r, b = box(p)
            inset = min(5, w / 5)
            y = b - min(6, h / 5)
            c.create_line(left + inset, y, r - inset, y, fill=part_colour(i), width=2)
        if show_flows:
            grid = self.e.w, self.e.h
            instruction = future.get(self.sel, self.e.grid.get(self.sel, EMPTY))
            preview = preview_launch(instruction, self.sel,
                                     self.e.frames[head.sequence] if head else None, grid, self.e.places)
            draw_flows(c, box, grid, self.sel, preview, stacks, flow_trails, audible,
                       focus)
        if show_flows and (has_flow or lit_cells):
            active = [self.e.heads[i].sequence for i, stack in stacks.items() if stack]
            key = "◆  Entry     ━  Travelled path     ▶  Current cell"
            if active:
                key += "     ·     " + ", ".join(active)
            self.flow_key.configure(text=key)
            if not self.flow_key.winfo_manager():
                self.flow_key.pack(side="bottom", fill="x", before=c)
        elif self.flow_key.winfo_manager():
            self.flow_key.pack_forget()
        badge_offsets = {}
        for i, hd in self.e.heads.items():
            pos = positions.get(i, (hd.x, hd.y))
            left, t, r, b = box(pos)
            small_badge = overview and w >= 20 and h >= 19
            if (h < 32 or w < 36) and not small_badge:
                c.create_line(left, t + 1, r, t + 1, fill=part_colour(i), width=2)
                continue
            badge = f"{i}{ARROWS[directions.get(i, hd.direction)]}"
            badge_height = 8 if small_badge else 12
            badge_width = (5 if small_badge else 7) * len(badge) + 4
            left += badge_offsets.get(pos, 0)
            if left + badge_width + 2 > r:
                c.create_line(r - 3, t + 2, r - 3, t + 12, fill=part_colour(i), width=2)
                continue
            badge_offsets[pos] = badge_offsets.get(pos, 0) + badge_width + 1
            c.create_rectangle(left + 2, t + 1, left + 2 + badge_width, t + 1 + badge_height,
                               fill=part_colour(i), outline="", tags="playhead_badge")
            c.create_text(left + 4, t + 1 + badge_height / 2,
                          font=("Menlo", -8 if small_badge else -10, "bold"), text=badge,
                          anchor="w", fill=ink(part_colour(i)))
            if hd.error:
                c.create_text(r - 5, t + 2, text="!", anchor="ne", fill="black")
        for i, p in markers:
            left, t, r, b = box(p)
            dot = min(6, w / 4, h / 4)
            c.create_oval(r - 2*dot, b - 2*dot, r - dot, b - dot, fill=part_colour(i), outline="")
        rect = self.rect()
        left, t, _, _ = box((rect.x, rect.y))
        c.create_rectangle(
            left + 1, t + 1, left + w * rect.w - 1, t + h * rect.h - 1, width=2, outline=SELECTION
        )
        self.draw_inspector(head, directions, traces, audible, stacks)

    def draw_inspector(self, head, directions, traces, audible, stacks):
        if (
            self.e.grid.get(self.sel, EMPTY) != self.displayed
            and not self.input.edit_modified()
        ):
            self.refresh()
        self.show_controls(self.e.bindings[head.binding] if head else None)
        if head:
            self.playhead_heading.configure(text=f"Playhead {head.id} · {head.sequence}")
            self.head_name.configure(text=head.binding)
            self.head_badge.configure(text=f"{head.id}{ARROWS[directions.get(head.id, head.direction)]}",
                                      bg=part_colour(head.id), fg=ink(part_colour(head.id)))
            last_change = next(
                (
                    (b, i)
                    for b, i, k, data in reversed(traces)
                    if k == "write" and self.sel in data and float(b) <= audible
                ),
                None,
            )
            change = (
                ""
                if last_change is None
                else f"\nLast change at {last_change[0]} by "
                + (
                    "editor"
                    if last_change[1] is None
                    else "head " + str(last_change[1])
                )
            )
            lines = [f"{head.status.capitalize()}   ·   {head.direction}"]
            if stacks.get(head.id):
                route = stacks[head.id][-1]
                start = (f" {ARROWS[route.heading]} ({route.target.x}, {route.target.y})"
                         if route.target else "")
                until = "to the end of the passage" if route.open else f"until beat {route.end}"
                lines.append(f"Flow{start} · {until}\nReturn to ({route.cell.x}, {route.cell.y})")
            if head.locals:
                lines.extend(["", "Variables"])
                lines.extend(f"{k} = {reprlib.repr(v)}" for k, v in head.locals.copy().items())
            if head.error or change:
                lines.extend(filter(None, [head.error, change.strip()]))
            if self.e.edits:
                lines.append(f"Pending edits   {len(self.e.edits)}")
            if self.t.late:
                lines.append(f"Late sends   {self.t.late}   ·   worst {self.t.max_lateness * 1000:.2f} ms")
            if self.server and self.server.coarse_ramps:
                lines.append(f"Ramps using 1/96-beat updates   {self.server.coarse_ramps}")
            detail_text = "\n".join(lines)
        else:
            self.playhead_heading.configure(text="Playhead inspector")
            self.head_name.configure(text="")
            self.head_badge.configure(text="—", bg="#545c61")
            detail_text = "No playheads"
        if self.detail_text != detail_text:
            self.detail_text = detail_text
            scroll = self.details.yview()[0]
            self.details.configure(state="normal")
            self.details.delete("1.0", "end")
            self.details.insert("1.0", detail_text)
            self.details.configure(state="disabled")
            self.details.yview_moveto(scroll)


def launch(path, *, block_size=None):
    root = tk.Tk()
    Editor(root, path, block_size=block_size)
    root.mainloop()
