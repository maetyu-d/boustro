"""OSC wire format and a client that owns exactly one server group."""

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
from .core import ControlChange, RampStart, mapped_pitch, Error, require
from .instruments import bound_definitions


BLOCK_SIZES = (1, 32)
DEFAULT_BLOCK_SIZE = 1
AUTO_LIVE_BLOCK = 0
LIVE_BLOCK_SIZES = (*BLOCK_SIZES, 64)
CONTROL_BUSES = 16384
AUDIO_BUSES = 4096


def synth_resources(block_size, *, memory_kib=65536):
    require(type(block_size) is int and block_size in LIVE_BLOCK_SIZES, "Choose a 1-, 32- or 64-sample processing block")
    return ("-z", str(block_size), "-m", str(memory_kib), "-w", "256",
            "-c", str(CONTROL_BUSES), "-a", str(AUDIO_BUSES))


def live_resources(bindings, block_size=AUTO_LIVE_BLOCK):
    # These stock graphs contain per-voice resonators or delay networks.
    heavy = any(b["synthDef"].startswith("galdr") or b["synthDef"] in ("gutterBody", "gutterSynth")
                for b in bindings.values())
    if type(block_size) is int and block_size == AUTO_LIVE_BLOCK:
        block_size = 64 if heavy else DEFAULT_BLOCK_SIZE
    return synth_resources(block_size, memory_kib=262144 if heavy else 65536)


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
        self.synth_names = {}
        self.timed_gates = set()
        self.render_rate = None
        self.server_rate = None
        self.single_sample = False

    def instrument_definitions(self, bindings, directory):
        definitions, self.synth_names, self.native_controls = bound_definitions(
            bindings, directory, timed_gates=self.timed_gates, audio_controls=self.audio_controls)
        self.line_synth = timing_definition(definitions, "boustroControlLine")
        self.audio_line_synth = timing_definition(definitions, "boustroAudioLine")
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
        return message("/n_set", nid, gate, value, *self.freeze_fields(head, binding))

    def finish_range(self):
        """End persistent voices at the selection edge and let written holds ring out."""
        msgs = []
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
        return setup + [message("/n_set", nid, *flat) for nid in nodes
                        if self.live is None or nid in self.live]

    def commands(self, beat, events, stopped=()):
        self.last_beat = beat
        msgs = []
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
            msgs.extend(self.free_bus_ramp(k) for k in list(self.bus_ramps) if k[0] in stopped)
        while self.releases and self.releases[0][0] <= beat:
            _, nid, gate, val, binding, head = heapq.heappop(self.releases)
            if self.single_sample or binding not in self.timed_gates:
                msgs.append(self.release_node(nid, gate, val, binding, head))
            elif fields := self.freeze_bus_fields(head, binding):
                msgs.append(message("/n_set", nid, *fields))
        for e in events:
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
                if e.binding in self.timed_gates and (not self.single_sample or not e.hold):
                    controls["i_boustroHold"] = hold_seconds
            if b.get("durationControl"):
                controls[b["durationControl"]] = self.hold_timing(beat, e.hold)[0]
            if b.get("tempoControl"):
                controls.setdefault(b["tempoControl"], float(60 / self.seconds_per_beat))
            flat = [i for pair in controls.items() for i in pair]
            if existing:
                msgs.append(message("/n_set", existing, *flat))
                continue
            if self.live is not None:
                require(len(self.live) < 512, "server voice limit")
            nid = self.allocate()
            if self.live is not None:
                self.live.add(nid)
            msgs.append(message("/s_new", self.synth_names.get(e.binding, b["synthDef"]), nid, 1, self.group, *flat))
            if policy == "persistent":
                self.persistent[owner] = nid
            if policy == "gated":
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


class Server(VoiceCommands):
    def __init__(self, bindings, directory, port=57110, managed=False, executable=None, *, block_size=AUTO_LIVE_BLOCK):
        self.bindings = bindings
        self.directory = Path(directory)
        self.prepare_ramps()
        definitions = self.instrument_definitions(bindings, self.directory)
        info_synth = timing_definition(definitions, "boustroTimingInfo")
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.1)
        self.process = None
        self.group = None
        self.live = set()
        self.persistent = {}
        self.releases = []
        self.horizon = 0
        self.last_dispatch = None
        self.registered = False
        self.errors = []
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
                    *live_resources(bindings, block_size),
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
            deadline = time.monotonic() + 6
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
            self.ready = True
        except BaseException:
            self.close()
            raise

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
        if path == "/fail":
            self.errors.append(str(args))
            raise Error("scsynth " + str(args))
        if path == "/n_end":
            self.live.discard(args[0])
            self.ends = (self.ends + [args[0]])[-256:]
            self.persistent = {k: v for k, v in self.persistent.items() if v != args[0]}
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
        return self.process is not None and self.process.poll() is not None

    def poll(self):
        require(not self.exited, "private audio server stopped")
        self.sock.setblocking(False)
        try:
            for _ in range(1024):
                if not self.receive()[0]:
                    break
        finally:
            self.sock.settimeout(0.1)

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

    def silence(self):
        if self.group is None or self.exited:
            return
        end = max(time.time(), self.horizon) + 0.05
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
        self.send(bundle(end, [message("/g_freeAll", self.group)]))
        time.sleep(max(0, end - time.time()) + 0.02)
        self.sync()
        self.releases.clear()
        self.persistent.clear()
        self.native_ramps.clear()
        for key in list(self.bus_ramps):
            self.free_bus_ramp(key)
        self.live.clear()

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
        self.count_length = count_in
        self.count_number = 1 if count_in else 0
        self.next_click = 0
        if count_in and self.server:
            self.server.prepare_click()
        self.start_position = self.audible
        self.start_beat = (self.engine.now if float(self.engine.now) == self.start_position
                           else Fraction(str(self.start_position)))
        self.range_finished = False
        self.count_start = time.monotonic() + self.lookahead
        self.origin = self.count_start - self.score_seconds(self.start_beat - count_in)
        self.wall = time.time() - time.monotonic()
        self.playing = True
        self.restore_pending = bool((self.server or self.osc_output) and (self.engine.voices or self.engine.ramps))
        if self.restore_pending and not count_in:
            self.restore_voices()

    def restore_voices(self):
        self.restore_pending = False
        e = self.engine
        beat = self.start_beat
        members = None
        if e.song and e.song.starts[e.song_index:e.song_index + 1] == [beat]:
            members = e.song.parts(e.song_index) if e.song_index < len(e.song.names) else set()
        active = []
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
                self.check_deadline(when, self.server.dispatch(beat, active, when + self.wall))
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
        if self.restore_pending and self.origin + self.score_seconds(self.start_beat) <= now + self.lookahead:
            self.restore_voices()
        for _ in range(1024):
            e = self.engine
            due = e.next_due()
            if self.server and self.server.releases:
                release = self.server.releases[0][0]
                due = release if due is None else min(release, due)
            if until is not None and (due is None or due >= until):
                when = self.origin + self.score_seconds(until)
                if self.server and not self.range_finished and when <= now + self.lookahead:
                    self.check_deadline(when, self.server.dispatch(until, [], when + self.wall, e.heads))
                    self.range_finished = True
                return
            if due is None:
                return
            when = self.origin + self.score_seconds(due)
            if when > now + self.lookahead:
                return
            advances = due == e.next_due()
            events = e.advance(audio=self.server is not None or self.osc_output is not None) if advances else []
            if self.server:
                sent = self.server.dispatch(
                    due, events, when + self.wall, e.stopped_parts if advances else ()
                )
                self.check_deadline(when, sent)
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
