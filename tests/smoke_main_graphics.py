"""Exercise interactions on the packaged Metal child views in the main editor."""
import ctypes
import _tkinter
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(RES))
from PySide6.QtCore import Qt
from boustro.editor import Editor
from boustro.files import EXAMPLES, load
from boustro.syntax import source


def main():
    root = tk.Tk()
    editor = Editor(root, EXAMPLES/"copper-return.json")
    root.lift()
    root.focus_force()
    graphics = editor.graphics
    assert graphics is not None
    warnings = []
    for view in graphics.views.values():
        view.engine().warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))

    def settle():
        end = time.monotonic() + .12
        while time.monotonic() < end:
            root.update()
            time.sleep(.003)

    def click(view, x, y, modifiers=Qt.NoModifier, *, right_arrow=False):
        # Post through Cocoa's real window queue. Sending events directly to Qt
        # would miss flipped-parent geometry and Tk dispatcher re-entry bugs.
        ptr = ctypes.c_void_p
        class Point(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ptr
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.objc_getClass.restype = ptr
        def send(returns, obj, method, types=(), args=()):
            call = ctypes.CFUNCTYPE(returns,ptr,ptr,*types)(("objc_msgSend",objc))
            return call(obj,objc.sel_registerName(method.encode()),*args)

        tk_window = ctypes.CDLL(_tkinter.__file__).Tk_MacOSXGetNSWindowForDrawable
        tk_window.argtypes = [ptr]
        tk_window.restype = ptr
        window = tk_window(root.winfo_id())
        send(None,window,"makeKeyAndOrderFront:",(ptr,),(None,))
        number = send(ctypes.c_long,window,"windowNumber")
        host = graphics.hosts[graphics.active]
        point = Point(x+host.winfo_rootx()-root.winfo_rootx(),
                      root.winfo_height()-(y+host.winfo_rooty()-root.winfo_rooty()))
        content = send(ptr,window,"contentView")
        assert send(ptr,content,"hitTest:",(Point,),(point,)) == view.winId()
        app = send(ptr,objc.objc_getClass(b"NSApplication"),"sharedApplication")
        types = (ctypes.c_ulong,Point,ctypes.c_ulong,ctypes.c_double,ctypes.c_long,ptr,ctypes.c_long,ctypes.c_long,ctypes.c_float)
        for kind in (1,2):
            event = send(ptr,objc.objc_getClass(b"NSEvent"),
                         "mouseEventWithType:location:modifierFlags:timestamp:windowNumber:context:eventNumber:clickCount:pressure:",
                         types,(kind,point,1<<17 if modifiers & Qt.ShiftModifier else 0,time.monotonic(),number,None,74,1,1))
            send(None,app,"postEvent:atStart:",(ptr,ctypes.c_bool),(event,False))
        settle()
        if right_arrow:
            # Keep each autoreleased character string alive until its event has
            # been created. The host loop drains its autorelease pool at settle.
            for kind in (10,11):
                key = send(ptr,objc.objc_getClass(b"NSString"),"stringWithUTF8String:",(ctypes.c_char_p,),(chr(0xf703).encode(),))
                event = send(ptr,objc.objc_getClass(b"NSEvent"),
                    "keyEventWithType:location:modifierFlags:timestamp:windowNumber:context:characters:charactersIgnoringModifiers:isARepeat:keyCode:",
                    (ctypes.c_ulong,Point,ctypes.c_ulong,ctypes.c_double,ctypes.c_long,ptr,ptr,ptr,ctypes.c_bool,ctypes.c_ushort),
                    (kind,point,0,time.monotonic(),number,None,key,key,False,124))
                send(None,app,"postEvent:atStart:",(ptr,ctypes.c_bool),(event,False))
            settle()

    try:
        settle()
        arr = editor.arrangement
        v = graphics.views["song"]
        assert v.isExposed() and v.rendererInterface().graphicsApi().name == "Metal"
        x = arr.chart.winfo_x() + (arr.edges[0]+arr.edges[1])/2
        click(v,x,arr.ruler+arr.lane/2)
        assert (arr.index,arr.part)==(0,0)
        centre = arr.chart.winfo_width()*.6
        anchor = arr.chart.canvasx(centre)/arr.scale
        graphics.zoomSong(2,arr.chart.winfo_x()+centre)
        settle()
        assert arr.zoom.get()=="2×" and abs(arr.chart.canvasx(centre)/arr.scale-anchor) < 2/arr.scale
        graphics.zoomSong(.5,arr.chart.winfo_x()+centre)
        settle()
        time.sleep(graphics.app.styleHints().mouseDoubleClickInterval()/1000+.05)
        before = 0 in editor.e.song.scenes[editor.e.song.names[0]]
        click(v,x,arr.ruler+arr.lane/2,Qt.ShiftModifier)
        assert (0 in editor.e.song.scenes[editor.e.song.names[0]]) != before
        graphics.editSection(0,0)
        settle()
        arr.scope.set("occurrence"); arr.change_scope()
        arr.enabled.set(True)
        arr.code.replace("1.0","end-1c","set(step: 1/3)")
        arr.apply_cell()
        settle()
        assert graphics.song.property("sections")[0]["cells"][0]["override"]
        editor.views.select(editor.grid_view)
        settle()
        v=graphics.views["grid"]
        assert v.isExposed() and not graphics.views["song"].isVisible()
        # Fitted cells start to the right of the row names.
        editor.fit_view()
        settle()
        edge=graphics.grid.property("gutter")
        w,h=(v.width()-edge)/editor.e.w,v.height()/editor.e.h
        click(v,edge+1.5*w,1.5*h,right_arrow=True)
        assert editor.sel==(2,1), editor.sel
        click(v,edge+3.5*w,2.5*h,Qt.ShiftModifier)
        assert editor.anchor==(2,1) and editor.sel==(3,2)
        editor.use_template("rest(3/4)")
        click(v,edge+.5*w,.5*h)
        assert editor.sel==(3,2) and editor.input.edit_modified()
        editor.edit()
        assert "rest" in source(editor.e.grid[(3,2)])
        editor.scale(1.5)
        assert graphics.grid.property("zoom")==1.5
        editor.fit_view()
        assert graphics.grid.property("zoom")==1
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"Integrated.boustro"
            with patch("tkinter.filedialog.asksaveasfilename",return_value=str(folder)):
                editor.save_as()
            reopened=load(folder/"project.json")
            assert reopened.grid[3,2]==editor.e.grid[3,2]
            assert reopened.project["song"]["timeline"][0]["overrides"]["0"]["source"]=="set(step: 1/3)"
        editor.e.resize_grid(1000,1000)
        editor.last_draw=None
        editor.draw()
        settle()
        assert graphics.grid.property("cols")==1000 and graphics.grid.property("sparse")
        # A large score opens at a readable size. Fit paints all of it.
        assert not graphics.grid.property("overview") and graphics.grid.property("zoom")>1
        zoom=graphics.grid.property("zoom")
        editor.apply_song(editor.e.project["song"])
        settle()
        editor.views.select(editor.grid_view)
        settle()
        assert graphics.grid.property("zoom")==zoom, "Applying an edit moved the grid"
        editor.fit_view()
        settle()
        assert graphics.grid.property("overview") and graphics.grid.property("picture")
        click(v,v.width()*.9995,v.height()*.9995)
        assert editor.sel==(999,999)
        editor.switch_project(load(EXAMPLES/"first-steps.json"), EXAMPLES/"first-steps.json")
        settle()
        click(v, v.width()*5.5/8, v.height()/2)
        assert editor.sel == (5,0), editor.sel
        click(v, v.width()/16, 8)
        assert editor.sel == (5,0), "The margin above the grid selected a cell"
        assert editor.control_ramp.winfo_x()+editor.control_ramp.winfo_reqwidth() <= editor.control_ramp.master.winfo_width()
        assert not warnings,warnings
        print("Metal views passed mouse, range selection, draft protection, zoom, occurrence overrides, save/reopen and million-cell fit.")
    finally:
        editor.disconnect()
        root.destroy()


if __name__=="__main__":
    main()
