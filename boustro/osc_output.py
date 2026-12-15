"""Editable OSC routes and a deadline-driven UDP sender."""
from collections import deque
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import socket
import struct
import threading
import time
from tempfile import NamedTemporaryFile

from .core import Event, ControlChange, EffectControl, EffectSend, PartGain, RampStart, mapped_pitch
from .layout import preference_path
from .server import message


@dataclass(frozen=True)
class Route:
    address: str
    arguments: str
    enabled: bool = True


DEFAULTS = {
    "note": Route("/boustro/note", "head instrument pitch hold beat controls"),
    "control": Route("/boustro/control", "head instrument control value"),
    "ramp": Route("/boustro/ramp", "head instrument control value target duration"),
    "send": Route("/boustro/part/send", "head effect value target duration"),
    "fx": Route("/boustro/fx", "effect controls"),
    "gain": Route("/boustro/part/gain", "head value target duration"),
    "part_stop": Route("/boustro/part/stop", "head"),
    "stop": Route("/boustro/stop", ""),
}
FIELDS = {key: route.arguments.split() for key, route in DEFAULTS.items()}
FIELDS["note"] += ["degree", "semitones", "sequence", "hold_beats"]
FIELDS["gain"] += ["beat"]
FIELDS["control"] += ["beat"]
FIELDS["ramp"] += ["beat"]


def validate(host, port, routes):
    if not isinstance(host, str) or not host.strip() or "\0" in host or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Enter a hostname or IPv4 address and a UDP port from 1 to 65535.")
    for key in DEFAULTS:
        route = routes[key]
        if type(route.enabled) is not bool or not isinstance(route.address, str) or not re.fullmatch(
                r"(?:/[A-Za-z0-9_.~:+-]+)+", route.address):
            raise ValueError(f"{key}: enter a concrete OSC address such as /synth/note.")
        if not isinstance(route.arguments, str):
            raise ValueError(f"{key}: enter space-separated field names.")
        for name in route.arguments.split():
            if name in FIELDS[key] or (key == "note" and re.fullmatch(r"param:[A-Za-z_][A-Za-z0-9_]*", name)):
                continue
            raise ValueError(f"{key}: unknown argument {name!r}.")


def load_settings():
    try:
        data = json.loads(preference_path().with_name("osc-output.json").read_text())
        host, port = data["host"], data["port"]
        routes = {k: Route(**data["routes"][k]) if k in data["routes"] else DEFAULTS[k] for k in DEFAULTS}
        validate(host, port, routes)
        return (host, port), routes
    except (OSError, ValueError, KeyError, TypeError):
        return ("127.0.0.1", 57120), DEFAULTS.copy()


def save_settings(destination, routes):
    path = preference_path().with_name("osc-output.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(host=destination[0], port=destination[1], routes={k: asdict(v) for k,v in routes.items()})
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            json.dump(data, stream, indent=2)
            stream.flush()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


class OSCOutput:
    def __init__(self, host, port, routes=None):
        routes = DEFAULTS if routes is None else routes
        validate(host, port, routes)
        self.routes = {k: (v.address, v.arguments.split()) for k,v in routes.items() if v.enabled}
        self.destination = host, port
        self.address = socket.gethostbyname(host), port
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setblocking(False)
        self.condition = threading.Condition()
        self.queue = deque()
        self.closed = False
        self.silenced = False
        self.generation = 0
        self.dropped = 0
        self.thread = threading.Thread(target=self.run, name="boustro OSC output", daemon=True)
        self.thread.start()

    def schedule(self, when, events, stopped, engine, spb):
        if not events and not stopped:
            return
        with self.condition:
            if self.closed:
                return
            if len(self.queue) >= 4096:
                self.dropped += len(events) + len(stopped)
                return
            self.silenced = False
            self.queue.append((when, tuple(events), tuple(stopped), engine.bindings, spb))
            self.condition.notify()

    def packet(self, kind, values, controls=()):
        address, fields = self.routes[kind]
        args = []
        for name in fields:
            if name == "controls":
                args.extend(item for pair in controls for item in pair)
            elif name.startswith("param:"):
                args.append(float(dict(controls).get(name[6:], 0)))
            else:
                args.append(values[name])
        if any(isinstance(value, str) and "\0" in value for value in args):
            raise ValueError("An OSC string cannot contain a null byte")
        return message(address, *args)

    def event_packet(self, event, bindings, spb):
        if isinstance(event, EffectSend):
            if "send" in self.routes:
                return self.packet("send", dict(head=event.head, effect=event.effect, value=event.initial,
                                                target=event.target, duration=(event.end-event.start)*spb))
        elif isinstance(event, EffectControl):
            if "fx" in self.routes:
                return self.packet("fx", dict(effect=event.effect), event.values.items())
        elif isinstance(event, PartGain):
            if "gain" in self.routes:
                return self.packet("gain", dict(head=event.head, value=event.initial, target=event.target,
                                                duration=(event.end-event.start)*spb, beat=event.start))
        elif isinstance(event, ControlChange):
            ramp = isinstance(event, RampStart)
            kind = "ramp" if ramp else "control"
            if kind in self.routes:
                values = dict(head=event.head, instrument=event.binding, control=event.control,
                              value=event.value, beat=event.beat)
                if ramp:
                    values.update(target=event.target, duration=(event.end-event.beat)*spb)
                return self.packet(kind, values)
        elif isinstance(event, Event) and event.audible and "note" in self.routes:
            return self.packet("note", dict(head=event.lane[0], instrument=event.binding,
                               pitch=mapped_pitch(bindings[event.binding],event.degree,event.semitones),
                               hold=event.hold*spb, beat=event.beat, degree=event.degree,
                               semitones=float(event.semitones), sequence=event.sequence,
                               hold_beats=event.hold), event.controls)

    def send(self, packet):
        try:
            self.socket.sendto(packet, self.address)
        except OSError:
            self.dropped += 1

    def run(self):
        while True:
            with self.condition:
                while not self.closed and not self.queue:
                    self.condition.wait()
                if self.closed:
                    return
                when, events, stopped, bindings, spb = self.queue.popleft()
                generation = self.generation
            packets = []
            for head in stopped:
                if "part_stop" in self.routes:
                    try:
                        packets.append(self.packet("part_stop", dict(head=head)))
                    except (ValueError, ArithmeticError, struct.error):
                        self.dropped += 1
            for event in events:
                try:
                    packet = self.event_packet(event, bindings, spb)
                    if packet:
                        packets.append(packet)
                except (ValueError, ArithmeticError, struct.error):
                    self.dropped += 1
            with self.condition:
                while generation == self.generation and not self.closed:
                    delay = when - time.monotonic()
                    if delay <= 0:
                        break
                    self.condition.wait(delay)
            for packet in packets:
                with self.condition:
                    if generation != self.generation or self.closed:
                        break
                    self.send(packet)

    def silence(self):
        with self.condition:
            self.queue.clear()
            self.generation += 1
            if not self.closed and "stop" in self.routes:
                self.send(self.packet("stop", {}))
            self.silenced = True
            self.condition.notify()

    def close(self, *, notify=True):
        with self.condition:
            if self.closed:
                return
            if notify and not self.silenced:
                self.silence()
            self.closed = True
            self.condition.notify()
        self.thread.join()
        self.socket.close()
