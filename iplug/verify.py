"""Exercise the installed app under Cocoa without sending sound to speakers."""
import ctypes
import json
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import wave
from array import array

from ..editor import Editor
from ..catalogue import GROUPS
from ..files import EXAMPLES, load
from ..notation import WHEEL, PART_COLOURS
from ..syntax import functions, methods, read_only_names
from ..server import BLOCK_SIZES
from ..render import export_wav
from .native import lib


def menu(node):
    result=[]
    if node.index('end') is None:
        return result
    for i in range(node.index('end')+1):
        kind=node.type(i)
        if kind in ('separator','tearoff'):
            result.append(None)
            continue
        label=node.entrycget(i,'label')
        if kind=='cascade':
            child=node.nametowidget(node.entrycget(i,'menu'))
            result.append({label:menu(child)})
        else:
            result.append(label)
    return result


def verify():
    root=tk.Tk()
    errors=[]
    def fail(kind,error,tb):
        import traceback
        traceback.print_exception(kind,error,tb)
        errors.append(error)
    root.report_callback_exception=fail
    ui=Editor(root,EXAMPLES/'first-steps.json')
    g=ui.graphics
    def wait(seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            root.update()
            time.sleep(.005)
        assert not errors,errors
    def pump(view,name=None):
        start=lib.studio_paints(g.canvas.handle)
        ui.views.select(view)
        wait(.3)
        assert lib.studio_paints(g.canvas.handle)>start,ascii(ui.message.get())
        if os.environ.get('BOUSTRO_CAPTURE') and name:
            lib.studio_preview.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
            lib.studio_preview.restype=None
            for obj,tag in [(g.canvas,name),(g.bar,'transport')]:
                lib.studio_preview(obj.handle,os.fsencode(os.environ['BOUSTRO_CAPTURE']+'/'+tag+'.png'))
            wait(.12)
    def click(x,y,bar=False):
        lib.studio_test_click.argtypes=[ctypes.c_void_p,ctypes.c_float,ctypes.c_float]
        assert lib.studio_test_click((g.bar if bar else g.canvas).handle,x,y)
        g.pump()
    try:
        pump(ui.grid_view,'first-steps')
        contract=json.loads(Path(__file__).with_name('contract.json').read_text())
        assert menu(root.nametowidget(root['menu']))==contract['menus']
        assert [list(WHEEL),list(PART_COLOURS),list(BLOCK_SIZES)]==[contract[k] for k in ('pitch','parts','blocks')]
        for actual,key in [(functions,'functions'),(methods,'methods'),(read_only_names,'read_only')]:
            assert sorted(actual)==contract[key]
        print('Release menus, colours, language names and block sizes matched',flush=True)
        click(g.cw*2.5,g.oy+g.ch/2)
        assert ui.sel==(2,0),ui.sel
        ui.input.delete('1.0','end')
        ui.input.insert('1.0','note(5)')
        ui.edit()
        assert ui.history.undo
        g.zoomCentre(1.5)
        root.geometry('1250x720')
        pump(ui.grid_view)
        g.fit()
        ui.silent.set(True)
        ui.count_in.set(False)
        click(42,18,True)
        wait(.2)
        assert ui.t.playing and ui.t.audible>0,ascii(ui.message.get())
        click(126,18,True)
        assert not ui.t.playing
        click(207,18,True)
        click(305,18,True)
        assert 'All sound off' in ui.message.get(),ascii(ui.message.get())
        print('Native grid, edit, zoom, resize and transport passed',flush=True)
        ui.install(load(EXAMPLES/'acid-song.json'))
        pump(ui.arrangement,'song')
        v=ui.arrangement
        click(v.chart.winfo_x()+v.edges[1]+2,71)
        assert v.index==1 and v.part is not None
        ui.install(load(EXAMPLES/'showcases/compass-rose.json'))
        pump(ui.flows,'flows')
        assert len(ui.flows.calls)>=4
        x,y=ui.flows.calls[-1]
        click(g.ox+g.cw*(x+.5),g.oy+g.ch*(y+.5))
        assert ui.flows.picker.current()==len(ui.flows.calls)-1
        pump(ui.grid_view,'compass')
        click(42,18,True)
        pump(ui.flows,'moving')
        g.draw_flows()
        assert g.canvas.last['routes'] and g.canvas.last['routes'][0][5]>=0
        pump(ui.grid_view,'playing')
        ui.last_draw=None
        ui.draw()
        assert g.canvas.last['heads'] and g.canvas.last['routes']
        assert 'serializable' not in ui.message.get()
        click(207,18,True)
        assert lib.studio_paints(g.bar.handle)>0
        ui.install(load(EXAMPLES/'showcases/black-tie-optional.json'))
        pump(ui.grid_view,'dense')
        print('Arrangement, flows and dense score passed',flush=True)
        count=0
        for group,scores in GROUPS:
            assert [list(s) for s in scores]==contract['scores'][group]
            for score in scores:
                ui.install(load(EXAMPLES/score.path))
                ui.arrangement.index=0
                for view in (ui.grid_view,ui.arrangement,ui.flows):
                    ui.views.select(view)
                    root.update_idletasks()
                    ui.change_view()
                    g.pump()
                    if view==ui.grid_view:
                        ui.last_draw=None
                        ui.draw()
                    elif view==ui.arrangement:
                        view.draw()
                    else:
                        ui.flows.draw()
                    assert g.key is not None,score
                    wait(.025)
                count+=1
        print(count,'projects exercised in all three views',flush=True)
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'audio.wav'
            e=load(EXAMPLES/'first-steps.json')
            export_wav(e.project,EXAMPLES,out,0,2,0,rate=48000,block_size=64)
            with wave.open(str(out)) as f:
                assert f.getframerate()==48000 and f.getnchannels()==2
                assert f.getnframes()==round(48000*120/104)
                samples=array('h',f.readframes(f.getnframes()))
                assert all(max(samples[k::2])>100 for k in (0,1))
        print('Bundled stereo WAV passed',flush=True)
    finally:
        ui.pause()
        g.close()
        root.destroy()
    print('Metal UI OK',flush=True)
