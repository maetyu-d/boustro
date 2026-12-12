"""Finite independent auditions, driven by a monotonic clock on a worker thread."""

import copy
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from .server import DEFAULT_BLOCK_SIZE, Server, beat_seconds


class Audition:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stop = threading.Event()
        self.future = None

    def start(self, bindings, directory, tempo, events, duration, port=None, *, block_size=DEFAULT_BLOCK_SIZE):
        if self.future and not self.future.done():
            raise ValueError("An audition is already playing")
        if self.future:
            self.future.result()
        self.stop.clear()
        self.future = self.pool.submit(
            self._run,
            copy.deepcopy(bindings),
            directory,
            tempo,
            tuple(events),
            duration,
            port,
            block_size,
        )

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
