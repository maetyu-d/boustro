"""Finite independent auditions, driven by a monotonic clock on a worker thread."""

from fractions import Fraction
import copy
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from .server import AUTO_LIVE_BLOCK, Server, beat_seconds


class Audition:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stop = threading.Event()
        self.future = None

    def start(self, bindings, directory, tempo, events, duration, port=None, *, block_size=AUTO_LIVE_BLOCK):
        self._submit(self._run, copy.deepcopy(bindings), directory, tempo, tuple(events), duration, port, block_size)

    def start_phrase(self, prepare, directory, tempo, block_size):
        def run():
            bindings, events, duration = prepare(self.stop)
            if not self.stop.is_set():
                self._run(bindings, directory, tempo, events, duration, None, block_size)
        self._submit(run)

    def _submit(self, fn, *args):
        if self.future and not self.future.done():
            raise ValueError("An audition is already playing")
        if self.future:
            self.future.result()
        self.stop.clear()
        self.future = self.pool.submit(fn, *args)

    def _run(self, bindings, directory, tempo, events, duration, port, block_size):
        server = Server(bindings, directory, port=port or 57110, managed=port is None, block_size=block_size)
        try:
            spb = server.seconds_per_beat = 60 / tempo
            start = time.monotonic() + 0.12
            wall = time.time() - time.monotonic()
            onsets = {}
            for event in events:
                onsets.setdefault(event.beat, []).append(event)
            beats = iter(sorted(onsets))
            next_beat = next(beats, None)
            finish = duration
            boundary = duration
            while not self.stop.is_set():
                server.poll()
                due = min(
                    [
                        v
                        for v in (
                            next_beat,
                            boundary,
                            server.releases[0][0] if server.releases else None,
                        )
                        if v is not None
                    ],
                    default=None,
                )
                if due is None:
                    if time.monotonic() >= start + float(finish) * spb + 0.25:
                        break
                elif start + beat_seconds(due, spb, server.server_rate) <= time.monotonic() + 0.1:
                    server.dispatch(
                        due, onsets.get(due, ()), wall + start + beat_seconds(due, spb, server.server_rate),
                        finish=due == boundary,
                    )
                    if due == boundary:
                        boundary = None
                    finish = max(finish, due)
                    if due == next_beat:
                        next_beat = next(beats, None)
                    continue
                self.stop.wait(0.005)
        finally:
            if self.stop.is_set():
                server.panic()
            else:
                server.close()

    def stop_playback(self):
        self.stop.set()
        if self.future:
            future, self.future = self.future, None
            future.result()

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=True)


def capture_head(engine, head_id, start, end, span):
    previous = engine.work
    try:
        engine.work = 0
        return engine.capture(
            dict(
                source=engine.heads[head_id].sequence, start=start, end=end, column=span
            ),
            owner=head_id,
        )
    finally:
        engine.work = previous


def vary_phrase(engine, phrase, start, end, reverse, repeats):
    from .material import transformed

    previous = engine.work
    try:
        engine.work = 0
        result = transformed(
            "sliceX", [phrase], {"start": start, "end": end}, None, engine.charge
        )
        if reverse:
            result = transformed("mirror", [result], {"axis": "x"}, None, engine.charge)
        if repeats != 1:
            result = transformed(
                "repeat", [result], {"x": repeats}, None, engine.charge
            )
        return result
    finally:
        engine.work = previous


def phrase_events(phrase, mirror=False):
    from dataclasses import replace

    events = []
    for lane, row in enumerate(phrase.rows):
        columns = reversed(row) if mirror else row
        for x, bundle in enumerate(columns):
            for offset, event in bundle:
                events.append(
                    replace(
                        event, beat=x * phrase.span + offset, lane=(lane,), audible=True
                    )
                )
    return sorted(events, key=lambda e: e.beat)

def first_playhead_bar(project, owner, start, span, stop):
    """Run an isolated score until the first sounding bar at or after start."""
    from .core import Engine

    engine = Engine(project)
    end = engine.song.end if engine.song else start + 64
    events = []
    while (beat := engine.next_due()) is not None and beat < end and not stop.is_set():
        batch = engine.advance()
        if engine.heads[owner].error:
            raise ValueError(engine.heads[owner].error)
        if beat < start:
            continue
        for event in batch:
            if event.lane[0] == owner:
                if not events:
                    start = beat - (beat - start) % span
                    end = min(end, start + span)
                events.append(event)
    if not events and not stop.is_set():
        raise ValueError("No notes from this playhead in the preview range.")
    return events, start, end - start


def revoice_bar(events, start, duration, sources, candidate, directory):
    """Preserve sounding pitch, rhythm and mutually mapped articulation controls."""
    from .core import Event, mapped_pitch
    from .instruments import controls

    raw_modes = ("raw", "variant")
    pitch = candidate["pitch"]
    raw_target = pitch["mode"] in raw_modes
    if raw_target:
        _, native = controls(directory / candidate["file"])
        fallback = native[pitch["control"]][0]
    else:
        fallback = mapped_pitch({"pitch": {"mode": "midi"}}, 60)
        candidate = dict(candidate, pitch=dict(pitch, mode="frequency"))
    mappings = candidate.get("controls", {})
    rendered = []
    for event in events:
        src = sources[event.binding]
        src_pitch = src["pitch"]
        compatible = (src_pitch["mode"] in raw_modes) == raw_target
        value = fallback
        if compatible and (not raw_target or src_pitch["control"] == pitch["control"]):
            value = mapped_pitch(src, event.degree, event.semitones)
        params = {k: Fraction(str(v)) for k, v in candidate.get("defaults", {}).items() if k in mappings}
        for k, v in event.controls:
            if k in mappings:
                spec = mappings[k]
                params[k] = min(max(v, spec.get("min", v)), spec.get("max", v))
        rendered.append(Event(event.beat - start, event.sequence, event.lane, event.ordinal,
                              candidate["id"], Fraction(str(value)), tuple(params.items()),
                              min(event.hold, start + duration - event.beat), candidate["policy"],
                              event.identity, True))
    return {candidate["id"]: candidate}, rendered, duration
