import copy
import heapq
import math
import operator
import random
import re
from bisect import bisect_right
from types import SimpleNamespace
from collections import deque
from dataclasses import dataclass, field, replace
from fractions import Fraction as F
from .syntax import cell_source, declarations, parse_cell, split_name, Error, Node, node, parse, suggest, functions, source, bind, validate, require, base_instruction, read_only_names, section_clocks, flow_clocks
from .sampling import AudioReplay, SampleBank
from .song import Song
from . import harmony, composition, vocoder
from .material import Material, WrittenEvent, WrittenPhrase, transformed, integer, described

DIR = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}
ARROW = dict(zip("><^v", DIR))
EMPTY = node("empty")
NEVER = F(10**9)  # The end of a flow that has no length of its own.
MAX_FLOW_DEPTH = 32
MAX_CURVE_SEGMENTS = 256
RAMP_TICK = F(1, 96)


def num(v):
    if type(v) not in (F, int):
        raise Error(f"Expected a number, not {described(v)}")
    v = F(v)
    require(
        v.numerator.bit_length() <= 127 and v.denominator.bit_length() <= 127,
        "rational overflow",
    )
    if v.denominator == 1:
        require(-(1 << 63) <= v < 1 << 63, "integer overflow")
    return v


def stroke_count(value):
    count = integer(value)
    require(1 <= count <= 65536, "hits must be a positive integer within the event limit")
    return count


def stroke_parameters(fields, controls, count, *, checking=False):
    """Resolve control lists once per stroke. Degree arrays remain chords."""
    explicit = fields.get("params", {})
    require(isinstance(explicit, dict), "params must be a record")
    direct = {k: v for k, v in fields.items() if k in controls and k not in explicit
              and isinstance(v, tuple)}
    nested = {k: v for k, v in explicit.items() if isinstance(v, tuple)}
    lengths = {len(v) for v in (*direct.values(), *nested.values())}
    if count is None:  # A nonconstant hits expression during editor validation.
        count = next(iter(lengths), 1)
    require(not lengths or lengths == {count} and count > 0,
            "each stroke control list must have one value per hit")
    for index in range(1 if checking and not lengths else count):
        params = dict(fields)
        params.update((k, values[index]) for k, values in direct.items())
        if nested:
            params["params"] = {**explicit, **{k: values[index] for k, values in nested.items()}}
        yield params


def boolean(v):
    if type(v) is not bool:
        raise Error(f"Expected a question such as t % 4 == 0, or true or false, not {described(v)}")
    return v


def rhythm_pattern(value):
    require(type(value) is tuple and 1 <= len(value) <= 256,
            "mask needs a pattern of 1 to 256 steps")
    require(all(type(bit) in (bool, int, F) and bit in (0, 1) for bit in value),
            "mask steps must be 0 or 1")
    return value


def positive(v):
    if num(v) <= 0:
        raise Error(f"A length or count must be more than 0, not {v}")
    return v


def is_constant(value):
    if isinstance(value, Node):
        return value.op in (
            "number",
            "symbol",
            "bool",
            "string",
            "binary",
            "unary",
            "array",
            "record",
            "phrase",
        ) and is_constant(value.args)
    return not isinstance(value, tuple) or all(is_constant(x) for x in value)


def lit(v):
    if type(v) in (F, int):
        return node("number", v)
    if type(v) is bool:
        return node("bool", v)
    if isinstance(v, Symbol):
        return node("symbol", str(v))
    if type(v) is str:
        return node("string", v)
    if type(v) is dict:
        return node("record", tuple((k, lit(i)) for k, i in v.items()))
    if isinstance(v, tuple) and not isinstance(v, Node):
        return node("array", *map(lit, v))
    raise Error("expected literal")


@dataclass(frozen=True)
class Cell:
    x: int
    y: int


def flow_knots(curve):
    """Normalized performance times at equally spaced written beat positions."""
    if isinstance(curve, str):
        if curve == "linear":
            return ()
        require(curve in ("accelerate", "decelerate"), "unknown flow curve")
        curve = tuple(range(9, 1, -1) if curve == "accelerate" else range(2, 10))
    require(type(curve) is tuple and 1 <= len(curve) <= MAX_CURVE_SEGMENTS,
            "flow curve needs 1 to 256 positive duration weights")
    times = [F(0)]
    for weight in curve:
        times.append(num(times[-1] + positive(weight)))
    if all(weight == curve[0] for weight in curve):
        return ()
    return tuple(num(t / times[-1]) for t in times)


@dataclass(frozen=True)
class TimedRoute:
    cell: Cell
    direction: str
    end: F
    start: F = F(0)
    knots: tuple = ()
    # A stack frame's cell/direction are its return address. Keep the launch
    # information as well, so the editor can display an active or restored flow.
    target: Cell = None
    heading: str = None
    caller: Cell = None
    semitones: F = F(0)
    resume_step: int = 0
    path: tuple = ()
    cells: int = 0
    visits: int = 0
    open: bool = False  # No length was given: return at an empty cell, a cell limit or the start.

    def finished(self, pos, empty):
        """Whether a flow without a length has played its passage."""
        return self.open and (empty or bool(self.cells and self.visits >= self.cells)
                              or bool(self.visits and pos == (self.target.x, self.target.y)))

    def written_beat(self, performed):
        span = self.end - self.start
        phase = (performed - self.start) / span
        i = bisect_right(self.knots, phase) - 1
        fraction = (phase - self.knots[i]) / (self.knots[i + 1] - self.knots[i])
        return num(self.start + span * (i + fraction) / (len(self.knots) - 1))

    def performed_beat(self, written):
        if written >= self.end:
            return written  # A hold can ring beyond the flow at ordinary tempo.
        span = self.end - self.start
        segment = (written - self.start) * (len(self.knots) - 1) / span
        i = int(segment)
        phase = self.knots[i] + (segment - i) * (self.knots[i + 1] - self.knots[i])
        return num(self.start + span * phase)

    def performed_event(self, event, written):
        onset = self.performed_beat(written)
        hold = num(self.performed_beat(written + event.hold) - onset)
        return replace(event, beat=onset, hold=hold)


class Symbol(str):
    pass


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class Event:
    beat: F
    sequence: str
    lane: tuple
    ordinal: int
    binding: str
    degree: F
    controls: tuple
    hold: F
    policy: str
    identity: int
    audible: bool
    version: int = 1
    semitones = F(0)

    def transposed(self, interval):
        data = vars(self).copy()
        shift = num(data.pop("semitones", 0) + interval)
        return TransposedEvent(**data, semitones=shift) if shift else Event(**data)


@dataclass(frozen=True)
class TransposedEvent(Event):
    # Keep ordinary event traces and captured scores compatible with earlier boustro versions.
    semitones: F = F(0)


@dataclass
class LinearRamp:
    start: F
    end: F
    initial: F
    target: F

    def value(self, beat):
        return self.initial + (self.target - self.initial) * (beat - self.start) / (self.end - self.start)


@dataclass
class PartGain(LinearRamp):
    head: int

    def at(self, beat):
        return self.target if beat >= self.end else self.value(max(self.start, beat))


@dataclass
class EffectSend(PartGain):
    effect: str


@dataclass
class Spectral:
    beat: F
    head: int
    mode: str
    source: int
    amount: F
    decay: F
    after: F


SPECTRAL_MODES = ("envelope", "morph", "freeze", "memory", "off")


@dataclass
class EffectControl:
    beat: F
    effect: str
    values: dict


@dataclass
class ControlRamp(LinearRamp):
    due: F


@dataclass
class CounterRamp(LinearRamp):
    stepped: bool

    def reading(self, beat):
        value = self.value(min(beat, self.end))
        return F(value // 1) if self.stepped else value


@dataclass(frozen=True)
class ControlChange:
    beat: F
    head: int
    binding: str
    control: str
    value: F


@dataclass(frozen=True)
class RampStart(ControlChange):
    target: F
    end: F


class MissingControl(Error):
    """This instrument lacks the control, though another in the score may have it."""


def missing_control(binding, control):
    known = {*binding.get("controls", {}), "hold", "step"}
    return f"{binding['id']} has no setting called {control}" + suggest(control, known)


def need_direction(value):
    require(isinstance(value, str) and value in DIR, "Choose \\left, \\right, \\up or \\down as the direction")


def ramp_control(binding, control):
    if binding["policy"] not in ("gated", "persistent"):
        raise MissingControl(f"ramp needs a gated or persistent instrument, one that can hold a note. {binding['id']} can't")
    require(isinstance(control, str) and control, "Name the setting to ramp, such as \\cutoff")
    if control not in binding.get("controls", {}):
        raise MissingControl(missing_control(binding, control))
    spec = binding["controls"][control]
    mapped = spec.get("control", control)
    reserved = {binding["pitch"]["control"], binding.get("durationControl"), binding.get("tempoControl"),
                binding.get("gate", {}).get("control"), binding.get("stop", {}).get("control")}
    require(spec.get("rate") not in ("initial", "trigger") and not mapped.startswith("t_")
            and mapped not in reserved, f"{control} is not a continuous voice control")
    return spec


def limits_message(name, spec):
    low, high = spec.get("min"), spec.get("max")
    if low is None or high is None:
        return f"{name} must be at least {low}" if high is None else f"{name} must be at most {high}"
    return f"{name} must be between {low} and {high}"


def ramp_level(spec, value):
    value = num(value)
    require(spec.get("min", -math.inf) <= value <= spec.get("max", math.inf), lambda: limits_message("The ramp", spec))
    return value


RESET_CLOCKS = {"beat", "t", "sectionBeat", "sectionProgress", "flowStep", "flowProgress"}


@dataclass
class CounterReset:
    every: F
    chance: F
    due: F


@dataclass
class Head:
    id: int
    sequence: str
    x: int
    y: int
    direction: str
    binding: str
    audible: bool
    step: F
    rng: random.Random
    due: F = F(0)
    status: str = "running"
    error: str = ""
    flow_returns: list[TimedRoute] = field(default_factory=list)
    # Next timed instruction in the current flow, or in the main part.
    step_index: int = 0
    counter_resets: dict = field(default_factory=dict)
    counter_origins: dict = field(default_factory=dict)

    counter_ramps: dict = field(default_factory=dict)
    counter_bases: dict = field(default_factory=dict)
    gain: "PartGain | None" = None
    sends: dict = field(default_factory=dict)
    scale: "tuple | str | None" = None
    last_chord: tuple = ()
    collision: str = "pass"
    processes: dict = field(default_factory=dict)
    groove: tuple = ()
    section_shift: F = F(0)
    section_density: F = F(1)
    listener: tuple = ()
    follow_pitch: tuple = ()

    def counter_key(self, name):
        return (name, len(self.flow_returns)) if name in flow_clocks else name

    def discard_flow_counters(self, depth):
        self.counter_origins.pop(depth, None)
        self.counter_bases.pop(depth, None)
        for name in flow_clocks:
            self.counter_ramps.pop((name, depth), None)

    def clear_flows(self):
        for depth in range(1, len(self.flow_returns) + 1):
            self.discard_flow_counters(depth)
        self.flow_returns.clear()


def grid_dimensions(width, height):
    width, height = integer(width), integer(height)
    require(
        min(width, height) > 0 and width * height <= 1_000_000,
        "Grid dimensions must be positive and contain at most 1,000,000 cells",
    )
    return width, height


class Engine:
    def __init__(self, project):
        self.project = project = copy.deepcopy(project)
        self.grid = {}
        self.grid_revision = 0
        self.places = {}  # Names written in front of cells, and where they are.
        self.samples = SampleBank()
        self.grooves = {}
        self.forks = []
        self.branch_count = 0
        self.harmonies = {}
        self.mods = {}
        self.evolution = {}
        self.automation = {}
        self.frames = {}
        self.regions = {}
        self.heads = {}
        self.now = F(0)
        self.voices = {}
        self.ramps = {}  # (playhead, binding, control) -> linear beat envelope
        self.batch = []
        self.include_controls = False
        self.history = deque()
        self.trace = deque(maxlen=2048)
        self.queue = []
        self.serial = 0
        self.counter = 0
        self.ordinal_beat = None
        self.ordinal = 0
        self.edits = []
        self.history_floor = F(0)
        self.evicted_through = F(-1)
        self.work = 0
        self.limit = integer(project.get("workLimit", 10000))
        require(32 <= self.limit <= 100000, "invalid work limit")
        require(project["version"] == 1, "unsupported project version")
        require(
            not set(project)
            - set(
                "version grid tempo tick defaultStep seed bindings effects sequences regions playheads cells retention workLimit song".split()
            ),
            "unknown project field",
        )
        self.w, self.h = grid_dimensions(
            project["grid"]["width"], project["grid"]["height"]
        )
        self.tick = positive(F(str(project.get("tick", "1/4"))))
        self.tempo = positive(F(str(project.get("tempo", 120))))
        self.retention = positive(F(str(project.get("retention", 64))))
        from .effects import effect_bindings
        self.effects = effect_bindings(project.get("effects", []))
        self.effect_values = {}
        self.spectral = {}
        self.vocoders = {}
        self.bindings = {}
        require(project["bindings"], "project needs an instrument binding")
        project.setdefault(
            "sequences", [dict(id="main", x=0, y=0, width=self.w, height=self.h)]
        )
        require(project["sequences"], "project needs a sequence frame")
        project.setdefault(
            "playheads",
            [
                dict(
                    id=0,
                    sequence=project["sequences"][0]["id"],
                    x=0,
                    y=0,
                    direction="right",
                    instrument=project["bindings"][0]["id"],
                )
            ],
        )
        require(len(project["playheads"]) <= 64, "playhead limit")

        def known(obj, fields):
            require(
                isinstance(obj, dict) and set(obj) <= set(fields.split()),
                "unknown fields: " + str(set(obj) - set(fields.split())),
            )

        known(project["grid"], "width height")
        for b in project["bindings"]:
            require(
                b["id"] not in self.bindings
                and b["policy"] in ("persistent", "oneShot", "gated"),
                "invalid binding",
            )
            known(
                b,
                "id version synthDef file policy pitch defaults controls gate stop durationControl tempoControl",
            )
            for key in ("id", "synthDef", "file"):
                require(isinstance(b[key], str) and b[key], "invalid binding " + key)
            if "tempoControl" in b:
                require(isinstance(b["tempoControl"], str) and b["tempoControl"], "invalid tempo control")
            pitch = b["pitch"]
            known(pitch, "mode control rootHz ratios period divisions")
            require(isinstance(pitch["control"], str), "missing pitch control")
            if pitch["mode"] in ("scaleDegree", "table"):
                require(
                    pitch["ratios"]
                    and all(float(r) > 0 and math.isfinite(r) for r in pitch["ratios"]),
                    "invalid tuning ratios",
                )
            if "rootHz" in pitch:
                require(pitch["rootHz"] > 0, "invalid tuning root")
            if "period" in pitch:
                require(pitch["period"] > 0, "invalid tuning period")
            if pitch["mode"] == "nTet":
                positive(integer(pitch["divisions"]))
            mapped_pitch(b, 0)
            if b["policy"] == "gated":
                gate = b["gate"]
                require(
                    all(k in gate for k in ("control", "start", "release")),
                    "invalid gate binding",
                )
            for c in b.get("controls", {}).values():
                known(c, "min max control rate")
                require(
                    c.get("min", -math.inf) <= c.get("max", math.inf),
                    "invalid control range",
                )
            self.bindings[b["id"]] = b
            self.event(
                SimpleNamespace(sequence="", id=0, audible=False), b["id"], 0, {}
            )
        for group, dest in [("sequences", self.frames), ("regions", self.regions)]:
            for r in project.get(group, []):
                known(r, "id x y width height")
                require(r["id"] not in section_clocks, "reserved section clock name")
                require(r["id"] not in flow_clocks, "reserved flow clock name")
                require(
                    r["id"] not in self.frames and r["id"] not in self.regions,
                    "duplicate frame or region",
                )
                dest[r["id"]] = self.rect(r["x"], r["y"], r["width"], r["height"])
        custom = declarations(c["source"] for c in project["cells"])
        self.call_stack = []
        for c in project["cells"]:
            known(c, "x y source")
            p = self.pos(c["x"], c["y"])
            require(p not in self.grid, "duplicate cell")
            name, self.grid[p] = parse_cell(c["source"],custom=custom)
            if name:
                require(name not in self.places, f"Two cells are named {name}")
                self.places[name] = p
        self.definitions = composition.definitions(self.grid)
        self.check_places(self.places, self.definitions)
        self.named_phrases = {}
        for h in project["playheads"]:
            known(h, "id sequence x y direction instrument audible")
            require(h["id"] not in self.heads, "duplicate playhead")
            self.heads[h["id"]] = self._make_head(h)
        self.song = Song(project["song"], self.heads) if "song" in project else None
        self.song_index = 0
        self.stopped_parts = set()
        self.next_head_id = max(self.heads, default=-1) + 1
        for instr in self.grid.values():
            self.work = 0
            self.check_authored_instruction(instr)
        self.check_variations()
        self.work = 0

    def _make_head(self, h):
        i = integer(h["id"])
        self.pos(h["x"], h["y"])
        require(type(h.get("audible", True)) is bool, "audible must be boolean")
        require(
            h["sequence"] in self.frames
            and h["direction"] in DIR
            and h["instrument"] in self.bindings,
            "invalid playhead",
        )
        head = Head(
            i,
            h["sequence"],
            h["x"],
            h["y"],
            h["direction"],
            h["instrument"],
            h.get("audible", True),
            positive(F(str(self.project.get("defaultStep", "1/4")))),
            random.Random(self.project.get("seed", 0) + i),
        )
        head.locals = {}
        head.defaults = {}
        head.due = self.now
        return head

    def add_head(self, x, y, direction, sequence, instrument, audible):
        require(len(self.heads) < 64, "playhead limit")
        declaration = dict(
            id=self.next_head_id,
            x=x,
            y=y,
            direction=direction,
            sequence=sequence,
            instrument=instrument,
            audible=audible,
        )
        head = self._make_head(declaration)
        self.heads[head.id] = head
        if self.song:
            head.status = "stopped"
        self.next_head_id += 1
        self.project["playheads"].append(declaration)
        return head

    def duplicate_head(self, head_id):
        require(head_id in self.heads, "unknown playhead")
        source = next(h for h in self.project["playheads"] if h["id"] == head_id)
        return self.add_head(
            source["x"],
            source["y"],
            source["direction"],
            source["sequence"],
            source["instrument"],
            source.get("audible", True),
        )

    def edit_head(self, head_id, x, y, direction, sequence, instrument, audible):
        require(head_id in self.heads, "unknown playhead")
        declaration = dict(
            id=head_id,
            x=x,
            y=y,
            direction=direction,
            sequence=sequence,
            instrument=instrument,
            audible=audible,
        )
        head = self._make_head(declaration)
        original = next(h for h in self.project["playheads"] if h["id"] == head_id)
        if self.song and head_id not in self.scene_parts():
            head.status = "stopped"
        original.update(declaration)
        self.heads[head_id] = head
        self.clear_head_playback(head_id)
        return head

    def remove_head(self, head_id):
        require(head_id in self.heads, "unknown playhead")
        self.project["playheads"] = [
            h for h in self.project["playheads"] if h["id"] != head_id
        ]
        if self.song:
            for parts in self.song.scenes.values():
                if head_id in parts:
                    parts.remove(head_id)
            for scene, cells in self.project["song"].get("entryCells", {}).items():
                cells.pop(str(head_id), None)
                self.song.entries.pop((scene, head_id), None)
            for section, overrides in zip(self.project["song"]["timeline"], self.song.overrides):
                overrides.pop(head_id, None)
                if "overrides" in section:
                    section["overrides"].pop(str(head_id), None)
                    if not section["overrides"]:
                        del section["overrides"]
        self.vocoders = {i: v for i, v in self.vocoders.items()
                         if head_id not in (i, v.source, v.controls.get("alternate"))}
        self.spectral = {i: v for i, v in self.spectral.items()
                         if i != head_id and v.source != head_id}
        del self.heads[head_id]
        self.clear_head_playback(head_id)

    def clear_head_playback(self, head_id):
        self.forks = [a for a in self.forks if a.id != head_id]
        self.cancel_queued_onsets(head_id)
        self.voices = {k: e for k, e in self.voices.items() if e.lane[0] != head_id}
        self.automation = {k:v for k,v in self.automation.items() if k[0]!=head_id}
        self.ramps = {k: r for k, r in self.ramps.items() if k[0] != head_id}

    def cancel_queued_onsets(self, head_id):
        self.queue = [item for item in self.queue if item[2].lane[0] != head_id]
        heapq.heapify(self.queue)

    def audio_source(self, head, source):
        if isinstance(source, str):
            matches = [i for i, h in self.heads.items() if h.sequence == source]
            require(len(matches) == 1, "audio source must identify one playhead")
            source = matches[0]
        elif source is not None:
            source = integer(source)
            require(source in self.heads, "unknown audio source")
        return head if source is None else source

    def spectral_change(self, head, mode, source=None, amount=1, decay=4, after=F(1, 12)):
        require(mode in SPECTRAL_MODES, "expected envelope, morph, freeze, memory or off")
        source = self.audio_source(head, source)
        require(0 <= num(amount) <= 1, "spectral amount must be between 0 and 1")
        require(0 < num(decay) <= 1024, "spectral decay must be in (0, 1024] beats")
        require(0 <= num(after) <= 1024, "spectral after must be in [0, 1024] beats")
        return Spectral(self.now, head, mode, source,
                        num(amount), num(decay), num(after))

    def check_phrases(self, value, keep=False):
        """Validate constant phrases, accepting any instrument that can play every event."""
        if isinstance(value, Node) and value.op == "phrase":
            if not is_constant(value):
                return
            self.check_playable(self.constant_phrase(value) if keep else self.build_phrase(value, None))
            return
        if isinstance(value, tuple):
            for item in value:
                self.check_phrases(item, keep)

    def check_playable(self, phrase):
        failures = []
        for b in self.bindings:
            part = SimpleNamespace(binding=b, sequence="", id=0, audible=False,
                                   defaults={}, scale=None, step=F(1))
            try:
                for _, _, event in phrase.strokes():
                    self.written_strokes(part, event)
                return
            except (TypeError, ValueError, KeyError, ArithmeticError) as exc:
                failures.append(str(exc))
        raise Error("invalid phrase: " + ", ".join(dict.fromkeys(failures)))

    def check_variations(self):
        """Build phrases derived from other named phrases, so mistakes show before playback."""
        for name, (params, body) in self.definitions.items():
            if params is None and body.op != "phrase":
                try:
                    self.check_playable(self.named_phrase(name))
                except (TypeError, ValueError, KeyError, ArithmeticError) as exc:
                    raise Error(f"phrase {name}: {exc}") from exc

    def check_authored_instruction(self, instr):
        self.check_phrases(instr, keep=instr.op == "definition")
        base = base_instruction(instr)
        if base.op == "call" and base.args[0] == "if":
            for body in base.args[1][1:]:  # Each choice has to be a sound instruction by itself.
                self.check_authored_instruction(body[1].args[0])
            return
        if base.op == "call" and base.args[0] in ("chord", "note", "emit", "set", "use", "ramp", "send", "fx", "spectral", "vocode"):
            # A shared cell may execute under any configured binding.
            failures = []
            for b in self.bindings:
                try:
                    self.check_instruction(
                        instr,
                        SimpleNamespace(binding=b, sequence="", id=0, audible=False),
                    )
                    return
                except (TypeError, ValueError, KeyError, ArithmeticError) as exc:
                    if self.work > self.limit:
                        raise
                    failures.append((b, exc))
            # Only instruments that have every setting can say what else is wrong.
            failures = [f for f in failures if not isinstance(f[1], MissingControl)] or failures
            messages = {}
            for b, exc in failures:
                messages.setdefault(str(exc), b)
            text, b = min(messages.items(), key=lambda m: "Did you mean" not in m[0])
            raise Error(text if len(messages) == 1 or b in text else f"{b}: {text}")
        if instr.op in ("transpose", "mask") or (base.op == "call" and base.args[0] in ("harmony", "scale", "followHarmony", "flow", "recordAudio", "replayAudio", "chop")) or (
                base.op == "method" and base.args[1] == "transpose"):
            self.check_instruction(instr, None)

    def pos(self, x, y):
        x = integer(x)
        y = integer(y)
        require(0 <= x < self.w and 0 <= y < self.h, f"({x}, {y}) is outside the grid, which is {self.w} wide and {self.h} high. Counting starts at 0")
        return x, y

    def rect(self, x, y, w, h):
        x, y = self.pos(x, y)
        w = integer(w)
        h = integer(h)
        require(min(w, h) > 0, "empty rectangle")
        self.pos(x + w - 1, y + h - 1)
        return Rect(x, y, w, h)

    def resize_grid(self, width, height):
        """Keep world coordinates fixed. Check every retained address before publication."""
        width, height = grid_dimensions(width, height)
        if (self.w, self.h) == (width, height):
            return
        full_main = self.frames.get("main") == Rect(0, 0, self.w, self.h)

        def inside(x, y):
            return 0 <= x < width and 0 <= y < height

        def check_point(x, y, label):
            require(inside(x, y), f"{label} at ({x}, {y}) would be outside the grid")

        def check_rect(rect, label):
            check_point(rect.x + rect.w - 1, rect.y + rect.h - 1, label)

        def check_local(value, label):
            if isinstance(value, Cell):
                check_point(value.x, value.y, label)
            elif isinstance(value, Rect):
                check_rect(value, label)
            elif isinstance(value, dict):
                for entry in value.values():
                    check_local(entry, label)
            elif isinstance(value, tuple) and not isinstance(value, Node):
                for entry in value:
                    check_local(entry, label)

        if width < self.w or height < self.h:
            for (x, y), instruction in self.grid.items():
                if instruction != EMPTY:
                    check_point(x, y, "Live instruction")
            for cell in self.project["cells"]:
                if cell["source"].strip():
                    check_point(cell["x"], cell["y"], "Authored instruction")
            for head in [*self.heads.values(),*self.forks]:
                check_point(head.x, head.y, f"Playhead {head.id}")
                for route in head.flow_returns:
                    check_point(route.cell.x, route.cell.y, f"Flow return for playhead {head.id}")
                for name, value in head.locals.items():
                    check_local(value, f"Playhead {head.id} variable {name}")
            for h in self.project["playheads"]:
                check_point(h["x"], h["y"], f"Start of playhead {h['id']}")
            for name, frame in self.frames.items():
                if name != "main" or not full_main:
                    check_rect(frame, f"Sequence {name}")
            for name, region in self.regions.items():
                check_rect(region, f"Region {name}")
            for edit in self.edits:
                for x, y in edit[2]:
                    check_point(x, y, "Pending edit")
            # Only explicit blanks can remain outside after these checks.
            self.grid = {pos: n for pos, n in self.grid.items() if inside(*pos)}
            self.project["cells"] = [
                c for c in self.project["cells"] if inside(c["x"], c["y"])
            ]
            self.trace.clear()

        self.w, self.h = width, height
        self.project["grid"].update(width=width, height=height)
        if full_main:
            self.frames["main"] = Rect(0, 0, width, height)
            next(f for f in self.project["sequences"] if f["id"] == "main").update(
                width=width, height=height
            )

    def stuck(self, h):
        """Explain a playhead that ran out of work by going round in no time."""
        if self.work <= self.limit:
            return ""
        visits = [visit for beat, i, kind, visit in self.trace if kind == "visit" and beat == self.now and i == h.id]
        if len(set(visits)) == len(visits):
            return ""
        return "The playhead went round without reaching a note, rest or wait, so no time passed"

    def unknown_name(self, kind, name, known):
        if not isinstance(name, str):
            return f"Write the name of an {kind}, such as \\{next(iter(known), 'name')}"
        return f"This score has no {kind} called {name}" + suggest(name, known)

    def unknown_word(self, k, h):
        if k in DIR:
            return f"Write \\{k}, with a backslash"
        if k in functions or k == "steps" or k in self.definitions:
            return f"{k} needs brackets, as in {k}(…)"
        if re.fullmatch(r"[A-G][sb]?-?\d", k):
            return f"{k} only works as the root of a scale. Write a number for the note"
        known = {*h.locals, *self.definitions, *self.places, *self.regions, *self.evolution, *self.mods, *read_only_names}
        return f"Nothing is called {k} yet" + (suggest(k, known) or ". Give it a value first, or define it with def")

    def charge(self, n):
        self.work += n
        require(self.work <= self.limit, "This cell asks for too much work at once")

    def measure(self, value):
        """Count logical references, including nested arrays sharing the same values."""
        if isinstance(value, Node) and value.op == "phrase":
            self.charge(1 + len(value.args[0]))
            return
        self.charge(1)
        if isinstance(value, composition.Pattern):
            self.measure(value.values)
        elif isinstance(value, Material):
            self.charge(value.w * value.h)
            if value.span:
                for row in value.rows:
                    self.charge(sum(map(len, row)))
            else:
                for row in value.rows:
                    for n in row:
                        self.measure(n)
        elif isinstance(value, tuple):
            for item in value:
                self.measure(item)
        elif isinstance(value, dict):
            for item in value.values():
                self.measure(item)

    def material(self, v):
        if isinstance(v, str) and v in self.frames:
            v = self.frames[v]
        if isinstance(v, Material):
            return v
        require(isinstance(v, Rect), "expected a region, patch or phrase")
        self.charge(v.w * v.h)
        return Material(
            tuple(
                tuple(self.grid.get((x, y), EMPTY) for x in range(v.x, v.x + v.w))
                for y in range(v.y, v.y + v.h)
            )
        )

    def plan(self, m, r, clear=False):
        require(
            isinstance(r, Rect) and not m.span and m.w <= r.w and m.h <= r.h,
            "patch exceeds destination",
        )
        self.charge(r.w * r.h if clear else m.w * m.h)
        for row in m.rows:
            for instr in row:
                self.measure(instr)
        changes = (
            {(r.x + x, r.y + y): EMPTY for y in range(r.h) for x in range(r.w)}
            if clear
            else {}
        )
        changes.update(
            {
                (r.x + x, r.y + y): v
                for y, row in enumerate(m.rows)
                for x, v in enumerate(row)
            }
        )
        return changes

    def commit(self, changes, owner):
        previous = {p: self.grid.get(p, EMPTY) for p in changes}
        if any(n.op=="definition" or previous[p].op=="definition" for p,n in changes.items()):
            self.definitions = composition.definitions({**self.grid,**changes})
            # A variation is rebuilt, because a phrase it is based on may have changed.
            live = {id(body) for params, body in self.definitions.values() if params is None and body.op == "phrase"}
            self.named_phrases = {k: v for k, v in self.named_phrases.items() if k in live}
        self.grid.update(changes)
        self.grid_revision += 1
        self.trace.append((self.now, owner, "write", previous))

    def cell_text(self, pos):
        """A cell as it is written, with its place name."""
        name = next((k for k, p in self.places.items() if p == pos), "")
        return cell_source(name, self.grid.get(pos, EMPTY))

    def check_places(self, places, definitions):
        for name in places:
            for kind, known in (("phrase or function", definitions), ("region", self.regions), ("sequence", self.frames)):
                require(name not in known, lambda: f"{name} is already the name of a {kind}")

    @staticmethod
    def moved_places(places, changes, sources):
        """Place names after an edit. An edited cell has only the name written in its new text."""
        places = {name: pos for name, pos in places.items() if pos not in changes}
        for pos, text in (sources or {}).items():
            name = split_name(text or "")[0]
            if name:
                require(name not in places, lambda: f"{name} already names the cell at {places[name]}")
                places[name] = pos
        return places

    def coming_places(self, *entries):
        """Follow the names through edits still waiting for their beat, in the order they will happen."""
        places = self.places
        for entry in sorted([*self.edits, *entries], key=lambda e: e[:2]):
            places = self.moved_places(places, entry[2], entry[3] if len(entry) > 3 else None)
        return places

    def _check_area_name(self, name):
        require(
            parse(name) == node("id", name)
            and name not in read_only_names,
            "Choose a boustro identifier",
        )
        require(
            name not in self.frames
            and name not in self.regions
            and name not in self.places
            and all(name not in head.locals for head in self.heads.values()),
            "Name already in use",
        )

    def create_sequence(self, name, selection):
        self._check_area_name(name)
        r = self.rect(selection.x, selection.y, selection.w, selection.h)
        self.project["sequences"].append(
            dict(id=name, x=r.x, y=r.y, width=r.w, height=r.h)
        )
        self.frames[name] = r

    def name_region(self, name, selection):
        self._check_area_name(name)
        r = self.rect(selection.x, selection.y, selection.w, selection.h)
        self.project.setdefault("regions", []).append(
            dict(id=name, x=r.x, y=r.y, width=r.w, height=r.h)
        )
        self.regions[name] = r

    def redefine_region(self, name, selection):
        self._redefine_area(name, selection, self.regions, "regions")

    def redefine_sequence(self, name, selection):
        self._redefine_area(name, selection, self.frames, "sequences")

    def _redefine_area(self, name, selection, areas, group):
        require(name in areas, "Unknown area")
        r = self.rect(selection.x, selection.y, selection.w, selection.h)
        declaration = next(item for item in self.project[group] if item["id"] == name)
        declaration.update(x=r.x, y=r.y, width=r.w, height=r.h)
        areas[name] = r

    def instantiate(self, name, original, x, y):
        self.work = 0
        self._check_area_name(name)
        m = self.material(self.frames[original])
        r = self.rect(x, y, m.w, m.h)
        changes = self.plan(m, r)
        self.apply_editor(changes)
        self.frames[name] = r
        self.project["sequences"].append(
            dict(id=name, x=r.x, y=r.y, width=r.w, height=r.h)
        )

    def assign_head(self, head_id, sequence):
        require(
            sequence in self.frames and head_id in self.heads,
            "unknown playhead or frame",
        )
        self.heads[head_id].sequence = sequence
        for declaration in self.project["playheads"]:
            if declaration["id"] == head_id:
                declaration["sequence"] = sequence

    def edit(self, cells, beat=None, *, prior_work=0):
        self.work = prior_work
        changes = {}
        sources = {}
        cells = list(cells)
        custom = self.definitions.keys() | declarations(s for _,_,s in cells)
        for x, y, s in cells:
            self.charge(1)
            pos = self.pos(x, y)
            require(pos not in changes, "duplicate edit coordinate")
            changes[pos] = parse_cell("" if s is None else s, custom=custom)[1]
            sources[pos] = s
            self.measure(changes[pos])
            self.check_authored_instruction(changes[pos])
        if custom or self.definitions or any(n.op == "definition" for n in changes.values()):
            draft = copy.copy(self)
            draft.definitions = composition.definitions({**self.grid,**changes})
            if any(n.op == "definition" or self.grid.get(p, EMPTY).op == "definition" for p, n in changes.items()):
                draft.named_phrases = {k: v for k, v in self.named_phrases.items() if v[0].op == "phrase"}
                draft.check_variations()
        require(len(self.edits) < 256, "pending edit limit")
        due = self.now if beat is None else F(beat)
        require(due >= self.now, "edit behind frontier")
        places = self.coming_places((due, self.serial + 1, changes, sources))
        self.check_places(places, composition.definitions({**self.grid, **changes}) if places else {})
        self.serial += 1
        heapq.heappush(self.edits, (due, self.serial, changes, sources))
        return self.serial

    def apply_editor(self, changes, sources=None):
        self.commit(changes, None)
        self.places = self.moved_places(self.places, changes, sources)
        cells = {(c["x"], c["y"]): c for c in self.project["cells"]}
        for (x, y), instr in changes.items():
            text = source(instr) if sources is None else sources[x, y]
            if text is None:
                cells.pop((x, y), None)
            else:
                cells[x, y] = dict(x=x, y=y, source=text)
        self.project["cells"] = list(cells.values())

    def scene_parts(self):
        if self.song and 0 < self.song_index <= len(self.song.names):
            return self.song.parts(self.song_index - 1)
        return ()

    def end_arrangement(self):
        self.ramps.clear()
        self.automation.clear()
        self.forks.clear()
        for head in self.heads.values():
            if head.flow_returns:
                head.step_index = head.flow_returns[0].resume_step
            head.clear_flows()
        if self.song:
            self.song_index = len(self.song.starts)

    def change_scene(self):
        previous = set(self.scene_parts())
        self.song_index += 1
        self.evolution.clear()
        for part in self.heads.values():
            part.section_shift,part.section_density = F(0),F(1)
        current = set(self.scene_parts())
        self.stopped_parts = previous - current
        for i in self.stopped_parts:
            if self.vocoders.pop(i, None) and self.include_controls:
                self.batch.append(vocoder.patch(self, i, "off"))
            if self.spectral.pop(i, None) and self.include_controls:
                self.batch.append(self.spectral_change(i, "off"))
            self.clear_head_playback(i)
        for declaration in self.project["playheads"]:
            i = declaration["id"]
            for clock in ("sectionBeat", "sectionProgress"):
                self.heads[i].counter_ramps.pop(clock, None)
                self.heads[i].counter_bases.pop(clock, None)
            if i not in current:
                self.heads[i].status = "stopped"
                if self.heads[i].flow_returns:
                    self.trace.append((self.now, i, "flow", tuple(self.heads[i].flow_returns)))
                self.heads[i].clear_flows()
            elif i not in previous:
                sends = self.heads[i].sends
                gain = self.heads[i].gain
                self.heads[i] = self._make_head(declaration)
                self.heads[i].gain = gain
                self.heads[i].sends = sends
            if i in current:
                scene = self.song.names[self.song_index - 1]
                instruction = self.song.instruction(self.song_index - 1, i)
                head = self.heads[i]
                if instruction and head.status == "running":
                    self.work = 0
                    self.immediate = 0
                    rng = head.rng.getstate()
                    try:
                        actions = instruction.args if instruction.op == "entry_list" else (instruction,)
                        for action in actions:
                            route = self.entry_action(action, head)
                            if isinstance(route, TimedRoute):
                                self.enter_flow(head, route, section_entry=True)
                    except (ValueError, KeyError, ArithmeticError, TypeError, IndexError, RecursionError) as exc:
                        head.rng.setstate(rng)
                        head.status = "paused"
                        head.error = f"Section {scene}: {source(instruction)} — {exc}"

    def next_due(self):
        return min(
            [h.due for h in self.heads.values() if h.status == "running"]
            + [max(self.now, rule.due) for h in self.heads.values() if h.status == "running"
               for rule in h.counter_resets.values()]
            + [max(self.now, ramp.end) for h in self.heads.values() if h.status == "running"
               for ramp in h.counter_ramps.values()]
            + [a.due for a in self.forks]
            + [r.due for r in self.ramps.values()]
            + [q[0] for q in self.queue[:1] + self.edits[:1]]
            + (
                self.song.starts[self.song_index : self.song_index + 1]
                if self.song
                else []
            ),
            default=None,
        )

    def next_cell(self, h):
        dx, dy = DIR[h.direction]
        return (h.x + dx) % self.w, (h.y + dy) % self.h

    def advance(self, *, audio=False):
        now = self.next_due()
        if now is None:
            return []
        self.now = now
        self.stopped_parts = set()
        self.batch = []
        self.include_controls = audio
        # Return before processing entry code or fetching a cell at the endpoint.
        for h in self.heads.values():
            while h.status == "running" and h.flow_returns and h.flow_returns[-1].end <= now:
                self.trace.append((now, h.id, "flow", tuple(h.flow_returns)))
                h.discard_flow_counters(len(h.flow_returns))
                resume = h.flow_returns.pop()
                h.x, h.y, h.direction = resume.cell.x, resume.cell.y, resume.direction
                h.step_index = resume.resume_step
        # Reset before same-beat section entry code and grid instructions.
        for h in self.heads.values():
            if h.status == "running":
                if h.counter_ramps:
                    self.advance_counter_ramps(h)
                for target, rule in h.counter_resets.items():
                    if rule.due <= now:
                        self.reset_counter(h, target, rule.chance)
                        rule.due += (1 + (now - rule.due) // rule.every) * rule.every
        self.voices = {
            k: e
            for k, e in self.voices.items()
            if e.policy == "persistent" or e.beat + e.hold > now
        }
        for key, ramp in list(self.ramps.items()):
            if ramp.due == now:
                self.update_sounding(key, ramp.value(now))
                if now == ramp.end:
                    head, binding, control = key
                    defaults = self.heads[head].defaults.setdefault(binding, {})
                    if control in defaults.get("params", {}):
                        defaults["params"] = {**defaults["params"], control: ramp.target}
                    else:
                        defaults[control] = ramp.target
                    del self.ramps[key]
                    if key in self.automation:
                        owner = self.heads[head]
                        if owner.status == "running" and owner.binding == binding:
                            composition.automate(self,owner,self.automation[key])
                        else:
                            del self.automation[key]
                else:
                    ramp.due = min(now + RAMP_TICK, ramp.end)
        if self.song and self.song.starts[self.song_index : self.song_index + 1] == [now]:
            self.change_scene()
        self.history_floor = max(self.history_floor, now - self.retention)
        while self.history and self.history[0].beat < self.history_floor:
            self.history.popleft()
        while self.queue and self.queue[0][0] == now:
            self.publish(*heapq.heappop(self.queue)[2:])
        while self.edits and self.edits[0][0] == now:
            self.apply_editor(*heapq.heappop(self.edits)[2:])
        running = [h for _,h in sorted(self.heads.items())]
        # Collision decisions use the same incoming positions for every branch.
        meetings = {}
        for child in self.forks:
            if child.due == now and now < child.flow_returns[0].end and child.collision!="pass":
                meetings.setdefault((child.id,child.x,child.y),[]).append(child)
        for group in meetings.values():
            if len(group)>1:
                if group[0].collision=="merge":
                    for child in group[1:]:
                        child.status = "stopped"
                else:
                    attr = "locals" if group[0].collision=="locals" else "direction"
                    values = [getattr(child,attr) for child in group]
                    for index,child in enumerate(group):
                        setattr(child,attr,values[index-1])
        running.extend(child for child in self.forks if child.status=="running")
        self.branch_count = sum(child.status=="running" and child.flow_returns[0].end>now for child in self.forks)
        self.forks = []
        self.starting_forks = []
        for h in running:
            i = h.id
            fork = h is not self.heads[i]
            if fork:
                if h.flow_returns[0].end <= now or self.heads[i].status != "running":
                    continue
                while h.flow_returns[-1].end <= now:
                    resume = h.flow_returns.pop()
                    h.x,h.y,h.direction = resume.cell.x,resume.cell.y,resume.direction
                    h.step_index = resume.resume_step
                self.forks.append(h)
            if h.due != now or h.status != "running":
                continue
            self.work = 0
            self.immediate = 0
            while h.due == now and h.status == "running":
                n = self.grid.get((h.x, h.y), EMPTY)
                if h.flow_returns and h.flow_returns[-1].finished((h.x, h.y), n.op == "empty"):
                    self.charge(1)
                    self.trace.append((now, i, "flow", tuple(h.flow_returns)))
                    h.discard_flow_counters(len(h.flow_returns))
                    resume = h.flow_returns.pop()
                    h.x, h.y, h.direction = resume.cell.x, resume.cell.y, resume.direction
                    h.step_index = resume.resume_step
                    continue
                rng = h.rng.getstate()
                try:
                    self.charge(1)
                    if h.flow_returns and h.flow_returns[-1].path:
                        top = h.flow_returns[-1]
                        h.direction = top.path[top.visits%len(top.path)]
                    self.jumped = False
                    route = self.eval(n, h)
                    if self.starting_forks:
                        running.extend(self.starting_forks)
                        self.starting_forks = []
                    visit = (h.x, h.y, h.direction)
                    if h.flow_returns:
                        visit += (h.flow_returns[-1],)
                    self.trace.append((now, i, "visit", visit))
                    if isinstance(route, TimedRoute):
                        self.enter_flow(h, route)
                    elif h.status == "running" and not self.jumped:
                        if h.flow_returns:
                            top = h.flow_returns[-1]
                            if top.cells or top.path or top.open:
                                h.flow_returns[-1] = replace(top,visits=top.visits+1)
                                if top.cells and top.visits+1 >= top.cells and not top.open:
                                    h.due = top.end
                        h.x, h.y = self.next_cell(h)
                except (
                    ValueError,
                    KeyError,
                    ArithmeticError,
                    TypeError,
                    IndexError,
                    RecursionError,
                ) as e:
                    h.rng.setstate(rng)
                    h.status = "paused"
                    h.error = f"({h.x},{h.y}) {source(n) or 'empty cell'} — {self.stuck(h) or e}"
        for child in self.forks:
            if child.error:
                parent = self.heads[child.id]
                parent.status,parent.error = "paused",child.error
        self.forks = [a for a in self.forks if self.heads[a.id].status=="running"]
        # Observe one generation only. A reply cannot feed a cycle on this beat.
        if not any(h.listener for h in self.heads.values()):
            return self.batch
        sources = [v for v in self.batch if isinstance(v,Event) and v.audible]
        for h in self.heads.values():
            if not h.listener or h.status != "running":
                continue
            part, body = h.listener
            self.work = self.immediate = 0
            for event in sources:
                if not composition.matches(event,part):
                    continue
                try:
                    proxy = copy.copy(h)
                    proxy.locals = dict(h.locals,triggerDegree=event.degree, triggerHold=event.hold,
                                        triggerAmp=dict(event.controls).get("amp",F(0)))
                    proxy.flow_returns = []
                    proxy.groove = ()
                    self.eval(body,proxy)
                except (ValueError,KeyError,ArithmeticError,TypeError,IndexError,RecursionError) as exc:
                    h.status,h.error = "paused",str(exc)
                    break
        return self.batch

    def entry_action(self, action, h):
        """Run one section entry instruction. Playing a phrase redirects the part, as a flow does."""
        base = base_instruction(action)
        if action.op == "call" and action.args[0] == "if":
            fields = bind(*action.args)
            chosen = fields.get("then" if boolean(self.value(fields["condition"], h)) else "else")
            return self.entry_action(chosen.args[0], h) if chosen else None
        if base.op != "call" or base.args[0] != "play":
            return self.eval(action, h)
        step = h.step_index
        if h.flow_returns:
            resume = h.flow_returns[0]
            self.trace.append((self.now, h.id, "flow", tuple(h.flow_returns)))
            h.x, h.y, h.direction = resume.cell.x, resume.cell.y, resume.direction
            step = resume.resume_step
            h.clear_flows()
        self.cancel_queued_onsets(h.id)
        h.step_index = 0
        try:
            self.eval(action, h)
        finally:
            h.step_index = step

    def enter_flow(self, h, route, *, section_entry=False):
        end = route.end
        direction = h.direction
        before = tuple(h.flow_returns)
        resume_step = h.step_index
        if section_entry:
            # An entry redirects the part on the downbeat, even during a long step.
            if h.flow_returns:
                resume = h.flow_returns[0]
                cell, direction = resume.cell, resume.direction
                resume_step = resume.resume_step
            else:
                cell = Cell(h.x, h.y)
            h.clear_flows()
            self.cancel_queued_onsets(h.id)
        else:
            require(len(h.flow_returns) < MAX_FLOW_DEPTH, "flow nesting limit reached")
            cell = Cell(*self.next_cell(h))
            resume_step += 1
            if h.flow_returns:
                end = min(end, h.flow_returns[-1].end)
                route = replace(route, semitones=num(h.flow_returns[-1].semitones + route.semitones))
        self.trace.append((self.now, h.id, "flow", before))
        h.flow_returns.append(replace(route, cell=cell, direction=direction, end=end,
                                      target=route.cell, heading=route.direction, resume_step=resume_step,
                                      caller=None if section_entry else Cell(h.x, h.y)))
        h.x, h.y, h.direction = route.cell.x, route.cell.y, route.direction
        h.step_index = 0
        h.due = self.now

    def with_ramp_levels(self, e, beat):
        if self.ramps:
            levels = {control: r.value(beat) for (head, binding, control), r in self.ramps.items()
                      if head == e.lane[0] and binding == e.binding and r.start <= beat <= r.end}
            if levels:
                e = replace(e, controls=tuple((dict(e.controls) | levels).items()))
        return e

    def publish(self, e, origin=None):
        if isinstance(e, AudioReplay):
            if self.include_controls:
                self.batch.append(e)
            return
        e = self.with_ramp_levels(e, self.now)
        self.counter += 1
        if self.ordinal_beat != self.now:
            self.ordinal = 0
            self.ordinal_beat = self.now
        e = replace(e, beat=self.now, ordinal=self.ordinal, identity=self.counter)
        self.ordinal += 1
        self.batch.append(e)
        self.history.append(e)
        if e.audible and e.policy == "gated" and e.hold:
            self.voices[e.identity] = e
        if e.audible and e.policy == "persistent":
            self.voices[(e.lane, e.binding)] = e
        head = self.heads.get(e.lane[0])
        if head:
            # Older snapshots have no source address for pending strokes.
            cell = (head.x, head.y) if origin is None else origin
            self.trace.append((self.now, head.id, "event", cell))
        if len(self.history) > 65536:
            self.history_floor = max(self.history_floor, self.history[0].beat)
            oldest = self.history.popleft().beat
            self.evicted_through = oldest
            while self.history and self.history[0].beat == oldest:
                self.history.popleft()

    def update_sounding(self, key, value, ramp=None):
        head, binding, control = key
        for identity, voice in self.voices.items():
            if voice.lane[0] == head and voice.binding == binding:
                controls = dict(voice.controls)
                controls[control] = value
                self.voices[identity] = replace(voice, controls=tuple(controls.items()))
        if self.include_controls:
            self.batch.append(RampStart(self.now, *key, value, ramp.target, ramp.end) if ramp
                              else ControlChange(self.now, *key, value))

    def start_ramp(self, h, p):
        control = p["control"]
        binding = self.bindings[h.binding]
        spec = ramp_control(binding, control)
        key = (h.id, h.binding, control)
        end = num(self.now + positive(p["beats"]))
        target = ramp_level(spec, p["to"])
        if "from" in p:
            initial = p["from"]
        elif key in self.ramps:
            initial = self.ramps[key].value(self.now)
        else:
            defaults = h.defaults.get(h.binding, {})
            initial = defaults.get("params", {}).get(control, defaults.get(control))
            if initial is None and control in binding.get("defaults", {}):
                initial = F(str(binding["defaults"][control]))
            sounding = (e for e in self.voices.values() if e.lane[0] == h.id and e.binding == h.binding
                        and control in dict(e.controls))
            latest = max(sounding, key=lambda e: e.identity, default=None)
            if latest is not None:
                initial = dict(latest.controls)[control]
            require(initial is not None, "ramp needs from: when the starting control value is unknown")
        initial = ramp_level(spec, initial)
        self.ramps[key] = ControlRamp(self.now, end, initial, target, min(self.now + RAMP_TICK, end))
        self.update_sounding(key, initial, self.ramps[key])

    def advance_counter_ramps(self, h):
        for key, ramp in list(h.counter_ramps.items()):
            name = key[0] if isinstance(key, tuple) else key
            if name not in RESET_CLOCKS:
                h.locals[name] = ramp.reading(self.now)
            if self.now < ramp.end:
                continue
            del h.counter_ramps[key]
            if name == "flowStep":
                depth = key[1]
                if depth == len(h.flow_returns):
                    h.step_index = int(ramp.target)
                else:
                    # A nested flow is holding this counter's return value.
                    h.flow_returns[depth] = replace(h.flow_returns[depth], resume_step=int(ramp.target))
            elif name in RESET_CLOCKS:
                origin = key[1] if name == "flowProgress" else name
                h.counter_origins[origin] = ramp.end
                h.counter_bases[origin] = ramp.target

    def reset_counter(self, h, target, chance):
        if target in flow_clocks and not h.flow_returns:
            return
        if target in section_clocks and not self.song:
            return
        if chance == 0 or (chance < 1 and h.rng.randrange(chance.denominator) >= chance.numerator):
            return
        h.counter_ramps.pop(h.counter_key(target), None)
        if target == "flowStep":
            h.step_index = 0
        elif target in RESET_CLOCKS:
            key = len(h.flow_returns) if target == "flowProgress" else target
            h.counter_origins[key] = self.now
            h.counter_bases.pop(key, None)
        else:
            h.locals[target] = F(0)

    def value(self, n, h):
        """Evaluate an argument. Here transpose returns a new phrase and may not rewrite a cell."""
        if n.op == "method" and n.args[1] == "transpose":
            self.charge(1)
            phrase = self.value(n.args[0], h)
            require(isinstance(phrase, Material) and phrase.span, "expected a phrase to transpose")
            return self.transposed_phrase(phrase, num(self.value(bind("transpose", n.args[2], True)["semitones"], h)))
        return self.eval(n, h)

    def eval(self, n, h, *, semitones=F(0), sounding=True):
        self.charge(1)
        op, a = n

        def ev(child):
            return self.value(child, h)

        if op == "transpose":
            return self.eval(a[1], h, semitones=num(semitones + num(ev(a[0]))), sounding=sounding)
        if op == "mask":
            pattern = rhythm_pattern(ev(a[0]))
            rotation = integer(ev(a[2])) if a[2] is not None else 0
            ramp = h.counter_ramps.get(h.counter_key("flowStep"))
            step = int(ramp.reading(self.now)) if ramp else h.step_index
            enabled = pattern[(step - rotation) % len(pattern)]
            return self.eval(a[1], h, semitones=semitones, sounding=sounding and bool(enabled))
        if op == "definition":
            return
        if op == "invoke":
            require(a[0] in self.definitions and a[0] not in self.call_stack and len(self.call_stack)<16,
                    "missing or recursive function")
            params,body = self.definitions[a[0]]
            require(len(params)==len(a[1]),"argument count mismatch")
            values = {}
            for i,(key,arg) in enumerate(a[1]):
                key = key or params[i]
                require(key in params and key not in values,"invalid argument")
                values[key] = ev(arg)
            self.call_stack.append(a[0])
            prior = h.locals
            h.locals = {**prior, **values}
            try:
                return self.eval(body,h,semitones=semitones,sounding=sounding)
            finally:
                h.locals = prior
                self.call_stack.pop()
        if op == "empty":
            return
        if op == "number":
            return num(a[0])
        if op == "symbol":
            return Symbol(a[0])
        if op in ("bool", "string", "quote"):
            return a[0]
        if op == "dir":
            h.direction = ARROW[a[0]]
            return
        if op == "id":
            k = a[0]
            if h is None:
                return self.named_phrase(k)  # A definition reads other definitions, never a part's variables.
            if h.counter_ramps:
                ramp = h.counter_ramps.get(h.counter_key(k))
                if ramp:
                    return num(ramp.reading(self.now))
            if k == "t":
                return h.counter_bases.get(k, 0) + (self.now - h.counter_origins.get(k, 0)) // self.tick
            if k == "beat":
                return h.counter_bases.get(k, 0) + self.now - h.counter_origins.get(k, 0)
            if k in flow_clocks:
                require(h.flow_returns, f"{k} requires an active flow")
                if k == "flowStep":
                    return h.step_index
                route = h.flow_returns[-1]
                depth = len(h.flow_returns)
                return num(h.counter_bases.get(depth, 0) + (self.now - h.counter_origins.get(depth, route.start)) / (route.end - route.start))
            if k in section_clocks:
                require(self.song and 0 < self.song_index <= len(self.song.names),
                        f"{k} requires an active arrangement section")
                start, end = self.song.starts[self.song_index - 1:self.song_index + 1]
                if k == "sectionLength":
                    return num(end - start)
                if k == "sectionBeat":
                    return num(h.counter_bases.get(k, 0) + self.now - max(start, h.counter_origins.get(k, 0)))
                return num(h.counter_bases.get(k, 0) + (self.now - max(start, h.counter_origins.get(k, 0))) / (end - start))
            if k in h.locals:
                return h.locals[k]
            if k in self.definitions and self.definitions[k][0] is None:
                return self.named_phrase(k)
            if k in self.places:
                return Cell(*self.places[k])
            if k in self.evolution:
                return self.evolution[k].value(min(self.now,self.evolution[k].end))
            if k in self.mods:
                return self.mods[k].at(self.now)
            if k in self.regions:
                return self.regions[k]
            if k in self.frames or k in ("world", "here"):
                return k
            raise Error(self.unknown_word(k, h))
        if op == "assign":
            require(a[0] in h.locals or len(h.locals) < 128, "variable limit")
            value = ev(a[1])
            if a[0] in h.counter_resets:
                num(value)
            self.measure(value)
            h.counter_ramps.pop(a[0], None)
            h.locals[a[0]] = copy.copy(value) if isinstance(value,composition.Pattern) else value
            return
        if op == "vary":
            phrase = ev(a[0])
            require(isinstance(phrase, Material) and phrase.span, f"{a[1]} expects a phrase")
            return self.varied_phrase(phrase, a[1], a[2], h)
        if op == "phrase":
            return self.build_phrase(n, h)
        if op == "array":
            return tuple(map(ev, a))
        if op == "record":
            return {k: ev(v) for k, v in a[0]}
        if op == "index":
            arr = ev(a[0])
            i = integer(ev(a[1]))
            if type(arr) is not tuple:
                raise Error(f"Only a list can be followed by [ ], not {described(arr)}")
            if not 0 <= i < len(arr):
                raise Error(f"There's no item {i}. This list has {len(arr)}, counted from 0" if arr else "This list is empty")
            return arr[i]
        if op == "unary":
            if a[0] == "-" and a[1].op == "number":
                return num(-a[1].args[0])
            k, v = a[0], ev(a[1])
            if k == "+":
                return num(v)
            if k == "!":
                return not boolean(v)
            return num(-num(v) if k == "-" else ~integer(v))
        if op == "binary":
            k, left, right = a
            left = ev(left)
            if k == "&&":
                return boolean(left) and boolean(ev(right))
            if k == "||":
                return boolean(left) or boolean(ev(right))
            right = ev(right)
            if k in ("==", "!="):
                return (
                    (
                        type(left) is type(right)
                        or type(left) in (int, F)
                        and type(right) in (int, F)
                    )
                    and left == right
                ) == (k == "==")
            left = num(left)
            right = num(right)
            binary = {
                "+": operator.add,
                "-": operator.sub,
                "*": operator.mul,
                "/": operator.truediv,
                "%": operator.mod,
                "<": operator.lt,
                ">": operator.gt,
                "<=": operator.le,
                ">=": operator.ge,
            }
            if k in binary:
                if k == "%":
                    integer(left)
                    require(integer(right) > 0, "The number after % must be more than 0")
                if k == "/" and not right:
                    raise Error("Can't divide by 0")
                v = binary[k](left, right)
                return v if type(v) is bool else num(v)
            left = integer(left)
            right = integer(right)
            if k in ("<<", ">>"):
                require(0 <= right <= 63, "invalid shift")
                mask = (1 << 64) - 1
                u = (left << right) & mask if k == "<<" else (left & mask) >> right
                return num(u - (1 << 64) if u >> 63 else u)
            return num(
                {"&": operator.and_, "^": operator.xor, "|": operator.or_}[k](
                    left, right
                )
            )
        receiver = ev(a[0]) if op == "method" else None
        name, args = a[-2:]
        fields = bind(name, args, op == "method")
        if name == "if":
            chosen = fields.get("then" if boolean(ev(fields["condition"])) else "else")
            return self.eval(chosen.args[0], h, semitones=semitones, sounding=sounding) if chosen else None
        if name == "branch":
            direction = ev(fields["yes" if boolean(ev(fields["condition"])) else "no"])
            need_direction(direction)
            h.direction = direction
            return
        if name in ("scale", "harmony", "followHarmony"):
            key = ev(fields["name"]) if "name" in fields else None
            if name != "scale":
                require(isinstance(key, str) and key, "expected a harmony name")
            if name == "followHarmony":
                h.scale = None if key == "off" else key
                return
            root = fields.get("root")
            value = self.harmony_root(root, h)
            tuning = harmony.tuning(value, ev(fields["mode"]))
            if name == "scale":
                h.scale = tuning
            else:
                require(key != "off" and (key in self.harmonies or len(self.harmonies) < 128),
                        "reserved harmony name or too many environments")
                self.harmonies[key] = tuning
            return
        start = fields.get("to" if name == "jump" else "from")
        if name in ("flow", "splitFlow", "jump") and start and start.op == "id":
            k = start.args[0]
            require(k in (*DIR, "here", "world") or any(k in known for known in (
                h.locals, self.definitions, self.places, self.evolution, self.mods, self.regions, self.frames)),
                lambda: f"There's no place called {k}" + (suggest(k, self.places) or f". Name a cell by writing {k}: in front of it"))
        p = {k: ev(v) for k, v in fields.items()}
        if name == "section":
            require(self.song and 0<self.song_index<=len(self.song.names),"section needs an arrangement")
            scene = self.song.names[self.song_index-1]
            require(p.get("name",scene)==scene,"section name mismatch")
            # Set these first: an inherited entry may play a phrase at once.
            density = num(p.get("density",1))
            require(0<=density<=4,"density must be 0–4")
            h.section_shift,h.section_density = num(p.get("transpose",0)),density
            parent = p.get("inherit")
            route = None
            if parent is not None:
                require(parent in self.song.scenes and parent!=scene,"invalid inherited section")
                entry = self.song.entries.get((parent,h.id))
                if entry:
                    for command in entry.args if entry.op=="entry_list" else (entry,):
                        require(not (command.op=="call" and command.args[0]=="section"),"nested section inheritance")
                        result = self.entry_action(command,h)
                        if isinstance(result,TimedRoute):
                            route = result
            return route
        if name == "evolve":
            span = p.pop("over",None)
            if span is None:
                require(self.song and 0<self.song_index<=len(self.song.names),"specify over outside a section")
                span = self.song.starts[self.song_index]-self.now
            end = num(self.now+positive(span))
            require(p and len(self.evolution.keys()|p.keys())<=128,"expected 1–128 evolution variables")
            changes = {}
            for key,pair in p.items():
                require(key not in read_only_names and isinstance(pair,tuple) and len(pair)==2,"expected [start,end]")
                changes[key] = LinearRamp(self.now,end,num(pair[0]),num(pair[1]))
            self.evolution.update(changes)
            return
        if name in ("last","density","silent","when","playWhenSilent") or (name=="follow" and op=="call"):
            return composition.relation(self,h,name,p,semitones,sounding)
        if name in ("attract","reharmonise"):
            scale = self.harmonies.get(h.scale) if isinstance(h.scale,str) else h.scale
            require(scale and isinstance(p["chord"],str),"set a scale and give a chord name")
            amount = num(p.get("amount",1))
            require(0<=amount<=1,"attraction must be 0–1")
            def pull(midi):
                return num(amount*(harmony.nearest(midi,scale,p["chord"])-midi))
            if name == "attract":
                midi = num(p["midi"])
                return num(midi+pull(midi))
            require(isinstance(receiver,Material) and receiver.span,"expected a phrase")
            self.measure(receiver)
            receiver = self.resolved_phrase(h,receiver)
            def retune(event):
                binding = self.bindings[event.binding]
                if binding["pitch"]["mode"] in ("raw","variant"):
                    return event
                hz = mapped_pitch(binding,event.degree,event.semitones)
                require(hz>0,"cannot retune nonpositive pitch")
                midi = F(str(round(69+12*math.log2(hz/440),8)))
                result = event.transposed(pull(midi))
                self.validate_event(result)
                return result
            return type(receiver)(tuple(tuple(tuple((off,retune(v)) for off,v in bundle)
                                         for bundle in row) for row in receiver.rows),receiver.span)
        if name in ("choose","walk","markov"):
            return composition.draw(h,name,p)
        if name in ("sine","triangle","smoothRandom"):
            seed = integer(p["seed"]) if "seed" in p else self.project.get("seed",0)+h.id
            return composition.Wave(name,self.now,num(positive(p["period"])),seed)
        if name == "mod":
            key = p["name"]
            require(isinstance(key,str) and key not in read_only_names and isinstance(p["wave"],composition.Wave)
                    and (key in self.mods or len(self.mods)<128), "invalid modulator")
            self.mods[key] = p["wave"]
            return
        if name == "modulate":
            spec = ramp_control(self.bindings[h.binding],p["control"])
            wave = self.mods[p["name"]]
            require(wave.period >= F(1,4),"continuous modulation needs period >= 1/4")
            composition.automate(self,h,(wave,p["control"],ramp_level(spec,p["min"]),ramp_level(spec,p["max"])))
            return
        if name == "unmod":
            self.automation.pop((h.id,h.binding,p["control"]),None)
            return
        if name in composition.PATTERNS or name in ("groove", "useGroove"):
            return composition.execute(self,h,name,p,receiver)
        if name in ("cell", "region", "offset"):
            if name == "offset":
                require(receiver == "here", "expected here")
                return Cell(*self.pos(h.x + integer(p["dx"]), h.y + integer(p["dy"])))
            require(receiver in (None, "world"), "invalid address receiver")
            f = (
                self.frames[h.sequence]
                if receiver is None
                else Rect(0, 0, self.w, self.h)
            )
            x, y = integer(p["x"]), integer(p["y"])
            w, hgt = integer(p.get("width", 1)), integer(p.get("height", 1))
            require(
                x >= 0 and y >= 0 and x + w <= f.w and y + hgt <= f.h,
                f"cell or region ({x}, {y}) is outside this part's sequence, which is {f.w} wide and {f.h} high. Counting starts at 0",
            )
            return (
                Cell(*self.pos(f.x + x, f.y + y))
                if name == "cell"
                else self.rect(f.x + x, f.y + y, w, hgt)
            )
        if op == "method" and name == "transpose" and isinstance(receiver, Material) and receiver.span:
            return self.transposed_phrase(receiver, num(p["semitones"]))
        if op == "method" and name in ("instruction", "get", "replace", "set", "transpose"):
            require(isinstance(receiver, Cell), "expected cell")
            receiver = (receiver.x, receiver.y)
            old = self.grid.get(receiver, EMPTY)
            if name == "instruction":
                return old
            if name == "transpose":
                interval = num(p["semitones"])
                if not interval:
                    return
                if old.op == "transpose" and is_constant(old.args[0]):
                    interval = num(interval + num(ev(old.args[0])))
                    old = old.args[1]
                new = node("transpose", lit(interval), old) if interval else old
                self.check_authored_instruction(new)
                self.commit({receiver: new}, h.id)
                return
            if name == "replace":
                new = p["instruction"]
                require(isinstance(new, Node), "expected quote")
            else:
                wrappers = []
                while old.op in ("transpose", "mask"):
                    wrappers.append(old)
                    old = old.args[1]
                require(old.op in ("call", "method"), f"The cell at ({receiver[0]}, {receiver[1]}) has no settings to change")
                k = p["field"]
                d = bind(old.args[-2], old.args[-1], old.op == "method")
                if name == "get":
                    return d[k]
                d[k] = lit(p["value"])
                new = Node(old.op, old.args[:-1] + (tuple(d.items()),))
                for wrapper in reversed(wrappers):
                    new = node(wrapper.op, wrapper.args[0], new, *wrapper.args[2:])
            self.check_instruction(new, h)
            self.commit({receiver: new}, h.id)
            return
        if op == "method" and name in ("sustain", "follow"):
            return self.phrase_answer(receiver, name, p, h)
        if op == "method":
            items = (
                list(receiver)
                if name.startswith("interleave") and type(receiver) is tuple
                else [receiver]
            )
            require(items, "empty materials")
            materials = [self.material(i) for i in items]
            event_target = name == "randomise" and p["target"] in ("pitch", "hold", "instrument", "parameter")
            if event_target or not all(isinstance(m, WrittenPhrase) for m in materials):
                materials = [self.resolved_phrase(h, m) for m in materials]
            if (
                name == "randomise"
                and "values" in p
                and p["target"] in ("columns", "rows", "bundles")
            ):
                p["values"] = tuple(self.material(v) for v in p["values"])
                if any(isinstance(m, WrittenPhrase) for m in (*materials, *p["values"])):
                    materials = [self.resolved_phrase(h, m) for m in materials]
                    p["values"] = tuple(self.resolved_phrase(h, m) for m in p["values"])
            m = transformed(name, materials, p, h and h.rng, self.charge, self.validate_event)
            if name == "randomise" and not m.span:
                for row in m.rows:
                    for instr in row:
                        self.check_instruction(instr, h)
            if name == "randomise" and m.span and not getattr(m, "pending", False):

                def resolved(e):
                    self.validate_event(e)
                    b = self.bindings[e.binding]
                    return replace(e, policy=b["policy"], version=b.get("version", 1))

                m = replace(m, rows=tuple(
                    tuple(tuple((off, resolved(e)) for off, e in bundle) for bundle in row)
                    for row in m.rows))
            return m
        if name in ("resetCounter", "cancelReset", "rampCounter"):
            target = p["counter"]
            require(isinstance(target, str) and (target in RESET_CLOCKS or target in h.locals),
                    "expected a named counter or an initialized numeric local")
            if name == "rampCounter":
                initial = num(ev(node("id", target)))
                goal = num(p["to"])
                end = num(self.now + positive(p["beats"]))
                stepped = boolean(p.get("stepped", False)) or target in ("t", "flowStep")
                if stepped:
                    integer(initial)
                    integer(goal)
                if target == "flowStep":
                    require(goal >= 0, "flowStep target must be nonnegative")
                h.counter_ramps[h.counter_key(target)] = CounterRamp(self.now, end, initial, goal, stepped)
                return
            if name == "cancelReset":
                h.counter_resets.pop(target, None)
                return
            if target not in RESET_CLOCKS:
                num(h.locals[target])
            chance = num(p.get("chance", 1))
            require(0 <= chance <= 1, "reset chance must be between 0 and 1")
            if "every" in p:
                every = num(positive(p["every"]))
                previous = h.counter_resets.get(target)
                if previous is None or previous.every != every:
                    h.counter_resets[target] = CounterReset(every, chance, num(self.now + every))
                else:
                    previous.chance = chance
            else:
                self.reset_counter(h, target, chance)
            return
        if name == "rand":
            n = integer(p["n"])
            require(n > 0, "rand needs a number above 0")
            return h.rng.randrange(n)
        if name == "stop":
            if h.flow_returns and h.flow_returns[-1].open:
                top = h.flow_returns[-1]  # Nothing to wait for, so return now.
                h.flow_returns[-1] = replace(top, cells=1, visits=0)
            elif h.flow_returns:
                h.due = h.flow_returns[-1].end
            else:
                h.status = "stopped"
            return
        if name in ("flow","splitFlow"):
            path = p.get("path",())
            require(isinstance(path,tuple) and len(path)<=256 and all(d in DIR for d in path)
                    and ("path" not in p or path), "invalid flow path")
            directions = p["directions"] if name=="splitFlow" else (p["direction"],)
            require(isinstance(directions,tuple) and 1<=len(directions)<=8 and all(d in DIR for d in directions),
                    "Choose \\left, \\right, \\up or \\down as the direction")
            cells = integer(p.get("cells",0))
            require(0<=cells<=65536 and ("cells" not in p or cells), "invalid cell limit")
            knots = flow_knots(p.get("curve","linear"))
            timed = "beats" in p
            require(timed or "curve" not in p, "A curve needs a length, as in flow(fill, 4, curve: \\accelerate)")
            end = num(self.now+positive(p["beats"])) if timed else NEVER
            shift = num(semitones+num(p.get("transpose",0)))
            reverse = boolean(p.get("reverse",False))
            opposite = dict(left="right",right="left",up="down",down="up")
            if reverse:
                path = tuple(opposite[d] for d in reversed(path))
            def launch(direction):
                if reverse:
                    direction = opposite[direction]
                start = p.get("from","here")
                if start=="here":
                    dx,dy = DIR[path[0] if path else direction]
                    start = Cell((h.x+dx)%self.w,(h.y+dy)%self.h)
                require(isinstance(start,Cell), "flow needs a starting place, such as world.cell(0, 2)")
                return TimedRoute(start,direction,end,self.now,knots,semitones=shift,path=path,cells=cells,open=not timed)
            if name=="flow":
                return launch(directions[0])
            require(not h.flow_returns and self.branch_count+len(directions)<=64,
                    "split requires a main playhead and available branches")
            mode = p.get("collision","pass")
            require(mode in ("pass","swap","merge","locals"),"invalid collision mode")
            for direction in directions:
                child = copy.deepcopy(h)
                child.collision = mode
                child.rng.seed(h.rng.getrandbits(64))
                self.enter_flow(child,launch(direction))
                self.starting_forks.append(child)
            self.branch_count += len(directions)
            self.schedule_cell(h,end-self.now)
            return
        if name == "turn":
            need_direction(p["direction"])
            h.direction = p["direction"]
            return
        if name == "jump":
            require(isinstance(p["to"], Cell), "jump needs a place to go, such as jump(fill)")
            if "direction" in p:
                need_direction(p["direction"])
                h.direction = p["direction"]
            h.x, h.y = p["to"].x, p["to"].y
            self.jumped = True  # The playhead is already on its next cell.
            return
        if name == "use":
            require(p["instrument"] in self.bindings, "missing binding")
            h.binding = p["instrument"]
            return
        if name in ("recordAudio", "replayAudio", "chop"):
            key = p["name"]
            require(isinstance(key, str) and key, "expected a sample name")
            if name == "recordAudio":
                take = self.samples.record(key, self.now, num(positive(p["beats"])), self.tempo)
                if self.include_controls:
                    self.batch.append(take)
            else:
                take = self.samples.completed(key, self.now)
                from .sampling import fragments
                events = fragments(take, h.id, self.now, p, name == "chop")
                duration = events[-1].start + events[-1].beats - self.now
                self.charge(len(events))
                if sounding and h.audible:
                    events = composition.perform(self,h,events)
                    self.schedule_events(events, (h.x,h.y))
                    end = max(v.start+v.beats for v in events)
                    self.samples.busy_until[take] = max(end, self.samples.busy_until.get(take, end))
                self.schedule_cell(h, duration)
            return
        if name in ("spectral", "vocode"):
            if name == "vocode":
                change = vocoder.patch(self, h.id, **p)
                own, other = self.vocoders, self.spectral
                bypass = self.spectral_change
            else:
                change = self.spectral_change(h.id, **p)
                own, other = self.spectral, self.vocoders
                bypass = lambda i, mode: vocoder.patch(self, i, mode)
            if change.mode == "off":
                own.pop(h.id, None)
            else:
                if other.pop(h.id, None) and self.include_controls:
                    self.batch.append(bypass(h.id, "off"))
                own[h.id] = change
            if self.include_controls:
                self.batch.append(change)
            return
        if name in ("send", "fx"):
            effect = p.pop("effect")
            require(isinstance(effect, str) and effect in self.effects, lambda: self.unknown_name("effect", effect, self.effects))
            if name == "send":
                target = num(p["to"])
                require(0 <= target <= 1, "send level must be between 0 and 1")
                duration = positive(p["beats"]) if "beats" in p else F(0)
                current = h.sends[effect].at(self.now) if effect in h.sends else F(0)
                change = EffectSend(self.now, num(self.now + duration), current if duration else target,
                                    target, h.id, effect)
                h.sends[effect] = change
            else:
                from .effects import checked_values
                values = checked_values(self.effects[effect], p)
                self.effect_values.setdefault(effect, {}).update(values)
                change = EffectControl(self.now, effect, values)
            if self.include_controls:
                self.batch.append(change)
            return
        if name == "gain":
            target = num(p["to"])
            require(-160 <= target <= 60, "gain must be between -160 and +60 dB")
            duration = positive(p["beats"]) if "beats" in p else F(0)
            current = h.gain.at(self.now) if h.gain else F(0)
            h.gain = PartGain(self.now, num(self.now + duration), current if duration else target, target, h.id)
            if self.include_controls:
                self.batch.append(h.gain)
            return
        if name == "ramp":
            self.automation.pop((h.id,h.binding,p["control"]),None)
            self.start_ramp(h, p)
            return
        if name in ("wait", "rest"):
            self.schedule_cell(h, positive(p.get("beats", h.step)))
            return
        if name == "place":
            self.commit(
                self.plan(
                    self.material(p["patch"]), p["into"], boolean(p.get("clear", False))
                ),
                h.id,
            )
            return
        if name == "capture":
            return self.capture(p)
        if name == "play":
            m = p["phrase"]
            require(isinstance(m, Material) and m.span, "play needs a phrase, such as one named with def")
            length = m.w * m.span
            duration = positive(num(p["beats"])) if "beats" in p else length
            if not sounding:
                self.schedule_cell(h, duration)
                return
            own_voice = isinstance(m, WrittenPhrase) and m.h == 1
            m = self.resolved_phrase(h, m)
            self.charge(m.w * m.h)
            pending = []
            strokes = [(x * m.span + off, y, e) for y, row in enumerate(m.rows)
                       for x, b in enumerate(row) for off, e in b]
            loops = -(-duration // length) if strokes else 0
            self.charge(loops)
            for cycle in range(loops):
                for onset, y, e in strokes:
                    onset += cycle * length
                    if onset < duration:
                        self.charge(1)
                        pending.append(
                            replace(
                                e,
                                beat=self.now + onset,
                                sequence=h.sequence,
                                lane=(h.id,) if own_voice else (h.id, y),
                                audible=h.audible,
                                policy=self.bindings[e.binding]["policy"],
                                version=self.bindings[e.binding].get("version", 1),
                            )
                        )
            self.schedule_cell(h, duration, pending, semitones=semitones)
            return
        scale = h.scale
        voiced = None
        if name == "chord":
            require(scale is not None, "chord needs a scale first, such as scale(\\major)")
            if isinstance(scale, str):
                require(scale in self.harmonies, f"No harmony called {scale} has been set yet")
                scale = self.harmonies[scale]
            options = {key: p.pop(key) for key in harmony.VOICING if key in p}
            shift = semitones + (h.flow_returns[-1].semitones if h.flow_returns else 0)
            tones = None
            pedal = p.pop("pedal",None)
            if isinstance(p["degree"],str):
                tones = harmony.functional(scale,p["degree"])
                require("voices" not in options or integer(options["voices"]) == len(tones),"chord quality sets voice count")
                options["voices"] = len(tones)
                scale = (scale[0],"chromatic")
            p["degree"] = harmony.voicing(scale, p["degree"], options, h.last_chord, shift, tones)
            if pedal is not None:
                p["degree"] = (integer(pedal)-scale[0],)+tuple(harmony.pitch(scale,d)-scale[0] for d in p["degree"])
                scale = (scale[0],"chromatic")
            voiced = tuple(num(harmony.pitch(scale, d) + shift) for d in p["degree"])
            name = "note"
        b = p.get("instrument", h.binding)
        controls = self.bindings[b].get("controls", {}) if b in self.bindings else {}
        # Preserve older instruments with an actual control named hits.
        ratchet = name == "note" and "hits" in p and "hits" not in controls
        count = stroke_count(p.pop("hits")) if ratchet else 1
        self.check_fields(h, p)
        defaults = dict(h.defaults.get(b, {}))
        if name == "set":
            require(not set(p) & {"degree", "instrument"}, "invalid default field")
            step = positive(p.get("step", h.step))
            defaults.update({k: v for k, v in p.items() if k != "step"})
            self.event(h, b, 0, defaults)
            h.step = step
            h.defaults[b] = defaults
            return
        step = positive(p.get("step", h.step))
        defaults.update(p)
        degree = p["degree"]
        if h.follow_pitch and not voiced and name in ("note","emit"):
            part, interval = h.follow_pitch
            prior = composition.latest(self,part)
            if prior:
                degree = prior.degree
                semitones += interval
        events = self.note_strokes(h, b, degree, defaults, scale, step, count if ratchet else None)
        self.schedule_cell(h, step if name == "note" else 0, events if sounding else (), semitones=semitones)

        if voiced and sounding and h.audible and self.bindings[b]["pitch"]["mode"] not in ("raw", "variant"):
            h.last_chord = voiced

    def note_strokes(self, h, b, degree, fields, scale, step, count=None):
        """Resolve a note's chord tones and ratchet strokes, starting now."""
        controls = self.bindings[b].get("controls", {})
        chord = degree if type(degree) is tuple else (degree,)
        if isinstance(scale, str):
            require(scale in self.harmonies, f"No harmony called {scale} has been set yet")
            scale = self.harmonies[scale]

        def sound(d, params):
            if scale is None:
                return self.event(h, b, d, params)
            binding = self.bindings[b]
            mode = binding["pitch"]["mode"]
            if mode in ("raw", "variant"):
                return self.event(h, b, d, params)
            midi = harmony.pitch(scale, d)
            if mode == "midi":
                return self.event(h, b, midi, params)
            base = 1 if mode in ("ratio", "frequency") else 0
            hz = mapped_pitch(binding, base)
            require(hz > 0, "invalid tuning root")
            shift = F(str(69 + 12 * math.log2(hz / 440)))
            event = self.event(h, b, base, params).transposed(midi - shift)
            self.validate_event(event)
            return event

        if count is None:
            return [sound(d, fields) for d in chord]
        self.charge(count * max(1, len(chord)))
        spacing = num(step / count)
        events = []
        for index, params in enumerate(stroke_parameters(fields, controls, count)):
            onset = num(self.now + index * spacing)
            for d in chord:
                events.append(replace(sound(d, params), beat=onset))
        return events

    def build_phrase(self, n, h):
        """Place written events in columns. Their instrument is chosen when a part plays them."""
        def ev(value):
            return self.value(value, h)

        events, options, *steps = n.args
        shared = dict(options)
        beats = positive(num(ev(shared.pop("beats"))))
        span = positive(num(ev(shared.pop("column")))) if "column" in shared else self.tick
        width = beats / span
        if steps and "column" not in dict(options) and width.denominator != 1:
            # An odd count of triplets can end between ticks. Use the largest column that fits both.
            span = F(math.gcd(beats.numerator * span.denominator, span.numerator * beats.denominator),
                     beats.denominator * span.denominator)
            width = beats / span
        require(width.denominator == 1, f"a {beats}-beat phrase needs a column that divides it, not {span}")
        width = int(width)
        require(width <= 65536, "too many phrase columns")
        shared = {k: ev(v) for k, v in shared.items()}
        row = [[] for _ in range(width)]
        for event in events:
            fields = {k: ev(v) for k, v in event}
            at = num(fields.pop("at"))
            require(0 <= at < beats, f"phrase event at beat {at} is outside 0 to {beats}")
            column, offset = divmod(at, span)
            row[int(column)].append((offset, WrittenEvent(tuple({**shared, **fields}.items()))))
        # Keep simultaneous events in written order.
        return WrittenPhrase((tuple(tuple(sorted(b, key=lambda e: e[0])) for b in row),), span, tuple(shared.items()),
                             num(shared["step"]) if steps and "column" not in dict(options) else F(0))

    def varied_phrase(self, phrase, method, changes, h):
        """Drop, change or add events at given beats, returning a new phrase."""
        self.measure(phrase)
        written = isinstance(phrase, WrittenPhrase) and all(isinstance(e, WrittenEvent) for _, _, e in phrase.strokes())
        require(method == "without" or written, "with needs a written phrase, before any reharmonise, follow or sustain")
        length = phrase.w * phrase.span
        rows = [list(row) for row in phrase.rows]
        for change in changes:
            fields = {} if method == "without" else {k: self.value(v, h) for k, v in change}
            at = num(self.value(change, h) if method == "without" else fields.pop("at"))
            require(0 <= at < length, f"beat {at} is outside 0 to {length}")
            column, offset = divmod(at, phrase.span)
            column = int(column)
            found = False
            for row in rows:
                hits = [i for i, (off, _) in enumerate(row[column]) if off == offset]
                if not hits:
                    continue
                found = True
                bundle = list(row[column])
                if method == "without":
                    bundle = [item for item in bundle if item[0] != offset]
                elif "degree" in fields:
                    # A new pitch replaces everything on this beat, and is already the sounding pitch.
                    old = bundle[hits[0]][1]
                    bundle[hits[0]] = offset, WrittenEvent(tuple({**dict(old.fields), **fields}.items()))
                    bundle = [item for i, item in enumerate(bundle) if i not in hits[1:]]
                else:
                    for i in hits:
                        old = bundle[i][1]
                        bundle[i] = offset, replace(old, fields=tuple({**dict(old.fields), **fields}.items()))
                row[column] = tuple(bundle)
            if found:
                continue
            require(method == "with", f"the phrase has no note at beat {at}")
            require("degree" in fields, f"the phrase has no note at beat {at}. Give a pitch to add one")
            require(len(rows) == 1, "add notes before combining phrases with interleaveY or repeat")
            event = offset, WrittenEvent(tuple({**dict(phrase.shared), **fields}.items()))
            rows[0][column] = tuple(sorted((*rows[0][column], event), key=lambda e: e[0]))
        return replace(phrase, rows=tuple(map(tuple, rows)))

    def transposed_phrase(self, phrase, interval):
        """Shift pitched events. Raw and variant instruments keep their written values."""
        self.measure(phrase)

        def shift(event):
            if isinstance(event, WrittenEvent):
                return replace(event, semitones=num(event.semitones + interval))
            if self.bindings[event.binding]["pitch"]["mode"] in ("raw", "variant"):
                return event
            event = event.transposed(interval)
            self.validate_event(event)
            return event

        return replace(phrase, rows=tuple(tuple(tuple((off, shift(e)) for off, e in bundle) for bundle in row)
                                          for row in phrase.rows))

    def named_phrase(self, name):
        return self.constant_phrase(self.definitions[name][1])

    def constant_phrase(self, body):
        """Build a definition once, ahead of playback, without charging its first reader."""
        cached = self.named_phrases.get(id(body))
        if cached is None:
            work = self.work
            try:
                self.work = 0
                cached = self.named_phrases[id(body)] = body, self.value(body, None)
            finally:
                self.work = work
        return cached[1]

    def written_strokes(self, h, event):
        """Give a written event the part's instrument, defaults and scale."""
        fields = dict(event.fields)
        b = fields.get("instrument", h.binding)
        controls = self.bindings[b].get("controls", {}) if b in self.bindings else {}
        ratchet = "hits" in fields and "hits" not in controls
        count = stroke_count(fields.pop("hits")) if ratchet else None
        self.check_fields(h, fields)
        step = positive(fields.get("step", h.step))
        strokes = self.note_strokes(h, b, fields["degree"], {**h.defaults.get(b, {}), **fields}, h.scale, step, count)
        if event.semitones and self.bindings[b]["pitch"]["mode"] not in ("raw", "variant"):
            strokes = [stroke.transposed(event.semitones) for stroke in strokes]
            for stroke in strokes:
                self.validate_event(stroke)
        return strokes

    def resolved_phrase(self, h, phrase):
        if not getattr(phrase, "pending", False):
            return phrase
        rows = []
        for row in phrase.rows:
            columns = [[] for _ in row]
            for x, bundle in enumerate(row):
                for offset, event in bundle:
                    self.charge(1)
                    strokes = self.written_strokes(h, event) if isinstance(event, WrittenEvent) else [event]
                    for stroke in strokes:
                        # A ratchet can cross columns. Strokes past the phrase end do not play.
                        shift = stroke.beat - self.now if isinstance(event, WrittenEvent) else 0
                        column, inside = divmod(x * phrase.span + offset + shift, phrase.span)
                        if column < phrase.w:
                            columns[int(column)].append((inside, stroke))
            rows.append(tuple(tuple(sorted(b, key=lambda e: e[0])) for b in columns))
        return WrittenPhrase(tuple(rows), phrase.span, step=phrase.step)

    def schedule_cell(self, h, duration, pending=(), *, semitones=0):
        semitones += h.section_shift
        if pending and h.section_density != 1:
            # Duplicate complete onset bundles together, preserving chords.
            times = sorted({v.beat for v in pending})
            copies = {}
            for i,onset in enumerate(times):
                span = (times[i+1] if i+1<len(times) else self.now+duration)-onset
                n = int(h.section_density)
                if h.rng.random() < h.section_density-n:
                    n += 1
                copies[onset] = [onset+span*j/n for j in range(n if span>0 else min(1,n))]
            pending = [replace(v,beat=t) for v in pending for t in copies[v.beat]]
            pending.sort(key=lambda v:v.beat)
        due = self.now + duration
        if h.flow_returns:
            route = h.flow_returns[-1]
            semitones = num(semitones + route.semitones)
            if route.knots:
                # Cell offsets are relative to now. Map both ends of each note
                # so chords, ratchets and phrase gates share the playhead clock.
                offset = route.written_beat(self.now) - self.now
                due = route.performed_beat(min(due + offset, route.end))
                pending = [route.performed_event(e, e.beat + offset) for e in pending
                           if e.beat + offset < route.end]
            else:
                due = min(due, route.end)
                pending = [e for e in pending if e.beat < route.end]
        if pending:
            if semitones:
                shifted = []
                for event in pending:
                    if self.bindings[event.binding]["pitch"]["mode"] not in ("raw", "variant"):
                        event = event.transposed(semitones)
                        self.validate_event(event)
                    shifted.append(event)
                pending = shifted
            self.schedule_events(composition.perform(self,h,pending), (h.x, h.y))
        if duration:
            h.due = due
            h.step_index += 1

    def schedule_events(self, pending, origin):
        require(len(self.queue) + len(pending) <= 65536, "playback queue full")
        self.check_count(sum(e.beat == self.now for e in pending))
        require(
            len(self.voices) + len(self.queue) + len(pending) <= 65536,
            "active logical voice limit",
        )
        for e in pending:
            if e.beat == self.now:
                self.publish(e, origin)
            else:
                self.serial += 1
                heapq.heappush(self.queue, (e.beat, self.serial, e, origin))

    def harmony_root(self, root, h):
        if root is None:
            return 60
        if root.op == "id" and root.args[0] not in getattr(h, "locals", {}) and root.args[0][:1] in "ABCDEFG":
            return root.args[0]
        return self.eval(root, h)

    def check_instruction(self, n, h):
        validate(n, True)
        shift = F(0)
        while n.op in ("transpose", "mask"):
            if n.op == "mask":
                pattern, n, rotation = n.args
                if is_constant(pattern):
                    rhythm_pattern(self.eval(pattern, h))
                if rotation is not None and is_constant(rotation):
                    integer(self.eval(rotation, h))
                continue
            amount, n = n.args
            if is_constant(amount):
                value = num(self.eval(amount, h))
                if shift is not None:
                    shift = num(shift + value)
            else:
                shift = None
        if n.op == "method" and n.args[1] == "transpose":
            amount = bind("transpose", n.args[2], True)["semitones"]
            if is_constant(amount):
                num(self.eval(amount, h))
        if n.op == "call":
            name, args = n.args
            fields = bind(name, args)
            if name in ("recordAudio", "replayAudio", "chop"):
                if is_constant(fields["name"]):
                    key = self.eval(fields["name"], h)
                    require(isinstance(key, str) and key, "expected a sample name")
                if "speed" in fields and is_constant(fields["speed"]):
                    require(num(self.eval(fields["speed"], h)) != 0, "speed cannot be zero")
                if name != "recordAudio" and all(is_constant(v) for k,v in fields.items() if k != "name"):
                    from .sampling import fragments
                    fragments(SimpleNamespace(beats=F(1)),0,F(0),
                              {k:self.eval(v,h) for k,v in fields.items() if k!="name"},name=="chop")
                for field in ("beats", "duration", "step", "slices", "hits"):
                    if field in fields and is_constant(fields[field]):
                        positive(self.eval(fields[field], h))
            if name == "vocode" and all(is_constant(v) for v in fields.values()):
                vocoder.patch(self, h.id, **{k:self.eval(v,h) for k,v in fields.items()})
            if name == "spectral":
                constants = {k: self.eval(v, h) for k, v in fields.items() if is_constant(v)}
                constants.setdefault("mode", "off")
                self.spectral_change(h.id, **constants)
            if name in ("send", "fx") and is_constant(fields["effect"]):
                key = self.eval(fields["effect"], h)
                require(isinstance(key, str) and key in self.effects, lambda: self.unknown_name("effect", key, self.effects))
                if name == "fx":
                    from .effects import checked_values
                    params = {k: v for k, v in fields.items() if k != "effect"}
                    require(params and params.keys() <= self.effects[key]["controls"].keys(),
                            "expected declared effect controls")
                    for alias, expr in params.items():
                        if is_constant(expr):
                            checked_values(self.effects[key], {alias: self.eval(expr, h)})
            if name == "send":
                if is_constant(fields["to"]):
                    require(0 <= num(self.eval(fields["to"], h)) <= 1, "send level must be between 0 and 1")
                if "beats" in fields and is_constant(fields["beats"]):
                    positive(self.eval(fields["beats"], h))
            if name == "ramp":
                spec = {}
                if is_constant(fields["control"]):
                    spec = ramp_control(self.bindings[h.binding], self.eval(fields["control"], h))
                if is_constant(fields["beats"]):
                    positive(self.eval(fields["beats"], h))
                for key in ("from", "to"):
                    if key in fields and is_constant(fields[key]):
                        ramp_level(spec, self.eval(fields[key], h))
            if name in ("scale", "harmony") and is_constant(fields["mode"]):
                root = fields.get("root")
                value = self.eval(root, h) if root and is_constant(root) else 60
                harmony.tuning(value, self.eval(fields["mode"], h))
            if name == "chord":
                options = {key: fields.pop(key) for key in harmony.VOICING if key in fields}
                fields.pop("pedal", None)
                if fields["degree"].op in ("symbol","string"):
                    count = len(harmony.functional((60,"major"),fields.pop("degree").args[0]))
                    options.setdefault("voices",node("number",F(count)))
                constants = {k: self.eval(v, h) for k, v in options.items() if is_constant(v)}
                harmony.validate_voicing(constants, "voices" in options and "voices" not in constants)
                name = "note"
            if name in ("note", "emit", "set"):
                binding = fields.get("instrument")
                target = binding.args[0] if binding and binding.op in ("symbol", "string") else h.binding
                controls = self.bindings.get(target, {}).get("controls", {})
                ratchet = name == "note" and "hits" in fields and "hits" not in controls
                hits = fields.pop("hits") if ratchet else None
                self.check_fields(h, fields, True)

                resolved = {
                    k: self.eval(v, h) for k, v in fields.items() if is_constant(v)
                }
                if "step" in resolved:
                    positive(resolved["step"])
                degrees = resolved.get("degree", 0)
                chord = degrees if type(degrees) is tuple else (degrees,)
                variants = (resolved,)
                if ratchet:
                    count = stroke_count(self.eval(hits, h)) if is_constant(hits) else None
                    variants = stroke_parameters(resolved, controls, count, checking=True)
                for params in variants:
                    if ratchet:
                        self.charge(max(1, len(chord)))
                    for d in chord:
                        self.event(h, resolved.get("instrument", h.binding), d, params)
                        if shift and name != "set" and "degree" in resolved:
                            mapped_pitch(self.bindings[resolved.get("instrument", h.binding)], d, shift)
            elif (
                name in ("wait", "rest")
                and "beats" in fields
                and is_constant(fields["beats"])
            ):
                positive(self.eval(fields["beats"], h))
            elif name == "use" and is_constant(fields["instrument"]):
                key = self.eval(fields["instrument"], h)
                require(key in self.bindings, lambda: self.unknown_name("instrument", key, self.bindings))
            elif name == "flow":
                require(not is_constant(fields["from"]), "flow needs a starting place, such as world.cell(0, 2)")
                if is_constant(fields["direction"]):
                    need_direction(self.eval(fields["direction"], h))
                if "beats" in fields and is_constant(fields["beats"]):
                    positive(self.eval(fields["beats"], h))
                require("beats" in fields or "curve" not in fields,
                        "A curve needs a length, as in flow(fill, 4, curve: \\accelerate)")
                if "curve" in fields and is_constant(fields["curve"]):
                    flow_knots(self.eval(fields["curve"], h))
            elif name == "jump":
                require(not is_constant(fields["to"]), "jump needs a place to go, such as jump(fill)")
                if "direction" in fields and is_constant(fields["direction"]):
                    need_direction(self.eval(fields["direction"], h))
            elif name == "turn" and is_constant(fields["direction"]):
                need_direction(self.eval(fields["direction"], h))

    def check_count(self, n):
        self.immediate += n
        require(self.immediate <= 256, "immediate event limit")

    def check_fields(self, h, p, syntax=False):
        b = p.get("instrument", h.binding)
        if syntax and isinstance(b, Node):
            b = b.args[0] if b.op == "symbol" else h.binding
        require(b in self.bindings, lambda: self.unknown_name("instrument", b, self.bindings))
        controls = self.bindings[b].get("controls", {})
        for k in sorted(set(p) - set(controls) - {"hold", "step", "degree", "instrument", "params"}):
            raise MissingControl(missing_control(self.bindings[b], k))
        if syntax:
            for k in ("step", "hold", "degree"):
                if k in p and p[k].op in ("symbol", "string", "bool"):
                    raise Error(f"{'The note' if k == 'degree' else k} must be a number")
            for k in set(p) & set(self.bindings[b].get("controls", {})):
                value = p[k]
                if value.op in ("number", "symbol", "bool", "string"):
                    c = self.bindings[b]["controls"][k]
                    require(value.op == "number", f"{k} must be a number")
                    require(c.get("min", -math.inf) <= value.args[0] <= c.get("max", math.inf), lambda: limits_message(k, c))
            if "degree" in p and p["degree"].op == "number":
                mapped_pitch(self.bindings[b], p["degree"].args[0])
            if "step" in p and p["step"].op == "number":
                positive(p["step"].args[0])
            if "hold" in p and p["hold"].op == "number":
                require(p["hold"].args[0] >= 0, "hold can't be less than 0")

    def event(self, h, b, d, p):
        binding = self.bindings[b]
        params = {**binding.get("defaults", {}), **p}
        if "hold" in p:
            num(p["hold"])
        hold = F(str(params.pop("hold", "1/4")))
        for k in ("step", "degree", "instrument"):
            params.pop(k, None)
        explicit = params.pop("params", {})
        require(isinstance(explicit, dict), "params must be a record")
        params.update(explicit)
        for key in set(params) & (set(explicit) | set(p)):
            num(params[key])
        e = Event(
            self.now,
            h.sequence,
            (h.id,),
            0,
            b,
            num(d),
            tuple((k, F(str(v))) for k, v in params.items()),
            hold,
            binding["policy"],
            0,
            h.audible,
            binding.get("version", 1),
        )
        self.validate_event(e)
        return e

    def validate_event(self, e):
        b = self.bindings[e.binding]
        require(num(e.hold) >= 0, "hold can't be less than 0")
        mapped_pitch(b, e.degree, e.semitones)
        for k, v in e.controls:
            c = b["controls"][k]
            require(
                c.get("min", -math.inf) <= num(v) <= c.get("max", math.inf),
                lambda: limits_message(k, c),
            )

    def phrase_answer(self, phrase, method, args, head):
        require(isinstance(phrase, Material) and phrase.span, "expected a phrase")
        self.measure(phrase)
        phrase = self.resolved_phrase(head, phrase)
        defaults = head.defaults.get(head.binding, {})
        columns = [[] for _ in range(phrase.w)]
        strokes = phrase.strokes()

        def add(onset, pitch, params):
            column, offset = divmod(onset, phrase.span)
            event = self.event(head, head.binding, pitch, params)
            columns[column].append((offset, event))

        if method == "sustain":
            degree = num(args["degree"])
            if strokes:
                first = strokes[0][0]
                end = max(onset + event.hold for onset, _, event in strokes)
                add(first, degree, dict(defaults, hold=end - first))
        else:
            pitches = args["degrees"]
            require(isinstance(pitches, tuple) and pitches, "follow needs a nonempty pitch array")
            pitches = tuple(num(pitch) for pitch in pitches)
            require(("from" in args) == ("to" in args), "supply both from and to controls")
            if "to" in args:
                require(isinstance(args["from"], str) and isinstance(args["to"], str)
                        and args["to"] in self.bindings[head.binding].get("controls", {}),
                        "unknown follow control mapping")
            for index, (onset, _, event) in enumerate(strokes):
                params = dict(defaults)
                if "hold" in args:
                    params["hold"] = args["hold"]
                if "to" in args:
                    controls = dict(event.controls)
                    require(args["from"] in controls, "missing source control " + args["from"])
                    params["params"] = {**params.get("params", {}), args["to"]: controls[args["from"]]}
                add(onset, pitches[index % len(pitches)], params)
        return type(phrase)((tuple(tuple(bundle) for bundle in columns),), phrase.span)

    def capture(self, p, *, owner=None):
        s = p["source"]
        start = num(p["start"])
        end = num(p["end"])
        span = positive(p.get("column", self.tick))
        require(
            s in self.frames
            and self.evicted_through < start
            and self.history_floor <= start < end <= self.now,
            "window incomplete or evicted",
        )
        width = integer((end - start) / span)
        events = []
        for e in self.history:
            self.charge(1)
            if e.sequence == s and start <= e.beat < end:
                events.append(e)
        lanes = sorted(
            {(h.id,) for h in self.heads.values() if h.sequence == s}
            | {e.lane for e in events}
        )
        if owner is not None:
            lanes = [lane for lane in lanes if lane[0] == owner]
        if "lanes" in p:
            selected = [(integer(i),) for i in p["lanes"]]
            require(
                len(set(selected)) == len(selected) and set(selected) <= set(lanes),
                "invalid capture lanes",
            )
            lanes = selected
        require(lanes, "empty lane selection")
        self.charge(width * len(lanes))
        rows = [[[] for _ in range(width)] for _ in lanes]
        indices = {v: i for i, v in enumerate(lanes)}
        for e in events:
            if e.lane in indices:
                x, off = divmod(e.beat - start, span)
                rows[indices[e.lane]][x].append((off, e))
        return Material(tuple(tuple(tuple(b) for b in row) for row in rows), span)


def mapped_pitch(b, d, semitones=0):
    p = b["pitch"]
    mode = p["mode"]
    d = num(d)
    if mode in ("scaleDegree", "table"):
        octv, i = divmod(integer(d), len(p["ratios"]))
        hz = p["rootHz"] * p["ratios"][i] * p.get("period", 2) ** float(octv)
    elif mode == "midi":
        hz = 440 * 2 ** float((d - 69) / 12)
    elif mode == "nTet":
        hz = p["rootHz"] * p.get("period", 2) ** float(d / p["divisions"])
    elif mode == "ratio":
        hz = p["rootHz"] * d
    else:
        require(mode in ("frequency", "variant", "raw"), "unknown pitch mapping")
        hz = d
    if semitones and mode not in ("raw", "variant"):
        shifted = hz * 2 ** float(num(semitones) / 12)
        require(abs(shifted) <= 3.4028234663852886e38 and (hz == 0 or abs(shifted) >= 2**-149),
                "transposed pitch outside audio range")
        hz = shifted
    require(math.isfinite(hz), "nonfinite mapped pitch")
    return float(hz)
