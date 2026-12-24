"""Reproduce the last Qt release's contract in a disposable bundle. macOS only."""
import os, shutil
import tempfile
import subprocess
from pathlib import Path

ROOT = Path(os.environ.get("BOUSTRO_ROOT",Path(__file__).resolve().parent.parent))
REF = '18b47f866b4409b32c35e510d41b4ea1370bc75c'
SCRIPT = r'''
import json, tkinter as tk, time
from pathlib import Path
from boustro.editor import Editor
from boustro.files import EXAMPLES, load
from boustro.catalogue import GROUPS
from boustro.notation import WHEEL, PART_COLOURS
from boustro.syntax import functions, methods, read_only_names
from boustro.server import BLOCK_SIZES

def menu(node):
    result=[]
    if node.index('end') is None: return result
    for i in range(node.index('end')+1):
        kind=node.type(i)
        if kind in ('separator','tearoff'):
            result.append(None)
            continue
        label=node.entrycget(i,'label')
        if kind=='cascade':
            child=node.nametowidget(node.entrycget(i,'menu'))
            result.append({label:menu(child)})
        else: result.append(label)
    return result

root=tk.Tk()
ui=Editor(root,EXAMPLES/'first-steps.json')
g=ui.graphics
def capture(name,view):
    ui.views.select(view)
    for _ in range(32):
        root.update()
        time.sleep(.014)
    assert g.views[name].grabWindow().save('reference/'+name+str(ui.e.w)+'x'+str(ui.e.h)+'.png')
capture('grid',ui.grid_view)
ui.install(load(EXAMPLES/'acid-song.json'))
capture('song',ui.arrangement)
ui.install(load(EXAMPLES/'showcases/black-tie-optional.json'))
capture('grid',ui.grid_view)
data=dict(release='v0.1.7',menus=menu(root.nametowidget(root['menu'])),
          pitch=list(WHEEL),parts=list(PART_COLOURS),blocks=list(BLOCK_SIZES),
          functions=sorted(functions),methods=sorted(methods),read_only=sorted(read_only_names),
          scores={label:[(a.label,a.path,a.view) for a in group] for label,group in GROUPS})
Path('reference/contract.json').write_text(json.dumps(data,indent=2,ensure_ascii=False,default=str)+'\n')
g.close()
root.destroy()
'''
def baseline():
    with tempfile.TemporaryDirectory() as tmp:
        app=Path(tmp)/'reference.app'
        shutil.copytree(ROOT/'dist/boustro.app',app,symlinks=True)
        res=app/'Contents/Resources'
        assert (res/'boustro/editor.py').read_bytes()==subprocess.check_output(['git','show',REF+':boustro/editor.py'],cwd=ROOT)
        (res/'boustro/__main__.py').write_text(SCRIPT)
        subprocess.run(['codesign','--force','--sign','-',app],check=True)
        (Path(__file__).parent/'reference').mkdir(exist_ok=True)
        subprocess.run([app/'Contents/MacOS/boustro'],cwd=Path(__file__).parent,check=True)

if __name__=='__main__': baseline()
