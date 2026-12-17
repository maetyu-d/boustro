"""Offline stereo rendering using scsynth's non-real-time OSC score format."""

import os
from pathlib import Path
import struct
import subprocess
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F

from .core import Engine, require
from .server import (message, server_binary, VoiceCommands, CONTROL_BUSES, AUDIO_BUSES,
                     DEFAULT_BLOCK_SIZE, hall_memory_kib, synth_resources)


class Score(VoiceCommands):
    def __init__(self, engine):
        self.prepare_ramps()
        self.effects = engine.effects
        self.bindings = engine.bindings
        self.seconds_per_beat = 60 / engine.tempo
        self.group = 1
        self.next_id = 1000
        self.releases = []
        self.persistent = {}
        self.live = None  # NRT has no notification channel; IDs are never recycled.


    def prepare_sample_buffer(self, msgs):
        from .sampling import CAPACITY_MS
        self.sample_buffer = 0
        msgs.append(message("/b_alloc", self.sample_buffer, self.render_rate * CAPACITY_MS // 1000 + 2, 2))


def packet(stream, seconds, messages):
    write_packet(stream, int(seconds * (1 << 32)), messages)


def write_packet(stream, timetag, messages):
    if messages:
        data = b"#bundle\0" + struct.pack(">Q", timetag)
        data += b"".join(struct.pack(">I", len(m)) + m for m in messages)
        stream.write(struct.pack(">I", len(data)) + data)


def frame_timetag(frame, rate, block_size):
    """Place a frame on scsynth's integer-tick NRT clock (SC_World.cpp)."""
    block, offset = divmod(frame, block_size)
    ticks_per_block = (block_size << 32) // rate
    # scsynth consumes the previous block's upper boundary inclusively.
    return block * ticks_per_block + ((offset << 32) // rate) + 1


def export_wav(project, directory, path, start, end, tail=1, rate=48000, cancel=None, *, block_size=DEFAULT_BLOCK_SIZE):
    start, end, tail = map(F, (start, end, tail))
    require(
        0 <= start < end and tail >= 0,
        "Choose a positive beat range and nonnegative release tail",
    )
    require(rate in (44100, 48000, 96000), "Unsupported sample rate")
    engine = Engine(project)
    resources = synth_resources(block_size, memory_kib=65536 + hall_memory_kib(engine.effects))
    score = Score(engine)
    score.render_rate = rate
    score.configure_latency(engine, block_size)
    score.single_sample = block_size == 1
    spb = score.seconds_per_beat

    def frames(seconds):
        return round(seconds * rate)

    def check_length(seconds):
        require(
            frames(seconds) * 4 < 2**32 - 4096,
            "Render exceeds the stereo WAV size limit",
        )

    def check_cancel():
        if cancel is not None and cancel.is_set():
            raise ValueError("Export cancelled")

    check_length(end * spb + tail)
    path = Path(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        tmp = Path(tmp)
        commands = tmp / "commands.osc"
        full = tmp / "full.wav"
        result = tmp / "selection.wav"
        with commands.open("wb") as stream:
            setup = [message("/g_new", score.group, 0, 0)]
            definitions = score.instrument_definitions(engine.bindings, directory)
            score.assign_ramp_buses(CONTROL_BUSES, AUDIO_BUSES, 2)
            for i, (_, data) in enumerate(definitions.values()):
                definition = tmp / f"instrument-{i}.scsyndef"
                definition.write_bytes(data)
                setup.append(message("/d_load", str(definition.resolve())))
            packet(stream, 0, setup)
            stopped = False
            last = end
            while True:
                check_cancel()
                head = engine.next_due()
                times = ([head] if head is not None and head < end else []) + (
                    [end] if not stopped else []
                )
                if score.releases:
                    times.append(score.releases[0][0])
                if not times:
                    break
                due = min(times)
                check_length(due * spb + tail)
                advances = due == head and (
                    due < end
                    or (engine.song and due == engine.song.end == end and not stopped)
                )
                events = engine.advance(audio=True) if advances else []
                for h in engine.heads.values():
                    require(not h.error, h.error)
                msgs = score.commands(
                    due, events, engine.stopped_parts if advances else ()
                )
                if due == end and not stopped:
                    stopped = True
                    msgs.extend(score.finish_range())
                if msgs:
                    write_packet(stream, frame_timetag(frames(due * spb), rate, block_size), msgs)
                last = max(last, due)
            finish = last * spb + tail
            # Freeing a group takes effect at the beginning of its processing
            # block. Keep the final partial block alive until after the crop.
            end_frame = frames(finish) + score.latency_frames
            cleanup = end_frame + (-end_frame % block_size)
            write_packet(stream, frame_timetag(cleanup, rate, block_size), [message("/g_freeAll", score.group)])
        binary, plugins = server_binary()
        cmd = [
            binary,
            *plugins,
            *resources,
            "-o",
            "2",
            "-i",
            "0",
            "-D",
            "0",
            "-V",
            "-1",
            "-N",
            str(commands.resolve()),
            "_",
            str(full.resolve()),
            str(rate),
            "WAV",
            "int16",
        ]
        with (tmp / "render.log").open("w+b") as log:
            with subprocess.Popen(
                cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
            ) as proc:
                try:
                    while proc.poll() is None:
                        check_cancel()
                        try:
                            proc.wait(0.1)
                        except subprocess.TimeoutExpired:
                            pass
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            log.seek(0)
            diagnostics = log.read().decode(errors="replace")
            require(
                proc.returncode == 0
                and not any(
                    word in diagnostics.lower()
                    for word in (
                        "failure in server",
                        "exception",
                        "not installed",
                        "error",
                    )
                ),
                diagnostics[-2000:] or "scsynth render failed",
            )
        with wave.open(str(full), "rb") as src, wave.open(str(result), "wb") as dst:
            require(
                (src.getnchannels(), src.getsampwidth(), src.getframerate())
                == (2, 2, rate),
                "Unexpected scsynth output format",
            )
            first = frames(start * spb)
            remaining = frames(finish) - first
            require(
                remaining > 0 and src.getnframes() >= first + score.latency_frames + remaining,
                "Incomplete render",
            )
            src.setpos(first + score.latency_frames)
            dst.setparams((2, 2, rate, 0, "NONE", "not compressed"))
            while remaining:
                check_cancel()
                block = src.readframes(min(remaining, 65536))
                require(block, "Truncated WAV")
                dst.writeframesraw(block)
                remaining -= len(block) // 4
        check_cancel()
        os.replace(result, path)
    return path


class Exporter:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.cancel = threading.Event()
        self.future = None

    def start(self, *args, block_size=DEFAULT_BLOCK_SIZE):
        require(self.future is None, "An export is already running")
        self.future = self.pool.submit(export_wav, *args, cancel=self.cancel, block_size=block_size)

    def close(self):
        self.cancel.set()
        self.pool.shutdown(wait=True)
