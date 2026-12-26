"""OSC wire format and a client that owns exactly one server group."""

from collections import Counter
import heapq
from dataclasses import dataclass, replace
from fractions import Fraction
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from .core import Spectral, SPECTRAL_MODES, ControlChange, EffectSend, EffectControl, PartGain, RampStart, mapped_pitch, Error, require
from .instruments import ROOM_BUSES, bound_definitions, definition_controls
from .vocoder import Vocoder, BANDS, window
from .sampling import AudioTake, AudioReplay, CAPACITY_MS


BLOCK_SIZES = (1, 8, 16, 32, 64, 128, 256)
DEFAULT_BLOCK_SIZE = 1
AUTO_LIVE_BLOCK = 0
LIVE_BLOCK_SIZES = BLOCK_SIZES
CONTROL_BUSES = 16384
AUDIO_BUSES = 4096
# A cold first launch can wait on macOS code checks and CoreAudio. An exited
# private server is still reported at once.
MANAGED_START_SECONDS = 20
CONNECT_SECONDS = 6


def synth_resources(block_size, *, memory_kib=65536):
    require(type(block_size) is int and block_size in LIVE_BLOCK_SIZES, f"Choose a processing block in {BLOCK_SIZES} samples")
    return ("-z", str(block_size), "-m", str(memory_kib), "-w", "256",
            "-c", str(CONTROL_BUSES), "-a", str(AUDIO_BUSES))


HALL_GRAPHS = {"boustroLongHall", "boustroDiffuseHall"}


def hall_memory_kib(effects):
    # JPverbRaw has roughly 2.5 MiB of fixed delay storage per graph.
    return 4096 * sum(b["synthDef"] in HALL_GRAPHS for b in effects.values())


def playback_block(engine, requested):
    """Give the analysis bank vector processing in automatic playback mode."""
    if requested != AUTO_LIVE_BLOCK:
        return requested
    if (engine.spectral or engine.vocoders or any(
            name in str(cell) for cell in (*engine.grid.values(), engine.project.get("song", {}))
            for name in ("spectral", "vocode"))):
        return 64
    return requested


def live_resources(bindings, block_size=AUTO_LIVE_BLOCK, effects=None):
    # These stock graphs contain per-voice resonators or delay networks.
    heavy = any(b["synthDef"].startswith("galdr") or b["synthDef"] in ("gutterBody", "gutterSynth")
                for b in bindings.values())
    hall_memory = hall_memory_kib(effects or {})
    if type(block_size) is int and block_size == AUTO_LIVE_BLOCK:
        block_size = 64 if heavy or hall_memory else DEFAULT_BLOCK_SIZE
    return synth_resources(block_size, memory_kib=(262144 if heavy else 65536) + hall_memory)


# Older scripts writing their own raw NRT timestamps use the 32-frame clock.
SYNTH_RESOURCES = synth_resources(32)


def padded(b):
    return b + b"\0" * (-len(b) % 4)


def string(s):
    return padded(s.encode() + b"\0")


def message(path, *args):
    tags = ","
    data = b""
    for v in args:
        if isinstance(v, str):
            tags += "s"
            data += string(v)
        elif isinstance(v, bytes):
            tags += "b"
            data += struct.pack(">I", len(v)) + padded(v)
        elif type(v) is int:
            tags += "i"
            data += struct.pack(">i", v)
        else:
            tags += "f"
            data += struct.pack(">f", float(v))
    return string(path) + string(tags) + data


def bundle(stamp, msgs):
    # Keep the fractional word intact when adding the NTP epoch offset.
    tag = 1 if stamp is None else ((int(stamp * (1 << 32)) + (2208988800 << 32)) % (1 << 64))
    return (
        b"#bundle\0"
        + struct.pack(">Q", tag)
        + b"".join(struct.pack(">I", len(m)) + m for m in msgs)
    )


def beat_seconds(beat, seconds_per_beat, rate):
    seconds = beat * seconds_per_beat
    return round(seconds * rate) / rate if isinstance(rate, int) and rate > 0 else float(seconds)


def decode(data):
    def read(i):
        j = data.index(0, i)
        return data[i:j].decode(), (j + 4) & ~3

    path, i = read(0)
    tags, i = read(i)
    args = []
    for t in tags[1:]:
        if t == "s":
            v, i = read(i)
        elif t == "d":
            v = struct.unpack_from(">d", data, i)[0]
            i += 8
        elif t in "if":
            v = struct.unpack_from(">" + t, data, i)[0]
            i += 4
        else:
            break
        args.append(v)
    return path, args


def server_binary(executable=None):
    contents = Path(__file__).resolve().parents[2]
    helper = contents / "Helpers/boustroAudio.app/Contents"
    bundled = helper / "MacOS/scsynth"
    if executable is None and contents.name == "Contents" and bundled.is_file():
        return str(bundled), ["-U", str(helper / "Resources/plugins")]
    binary = executable or shutil.which(
        "scsynth"
    ) or "/Applications/SuperCollider.app/Contents/Resources/scsynth"
    if sys.platform == "darwin" and executable is None and Path(binary).parent.name == "Resources":
        stock = Path(binary).parent / "plugins"
        extra = Path(__file__).resolve().parents[1] / "packaging/macos/voice-plugins"
        if stock.is_dir() and extra.is_dir():
            return binary, ["-U", f"{stock}:{extra}"]
    return binary, []


@dataclass(frozen=True)
class BusRamp:
    segment: RampStart
    node: int
    bus: int
    audio: bool

    @property
    def mapping(self):
        return ("a" if self.audio else "c") + str(self.bus)


# Settings of the shared room. Each note brings its own; the latest one wins.
ROOM_CONTROLS = ("bpm", "pan", "revMix", "revSize", "revPre", "revWidth", "revDamp", "revShimmer",
                 "delaySync", "delayTime", "delayFb")


def room_defaults(data):
    """The wet settings of a graph that shares its echo and reverb, or None."""
    if data is None or data[:10] != b"SCgf\x00\x00\x00\x02\x00\x01" or b"boustroRoomBus" not in data:
        return None
    _, params = definition_controls(data)
    return {k: v for k, (v, _) in params.items()} if all(k in params for k in ROOM_BUSES) else None


def is_dry(values):
    """Whether a note can never reach the room, counting per-voice modulation of either mix."""
    def nonzero(name):
        return values.get(name, 0) != 0  # A mapped bus is text, and counts as wet.
    if nonzero("revMix") or nonzero("delayMix"):
        return False
    return not any(nonzero(f"modAmt{i}") and nonzero(f"modSrc{i}")
                   and (isinstance(values.get(f"modDst{i}"), str) or round(values.get(f"modDst{i}", 0)) in (13, 14))
                   for i in range(1, 9))


def timing_definition(definitions, name):
    data = (Path(__file__).with_name("dsp") / (name + ".scsyndef")).read_bytes()
    original = name
    while name in definitions:
        name += "_"
    if name != original:
        data = data[:10] + bytes([len(name)]) + name.encode("ascii") + data[11 + data[10]:]
    definitions[name] = (None, data)
    return name


class VoiceCommands:
    def prepare_ramps(self):
        self.seconds_per_beat = Fraction(1, 2)  # Default boustro tempo until a transport attaches.
        self.native_controls = {}
        self.native_ramps = {}
        self.bus_ramps = {}
        self.free_buses = []
        self.free_audio_buses = []
        self.audio_controls = {}
        self.coarse_ramps = 0
        self.last_beat = 0
        self.effects = {}
        self.return_group = None
        self.return_nodes = {}
        self.sleeping_returns = set()
        self.return_buses = {}
        self.send_nodes = {}
        self.processing_block = 64
        self.latency_frames = 0
        self.vocoder_group = None
        self.vocoder_cues = {}
        self.vocoder_token = 0
        self.spectral_group = None
        self.spectral_taps = {}
        self.spectral_strips = {}
        self.spectral_sources = {}
        self.part_groups = {}
        self.part_outputs = {}
        self.sample_buffer = None
        self.sample_group = None
        self.sample_prior = None
        self.sample_clocks = []
        self.recorded = {}
        self.sample_players = {}
        self.part_scratch = None
        self.synth_names = {}
        self.room_defaults = {}
        self.rooms = {}  # (head, binding) -> node, two buses and the settings in force
        self.part_tails = {}
        self.sounding = {}  # Live voice -> its instrument, to name the heaviest in an overload.
        self.graph_sizes = {}
        self.timed_gates = set()
        self.render_rate = None
        self.server_rate = None
        self.single_sample = False

    def instrument_definitions(self, bindings, directory):
        definitions, self.synth_names, self.native_controls = bound_definitions(
            bindings, directory, timed_gates=self.timed_gates, audio_controls=self.audio_controls)
        graphs = {name: room_defaults(data) for name, (_, data) in definitions.items()}
        self.room_defaults = {k: graphs[name] for k, name in self.synth_names.items() if graphs[name]}
        self.graph_sizes = {k: len(definitions[name][1]) for k, name in self.synth_names.items()}
        if self.room_defaults:
            self.room_synth = timing_definition(definitions, "boustroGaldrRoom")
        self.line_synth = timing_definition(definitions, "boustroControlLine")
        self.audio_line_synth = timing_definition(definitions, "boustroAudioLine")
        self.part_input_synth = timing_definition(definitions, "boustroPartInput")
        self.part_output_synth = timing_definition(definitions, "boustroPartOutput")
        self.sample_input_synth = timing_definition(definitions, "boustroSampleInput")
        self.sample_clock_synth = timing_definition(definitions, "boustroSampleClock")
        self.record_synth = timing_definition(definitions, "boustroSampleRecord")
        self.replay_synth = timing_definition(definitions, "boustroSampleReplay")
        self.send_synth = timing_definition(definitions, "boustroSend")
        self.spectral_synth = timing_definition(definitions, "boustroSpectral")
        self.cue_synth = timing_definition(definitions, "boustroSpectralCue")
        self.align_synth = timing_definition(definitions, "boustroAlign")
        self.vocoder_names = {n: timing_definition(definitions, f"boustroClassic{n}") for n in BANDS}
        self.vocoder_names[0] = timing_definition(definitions, "boustroFFT")
        if self.effects:
            from .effects import load_effect_definitions

            self.effect_names = load_effect_definitions(self.effects, directory, definitions)
        return definitions

    def assign_ramp_buses(self, control_buses, audio_buses, io_buses, client=0, clients=1):
        # Match sclang's per-client bus partition. Allocate downwards, leaving
        # the lower half of our own range available to instrument routing.
        require(0 <= client < clients, "Invalid scsynth client allocation")
        def partition(total, offset):
            count = (total - offset) // clients
            first = offset + count * client
            return list(range(first + (count + 1) // 2, first + count))

        self.free_buses = partition(control_buses, 0)
        self.free_audio_buses = partition(audio_buses, io_buses)

    def segment_seconds(self, start, end):
        rate = self.render_rate or self.server_rate
        if rate:
            frames_per_beat = self.seconds_per_beat * rate
            return (round(end * frames_per_beat) - round(start * frames_per_beat)) / rate
        return float((end - start) * self.seconds_per_beat)

    def segment_value(self, ramp, beat):
        if beat <= ramp.beat:
            return float(ramp.value)
        duration = self.segment_seconds(ramp.beat, ramp.end)
        phase = min(1, self.segment_seconds(ramp.beat, beat) / duration) if duration else 1
        return float(ramp.value) + float(ramp.target - ramp.value) * phase

    def hold_timing(self, beat, hold):
        release = beat + hold
        rate = self.render_rate or self.server_rate
        if not rate:
            return float(hold * self.seconds_per_beat), release
        frames_per_beat = self.seconds_per_beat * rate
        first, last = round(beat * frames_per_beat), round(release * frames_per_beat)
        if hold and first == last:
            # A gated strike needs one open sample before its release.
            last = first + 1
            release = last / frames_per_beat
        return (last - first) / rate, release

    def ramp_fields(self, name, ramp, beat):
        seconds = self.segment_seconds(beat, ramp.end)
        return {name: self.segment_value(ramp, beat) if seconds else float(ramp.target),
                "boustroTo_" + name: float(ramp.target),
                "boustroTime_" + name: seconds,
                "t_boustroRamp_" + name: 1}

    def allocate(self):
        self.next_id += 1
        return self.next_id

    def freeze_bus_fields(self, head, binding):
        fields = []
        for (owner, instrument, name), ramp in self.bus_ramps.items():
            if (owner, instrument) == (head, binding):
                fields.extend((name, self.segment_value(ramp.segment, self.last_beat)))
        return fields

    def freeze_fields(self, head, binding):
        fields = self.freeze_bus_fields(head, binding)
        for name in self.native_controls.get(binding, ()):
            if (head, binding, name) in self.native_ramps:
                fields.extend(("boustroTime_" + name, -1))
        return fields

    def release_node(self, nid, gate, value, binding, head):
        self.watch_release(nid, binding)
        return message("/n_set", nid, gate, value, *self.freeze_fields(head, binding))

    def watch_release(self, nid, binding, seconds=0.0):
        """A live server notes when a released voice should have ended. Renders have nothing to watch."""

    def finish_range(self):
        """End persistent voices at the selection edge and let written holds ring out."""
        msgs = self.freeze_rooms()
        for _, nid, _, _, binding, head in self.releases:
            if fields := self.freeze_fields(head, binding):
                msgs.append(message("/n_set", nid, *fields))
        for (lane, binding), nid in self.persistent.items():
            stop = self.bindings[binding].get("stop", {})
            msgs.append(self.release_node(nid, stop["control"], stop["value"], binding, lane[0])
                        if "control" in stop else message("/n_free", nid))
        self.persistent.clear()
        self.native_ramps.clear()
        msgs.extend(self.free_bus_ramp(k) for k in list(self.bus_ramps))
        return msgs

    def free_bus_ramp(self, key):
        ramp = self.bus_ramps.pop(key)
        (self.free_audio_buses if ramp.audio else self.free_buses).append(ramp.bus)
        return message("/n_free", ramp.node)

    def start_bus_ramp(self, key, segment, audio, pool):
        setup = [self.free_bus_ramp(key)] if key in self.bus_ramps else []
        ramp = BusRamp(segment, self.allocate(), pool.pop(), audio)
        self.bus_ramps[key] = ramp
        if not audio:
            setup.append(message("/c_set", ramp.bus, float(segment.value)))
        synth = self.audio_line_synth if audio else self.line_synth
        setup.append(message("/s_new", synth, ramp.node, 0, self.group, "bus", ramp.bus,
                             "initial", float(segment.value), "target", float(segment.target),
                             "seconds", self.segment_seconds(segment.beat, segment.end)))
        return setup

    def control_messages(self, e):
        beat = e.beat
        name = self.bindings[e.binding]["controls"][e.control].get("control", e.control)
        fields = {name: float(e.value)}
        key = (e.head, e.binding, name)
        setup = []
        if name in self.native_controls.get(e.binding, ()):
            if isinstance(e, RampStart):
                self.native_ramps[key] = e
                fields = self.ramp_fields(name, e, beat)
            elif key in self.native_ramps:
                if beat < self.native_ramps[key].end:
                    return []
                del self.native_ramps[key]
                # The synth reaches and holds the target on its own sample
                # clock. A block-timed n_set here could cut the segment short.
                return []
        else:
            ramp = self.bus_ramps.get(key)
            audio = name in self.audio_controls.get(e.binding, ())
            pool = self.free_audio_buses if audio else self.free_buses
            if isinstance(e, RampStart) and (ramp or pool):
                setup = self.start_bus_ramp(key, e, audio, pool)
                fields[name] = self.bus_ramps[key].mapping
            elif ramp:
                if beat < ramp.segment.end:
                    return []
                setup.append(self.free_bus_ramp(key))
            elif isinstance(e, RampStart):
                self.coarse_ramps += 1
        nodes = [nid for (lane, binding), nid in self.persistent.items()
                 if lane[0] == e.head and binding == e.binding]
        nodes.extend(nid for _, nid, _, _, binding, head in self.releases
                     if head == e.head and binding == e.binding)
        flat = [i for pair in fields.items() for i in pair]
        setup.extend(self.set_room((e.head, e.binding), fields))
        return setup + [message("/n_set", nid, *flat) for nid in nodes
                        if self.live is None or nid in self.live]

    def set_room(self, key, fields):
        if key not in self.rooms:
            return []
        node, _, _, current = self.rooms[key]
        changed = {k: v for k, v in fields.items() if k in ROOM_CONTROLS and current.get(k) != v}
        current.update(changed)
        return [message("/n_set", node, *(i for pair in changed.items() for i in pair))] if changed else []

    def freeze_rooms(self, heads=None):
        """Hold a room's swept settings before their ramp buses are recycled."""
        msgs = []
        for (head, binding, name), ramp in self.bus_ramps.items():
            if heads is None or head in heads:
                msgs.extend(self.set_room((head, binding), {name: self.segment_value(ramp.segment, self.last_beat)}))
        return msgs

    def room_sends(self, head, binding, controls, msgs, retuned=False):
        """Give a wet note the room it shares with this part's other notes on the instrument."""
        defaults = self.room_defaults.get(binding)
        if defaults is None:
            return {}
        key = head, binding
        values = {**defaults, **controls}
        dry = is_dry(values)
        if key not in self.rooms:
            if dry:
                return {}
            fields = {k: values[k] for k in ROOM_CONTROLS if k in values}
            echo, room, node = self.stereo_bus(), self.stereo_bus(), self.allocate()
            group, output = self.part_group(head, msgs), self.part_outputs.get(head)
            # Rooms follow every voice in the part and precede its fader and sends.
            msgs.append(message("/s_new", self.room_synth, node, 2 if output else 1, output or group,
                                "boustroEchoBus", echo, "boustroRoomBus", room,
                                *(i for pair in fields.items() for i in pair)))
            self.rooms[key] = node, echo, room, fields
            self.part_tails.setdefault(head, node)
        elif retuned or not dry:
            # A held node keeps the settings its new pitch leaves out.
            msgs.extend(self.set_room(key, controls if retuned else values))
        _, echo, room, _ = self.rooms[key]
        return {"boustroEchoBus": echo, "boustroRoomBus": room}

    def part_group(self, head, msgs):
        if head not in self.part_groups:
            group = self.allocate()
            after_parts = self.spectral_group or self.return_group or self.sample_group
            msgs.append(message("/g_new", group, 2 if after_parts else 1, after_parts or self.group))
            self.part_groups[head] = group
        return self.part_groups[head]

    def part_gain(self, gain, msgs):
        # Each group runs contiguously, so every strip can reuse the same stereo scratch bus.
        if self.part_scratch is None:
            self.part_scratch = self.stereo_bus()
        group = self.part_group(gain.head, msgs)
        previous = self.part_outputs.get(gain.head)
        if previous is None:
            msgs.append(message("/s_new", self.part_input_synth, self.allocate(), 0, group,
                                "scratch", self.part_scratch))
        output = self.allocate()
        self.part_outputs[gain.head] = output
        msgs.append(message("/s_new", self.part_output_synth, output, 4 if previous else 1, previous or group,
                            "scratch", self.part_scratch, "initial", float(gain.initial),
                            "target", float(gain.target), "seconds", self.segment_seconds(gain.start, gain.end)))

    def stereo_bus(self):
        available = set(self.free_audio_buses)
        bus = next((b for b in reversed(self.free_audio_buses) if b + 1 in available), None)
        require(bus is not None, "Not enough private stereo audio buses for this mix")
        self.free_audio_buses.remove(bus)
        self.free_audio_buses.remove(bus + 1)
        return bus

    def effect_fields(self, effect, values):
        fields = []
        for alias, value in values.items():
            spec = self.effects[effect]["controls"][alias]
            value = Fraction(str(value))
            if spec.get("unit") == "beats":
                value *= self.seconds_per_beat
            fields.extend((spec.get("control", alias), float(value)))
        return fields

    def ensure_return(self, effect, msgs):
        if effect in self.return_nodes:
            if effect in self.sleeping_returns:
                self.sleeping_returns.remove(effect)
                node = self.return_nodes[effect]
                fields = self.effect_fields(effect, self.effects[effect].get("defaults", {}))
                if fields:
                    msgs.append(message("/n_set", node, *fields))
                msgs.append(message("/n_run", node, 1))
            return
        bus = self.stereo_bus()
        if self.return_group is None:
            self.return_group = self.allocate()
            msgs.append(message("/g_new", self.return_group, 2 if self.sample_group else 1, self.sample_group or self.group))
        b = self.effects[effect]
        node = self.allocate()
        msgs.append(message("/s_new", self.effect_names[effect], node, 1, self.return_group,
                            b.get("input", "inBus"), bus, b.get("output", "outBus"), 0,
                            *self.effect_fields(effect, b.get("defaults", {}))))
        self.return_nodes[effect] = node
        self.return_buses[effect] = bus

    def spectral_tap(self, head, beat, msgs):
        if head not in self.spectral_taps:
            if head not in self.part_outputs:
                self.part_gain(PartGain(beat, beat, 0, 0, head), msgs)
            bus = self.stereo_bus()
            self.spectral_taps[head] = bus
            msgs.append(message("/s_new", self.send_synth, self.allocate(), 1,
                                self.part_groups[head], "scratch", self.part_scratch,
                                "bus", bus, "initial", 1., "target", 1., "seconds", 0.))
        return self.spectral_taps[head]

    def spectral_change(self, event, msgs):
        # Read immutable post-fader taps after every part, before returns and
        # recording. Add just the difference so unrelated voices pass unchanged.
        head = event.head
        if event.mode == "off" and head not in self.spectral_strips:
            return
        carrier = self.spectral_tap(head, event.beat, msgs)
        donor = self.spectral_tap(event.source, event.beat, msgs)
        if self.spectral_group is None:
            self.spectral_group = self.allocate()
            following = self.return_group or self.sample_group
            msgs.append(message("/g_new", self.spectral_group, 2 if following else 1,
                                following or self.group))
        new = head not in self.spectral_strips
        if new:
            self.spectral_strips[head] = self.stereo_bus(), (self.allocate(), self.allocate())
        cue, nodes = self.spectral_strips[head]
        previous = self.spectral_sources.get(head, donor)
        self.spectral_sources[head] = donor
        delay = self.sample_frames(event.beat, event.after) if event.after else 0
        msgs.append(message("/s_new", self.cue_synth, self.allocate(), 0, self.spectral_group,
                            "bus", cue, "code", donor * 8 + SPECTRAL_MODES.index(event.mode) + 1,
                            "amount", float(event.amount)))
        for channel, node in enumerate(nodes):
            fields = ("donor", donor, "previous", previous,
                      "decay", float(event.decay * self.seconds_per_beat), "after", delay)
            if new:
                msgs.append(message("/s_new", self.spectral_synth, node, 1, self.spectral_group,
                                    "cue", cue, "input", carrier + channel, "out", channel, *fields))
            else:
                msgs.append(message("/n_set", node, *fields))

    def effect_send(self, event, msgs):
        head, effect = event.head, event.effect
        if head not in self.part_outputs:
            self.part_gain(PartGain(event.start, event.start, 0, 0, head), msgs)
        self.ensure_return(effect, msgs)
        key = head, effect
        previous = self.send_nodes.get(key)
        node = self.allocate()
        msgs.append(message("/s_new", self.send_synth, node, 4 if previous else 1,
                            previous or self.part_groups[head], "scratch", self.part_scratch,
                            "bus", self.return_buses[effect], "initial", float(event.initial),
                            "target", float(event.target), "seconds", self.segment_seconds(event.start, event.end)))
        self.send_nodes[key] = node

    def sample_frames(self, start, beats):
        rate = self.render_rate or self.server_rate
        return max(1, round((start + beats) * self.seconds_per_beat * rate)
                   - round(start * self.seconds_per_beat * rate))

    def configure_latency(self, engine, block):
        self.processing_block = block
        size = window(engine)
        require(not size or (block <= size and size % block == 0),
                "FFT window must be a multiple of the processing block")
        self.latency_frames = max(0, size - block)

    def ensure_output(self, msgs):
        if self.sample_group is None:
            self.sample_prior = self.stereo_bus()
            self.sample_group = self.allocate()
            msgs.append(message("/s_new", self.sample_input_synth, self.allocate(), 0,
                                self.group, "prior", self.sample_prior))
            msgs.append(message("/g_new", self.sample_group, 1, self.group))

    def align_output(self, msgs):
        # Place the alignment stage after effects and before the recorder.
        self.ensure_output(msgs)
        self.vocoder_group = self.allocate()
        msgs.append(message("/g_new", self.vocoder_group, 0, self.sample_group))
        if self.latency_frames:
            msgs.append(message("/s_new", self.align_synth, self.allocate(), 1, self.vocoder_group,
                                "prior", self.sample_prior, "frames", self.latency_frames))

    def vocode(self, v, msgs):
        if v.mode == "off" and v.head not in self.vocoder_cues:
            return
        if self.vocoder_group is None:
            self.align_output(msgs)
        if v.head not in self.vocoder_cues:
            self.vocoder_cues[v.head] = self.stereo_bus()
        cue = self.vocoder_cues[v.head]
        self.vocoder_token = self.vocoder_token % 8000000 + 1
        msgs.append(message("/s_new", self.cue_synth, self.allocate(), 0, self.vocoder_group,
                            "bus", cue, "code", self.vocoder_token))
        if v.mode == "off":
            return
        c = v.controls
        if v.mode == "fft":
            require(c["size"] <= self.latency_frames + self.processing_block,
                    "Restart playback to reserve the larger FFT window")
        rate = self.render_rate or self.server_rate
        carrier = self.spectral_tap(v.head, v.beat, msgs)
        donor = self.spectral_tap(v.source, v.beat, msgs)
        alt = self.spectral_tap(c.get("alternate", v.source), v.beat, msgs)
        freeze = -1 if "freeze" not in c else self.sample_frames(v.beat, c["freeze"])
        fields = v.fields(rate)
        for channel in (0,1):
            msgs.append(message("/s_new", self.vocoder_names[c.get("bands",0)], self.allocate(),
                                1, self.vocoder_group, "cue", cue, "token", self.vocoder_token,
                                "input", carrier, "donor", donor, "other", alt, "out", channel,
                                "frames", self.latency_frames, "freeze", freeze, *fields))

    def sample_messages(self, event, msgs):
        rate = self.render_rate or self.server_rate
        recording = isinstance(event, AudioTake)
        take = event if recording else event.take
        if recording:
            if self.sample_buffer is None:
                self.prepare_sample_buffer(msgs)
            self.ensure_output(msgs)
            # Overlapping storage is recycled only after the last reader finishes.
            left, right = take.offset_ms, take.offset_ms + take.extent_ms
            self.recorded = {t: deadline for t, deadline in self.recorded.items()
                             if t.offset_ms >= right or t.offset_ms + t.extent_ms <= left}
            self.recorded[take] = None
        else:
            require(take in self.recorded,
                    f"{take.name}: audio unavailable; play from its recording cell")
        first = 1 + round(Fraction(take.offset_ms, 1000) * rate)
        fields = ("buf", self.sample_buffer, "first", first, "frames", self.sample_frames(take.start, take.beats))
        nid = self.allocate()
        if recording:
            while self.sample_clocks and self.sample_clocks[0][0] <= take.start:
                self.free_audio_buses.append(heapq.heappop(self.sample_clocks)[1])
            require(self.free_audio_buses, "no audio bus for recording clock")
            clock = self.free_audio_buses.pop()
            # Keep the trigger bus private until the recorder has finished its final block.
            hold = Fraction(self.latency_frames + 4 * getattr(self, "processing_block", 64), rate) / self.seconds_per_beat
            heapq.heappush(self.sample_clocks, (take.start + take.beats + hold, clock))
            msgs.append(message("/s_new", self.sample_clock_synth, self.allocate(), 1, self.sample_group,
                                "clockBus", clock))
            prior = self.sample_prior
            msgs.append(message("/s_new", self.record_synth, nid, 1, self.sample_group,
                                *fields, "prior", prior, "clockBus", clock, "latency", self.latency_frames))
        else:
            total = fields[-1]
            lo = min(total-1, round(event.left*total))
            hi = max(lo+1, round(event.right*total))
            play_frames = self.sample_frames(event.start, event.beats)
            if self.latency_frames:
                # Recording follows the aligned mix. A reverse read can ask for
                # the very last frame before it exists. Forward reads only need
                # enough headroom for the faster of the writer and reader.
                elapsed = self.sample_frames(take.start, event.start - take.start)
                needed = hi if event.reverse else max(lo + 1, hi - play_frames + 1)
                require(elapsed >= needed + self.latency_frames + self.processing_block,
                        f"{take.name}: allow one FFT window before reading this slice")
            fields = ("buf", self.sample_buffer, "first", first+lo, "frames", hi-lo, "reverse", int(event.reverse))
            group = self.part_group(event.head, msgs)
            output = self.part_outputs.get(event.head)
            msgs.append(message("/s_new", self.replay_synth, nid, 2 if output else 1, output or group,
                                *fields, "playFrames", play_frames))
            self.sample_players[nid] = (event.head, event.start + event.beats)

    def commands(self, beat, events, stopped=()):
        self.last_beat = beat
        msgs = []
        if self.latency_frames and self.vocoder_group is None:
            self.align_output(msgs)
        for nid, (owner, end) in list(self.sample_players.items()):
            if end <= beat or owner in stopped:
                if end > beat:
                    msgs.append(message("/n_free", nid))
                del self.sample_players[nid]
        if stopped:
            pending = []
            for entry in sorted(self.releases):
                _, nid, gate, val, binding, owner = entry
                if owner in stopped:
                    if entry[0] > beat or self.single_sample or binding not in self.timed_gates:
                        msgs.append(self.release_node(nid, gate, val, binding, owner))
                    elif fields := self.freeze_bus_fields(owner, binding):
                        msgs.append(message("/n_set", nid, *fields))
                else:
                    pending.append(entry)
            self.releases = pending
            for key, nid in list(self.persistent.items()):
                lane, binding = key
                if lane[0] in stopped:
                    stop = self.bindings[binding].get("stop", {})
                    msgs.append(
                        self.release_node(nid, stop["control"], stop["value"], binding, lane[0])
                        if "control" in stop
                        else message("/n_free", nid)
                    )
                    del self.persistent[key]
            self.native_ramps = {k: v for k, v in self.native_ramps.items() if k[0] not in stopped}
            msgs.extend(self.freeze_rooms(stopped))
            msgs.extend(self.free_bus_ramp(k) for k in list(self.bus_ramps) if k[0] in stopped)
        while self.releases and self.releases[0][0] <= beat:
            _, nid, gate, val, binding, head = heapq.heappop(self.releases)
            if self.single_sample or binding not in self.timed_gates:
                msgs.append(self.release_node(nid, gate, val, binding, head))
            elif fields := self.freeze_bus_fields(head, binding):
                msgs.append(message("/n_set", nid, *fields))
        # Last command on a strip wins if entry and grid share a timestamp.
        events = list(events)
        vocoders = {e.head: e for e in events if isinstance(e, Vocoder)}
        spectral = {e.head: e for e in events if isinstance(e, Spectral)}
        for e in events:
            if isinstance(e, (AudioTake, AudioReplay)):
                self.sample_messages(e, msgs)
                continue
            if isinstance(e, Vocoder):
                if vocoders.get(e.head) is e:
                    self.vocode(vocoders.pop(e.head), msgs)
                continue
            if isinstance(e, Spectral):
                if spectral.get(e.head) is e:
                    self.spectral_change(spectral.pop(e.head), msgs)
                continue
            if isinstance(e, EffectSend):
                self.effect_send(e, msgs)
                continue
            if isinstance(e, EffectControl):
                self.ensure_return(e.effect, msgs)
                msgs.append(message("/n_set", self.return_nodes[e.effect], *self.effect_fields(e.effect, e.values)))
                continue
            if isinstance(e, PartGain):
                self.part_gain(e, msgs)
                continue
            if isinstance(e, ControlChange):
                msgs.extend(self.control_messages(e))
                continue
            if not e.audible:
                continue
            b = self.bindings[e.binding]
            p = b["pitch"]
            controls = {p["control"]: mapped_pitch(b, e.degree, e.semitones)}
            owner = (e.lane, e.binding)
            existing = self.persistent.get(owner)
            for k, v in e.controls:
                c = b["controls"][k]
                if not existing or c.get("rate") != "initial":
                    controls[c.get("control", k)] = float(v)
            for name in self.native_controls.get(e.binding, ()):
                ramp = self.native_ramps.get((e.lane[0], e.binding, name))
                if ramp and beat < ramp.end:
                    if existing:
                        controls.pop(name, None)  # A new pitch keeps the node's sweep running.
                    else:
                        controls.update(self.ramp_fields(name, ramp, beat))
                elif existing and name in controls:
                    controls["boustroTime_" + name] = 0
            policy = b["policy"]
            for (head, binding, name), ramp in self.bus_ramps.items():
                if (head, binding) == (e.lane[0], e.binding):
                    if existing:
                        controls.pop(name, None)
                    elif policy == "persistent" or e.hold:
                        controls[name] = ramp.mapping
            gate = b.get("gate", {})
            if policy == "gated":
                controls[gate["control"]] = gate["start"]
                hold_seconds, release_beat = self.hold_timing(beat, e.hold)
                self_timed = e.binding in self.timed_gates and (not self.single_sample or not e.hold)
                if self_timed:
                    controls["i_boustroHold"] = hold_seconds
            if b.get("durationControl"):
                controls[b["durationControl"]] = self.hold_timing(beat, e.hold)[0]
            if b.get("tempoControl"):
                controls.setdefault(b["tempoControl"], float(60 / self.seconds_per_beat))
            controls.update(self.room_sends(e.lane[0], e.binding, controls, msgs, bool(existing)))
            flat = [i for pair in controls.items() for i in pair]
            if existing:
                msgs.append(message("/n_set", existing, *flat))
                continue
            if self.live is not None:
                require(len(self.live) < MAX_VOICES, f"More than {MAX_VOICES} notes are sounding at once. "
                        "Shorten their holds, or check that imported SynthDefs free themselves")
            nid = self.allocate()
            if self.live is not None:
                self.live.add(nid)
                self.sounding[nid] = e.binding
            group = self.part_group(e.lane[0], msgs) if self.synth_names else self.group
            output = self.part_tails.get(e.lane[0]) or self.part_outputs.get(e.lane[0])
            msgs.append(message("/s_new", self.synth_names.get(e.binding, b["synthDef"]), nid,
                                2 if output else 1, output or group, *flat))
            if policy == "persistent":
                self.persistent[owner] = nid
            if policy == "gated":
                if self_timed:
                    self.watch_release(nid, e.binding, hold_seconds)  # It releases itself.
                if e.hold:
                    heapq.heappush(
                        self.releases,
                        (
                            release_beat,
                            nid,
                            gate["control"],
                            gate["release"],
                            e.binding,
                            e.lane[0],
                        ),
                    )
                elif e.binding not in self.timed_gates:
                    msgs.append(
                        self.release_node(nid, gate["control"], gate["release"], e.binding, e.lane[0])
                    )
        return msgs


MAX_VOICES = 512
PING_SECONDS = 1.0  # How often a playing server is asked whether it is still there.
OVERLOAD = 100.0  # Percent of the audio deadline. Beyond it the output has gaps.
OVERLOAD_QUIET = 10.0  # Seconds without an overload before the next one is reported again.
LOST_SECONDS = 5.0  # An unanswered question this old means the server has gone.
STUCK_SECONDS = 120.0  # A released voice still sounding after this long is freed.
# scsynth reports these when a message reaches a voice that has already ended, which is harmless.
LATE_COMMANDS = ("/n_set", "/n_free", "/n_run", "/n_map", "/n_mapa", "/n_setn")


class Server(VoiceCommands):
    def __init__(self, bindings, directory, port=57110, managed=False, executable=None, *, block_size=AUTO_LIVE_BLOCK, effects=None):
        self.bindings = bindings
        self.directory = Path(directory)
        self.prepare_ramps()
        self.effects = effects or {}
        definitions = self.instrument_definitions(bindings, self.directory)
        # Load the recording and replay graphs only when a sampler is used.
        self.sample_definitions = [definitions.pop(name)[1] for name in
                                   (self.sample_clock_synth,
                                    self.record_synth, self.replay_synth)]
        info_synth = timing_definition(definitions, "boustroTimingInfo")
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.1)
        self.process = None
        self.group = None
        self.live = set()
        self.load = None  # Average and peak percent of the audio deadline, about once a second.
        self.overloaded_at = None
        self.persistent = {}
        self.releases = []
        self.horizon = 0
        self.last_dispatch = None
        self.registered = False
        self.errors = []
        self.notices = []  # Messages for the person playing, such as a voice that had to be freed.
        self.watched = {}  # Released voices: node ID to (when it should have ended, instrument).
        self.stuck = set()
        self.lost = False
        self.pinged = self.answered = time.monotonic()
        self.ends = []
        self.starts = []
        self.click_loaded = False
        self.ready = False
        try:
            if managed:
                binary, plugin_args = server_binary(executable)
                # Bind an unused private port; never send quit to an externally owned server.
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                    probe.bind(("127.0.0.1", 0))
                    self.port = probe.getsockname()[1]
                command = [
                    binary,
                    *live_resources(bindings, block_size, self.effects),
                    "-u",
                    str(self.port),
                    "-B",
                    "127.0.0.1",
                    "-i",
                    "0",
                    "-D",
                    "0",
                ]
                command += plugin_args
                executable_path = Path(sys.executable).resolve()
                bundled_launcher = Path(__file__).resolve().parents[2] / "MacOS/boustro"
                host = (
                    [sys.executable, "--audio-host"]
                    if executable_path == bundled_launcher
                    else [
                        sys.executable,
                        "-I",
                        str(Path(__file__).with_name("audio_host.py").resolve()),
                    ]
                )
                self.process = subprocess.Popen(
                    [*host, *command], stdin=subprocess.PIPE, start_new_session=True
                )
            deadline = time.monotonic() + (MANAGED_START_SECONDS if managed else CONNECT_SECONDS)
            while time.monotonic() < deadline:
                self.send(message("/status"))
                address, args = self.receive()
                if address == "/status.reply":
                    if len(args) >= 8 and 0 < args[7] < 1000000:
                        self.server_rate = round(args[7])
                    break
                if self.process and self.process.poll() is not None:
                    raise Error("managed scsynth exited")
            else:
                raise Error("scsynth did not respond")
            self.send(message("/notify", 1))
            reply = self.await_reply("/done", "/notify")
            self.registered = True
            require(len(reply) >= 2, "server did not assign a client ID")
            client = reply[1]
            self.next_id = (client << 26) + 1000
            group = self.allocate()
            for path, data in definitions.values():
                # macOS can reject UDP datagrams above 9216 bytes. Both servers are local.
                if len(data) < 8192:
                    self.send(message("/d_recv", data))
                    self.await_reply("/done", "/d_recv")
                elif path is not None:
                    self.send(message("/d_load", str(path)))
                    self.await_reply("/done", "/d_load")
                else:
                    with tempfile.NamedTemporaryFile(suffix=".scsyndef") as f:
                        f.write(data)
                        f.flush()
                        self.send(message("/d_load", f.name))
                        self.await_reply("/done", "/d_load")
            self.send(message("/g_new", group, 0, 0))
            self.sync()
            self.group = group
            probe = self.allocate()
            self.send(message("/s_new", info_synth, probe, 0, group))
            info = self.await_reply("/boustro/timing", probe)
            self.processing_block = int(info[2])
            self.single_sample = self.processing_block == 1
            self.server_rate = round(info[4])
            if len(reply) >= 3:
                self.assign_ramp_buses(int(info[3]), int(info[5]), int(info[6]), client, reply[2])
            elif managed:
                self.assign_ramp_buses(int(info[3]), int(info[5]), int(info[6]))
            clients = reply[2] if len(reply) >= 3 else (1 if managed else None)
            count = int(info[7]) // clients if clients else 0
            self.sample_candidates = range((client + 1) * count - 1, client * count - 1, -1)
            self.prepare_halls()
            self.ready = True
        except BaseException:
            self.close()
            raise

    def prepare_sample_buffer(self, msgs=None):
        if self.sample_buffer is not None:
            return
        # Use a free buffer from this client's negotiated partition on shared servers.
        for buf in self.sample_candidates:
            self.send(message("/b_query", buf))
            info = self.await_reply("/b_info", buf)
            if info[1] == 0:
                for definition in self.sample_definitions:
                    self.send(message("/d_recv", definition))
                    self.await_reply("/done", "/d_recv")
                self.send(message("/b_alloc", buf, self.server_rate * CAPACITY_MS // 1000 + 2, 2))
                self.await_reply("/done", "/b_alloc")
                self.sample_buffer = buf
                return
        raise Error("no private scsynth buffer available for audio sampling")

    def release_sample_buffer(self):
        if self.sample_buffer is not None:
            self.send(message("/b_free", self.sample_buffer))
            self.await_reply("/done", "/b_free")
            self.sample_buffer = None
            self.recorded.clear()

    def send(self, data):
        self.sock.sendto(data, ("127.0.0.1", self.port))

    def receive(self):
        try:
            data, addr = self.sock.recvfrom(65535)
        except (TimeoutError, socket.timeout, BlockingIOError):
            return "", []
        if addr != ("127.0.0.1", self.port):
            return "", []
        path, args = decode(data)
        self.answered = time.monotonic()
        if path == "/fail":
            self.errors = (self.errors + [str(args)])[-256:]
            if self.ready and args and args[0] in LATE_COMMANDS and "not found" in str(args[1:]):
                return path, args
            raise Error("scsynth " + str(args))
        if path == "/n_end":
            self.watched.pop(args[0], None)
            self.live.discard(args[0])
            self.sounding.pop(args[0], None)
            self.ends = (self.ends + [args[0]])[-256:]
            self.persistent = {k: v for k, v in self.persistent.items() if v != args[0]}
        if path == "/status.reply" and self.ready and len(args) >= 7:
            self.note_load(args[5], args[6], self.answered)
        if path == "/n_go":
            self.starts = (self.starts + [args[0]])[-256:]
        return path, args

    def await_reply(self, path, key):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            p, a = self.receive()
            if p == path and a and a[0] == key:
                return a
        raise Error("timeout waiting for " + path + " " + str(key))

    def sync(self):
        self.send(message("/sync", 123))
        self.await_reply("/synced", 123)

    @property
    def exited(self):
        """Whether the server has gone: its process ended, or it stopped answering."""
        return self.lost or (self.process is not None and self.process.poll() is not None)

    def poll(self):
        require(not self.exited, "private audio server stopped" if self.process else "scsynth stopped responding")
        self.sock.setblocking(False)
        try:
            for _ in range(1024):
                if not self.receive()[0]:
                    break
        finally:
            self.sock.settimeout(0.1)
        now = time.monotonic()
        if self.answered < self.pinged and now - self.pinged > LOST_SECONDS:
            self.lost = True
            raise Error("scsynth stopped responding")
        if now - self.pinged >= PING_SECONDS and self.answered >= self.pinged:
            self.pinged = now
            self.send(message("/status"))
        self.free_stuck(now)

    def note_load(self, average, peak, now):
        """Keep the latest load, and report an overload once until it has passed."""
        self.load = average, peak
        if peak < OVERLOAD:
            return
        fresh = self.overloaded_at is None or now - self.overloaded_at > OVERLOAD_QUIET
        self.overloaded_at = now
        if fresh:
            text = f"Sound overloaded at {round(peak)}%, so it may break up"
            if heaviest := self.heaviest():
                binding, count = heaviest
                text += f" · heaviest: {binding}, {count} {'voice' if count == 1 else 'voices'}"
            self.notices.append(text)

    def heaviest(self):
        """The instrument with the most graph sounding. Its file size stands in for the cost of a voice."""
        counts = Counter(self.sounding.values())
        return max(counts.items(), key=lambda item: item[1] * self.graph_sizes.get(item[0], 1), default=None)

    def watch_release(self, nid, binding, seconds=0.0):
        if getattr(self, "ready", False):
            self.watched[nid] = (time.monotonic() + seconds + STUCK_SECONDS, binding)

    def free_stuck(self, now):
        """Free voices that are still sounding long after their release, and say which instrument."""
        overdue = [nid for nid, (deadline, _) in self.watched.items() if deadline <= now]
        if not overdue:
            return
        self.send(bundle(None, [message("/n_free", nid) for nid in overdue[:256]]))
        for nid in overdue[:256]:
            binding = self.watched.pop(nid)[1]
            self.live.discard(nid)
            self.sounding.pop(nid, None)
            if binding not in self.stuck:
                self.stuck.add(binding)
                self.notices.append(
                    f"{binding}: a note was still sounding {round(STUCK_SECONDS)} seconds after its release, "
                    "so boustro freed it. Its SynthDef needs an envelope with doneAction: 2")

    def prepare_click(self):
        if not self.click_loaded:
            path = Path(__file__).resolve().parents[1] / "examples/synthdefs/boustroCountIn.scsyndef"
            self.send(message("/d_recv", path.read_bytes()))
            self.await_reply("/done", "/d_recv")
            self.click_loaded = True

    def click(self, stamp, accent):
        self.send(bundle(stamp, [message("/s_new", "boustroCountIn", self.allocate(),
                                         1, self.group, "freq", 1600 if accent else 1050)]))
        self.horizon = max(self.horizon, stamp)
        return True

    def dispatch(self, beat, events, stamp, stopped=(), *, finish=False):
        msgs = self.commands(beat, events, stopped)
        for event in events:
            if isinstance(event, AudioTake) and event in self.recorded:
                self.recorded[event] = (stamp + float(event.beats * self.seconds_per_beat)
                                        + self.latency_frames / self.server_rate)
        if finish:
            msgs.extend(self.finish_range())
        if msgs:
            packet = bundle(stamp, msgs)
            require(len(packet) <= 65507, "OSC bundle exceeds UDP capacity")
            self.send(packet)
            self.horizon = max(self.horizon, stamp)
            self.last_dispatch = (beat, stamp)
            return True
        return False

    def prepare_halls(self):
        # Creating a JPverbRaw unit clears its delay memory on the audio thread.
        # Allocate one per sync before transport starts, and sleep it until first use.
        for effect, binding in self.effects.items():
            if binding["synthDef"] not in HALL_GRAPHS or effect in self.return_nodes:
                continue
            msgs = []
            self.ensure_return(effect, msgs)
            msgs.append(message("/n_run", self.return_nodes[effect], 0))
            self.send(bundle(None, msgs))
            self.sync()
            self.sleeping_returns.add(effect)

    def silence(self):
        if self.group is None or self.exited:
            return
        end = max(time.time(), self.horizon) + 0.05
        if self.latency_frames:
            end += self.latency_frames / self.server_rate
        if self.bus_ramps and self.last_dispatch:
            beat, stamp = self.last_dispatch
            self.last_beat = beat + (end - stamp) / self.seconds_per_beat
        releases = []
        for (lane, binding), nid in self.persistent.items():
            stop = self.bindings[binding].get("stop", {})
            if "control" in stop:
                releases.append(self.release_node(nid, stop["control"], stop["value"], binding, lane[0]))
        for _, nid, gate, value, binding, head in self.releases:
            if nid in self.live:
                releases.append(self.release_node(nid, gate, value, binding, head))
        if releases:
            self.send(bundle(end, releases))
            end += 0.1
        self.recorded = {t: done for t, done in self.recorded.items() if done is not None and done <= end}
        self.send(bundle(end, [message("/g_freeAll", self.group)]))
        time.sleep(max(0, end - time.time()) + 0.02)
        self.sync()
        self.releases.clear()
        self.persistent.clear()
        self.native_ramps.clear()
        for key in list(self.bus_ramps):
            self.free_bus_ramp(key)
        for bus in self.return_buses.values():
            self.free_audio_buses.extend((bus, bus + 1))
        self.return_buses.clear()
        self.return_nodes.clear()
        self.sleeping_returns.clear()
        self.send_nodes.clear()
        for bus in list(self.spectral_taps.values()) + [v[0] for v in self.spectral_strips.values()]:
            self.free_audio_buses.extend((bus, bus + 1))
        self.spectral_group = None
        for bus in self.vocoder_cues.values():
            self.free_audio_buses.extend((bus, bus + 1))
        self.vocoder_cues.clear()
        self.vocoder_group = None
        self.spectral_taps.clear()
        self.spectral_strips.clear()
        self.spectral_sources.clear()
        self.return_group = None
        for _, echo, room, _ in self.rooms.values():
            self.free_audio_buses.extend((echo, echo + 1, room, room + 1))
        self.rooms.clear()
        self.part_tails.clear()
        self.part_groups.clear()
        self.part_outputs.clear()
        if self.part_scratch is not None:
            self.free_audio_buses.extend((self.part_scratch, self.part_scratch + 1))
            self.part_scratch = None
        if self.sample_prior is not None:
            self.free_audio_buses.extend((self.sample_prior, self.sample_prior + 1))
        self.free_audio_buses.extend(bus for _, bus in self.sample_clocks)
        self.sample_clocks.clear()
        self.sample_prior = self.sample_group = None
        self.sample_players.clear()
        self.live.clear()
        self.sounding.clear()
        self.watched.clear()

    def panic(self):
        """Drop this client's audio immediately, including scheduled onsets."""
        try:
            if self.process is not None:
                self.process.stdin.close()
                self.process.wait()
            else:
                if self.group is not None:
                    self.send(message("/n_free", self.group))
                    # Keep this client ID reserved until stale bundles have passed.
                    time.sleep(max(0, self.horizon - time.time()) + 0.02)
                self.release_sample_buffer()
                if self.registered:
                    self.send(message("/notify", 0))
        finally:
            self.sock.close()
            self.group = None
            self.ready = False

    def close(self):
        try:
            if self.exited:
                return
            if self.group is not None:
                self.silence()
                self.send(message("/n_free", self.group))
                self.sync()
            self.release_sample_buffer()
            if self.registered:
                self.send(message("/notify", 0))
        finally:
            try:
                if self.process and self.process.poll() is None:
                    self.send(message("/quit"))
                    try:
                        self.process.wait(2)
                    except subprocess.TimeoutExpired:
                        self.process.stdin.close()
                        self.process.wait()
            finally:
                if self.process is not None:
                    self.process.stdin.close()
                self.sock.close()
                self.group = None
                self.ready = False


class Transport:
    def __init__(self, engine, server=None, lookahead=0.1):
        self.engine = engine
        self.osc_output = None
        self.server = server
        self.lookahead = lookahead
        self.spb = 60 / engine.tempo
        self.playing = False
        self.count_number = 0
        self.count_length = 0
        self.late = 0
        self.max_lateness = 0.0
        self.audible = float(engine.now)
        if server:
            server.seconds_per_beat = self.spb

    def score_seconds(self, beat):
        return beat_seconds(beat, self.spb, getattr(self.server, "server_rate", None))

    def start(self, count_in=0):
        if self.server and self.engine.effects:
            self.server.prepare_halls()
        if self.server and any("recordAudio" in cell["source"] for cell in self.engine.project["cells"]):
            self.server.prepare_sample_buffer()
        if self.server and self.engine.samples.named:
            # Silent seeking, a backend change or a pause mid-take can leave
            # logical recordings without complete PCM on this server.
            bank = self.engine.samples
            bank.named = {k: t for k, t in bank.named.items() if t in self.server.recorded}
            bank.busy_until.clear()
        self.count_length = count_in
        self.count_number = 1 if count_in else 0
        self.next_click = 0
        if count_in and self.server:
            self.server.prepare_click()
        self.start_position = self.audible
        self.start_beat = (self.engine.now if float(self.engine.now) == self.start_position
                           else Fraction(str(self.start_position)))
        self.range_finished = False
        self.preroll = 0
        if isinstance(self.server, VoiceCommands) and self.server.server_rate:
            self.server.configure_latency(self.engine, self.server.processing_block)
            self.preroll = self.server.latency_frames / self.server.server_rate
        self.count_start = time.monotonic() + self.lookahead + self.preroll
        self.origin = self.count_start - self.score_seconds(self.start_beat - count_in)
        self.wall = time.time() - time.monotonic()
        self.playing = True
        self.restore_pending = bool((self.server or self.osc_output) and (self.engine.voices or self.engine.ramps or self.engine.effect_values or self.engine.spectral or self.engine.vocoders or any(h.gain or h.sends for h in self.engine.heads.values())))
        if self.restore_pending and not count_in:
            self.restore_voices()

    def restore_voices(self):
        self.restore_pending = False
        e = self.engine
        beat = self.start_beat
        members = None
        if e.song and e.song.starts[e.song_index:e.song_index + 1] == [beat]:
            members = e.song.parts(e.song_index) if e.song_index < len(e.song.names) else set()
        active = [PartGain(beat, max(beat, h.gain.end), h.gain.at(beat), h.gain.target, h.id)
                  for h in e.heads.values() if h.gain]
        active.extend(e.spectral.values())
        active.extend(replace(v, beat=beat) for v in e.vocoders.values())
        active.extend(EffectControl(beat, effect, values) for effect, values in e.effect_values.items())
        active.extend(EffectSend(beat, max(beat, send.end), send.at(beat), send.target, h.id, send.effect)
                      for h in e.heads.values() for send in h.sends.values())
        for key, ramp in e.ramps.items():
            if ramp.start <= beat < ramp.end and (members is None or key[0] in members):
                active.append(RampStart(beat, *key, ramp.value(beat), ramp.target, ramp.end))
        for event in e.voices.values():
            if members is not None and event.lane[0] not in members:
                continue
            remaining = event.beat + event.hold - beat
            if event.policy == "persistent" or remaining > 0:
                event = e.with_ramp_levels(event, beat)
                active.append(replace(event, beat=beat, hold=max(Fraction(0), remaining)))
        if active:
            when = self.origin + self.score_seconds(beat)
            if self.server:
                self.check_deadline(when - self.preroll, self.server.dispatch(beat, active, when + self.wall - self.preroll))
            if self.osc_output:
                self.osc_output.schedule(when, active, (), e, self.spb)

    def check_deadline(self, when, sent):
        if sent:
            delay = time.monotonic() - when
            if delay > 0:
                self.late += 1
                self.max_lateness = max(self.max_lateness, delay)

    def pump(self, until=None):
        if not self.playing:
            return
        now = time.monotonic()
        if self.count_length:
            elapsed = (now - self.count_start) / self.spb
            self.count_number = min(self.count_length, max(1, int(elapsed) + 1))
            # Skip missed clicks after a UI stall; never emit a burst of late beats.
            self.next_click = max(self.next_click, int(elapsed))
            while self.next_click < self.count_length:
                when = self.origin + self.score_seconds(self.start_beat - self.count_length + self.next_click)
                if when > now + self.lookahead:
                    break
                if self.server and when >= now - 0.025:
                    self.check_deadline(when, self.server.click(when + self.wall, self.next_click == 0))
                self.next_click += 1
            if now >= self.count_start + self.count_length * self.spb:
                self.count_length = self.count_number = 0
        self.audible = max(self.start_position, (now - self.origin) / self.spb)
        if (
            self.engine.song
            and self.audible >= self.engine.song.end
            and self.engine.song_index == len(self.engine.song.starts)
        ):
            self.audible = float(self.engine.song.end)
            self.playing = False
            return
        if self.server:
            self.server.poll()
        if self.restore_pending and self.origin + self.score_seconds(self.start_beat) <= now + self.lookahead + self.preroll:
            self.restore_voices()
        for _ in range(1024):
            e = self.engine
            due = e.next_due()
            if self.server and self.server.releases:
                release = self.server.releases[0][0]
                due = release if due is None else min(release, due)
            if until is not None and (due is None or due >= until):
                when = self.origin + self.score_seconds(until) - self.preroll
                if self.server and not self.range_finished and when <= now + self.lookahead:
                    self.check_deadline(when, self.server.dispatch(until, [], when + self.wall, e.heads))
                    self.range_finished = True
                return
            if due is None:
                return
            when = self.origin + self.score_seconds(due)
            if when > now + self.lookahead + self.preroll:
                return
            advances = due == e.next_due()
            events = e.advance(audio=self.server is not None or self.osc_output is not None) if advances else []
            if self.server:
                sent = self.server.dispatch(
                    due, events, when + self.wall - self.preroll, e.stopped_parts if advances else ()
                )
                self.check_deadline(when - self.preroll, sent)
            if self.osc_output and advances:
                self.osc_output.schedule(when, events, e.stopped_parts, e, self.spb)
        raise Error("transport horizon work limit")

    def pause(self):
        self.count_length = self.count_number = 0
        self.playing = False
        if self.osc_output:
            self.osc_output.silence()
        if self.server:
            self.server.silence()
        self.audible = max(self.audible, float(self.engine.now))
