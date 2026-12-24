"""Cocoa main-thread bridge between boustro's project and iPlug2's editor delegate."""
import ctypes as C
import _tkinter
import json
from pathlib import Path
from types import SimpleNamespace

from ..arranger import entry_caption
from ..core import EMPTY
from ..flow_view import preview_launch
from ..notation import ARROWS, part_colour, notation
from ..syntax import source, base_instruction
from .cells import describe


class Action(C.Structure):
    _fields_ = [('kind', C.c_int), ('x', C.c_float), ('y', C.c_float), ('flag', C.c_int)]


lib = C.CDLL(str(Path(__file__).resolve().parents[3] / 'Frameworks/Studio.dylib'))
ptr, integer = C.c_void_p, C.c_int
for name, result, args in (
    ('open', ptr, [ptr]), ('place', None, [ptr]+[integer]*4),
    ('send', None, [ptr,C.c_char_p,integer]), ('next', integer, [ptr,C.POINTER(Action)]),
    ('paints', integer, [ptr]), ('close', None, [ptr]),
):
    fn = getattr(lib, 'studio_'+name)
    fn.argtypes, fn.restype = args, result
root_view = C.CDLL(_tkinter.__file__).TkMacOSXGetRootControl
root_view.argtypes, root_view.restype = [ptr], ptr


class Surface:
    def __init__(self, parent):
        self.handle = lib.studio_open(parent)
        self.bounds = self.last = None

    def place(self, bounds):
        if bounds != self.bounds:
            lib.studio_place(self.handle, *bounds)
            self.bounds = bounds

    def send(self, document=False, **data):
        if not self.handle or (not document and self.last == data):
            return
        lib.studio_send(self.handle, json.dumps(data, ensure_ascii=False, allow_nan=False).encode(), document)
        self.last = None if document else data

    def close(self):
        if self.handle:
            lib.studio_close(self.handle)
            self.handle = None


class Graphics:
    def __init__(self, editor):
        self.ui = editor
        parent = root_view(editor.root.winfo_id())
        self.canvas, self.bar = Surface(parent), Surface(parent)
        self.bar.send(True, view='bar')
        self.active = self.key = self.engine = None
        self.grid = self
        self.zoom, self.px, self.py = 1, 0, 0
        self.closed = False
        self.hosts = {'grid': editor.canvas, 'song': editor.arrangement.labels.master,
                      'flows': editor.flows.canvas}
        for widget in (editor.canvas, editor.arrangement.chart, editor.flows.canvas):
            for event in ('<Button-1>', '<Double-Button-1>', '<Shift-Button-1>', '<B1-Motion>',
                          '<ButtonPress-2>', '<B2-Motion>', '<ButtonPress-3>', '<B3-Motion>', '<MouseWheel>'):
                widget.unbind(event)
        editor.root.bind('<Destroy>',lambda event: self.close() if event.widget is editor.root else None,add='+')
        self.place()

    def close(self):
        self.closed = True
        self.canvas.close()
        self.bar.close()

    def place(self):
        if self.closed: return
        u = self.ui
        tab = u.views.select()
        mode = 'song' if tab==str(u.arrangement) else 'flows' if tab==str(u.flows) else 'grid'
        if mode != self.active or self.engine is not u.e:
            if self.engine is not u.e:
                self.zoom,self.px,self.py = 1,0,0
            self.active,self.engine,self.key = mode,u.e,None
            u.last_draw = None
            u.arrangement.invalidate()
        for surface,host in ((self.bar,u.transport_host),(self.canvas,self.hosts[mode])):
            if not host.winfo_ismapped():
                surface.place((0,0,0,0))
                continue
            x = host.winfo_rootx()-u.root.winfo_rootx()
            y = host.winfo_rooty()-u.root.winfo_rooty()
            w,h = host.winfo_width(),host.winfo_height()
            if surface is self.canvas and mode=='song':
                c = u.arrangement.chart
                w,h = c.winfo_x()+c.winfo_width(),c.winfo_height()
            surface.place((x,y,w,h))

    def pump(self):
        if self.closed: return
        self.place()
        u=self.ui
        self.bar.send(label=u.beat.get(),running=u.t.playing)
        a=Action()
        for surface in (self.bar,self.canvas):
            while not self.closed and lib.studio_next(surface.handle,C.byref(a)):
                if a.kind==5:
                    u.guard((u.play,u.pause,u.stop,u.all_sound_off)[a.flag])
                elif self.key:
                    self.event(a)


    def event(self,a):
        u=self.ui
        if self.active=='song':
            v=u.arrangement
            if not u.e.song: return
            x=a.x-v.chart.winfo_x()
            if a.kind==3:
                v.chart.xview_moveto(v.chart.xview()[0]+a.x/(v.edges[-1]+1))
                v.scroll_rows('moveto',v.chart.yview()[0]+a.y/(60+30*len(v.parts)))
            elif a.kind==4:
                v.zoom_at(1.2**a.flag if abs(a.flag)==1 else 1+a.flag/10000,max(0,x))
            elif x>=0 and v.chart.canvasx(x)<v.edges[-1]:
                v.click(SimpleNamespace(x=x,y=a.y if a.y>=58 else -v.chart.canvasy(0), state=a.flag))
                if a.kind==2:
                    fn=v.edit_cell if v.part is not None else v.edit_section
                    u.root.after_idle(lambda: u.guard(fn))
            return
        if a.kind==3:
            if self.active=='grid': self.scroll(a.x/self.cw,a.y/self.ch)
            return
        if a.kind==4:
            if self.active=='grid': self.zoom_at(1.18**a.flag if abs(a.flag)==1 else 1+a.flag/10000,a.x,a.y)
            return
        pos=int((a.x-self.ox)//self.cw),int((a.y-self.oy)//self.ch)
        if self.active=='flows':
            if pos in u.flows.calls:
                u.flows.picker.current(u.flows.calls.index(pos))
                u.flows.canvas.focus_set()
            return
        if 0<=pos[0]<u.e.w and 0<=pos[1]<u.e.h and not u.draft_blocks_navigation():
            u.canvas.focus_set()
            u.sel=pos
            if not a.flag: u.anchor=pos
            u.refresh()
            u.last_draw=None

    def fit(self):
        self.zoom,self.px,self.py=1,0,0
        self.ui.last_draw=None

    def layout(self):
        e=self.ui.e
        self.width=max(1,self.ui.canvas.winfo_width())
        self.height=min(max(1,self.ui.canvas.winfo_height()),128*e.h)
        self.cw=min(max(190,self.width/e.w),self.zoom*self.width/e.w)
        self.ch=min(max(100,self.height/e.h),self.zoom*self.height/e.h)
        self.px=max(0,min(self.px,self.cw*e.w-self.width))
        self.py=max(0,min(self.py,self.ch*e.h-self.height))
        self.ox=-self.px
        self.oy=(self.ui.canvas.winfo_height()-self.height)/2-self.py

    def zoom_at(self,factor,x,y):
        self.layout()
        col,row=(x-self.ox)/self.cw,(y-self.oy)/self.ch
        self.zoom=max(1,min(200*max(self.ui.e.w,self.ui.e.h),self.zoom*factor))
        self.layout()
        self.px=col*self.cw-x
        self.py=row*self.ch-y+(self.ui.canvas.winfo_height()-self.height)/2
        self.layout()
        self.ui.last_draw=None

    def zoomCentre(self,factor):
        self.zoom_at(factor,self.ui.canvas.winfo_width()/2,self.ui.canvas.winfo_height()/2)

    def scroll(self,x,y):
        self.layout()
        self.px+=x*self.cw
        self.py+=y*self.ch
        self.ui.last_draw=None

    def follow(self,x,y):
        self.layout()
        if not self.px<=x*self.cw<=self.px+self.width-self.cw:
            self.px=(x+.5)*self.cw-self.width/2
        if not self.py<=y*self.ch<=self.py+self.height-self.ch:
            self.py=(y+.5)*self.ch-self.height/2
        self.layout()
        self.ui.last_draw=None

    def owners(self,pos):
        e=self.ui.e
        x,y=pos
        return [p for p in e.project['playheads'] if
                (f:=e.frames[p['sequence']]).x<=x<f.x+f.w and f.y<=y<f.y+f.h]

    def document(self,future):
        u=self.ui
        e=u.e
        key=(self.active,e,e.grid_revision,e.w,e.h,tuple(future.items()))
        if e.w*e.h>4096:
            key+=(self.ox,self.oy,self.cw,self.ch,self.canvas.bounds)
        if key==self.key: return
        nodes=e.grid.copy()
        nodes.update(future)
        self.nodes=nodes
        tiles=[]
        # Bound expensive notation and JSON work at overview scale.
        sparse=e.w*e.h>4096
        if sparse:
            import math
            dx=max(1,math.ceil(7/self.cw))
            dy=max(1,math.ceil(7/self.ch))
            seen=set()
            width,height=self.canvas.bounds[2:]
        for pos,node in nodes.items():
            if node==EMPTY: continue
            if sparse:
                x,y=pos
                bucket=x//dx,y//dy
                if not (-self.cw<=self.ox+x*self.cw<=width and -self.ch<=self.oy+y*self.ch<=height): continue
                if bucket in seen: continue
                seen.add(bucket)
            tiles.append(describe(e,pos,node,self.owners(pos)))
        self.canvas.send(True,view=self.active,cols=e.w,rows=e.h,tiles=tiles)
        self.key=key

    def routes(self,traces,sel):
        u=self.ui
        stacks,trails=u.audible_routes(traces)
        result=[]
        for part,routes in stacks.items():
            for route in routes:
                path=[]
                heading=route.heading or route.direction
                for x,y,heading in trails[id(route)]:
                    path.append((x,y))
                if not path and route.target is not None:
                    path.append((route.target.x,route.target.y))
                if not path: continue
                progress=(u.t.audible-float(route.start))/max(1e-9,float(route.end-route.start))
                label=notation(self.nodes.get(path[-1],EMPTY))[0]
                result.append([part_colour(part),path,ARROWS[heading],(route.caller.x,route.caller.y) if route.caller else path[0],
                               (route.target.x,route.target.y) if route.target else path[0],
                               max(0,min(1,progress)),label,
                               [float(k) for k in route.knots[1:-1:max(1,len(route.knots)//8)]] ])
        if not result and sel:
            names={p['sequence'] for p in self.owners(sel)}
            frame=u.e.frames[next(iter(names))] if len(names)==1 else None
            preview=preview_launch(self.nodes.get(sel,EMPTY),sel,frame,(u.e.w,u.e.h))
            if preview:
                result.append(['#548d82',[preview[0]],ARROWS[preview[1]],sel,preview[0],-1,'',[]])
        return result

    def draw_grid(self,traces,future,positions):
        u=self.ui
        self.layout()
        if u.follow.get() and u.selected.get() and int(u.selected.get()) in positions:
            self.follow(*positions[int(u.selected.get())])
        self.document(future)
        heads=[]
        pending={}
        seen={}
        for when,i,tag,data in traces:
            if tag!='visit': continue
            if float(when)<=u.t.audible: seen[i]=(float(when),data)
            else: pending.setdefault(i,(float(when),data))
        for i,h in u.e.heads.items():
            t,data=seen.get(i,(0,(h.x,h.y,h.direction)))
            x,y,d=data[:3]
            if len(data)>3 and i in pending:
                end,target=pending[i]
                if len(target)>3 and target[3] is data[3] and abs(x-target[0])+abs(y-target[1])==1 and end>t:
                    f=(u.t.audible-t)/(end-t)
                    x,y=x+f*(target[0]-x),y+f*(target[1]-y)
            heads.append((x,y,part_colour(i),str(i)+ARROWS[d]))
        self.canvas.send(x=self.ox,y=self.oy,w=self.cw,h=self.ch,heads=heads,
                         selection=(*u.anchor,*u.sel),routes=self.routes(traces,u.sel) if u.show_flows.get() else [])

    def draw_song(self,v):
        e=self.ui.e
        if self.key is not e:
            lanes=[]
            sections=[]
            for p in e.project['playheads']:
                i=p['id']
                lanes.append([i,str(i)+ARROWS[p['direction']],part_colour(i),
                              p['instrument'] if p['sequence']=='main' else p['sequence']])
            if e.song:
                song=e.project['song']
                for j,name in enumerate(e.song.names):
                    start,end=e.song.starts[j:j+2]
                    cells=[]
                    for i,*_ in lanes:
                        k=str(i)
                        change=song['timeline'][j].get('overrides',{}).get(k)
                        on=change['enabled'] if change else i in e.song.scenes[name]
                        code=change['source'] if change else song.get('entryCells',{}).get(name,{}).get(k,'')
                        cells.append([on,bool(change),entry_caption(code)])
                    sections.append([float(start),float(end),name,str(1+start/e.song.meter),cells])
            self.canvas.send(True,view='song',lanes=lanes,sections=sections)
            self.key=e
        self.canvas.send(choice=v.index,part=v.part if v.part is not None else -1,
                         left=v.chart.winfo_x(),scale=getattr(v,'scale',1),px=v.chart.canvasx(0),
                         py=v.chart.canvasy(0),beat=float(self.ui.t.audible))

    def draw_flows(self):
        u=self.ui
        view=u.flows
        traces=tuple(u.e.trace)
        future={}
        for beat,_,kind,data in reversed(traces):
            if float(beat)<=u.t.audible: break
            if kind=='write': future.update(data)
        height=max(1,view.canvas.winfo_height()-40)
        self.cw=max(1,view.canvas.winfo_width()-42)/u.e.w
        self.ch=min(128,height/u.e.h)
        self.ox,self.oy=32,26+(height-self.ch*u.e.h)/2
        changed=self.key
        self.document(future)
        if changed!=self.key:
            old=view.picker.current()
            sel=view.calls[old] if 0<=old<len(view.calls) else u.sel
            calls={}
            for pos,node in self.nodes.items():
                base=base_instruction(node)
                if base.op=='call' and base.args[0]=='flow':
                    calls[pos]=f'{pos}  {source(node)[:50]}'
            view.calls=sorted(calls,key=lambda pos:pos[::-1])
            view.picker.configure(values=[calls[p] for p in view.calls],state='readonly' if calls else 'disabled')
            if calls:
                view.picker.current(view.calls.index(sel) if sel in calls else 0)
            else:
                view.picker.set('No grid launches')
            view.heading.configure(text=f'Flow map   ·   {u.e.w} × {u.e.h}   ·   {len(calls)} launches')
        index=view.picker.current()
        sel=view.calls[index] if 0<=index<len(view.calls) else None
        code=source(self.nodes[sel]) if sel else 'No grid launches. Try Compass Rose in Examples → Routing and flows.'
        if code!=getattr(self,'last_code',None):
            view.code.configure(text=code[:144]+('…' if len(code)>144 else ''))
            self.last_code=code
        stacks,paths=u.audible_routes(traces)
        live=[]
        for i,stack in stacks.items():
            if not stack: continue
            r=stack[-1]
            path=paths[id(r)]
            pos='—'
            if path:
                x,y,d=path[-1]
                pos=f'{ARROWS[d]} ({x}, {y})'
            live.append((i,f'{i}  {u.e.heads[i].sequence}',pos,str(r.end)))
        if view.live_rows!=live:
            view.live_rows=live
            for child in view.routes.get_children(): view.routes.delete(child)
            for i,label,pos,end in live:
                view.routes.tag_configure(str(i),foreground=part_colour(i))
                view.routes.insert('', 'end',iid=str(i),values=(label,pos,end),tags=(str(i),))
            if not live: view.routes.insert('','end',values=('None active','',''))
        self.canvas.send(x=self.ox,y=self.oy,w=self.cw,h=self.ch,selection=(*sel,*sel) if sel else [],
                         routes=self.routes(traces,sel),heads=[])
