"""Verify pointer input, native pinch anchors and session edits on the packaged scene."""
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"dist/boustro Grid.app/Contents/Resources"))
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QInputDevice, QKeyEvent, QMouseEvent, QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtQuick import QQuickItem
from quick_grid.app import create_window
from boustro.syntax import parse


def main():
    app, engine, score = create_window()
    win = engine.rootObjects()[0]
    field = win.findChild(QQuickItem,"scoreField")
    deadline = time.monotonic()+3
    while not win.isExposed() and time.monotonic()<deadline:
        app.processEvents()
    assert win.isExposed()
    x, y = field.width()*.63, field.height()*.38
    pos = field.mapToScene(QPointF(x,y))
    global_pos = QPointF(win.mapToGlobal(pos.toPoint()))
    def send(event):
        app.sendEvent(win,event)
        app.processEvents()
    def coords():
        return [(field.property("contentX")+x)/field.property("cellW"),
                (field.property("contentY")+y)/field.property("cellH")]
    def click(scene_point):
        global_point = QPointF(win.mapToGlobal(scene_point.toPoint()))
        for typ, buttons in ((QEvent.MouseButtonPress,Qt.LeftButton),(QEvent.MouseButtonRelease,Qt.NoButton)):
            send(QMouseEvent(typ,scene_point,scene_point,global_point,Qt.LeftButton,buttons,Qt.NoModifier))
    click(pos)
    u, v = coords()
    assert score.selection == (int(u),int(v)),score.selection
    for _ in range(2):
        send(QWheelEvent(pos,global_pos,QPoint(),QPoint(0,120),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False))
        assert max(abs(a-b) for a,b in zip((u,v),coords())) < .015,(coords(),u,v)
    zoom = win.property("zoom")
    assert zoom > 1
    pad = QPointingDevice("Test trackpad",901,QInputDevice.DeviceType.TouchPad,
                          QPointingDevice.PointerType.Finger,QInputDevice.Capability.Position,5,1)
    for typ,value in ((Qt.BeginNativeGesture,0),(Qt.ZoomNativeGesture,.2),(Qt.ZoomNativeGesture,.2),(Qt.EndNativeGesture,0)):
        send(QNativeGestureEvent(typ,pad,2,pos,pos,global_pos,value,QPointF()))
    assert win.property("zoom") > zoom,"Native pinch did not zoom"
    assert max(abs(a-b) for a,b in zip((u,v),coords())) < .015,(coords(),u,v)
    assert not score.commit("note(")
    code = win.findChild(QQuickItem,"cellCode")
    code.forceActiveFocus()
    code.selectAll()
    for character in "rest(3/4)":
        send(QKeyEvent(QEvent.KeyPress, 0, Qt.NoModifier, character))
        send(QKeyEvent(QEvent.KeyRelease, 0, Qt.NoModifier, character))
    assert win.property("dirty") and code.property("text")=="rest(3/4)", code.property("text")
    button = next(item for item in win.findChildren(QQuickItem) if item.property("label")=="Apply cell")
    click(button.mapToScene(QPointF(button.width()/2,button.height()/2)))
    assert not win.property("dirty")
    assert score.e.grid[score.selection] == parse("rest(3/4)")
    score.openScore(1)
    score.openScore(0)
    score.selectCell(int(u),int(v))
    assert parse(win.property("committed")) == parse("rest(3/4)")
    score.close()
    print("Mouse selection, cursor-anchored wheel/pinch zoom, invalid draft and session edit retention passed.")


if __name__ == "__main__":
    main()
