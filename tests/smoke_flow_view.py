"""Exercise the actual Tk overlay and transport without audio."""
import tkinter as tk
from tkinter import ttk
from tests.test_boustro import engine
from boustro.editor import Editor
from boustro.files import EXAMPLES

root = tk.Tk()
errors = []
root.report_callback_exception = lambda typ, err, tb: errors.append(err)
ui = Editor(root, EXAMPLES / 'showcases/timed-flows.json')
root.update_idletasks()
c = ui.canvas

def draw_at(beat):
    while ui.e.next_due() is not None and ui.e.next_due() <= beat:
        ui.e.advance()
    ui.t.audible = float(beat)
    ui.draw()

def tags(name):
    return c.find_withtag(name)

def check_heading(group, direction):
    arrow, = set(tags(group)) & set(tags('flow_heading'))
    diamond, = set(tags(group)) & set(tags('flow_entry'))
    x1,y1,x2,y2 = c.coords(arrow)
    points = c.coords(diamond)
    if direction in ('left', 'right'):
        assert y1 == y2 and min(x1,x2) > max(points[::2])
        assert (x2 > x1) == (direction == 'right')
    else:
        assert x1 == x2 and max(y1,y2) < min(points[1::2])
        assert (y2 < y1) == (direction == 'up')

try:
    ui.views.select(ui.grid_view)
    root.update()
    ui.draw()
    assert tags('flow_preview') and not tags('flow_live')
    button = next(w for w in ui.input.master.winfo_children() if isinstance(w, ttk.Menubutton))
    templates = button.nametowidget(str(button.cget('menu')))
    templates = templates.nametowidget(templates.entrycget("Routing", "menu"))
    for title, suffix in (('Timed flow', ''), ('Accelerating flow', r', curve: \accelerate'), ('Decelerating flow', r', curve: \decelerate')):
        choices = templates.nametowidget(templates.entrycget(title, 'menu'))
        for label, direction, target in (('↑  Up','up','0, 4'), ('↓  Down','down','forwards'),
                                         ('←  Left','left','4, 0'), ('→  Right','right','1, 0')):
            choices.invoke(label)
            # A named cell is written by its name.
            start = target if target.isidentifier() else f'world.cell({target})'
            assert ui.input.get('1.0','end-1c') == (
                rf'flow(from: {start}, direction: \{direction}, beats: 4{suffix})')
    ui.refresh()
    for x, heading in enumerate(('right','left','down','up')):
        ui.sel = (x, 0)
        ui.refresh()
        ui.draw()
        check_heading('flow_preview', heading)
    ui.silent.set(True)
    ui.change_silent()
    ui.count_in.set(False)
    ui.play()
    ui.t.pump()
    ui.draw()
    assert tags('flow_live') and tags('flow_current_cell')
    ui.pause()
    for beat, heading in ((1,'right'),(3,'left'),(5,'down'),(7,'up')):
        draw_at(beat)
        assert tags('flow_path') and tags('flow_progress') and tags('flow_current_cell')
        assert ui.e.heads[0].flow_returns[-1].heading == heading
        check_heading('flow_live', heading)
    ui.show_flows.set(False)
    ui.draw()
    assert not any(tags(k) for k in ('flow_path','flow_live','flow_preview','flow_progress'))
    assert tags('score_label') and tags('grid_area')
    ui.show_flows.set(True)
    ui.open_path(EXAMPLES / 'showcases/false-landing.json')
    ui.views.select(ui.grid_view)
    root.update()
    draw_at(1.5)
    assert tags('flow_current_cell') and tags('flow_path')
    ui.scale(2)
    ui.draw()
    assert tags('flow_curve_tick') and tags('flow_heading')
    ui.t.count_number = 1
    ui.draw()
    assert not tags('flow_live')
    ui.t.count_number = 0
    # Two concurrent flows, including a wrap from the right edge to column zero.
    doc = engine([r'flow(cell(3,1), \right, 4)', 'stop()', '', ''],
                 ['rest(1)','rest(1)','rest(1)','rest(1)']).project
    from boustro.core import Engine
    doc['playheads'].append(dict(doc['playheads'][0],id=1))
    ui.install(Engine(doc))
    ui.fit_view()
    draw_at(1)
    assert len(tags('flow_current_cell'))==2
    left, top, right, bottom = c.coords('grid_area')
    for line in tags('flow_path'):
        x1,y1,x2,y2 = c.coords(line)
        assert abs(x2-x1)<=(right-left)/4+.01
    ui.stop()
    ui.draw()
    assert not tags('flow_live') and not tags('flow_path')
    assert not errors, errors
finally:
    root.destroy()
print('Tk preview, transport, four directions, curves, simultaneous playheads, edge wrapping and stop passed.')
