"""Qt Quick score surface. Only the boustro transport schedules audio."""
import heapq
import sys
from bisect import bisect_right
import time
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

from boustro.core import EMPTY, Engine
from boustro.editor_transport import EditorTransport
from boustro.files import EXAMPLES, authored_for_save, load
from boustro.graphics.cells import describe
from boustro.history import EditHistory
from boustro.flow_view import preview_launch
from boustro.notation import ARROWS, PITCH_NAMES, WHEEL, literal, notation, part_colour, pitch_colours, written_interval
from boustro.server import Server
from boustro.syntax import base_instruction, bind, source

HERE = Path(__file__).resolve().parent
TITLES = ["Borrowed Seconds", "Black Tie Optional", "False Landing"]
PATHS = [EXAMPLES / "showcases" / (name.lower().replace(" ", "-") + ".json") for name in TITLES]


class Score(QObject):
    document = Signal(int, int, str, float, "QVariantList", "QVariantList")
    cellsChanged = Signal("QVariantList")
    motion = Signal(float, float, str)
    tracksChanged = Signal("QVariantList")
    launchChanged = Signal(int, int, str)
    running = Signal(bool)
    notice = Signal(str)
    cellSource = Signal(int, int, str, str)

    def __init__(self):
        super().__init__()
        self.server = self.transport = None
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.refresh)
        self.selection = (0, 0)
        self.session_scores = {}

    @Slot(int)
    def openScore(self, index):
        if not 0 <= index < len(PATHS):
            return
        try:
            self.close()
            if hasattr(self, "e"):
                self.session_scores[self.index] = authored_for_save(self.e)
            e = Engine(self.session_scores[index]) if index in self.session_scores else load(PATHS[index])
            self.e, self.index = e, index
            self.transport = EditorTransport(e)
            self.history = EditHistory(e)
            self.frontier = dict(e.grid)
            self.cells = self.frontier.copy()
            self.last_tracks = None
            self.revision = e.grid_revision
            self.selection = (0, 0)
            self.owners = {}
            for part in e.project["playheads"]:
                frame = e.frames[part["sequence"]]
                for y in range(frame.y, frame.y + frame.h):
                    for x in range(frame.x, frame.x + frame.w):
                        self.owners.setdefault((x, y), []).append(part)
            heads = [dict(id=h.id, title=h.sequence, direction=ARROWS[h.direction], colour=part_colour(h.id), x=h.x, y=h.y)
                     for h in e.heads.values()]
            self.document.emit(e.w, e.h, TITLES[index], float(e.tempo),
                               [self.describe((x,y), e.grid.get((x,y), EMPTY))
                                for y in range(e.h) for x in range(e.w)], heads)
            self.selectCell(0, 0)
            self.refresh()
        except Exception as exc:
            self.notice.emit(str(exc))

    def describe(self, pos, node):
        return describe(self.e, pos, node, self.owners.get(pos, []))

    @Slot(int, int)
    def selectCell(self, x, y):
        if not (0 <= x < self.e.w and 0 <= y < self.e.h):
            return
        self.selection = x, y
        node = self.cells.get((x,y), EMPTY)
        self.cellSource.emit(x, y, source(node), self.describe((x,y), node)["caption"])
        frames = {p["sequence"] for p in self.owners.get((x, y), [])}
        frame = self.e.frames[next(iter(frames))] if len(frames) == 1 else None
        preview = preview_launch(node, (x,y), frame, (self.e.w,self.e.h))
        target, heading = preview if preview else ((-1,-1),None)
        self.launchChanged.emit(*target, ARROWS.get(heading,""))

    @Slot(str, result=bool)
    def commit(self, text):
        try:
            t = self.transport
            with t.state_lock:
                due = self.e.now
                if t.playing:
                    due = (max(due, Fraction(str(t.audible + t.lookahead/t.spb)))//self.e.tick+1)*self.e.tick
                due = self.history.ordered_beat(due)
                self.history.submit([(*self.selection, text)], due)
                if not t.playing:
                    while self.e.edits and self.e.edits[0][0] <= self.e.now:
                        self.e.apply_editor(*heapq.heappop(self.e.edits)[2:])
            self.refresh()
            self.notice.emit(f"Queued for beat {due}" if t.playing or due > self.e.now else "Cell updated")
            return True
        except Exception as exc:
            self.notice.emit(str(exc))
            return False

    def connect_audio(self):
        if not self.server:
            self.server = Server(self.e.bindings, PATHS[self.index].parent, managed=True)
            self.transport = EditorTransport(self.e, self.server)

    @Slot()
    def play(self):
        try:
            if self.transport.playing:
                return
            if self.e.song and self.e.now >= self.e.song.end:
                self.openScore(self.index)
            self.connect_audio()
            self.transport.start((self.e.song.meter if self.e.song else 4) if self.e.now == 0 else 0)
            self.timer.start()
            self.running.emit(True)
        except Exception as exc:
            self.close()
            self.notice.emit(str(exc))

    @Slot()
    def pause(self):
        if self.transport:
            self.transport.pause()
        self.timer.stop()
        self.running.emit(False)

    def close(self):
        self.timer.stop()
        if self.transport:
            self.transport.stop_worker()
            self.transport.playing = False
        if self.server:
            self.server.close()
            self.server = None
        self.running.emit(False)

    def refresh(self):
        t, e = self.transport, self.e
        try:
            t.pump()
            if not t.state_lock.acquire(blocking=False):
                return
            try:
                beat = t.audible
                trace = tuple(e.trace)
                revision = e.grid_revision
                changed = self.revision != revision
                if changed:
                    self.frontier = dict(e.grid)
                next_points = [(h.id,float(h.due),h.x,h.y,h.direction,
                                h.flow_returns[-1] if h.flow_returns else None)
                               for h in e.heads.values() if h.status == "running"]
            finally:
                t.state_lock.release()
            # Only expose cell writes once their scheduled beat becomes audible.
            ahead = {}
            for when, _, tag, data in reversed(trace):
                if float(when) <= beat:
                    break
                if tag == "write":
                    ahead.update(data)
            if changed or ahead or getattr(self, "pending_display", False):
                grid = self.frontier.copy()
                for pos, old in ahead.items():
                    if old == EMPTY:
                        grid.pop(pos, None)
                    else:
                        grid[pos] = old
                edits = [self.describe(p, grid.get(p, EMPTY)) for p in grid.keys() | self.cells.keys()
                         if self.cells.get(p) != grid.get(p)]
                self.cells, self.revision = grid, revision
                if edits:
                    self.cellsChanged.emit(edits)
                    if any(it["idx"] == self.selection[1]*e.w+self.selection[0] for it in edits):
                        self.selectCell(*self.selection)
            self.pending_display = bool(ahead)
            tracks = {i:[] for i in e.heads}
            def point(i, when, x, y, direction, route):
                tracks[i].append([float(when),x,y,ARROWS[direction],float(route.start) if route else -1])
            for when, i, tag, data in reversed(trace):
                if float(when) < beat-8:
                    break
                if tag == "visit" and i in tracks:
                    point(i, when, *data[:3], data[3] if len(data)>3 else None)
            for points in tracks.values():
                points.reverse()
            for args in next_points:
                point(*args)
            section = ""
            if e.song:
                section = e.song.names[min(len(e.song.names)-1,max(0,bisect_right(e.song.starts,beat)-1))]
            if t.count_number:
                section = f"Count-in  {t.count_number} / {t.count_length}"
            if tracks != self.last_tracks:
                self.tracksChanged.emit(list(tracks.values()))
                self.last_tracks = tracks
            self.motion.emit(beat, time.time()*1000, section)
            if t.playing and e.song and beat >= float(e.song.end):
                self.pause()
        except Exception as exc:
            self.close()
            self.notice.emit(str(exc))


def create_window():
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Metal)
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    app.setApplicationName("boustro Grid")
    engine = QQmlApplicationEngine()
    score = Score()
    engine.rootContext().setContextProperty("score", score)
    engine.load(QUrl.fromLocalFile(str(HERE/"Grid.qml")))
    if not engine.rootObjects():
        raise RuntimeError("The Qt Quick window could not be loaded")
    app.aboutToQuit.connect(score.close)
    return app, engine, score


def main():
    app, engine, score = create_window()
    return app.exec()
