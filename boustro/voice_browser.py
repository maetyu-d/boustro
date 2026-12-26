"""Audition installed and project voices independently of the score transport."""

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import copy
import json
import tkinter as tk
from tkinter import ttk, simpledialog, filedialog, messagebox

from .audition import first_playhead_bar, revoice_bar
from .core import Engine
from .syntax import ident
from .files import EXAMPLES, authored_for_save
from .dialogs import fields
from .instruments import binding_ramps, controls, imported_binding, standard_banks, suggest_import


@dataclass
class Voice:
    family: str
    binding: dict
    directory: Path

    def matches(self, binding, directory):
        if not binding or dict(self.binding, file=binding["file"]) != binding:
            return False
        local = (directory / binding["file"]).resolve()
        stock = (self.directory / self.binding["file"]).resolve()
        return local == stock or (local.is_file() and stock.is_file()
                                  and local.read_bytes() == stock.read_bytes())

    def note_cells(self, primary="", *, explicit=False):
        b = self.binding
        mode, synth = b["pitch"]["mode"], b["synthDef"]
        if primary.strip():
            notes = [Fraction(primary)]
        elif mode == "midi":
            root = {"boustroHotrod309": 55, "snareOto309": 50, "sosTom": 48}.get(synth, 36)
            if self.family in ("Galdr", "GutterSynth"):
                root = 60
            notes = [root, root + 7, root + 3, root + 12]
        elif mode in ("scaleDegree", "table", "nTet"):
            notes = [0, 2, 4, 7]
        elif mode == "frequency":
            notes = [220, 330, 275, 440]
        elif mode == "ratio":
            notes = [1, Fraction(3, 2), Fraction(5, 4), 2]
        else:
            _, params = controls(self.directory / b["file"])
            value = Fraction(format(params[b["pitch"]["control"]][0], ".7g"))
            notes = [value] * 4

        steps = ("1/2", "1/2", "1", "2") if len(notes) == 4 else ("4",)
        holds = ("1/3", "1/3", "2/3", "3/2") if len(notes) == 4 else ("2",)
        if self.family == "Galdr" and not primary.strip():
            # Galdr's keyboard arpeggiator becomes a timed boustro phrase.
            arps = {
                "galdrCourtOfIcicles": ([60, 63, 67, 72, 75, 79], 16, Fraction(1, 4), Fraction(55, 100)),
                "galdrBlastFurnace": ([48, 67, 51, 72, 55, 63, 79, 60, 75], 32, Fraction(1, 8), Fraction(9, 10)),
                "galdrDoomProcession": ([36, 43, 39, 46], 4, 1, Fraction(95, 100)),
            }
            if synth in arps:
                pitches, count, step, gate = arps[synth]
                notes = [pitches[i % len(pitches)] for i in range(count)]
                steps, holds = [step] * count, [step * gate] * count
            elif controls(self.directory / b["file"])[1]["attack"][0] >= 0.4:
                notes, steps, holds = ["[48,55,63]"], ["4"], ["7/2"]
            elif synth in ("galdrTundraBass", "galdrBlackenedBass"):
                notes = [36, 43, 39, 48]
        articulation = ("",) * len(notes)
        if self.family == "GutterSynth" and synth == "gutterBody" and len(notes) == 4:
            articulation = (", hardness:0.25", ", hardness:0.8",
                            ", contact:1, hardness:0.35", ", contact:0.58, focus:0.72")
        if self.family == "Acid" and len(notes) == 4:
            if b["policy"] == "persistent":
                articulation = (", hit:1, accent:1", ", hit:0, slide:0.11",
                                ", hit:1, slide:0", ", hit:1, accent:1")
            elif b["id"] in ("hat", "snare309", "clap309"):
                articulation = ("", "", ", hits:3, amp:[0.14,0.07,0.1]", "")
        name = b["id"]
        instrument = (chr(92) + name if ident.fullmatch(name) else json.dumps(name))
        target = f", instrument:{instrument}" if explicit else ""
        return [dict(x=i, y=0, source=f"note({n}{target}, step:{s}, hold:{h}{extra})")
                for i, (n, s, h, extra) in enumerate(zip(notes, steps, holds, articulation))]

    def score(self, primary="", *, tempo=120):
        cells = self.note_cells(primary)
        cells.append(dict(x=len(cells), y=0, source="stop()"))
        return dict(version=1, tempo=tempo, grid=dict(width=len(cells), height=1),
                    bindings=[self.binding], cells=cells)


def voice_catalog(project, directory):
    voices = [Voice(family, binding, EXAMPLES) for family, bank in standard_banks(EXAMPLES).items()
              for binding in bank.values()]
    builtins = {v.binding["id"]: v for v in voices}
    for name, binding in project.bindings.items():
        if name in builtins and builtins[name].matches(binding, directory):
            continue
        voices.append(Voice("Project", binding, directory))
    return voices


class VoiceBrowser(simpledialog.Dialog):
    def __init__(self, editor, paths=(), *, preset=None):
        self.editor = editor
        self.audition = editor.audition
        self.voices = voice_catalog(editor.e, editor.asset_dir)
        self.opened = {}
        self.paths = paths
        self.preset = preset
        self.initial = next(reversed(editor.e.bindings), None)
        self.poll_id = None
        super().__init__(editor.root, "Instrument browser")

    @staticmethod
    def choose_files(parent):
        return filedialog.askopenfilenames(parent=parent, title="Choose compiled SynthDefs",
                                           filetypes=[("Compiled SynthDefs", "*.scsyndef")])

    def body(self, frame):
        self.query = tk.StringVar(value=self.preset[0] if self.preset else "")
        search = ttk.Frame(frame)
        search.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        ttk.Label(search, text="Find voice or bank").pack(side="left", padx=(0, 6))
        ttk.Entry(search, textvariable=self.query).pack(side="left", fill="x", expand=True)
        self.query.trace_add("write", lambda *_: self.change_filter())
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        self.listing = ttk.Treeview(frame, columns=("family", "voice"), show="headings",
                                    height=12, selectmode="browse")
        for key, heading, width in (("family", "Bank", 160), ("voice", "Instrument", 160)):
            self.listing.heading(key, text=heading)
            self.listing.column(key, width=width)
        self.listing.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.listing.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.listing.configure(yscrollcommand=scroll.set)
        self.only_opened = tk.BooleanVar(value=False)
        self.listing.bind("<<TreeviewSelect>>", lambda _: self.update_actions())
        self.listing.bind("<Double-1>", lambda _: self.play(False))
        self.listing.bind("<Return>", lambda _: self.play(False) or "break")
        ttk.Label(frame, text="Primary value (blank for example phrase)").grid(row=2, column=0, sticky="w", pady=(8, 2))
        self.primary = ttk.Entry(frame)
        self.primary.grid(row=3, column=0, sticky="ew")
        self.status = tk.StringVar(value=f"{len(self.voices)} voices")
        ttk.Label(frame, textvariable=self.status, wraplength=375).grid(row=4, column=0, sticky="w", pady=5)
        self.info = tk.StringVar()
        ttk.Label(frame, textvariable=self.info, wraplength=375).grid(row=5, column=0, sticky="w")
        return self.listing

    def buttonbox(self):
        files = ttk.Frame(self, padding=(6, 2))
        files.pack(fill="x")
        ttk.Button(files, text="Open SynthDefs…", command=self.open_files).pack(side="left")
        self.mapping = ttk.Button(files, text="Edit mapping…", command=self.edit_mapping)
        self.mapping.pack(side="left")
        self.part = ttk.Button(files, text="Add part", command=self.add_part)
        self.part.pack(side="left")
        self.add = ttk.Button(files, text="Add to project", command=self.add_selected)
        self.add.pack(side="left")
        ttk.Checkbutton(files, text="Opened files only", variable=self.only_opened,
                        command=self.change_filter).pack(side="right")
        head = self.editor.selected.get()
        if head:
            name = self.editor.e.heads[int(head)].sequence
            ttk.Button(self, text=f"Preview playhead {head} · {name}",
                       command=self.play_head).pack(anchor="w", padx=8, pady=2)
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        for label, fn in (("Play selected", lambda: self.play(False)), ("Play all", lambda: self.play(True)),
                          ("Stop", self.stop), ("Close", self.cancel)):
            ttk.Button(bar, text=label, command=fn).pack(side="left", padx=2)
        self.write_note = ttk.Menubutton(bar, text="Use note in cell")
        self.write_note.pack(side="left", padx=2)
        self.note_menu = tk.Menu(self.write_note, tearoff=False, postcommand=self.populate_note_menu)
        self.write_note.configure(menu=self.note_menu)
        self.bind("<Escape>", self.cancel)
        if self.preset:
            initial = next(i for i, voice in enumerate(self.voices)
                           if (voice.family, voice.binding["id"]) == self.preset)
        else:
            initial = next((i for i in reversed(range(len(self.voices)))
                            if self.voices[i].binding["id"] == self.initial), 0)
        self.refresh(initial)
        if self.paths:
            self.after_idle(lambda: self.open_files(self.paths))

    def change_filter(self):
        self.stop()
        self.refresh()

    def refresh(self, selected=None):
        self.listing.delete(*self.listing.get_children())
        query = self.query.get().strip().casefold()
        for i, voice in enumerate(self.voices):
            if query not in (voice.family + " " + voice.binding["id"]).casefold():
                continue
            if not self.only_opened.get() or i in self.opened.values():
                self.listing.insert("", "end", iid=str(i), values=(voice.family, voice.binding["id"]))
        rows = self.listing.get_children()
        if rows:
            self.select(selected if str(selected) in rows else int(rows[0]))
        self.status.set(f"{len(rows)} voices")
        self.update_actions()

    def update_actions(self):
        selected = self.listing.selection()
        if not selected:
            self.write_note.state(["disabled"])
            self.add.state(["disabled"])
            self.part.state(["disabled"])
            self.mapping.state(["disabled"])
            self.info.set("")
            return
        i = int(selected[0])
        b = self.voices[i].binding
        installed = b["id"] in self.editor.e.bindings
        matches = self.voices[i].matches(self.editor.e.bindings.get(b["id"]), self.editor.asset_dir)
        self.write_note.state(["!disabled"] if matches else ["disabled"])
        self.add.state(["disabled"] if installed else ["!disabled"])
        self.part.state(["!disabled"])
        self.mapping.state(["!disabled"] if i in self.opened.values() else ["disabled"])
        text = f'{b["pitch"]["control"]} · {b["pitch"]["mode"]} · {b["policy"]}'
        try:
            path = self.voices[i].directory / b["file"]
            native = binding_ramps(b, path.read_bytes())
            names = [k for k, spec in b.get("controls", {}).items() if spec.get("control", k) in native]
            if names:
                text += "\nSynthDef ramps: " + ", ".join(names)
        except (OSError, ValueError) as exc:
            text += "\n" + str(exc)
        self.info.set(text + (" · Name in project" if installed else ""))

    def populate_note_menu(self):
        self.note_menu.delete(0, "end")
        voice = self.voices[int(self.listing.selection()[0])]
        try:
            cells = voice.note_cells(self.primary.get(), explicit=True)
        except (ValueError, OSError, ArithmeticError) as exc:
            self.status.set(str(exc))
            self.note_menu.add_command(label="Check primary value", state="disabled")
            return
        for instruction in dict.fromkeys(cell["source"] for cell in cells):
            self.note_menu.add_command(label=instruction,
                                       command=lambda text=instruction: self.use_note(text))

    def use_note(self, instruction):
        self.cancel()
        self.editor.views.select(self.editor.grid_view)
        self.editor.use_template(instruction)

    def open_files(self, paths=None):
        if paths is None:
            paths = self.choose_files(self)
        if not paths:
            return
        self.stop()
        selected = None
        errors = []
        for filename in paths:
            path = Path(filename).resolve()
            try:
                if path not in self.opened:
                    name, _ = controls(path)
                    # Known definitions keep their tuned boustro mappings, even when renamed on disk.
                    known = next((v for v in reversed(self.voices) if v.binding["synthDef"] == name
                                  and (v.directory / v.binding["file"]).is_file()
                                  and (v.directory / v.binding["file"]).read_bytes() == path.read_bytes()), None)
                    if known:
                        binding = dict(known.binding, file=str(path))
                    else:
                        taken = {self.voices[i].binding["id"] for i in self.opened.values()}
                        binding = suggest_import(self.editor.e, path, taken)
                    self.opened[path] = len(self.voices)
                    self.voices.append(Voice("Opened file", binding, path.parent))
                if selected is None:
                    selected = self.opened[path]
            except (OSError, ValueError, ArithmeticError) as exc:
                errors.append(f"{path.name} · {exc}")
        if selected is not None:
            self.query.set("")
            self.only_opened.set(True)
            self.primary.delete(0, "end")
            self.refresh(selected)
        if errors:
            messagebox.showerror("Could not open SynthDefs", "\n".join(errors), parent=self)

    def edit_mapping(self):
        i = int(self.listing.selection()[0])
        voice = self.voices[i]
        b = voice.binding
        path = voice.directory / b["file"]
        self.stop()
        try:
            _, params = controls(path)
            keys = tuple(params)
            mappings = []
            for key, meta in b["controls"].items():
                target = meta.get("control", key)
                mappings.append(key if target == key else f"{key}={target}")
            form = fields(self, "Instrument mapping", ("Binding name", b["id"], None),
                          ("Pitch control", b["pitch"]["control"], keys),
                          ("Pitch mode", b["pitch"]["mode"], tuple(dict.fromkeys((b["pitch"]["mode"], "midi", "frequency", "scaleDegree", "raw")))),
                          ("Lifetime", b["policy"], ("gated", "oneShot", "persistent")),
                          ("Gate control", b.get("gate", {}).get("control", "gate" if "gate" in keys else keys[0]), keys),
                          ("Controls (alias=control)", ",".join(mappings), None))
            if not form:
                return
            binding = imported_binding(self.editor.e, path, form["Binding name"], form["Pitch control"],
                                       form["Pitch mode"], form["Lifetime"], form["Gate control"],
                                       form["Controls (alias=control)"], original=b)
            voice.binding = binding
            self.refresh(i)
        except (OSError, ValueError, ArithmeticError) as exc:
            self.status.set(str(exc))

    def add_selected(self):
        i = int(self.listing.selection()[0])
        voice = self.voices[i]
        binding = dict(voice.binding)
        if binding["id"] in self.editor.e.bindings:
            return
        path = (voice.directory / binding["file"]).resolve()
        binding["file"] = str(path)
        self.stop()
        try:
            self.editor.install_instrument(binding, path)
        except (ValueError, OSError) as exc:
            self.status.set(str(exc))
            return
        self.update_actions()
        self.status.set(f'Added {binding["id"]} to the project')

    def add_part(self):
        voice = self.voices[int(self.listing.selection()[0])]
        self.stop()
        try:
            report = self.editor.add_part(voice.binding, voice.directory)
        except (ValueError, OSError, ArithmeticError) as exc:
            self.status.set(str(exc))
            return
        self.update_actions()
        self.status.set(report)

    def select(self, index):
        item = str(index)
        self.listing.selection_set(item)
        self.listing.focus(item)
        self.listing.see(item)

    def play(self, all_voices):
        self.stop()
        rows = self.listing.get_children()
        if all_voices and rows:
            self.play_voice(int(rows[0]), True)
        elif self.listing.selection():
            self.play_voice(int(self.listing.selection()[0]), False)

    def play_head(self):
        selection = self.listing.selection()
        if selection:
            self.stop()
            self.play_voice(int(selection[0]), False, playhead=True)

    def prepare_phrase(self, voice):
        ui = self.editor
        with ui.t.state_lock:
            head = ui.selected_head().id
            span = ui.e.song.meter if ui.e.song else 4
            end = Fraction(str(ui.t.audible))
            start = end - span
            recent = []
            if start >= ui.e.history_floor and start > ui.e.evicted_through:
                recent = [e for e in ui.e.history if start <= e.beat < end and e.lane[0] == head]
            sources = ui.e.bindings.copy()
            project = None if recent else copy.deepcopy(authored_for_save(ui.e))
            section = ui.e.song.starts[ui.arrangement.index] if ui.e.song else 0

        def prepare(stop):
            if recent:
                events, beat, duration = recent, start, span
            else:
                events, beat, duration = first_playhead_bar(project, head, section, span, stop)
            return revoice_bar(events, beat, duration, sources, voice.binding, voice.directory)
        return prepare

    def play_voice(self, index, all_voices, *, playhead=False):
        voice = self.voices[index]
        name = voice.binding["id"]
        try:
            if playhead:
                self.audition.start_phrase(self.prepare_phrase(voice), voice.directory, self.editor.e.tempo,
                                           self.editor.block_size.get())
            else:
                engine = Engine(voice.score("" if all_voices else self.primary.get(), tempo=self.editor.e.tempo))
                events = []
                while engine.next_due() is not None:
                    events.extend(engine.advance())
                    if engine.heads[0].error:
                        raise ValueError(engine.heads[0].error)
                self.audition.start(engine.bindings, voice.directory, engine.tempo, events, engine.now,
                                    block_size=self.editor.block_size.get())
        except (ValueError, OSError, KeyError, ArithmeticError) as exc:
            self.status.set(f"{name} · {exc}")
            return
        self.select(index)
        self.status.set(f"Auditioning {name}")
        future = self.audition.future

        def poll():
            self.poll_id = None
            if not future.done():
                self.poll_id = self.after(50, poll)
                return
            try:
                future.result()
            except Exception as exc:
                self.status.set(f"{name} · {exc}")
                return
            following = self.listing.next(str(index))
            if all_voices and following and not self.audition.stop.is_set():
                self.play_voice(int(following), True)
            else:
                self.status.set("Finished" if not self.audition.stop.is_set() else "Stopped")

        self.poll_id = self.after(50, poll)

    def stop(self):
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
            self.poll_id = None
        try:
            self.audition.stop_playback()
        except Exception as exc:
            self.status.set(str(exc))
        else:
            self.status.set("Stopped")

    def cancel(self, event=None):
        self.stop()
        super().cancel(event)
