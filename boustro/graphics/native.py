"""Qt Quick child views hosted in the main Tk window on macOS."""
import ctypes
from collections import deque
import _tkinter
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QUrl, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QWindow
from PySide6.QtQuick import QQuickImageProvider, QQuickView, QQuickWindow, QSGRendererInterface

from ..core import EMPTY
from ..flow_view import passages, preview_launch
from ..notation import ARROWS, ink, part_colour, row_scales
from ..syntax import base_instruction
from .cells import describe


class Overview(QQuickImageProvider):
    """The whole score as a picture, for when its cells are too small to hold text."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.image = QImage(1, 1, QImage.Format.Format_RGB32)

    def requestImage(self, name, size, requested):
        return self.image

    def paint(self, engine, positions, tiles, colour, new):
        # Leave a dark edge around each cell unless the score is enormous.
        side = 4 if max(engine.w, engine.h) <= 1024 else 1
        if new:
            self.image = QImage(engine.w * side, engine.h * side, QImage.Format.Format_RGB32)
            self.image.fill(QColor("#121719"))
        painter = QPainter(self.image)
        shades = {}
        for x, y in positions:
            node = tiles.get((x, y), EMPTY)
            if node == EMPTY:
                shade = "#121719"
            else:
                base = base_instruction(node)
                silent = base.op == "call" and base.args[0] in ("rest", "wait")
                shade = colour((x, y)), silent
            if shade not in shades:
                shades[shade] = QColor(shade) if isinstance(shade, str) else (
                    QColor(shade[0]).darker(290) if shade[1] else QColor(shade[0]).lighter(115))
            painter.fillRect(x * side, y * side, side, max(1, side - 1), shades[shade])
        painter.end()


class Graphics(QObject):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.active = None
        self.closed = False
        self.commands = deque()
        self.processing = False
        self.grid_key = self.song_key = None
        self.tiles = {}
        self.viewport = None
        self.sparse_revision = 0
        self.last_tracks = None
        self.rows = {}
        self.rows_engine = self.scales_key = self.document_path = None
        self.overview = Overview()
        self.overview_revision = 0
        self.views = {}
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Metal)
        if not QGuiApplication.instance():
            QGuiApplication.setAttribute(Qt.AA_PluginApplication)
            QGuiApplication.setAttribute(Qt.AA_DontUseNativeMenuBar)
        self.app = QGuiApplication.instance() or QGuiApplication(["boustro"])
        self.app.setQuitOnLastWindowClosed(False)
        # Aqua Tk returns a MacDrawable for winfo_id. Qt expects the backing NSView.
        control = ctypes.CDLL(_tkinter.__file__).TkMacOSXGetRootControl
        control.argtypes = [ctypes.c_void_p]
        control.restype = ctypes.c_void_p
        self.parent_window = QWindow.fromWinId(control(editor.root.winfo_id()))
        editor.root.bind("<Destroy>", lambda event: self.close() if event.widget is editor.root else None, add="+")
        self.hosts = {"grid": editor.canvas, "song": editor.arrangement.labels.master}
        for key, name in (("grid","ScoreGrid"), ("song","Arrangement")):
            view = QQuickView()
            view.setParent(self.parent_window)
            view.setResizeMode(QQuickView.SizeRootObjectToView)
            view.rootContext().setContextProperty("host", self)
            if key == "grid":
                view.engine().addImageProvider("score", self.overview)
            view.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name(name+".qml"))))
            if not view.rootObject():
                raise RuntimeError("; ".join(error.toString() for error in view.errors()))
            view.installEventFilter(self)
            self.views[key] = view
            self.hosts[key].bind("<Unmap>", lambda _, v=view: v.hide(), add="+")
            self.hosts[key].bind("<Configure>", lambda _: self.place(), add="+")
        # Aqua also translates mouse events into Tk canvas events beneath a
        # native child. Leave a single owner for selection, wheel and double-click.
        for widget, patterns in (
            (editor.canvas, ("<Button-1>","<Shift-Button-1>","<B1-Motion>","<ButtonPress-2>",
                             "<B2-Motion>","<ButtonPress-3>","<B3-Motion>","<MouseWheel>")),
            (editor.arrangement.chart, ("<Button-1>","<Double-Button-1>")),
        ):
            for pattern in patterns:
                widget.unbind(pattern)
        self.grid = self.views["grid"].rootObject()
        self.song = self.views["song"].rootObject()

    def close(self):
        if self.closed:
            return
        self.closed = True
        for view in self.views.values():
            view.hide()
            view.setParent(None)
            view.destroy()
        self.views.clear()

    def place(self):
        if self.closed:
            return
        ui = self.editor
        tab = ui.views.select()
        key = None
        if tab == str(ui.grid_view):
            key = "grid"
        elif tab == str(ui.arrangement):
            key = "song"
        if key != self.active:
            if self.active:
                self.views[self.active].hide()
            self.active = key
        if not key:
            return
        target = self.hosts[key]
        view = self.views[key]
        if not target.winfo_ismapped():
            view.hide()
            return
        x = target.winfo_rootx() - ui.root.winfo_rootx()
        y = target.winfo_rooty() - ui.root.winfo_rooty()
        w,h = target.winfo_width(),target.winfo_height()
        if key == "song":
            chart = ui.arrangement.chart
            w = chart.winfo_x() + chart.winfo_width()
            h = chart.winfo_height()
        if w > 1 and h > 1:
            # TKContentView has a bottom-left origin. Qt passes this rectangle
            # directly to its foreign Cocoa parent.
            view.setGeometry(x,ui.root.winfo_height()-y-h,w,h)
            view.show()

    def pump(self):
        if self.closed or self.processing:
            return
        self.processing = True
        try:
            self.place()
            self.app.processEvents()
            # Native callbacks can arrive inside Tcl's event dispatcher. Only
            # enter Tk from its own Python timer, after Qt has returned.
            while self.commands and not self.closed:
                engine, tab, callback, args = self.commands.popleft()
                if engine is self.editor.e and tab == self.active:
                    callback(*args)
        finally:
            self.processing = False

    def enqueue(self,callback,*args):
        self.commands.append((self.editor.e,self.active,callback,args))

    def eventFilter(self, obj, event):
        if self.closed or not self.active:
            return False
        if event.type() == QEvent.NativeGesture:
            if event.gestureType() == Qt.ZoomNativeGesture:
                point = event.position()
                if self.active == "grid":
                    self.grid.zoomAt(1+event.value(),point.x(),point.y())
                else:
                    self.zoomSong(1+event.value(),point.x())
                return True
        # Tk receives native keys on the focused canvas, including main menu
        # shortcuts. Accept the Qt copy without generating a second keystroke.
        return event.type() in (QEvent.KeyPress,QEvent.KeyRelease)

    @Slot(int,int,bool)
    def cell(self,x,y,extend):
        self.enqueue(self.select_cell,x,y,extend)

    def select_cell(self,x,y,extend):
        ui = self.editor
        if not (0<=x<ui.e.w and 0<=y<ui.e.h) or ui.draft_blocks_navigation():
            return
        ui.canvas.focus_set()
        ui.sel = (x,y)
        if not extend:
            ui.anchor = ui.sel
        ui.refresh()
        self.selection()

    def selection(self):
        ui = self.editor
        for name,value in zip(("selectedCol","selectedRow","anchorCol","anchorRow"),(*ui.sel,*ui.anchor)):
            self.grid.setProperty(name,value)
        owners = self.owners(ui.sel)
        frames = {p["sequence"] for p in owners}
        frame = ui.e.frames[next(iter(frames))] if len(frames)==1 else None
        launch = preview_launch(self.tiles.get(ui.sel, EMPTY),ui.sel,frame,(ui.e.w,ui.e.h),ui.e.places)
        pos,direction = launch or ((-1,-1),None)
        self.grid.setProperty("launchX",pos[0])
        self.grid.setProperty("launchY",pos[1])
        self.grid.setProperty("launchHeading",ARROWS.get(direction,""))

    def owners(self,pos):
        e = self.editor.e
        x,y = pos
        return [p for p in e.project["playheads"] if (f:=e.frames[p["sequence"]]).x<=x<f.x+f.w and f.y<=y<f.y+f.h]

    def passage(self,pos):
        """The arrangement passage a cell belongs to, or None."""
        e = self.editor.e
        key = e,frozenset(e.places.items())
        if self.rows_engine!=key:
            self.rows, self.rows_engine = passages(e), key
        return next((p for p in self.rows.get(pos[1],()) if p["x"]<=pos[0]<p["end"]),None)

    def readers(self,pos):
        """The playheads whose instrument names a cell's notes."""
        owners = self.owners(pos)
        if not owners and (passage := self.passage(pos)):
            owners = [p for p in self.editor.e.project["playheads"] if p["id"]==passage["id"]]
        return owners

    def cell_colour(self,pos):
        passage = self.passage(pos)
        if passage:
            return part_colour(passage["id"])
        owners = self.owners(pos)
        return part_colour(owners[0]["id"]) if owners else "#82908d"

    def draw_overview(self,snapshot,new):
        e = self.editor.e
        old = {} if new else self.tiles
        changed = [p for p in old.keys()|snapshot.keys()
                   if (a:=old.get(p,EMPTY)) is not (b:=snapshot.get(p,EMPTY)) and a!=b]
        if changed or new:
            self.overview.paint(e,changed,snapshot,self.cell_colour,new)
            self.overview_revision += 1
            self.grid.setProperty("picture",f"image://score/{self.overview_revision}")

    def scales(self):
        """The scale of each row, read again when the grid changes."""
        e = self.editor.e
        key = e,e.grid_revision
        if self.scales_key!=key:
            self.row_scales, self.scales_key = row_scales(e), key
        return self.row_scales

    def tile(self,pos,node):
        """A cell's notation, with its part's colour and any playhead parked on it."""
        e = self.editor.e
        item = describe(e,pos,node,self.readers(pos) if node!=EMPTY else [],self.scales().get(pos[1]))
        passage = self.passage(pos)
        item["tint"] = part_colour(passage["id"]) if passage and node!=EMPTY else ""
        if item["kind"]=="stop":
            home = next((p for p in e.project["playheads"] if (p["x"],p["y"])==pos),None)
            if home:
                item.update(caption=home["sequence"],detail=home["instrument"],tint=part_colour(home["id"]))
        return item

    def row_titles(self):
        """Headings for rows that no arrangement passage names."""
        e = self.editor.e
        rows = {}
        for (x,y),node in sorted(self.tiles.items()):
            if node!=EMPTY and y not in self.rows:
                rows.setdefault(y,[]).append(node)
        titles = {}
        for y,ops in rows.items():
            starts = sum(p["y"]==y for p in e.project["playheads"])
            if starts>1:
                titles[str(y)] = ["Playheads",f"{starts} parts wait here"]
            elif not starts and all(n.op=="definition" for n in ops):
                titles[str(y)] = ["Named phrases" if all(n.args[1] is None for n in ops) else "Definitions",f"{len(ops)} defined"]
        return titles

    def first_written(self):
        """Where a score opens: its first cell, or its first arrangement passage if it is large."""
        if self.rows and self.editor.e.w*self.editor.e.h>4096:
            y = min(self.rows)
            return self.rows[y][0]["x"],y
        return min((p for p,node in self.tiles.items() if node!=EMPTY),key=lambda p:(p[1],p[0]),default=(0,0))

    def draw_grid(self, traces, future, positions):
        ui = self.editor
        e,t = ui.e,ui.t
        parts = e.project["playheads"]
        key = (e,e.w,e.h,tuple((p["id"],p["sequence"],p["instrument"],p["direction"],p["x"],p["y"],
                                 e.frames[p["sequence"]].w,e.frames[p["sequence"]].h,
                                 e.frames[p["sequence"]].x,e.frames[p["sequence"]].y) for p in parts),
               frozenset(e.places.items()),frozenset(self.scales().items()))
        tile = self.tile
        revision = e.grid_revision
        new = key!=self.grid_key
        if new or revision!=self.revision or future or self.had_future:
            snapshot = e.grid.copy()
            snapshot.update(future)
            self.passage((0,0))
            self.draw_overview(snapshot,new)
            if new:
                # Applying an edit rebuilds the engine. Stay where the user was looking.
                document = ui.path,e.w,e.h
                stay = document==self.document_path
                self.document_path = document
                self.tiles = snapshot
                cells = [] if e.w*e.h>4096 else [tile((x,y),snapshot.get((x,y),EMPTY)) for y in range(e.h) for x in range(e.w)]
                instruments = {p["id"]:p["instrument"] for p in parts}
                heads = [dict(id=h.id,title=h.sequence,instrument=instruments[h.id],x=h.x,y=h.y,direction=ARROWS[h.direction],
                              colour=part_colour(h.id),ink=ink(part_colour(h.id))) for h in e.heads.values()]
                self.grid.setProperty("titles",self.row_titles())
                self.grid.document(e.w,e.h,cells,heads,stay,*self.first_written())
                self.grid.setProperty("passages",{str(y):[dict(p,colour=part_colour(p["id"]),ink=ink(part_colour(p["id"])))
                                                          for p in row] for y,row in self.rows.items()})
                self.grid_key = key
                self.last_tracks = None
            elif e.w*e.h<=4096:
                changes = [tile(p,snapshot.get(p,EMPTY)) for p in self.tiles.keys()|snapshot.keys()
                           if self.tiles.get(p,EMPTY)!=snapshot.get(p,EMPTY)]
                if changes:
                    self.grid.patch(changes)
            self.tiles = snapshot
            if e.w*e.h>4096:
                self.sparse_revision += 1
                self.grid.updateViewport()
            self.revision = revision
            self.had_future = bool(future)
        self.selection()
        tracks = {i:[] for i in e.heads}
        def point(i,beat,x,y,direction,flow):
            tracks[i].append([float(beat),x,y,ARROWS[direction],float(flow.start) if flow else -1])
        for beat,i,tag,data in reversed(traces):
            if float(beat)<t.audible-8:
                break
            if tag=="visit" and i in tracks:
                point(i,beat,*data[:3],data[3] if len(data)>3 else None)
        for h in e.heads.values():
            tracks[h.id].reverse()
            if h.status=="running":
                point(h.id,h.due,h.x,h.y,h.direction,h.flow_returns[-1] if h.flow_returns else None)
        if tracks!=self.last_tracks:
            self.grid.setProperty("tracks",list(tracks.values()))
            self.last_tracks = tracks
        self.grid.setProperty("showFlows",ui.show_flows.get())
        self.grid.clock(t.audible,float(e.tempo),t.playing and not t.count_number)
        if ui.follow.get() and ui.selected.get():
            i = int(ui.selected.get())
            if i in positions:
                self.grid.follow(*positions[i])

    @Slot(float,float,float,float,float,float)
    def visibleTiles(self,left,top,right,bottom,cell_width,cell_height):
        # At overview scale bound the delegates by screen area, including on
        # million-cell scores. The editor still selects exact world coordinates.
        import math
        ui=self.editor
        bounds=(max(0,int(left)),max(0,int(top)),min(ui.e.w,math.ceil(right)),min(ui.e.h,math.ceil(bottom)))
        step_x=max(1, math.ceil(9/max(.00001,cell_width)))
        step_y=max(1, math.ceil(9/max(.00001,cell_height)))
        key=(self.sparse_revision,bounds,step_x,step_y)
        if self.viewport==key:
            return
        self.viewport=key
        x0,y0,x1,y1=bounds
        if (x1-x0)*(y1-y0)<len(self.tiles):
            nodes=(((x,y),self.tiles.get((x,y),EMPTY)) for y in range(y0,y1) for x in range(x0,x1))
        else:
            nodes=self.tiles.items()
        used=set()
        items=[]
        named=set(ui.e.places.values())
        for (x,y),node in nodes:
            bucket=x//step_x,y//step_y
            if node==EMPTY and (x,y) not in named or bucket in used or not (x0<=x<x1 and y0<=y<y1):
                continue
            used.add(bucket)
            items.append(self.tile((x,y),node))
        self.grid.replaceTiles(items)

    @Slot(int,int,bool)
    def section(self,index,part,toggle):
        self.enqueue(self.select_section,index,part,toggle)

    def select_section(self,index,part,toggle):
        ui = self.editor
        view = ui.arrangement
        if not ui.e.song or not 0<=index<len(ui.e.song.names):
            return
        part = part if part in ui.e.heads else None
        if view.blocks(index, part):
            return
        view.chart.focus_set()
        view.index = index
        view.part = part
        if toggle and view.part is not None:
            ui.guard(lambda:view.toggle(part))
        view.invalidate()
        view.draw()

    @Slot(int,int)
    def editSection(self,index,part):
        self.enqueue(self.edit_entry,index,part)

    def edit_entry(self,index,part):
        self.select_section(index,part,False)
        ui = self.editor
        if (ui.arrangement.index,ui.arrangement.part)!=(index,part if part>=0 else None):
            return  # Unapplied code is holding the selection.
        action = ui.arrangement.edit_cell if part>=0 else ui.arrangement.edit_section
        ui.root.after_idle(lambda:ui.guard(action))

    @Slot(float,float)
    def zoomSong(self,factor,x):
        self.enqueue(self.zoom_song,factor,x)

    def zoom_song(self,factor,x):
        chart = self.editor.arrangement.chart
        self.editor.arrangement.zoom_at(factor,max(0,x-chart.winfo_x()))

    @Slot(float,float)
    def pan(self,dx,dy):
        self.enqueue(self.scroll_song,dx,dy)

    def scroll_song(self,dx,dy):
        view = self.editor.arrangement
        if not self.editor.e.song:
            return
        total = view.edges[-1]+1
        height = view.ruler+2+view.lane*len(view.parts)
        view.chart.xview_moveto(view.chart.xview()[0]+dx/total)
        view.scroll_rows("moveto",view.chart.yview()[0]+dy/height)

    def draw_song(self,view):
        ui = self.editor
        e,t = ui.e,ui.t
        key = (e,tuple((p["id"],p["sequence"],p["instrument"],p["direction"]) for p in e.project["playheads"]))
        if key!=self.song_key:
            from ..arranger import entry_caption
            parts = e.project["playheads"]
            lanes = [dict(id=p["id"],name=p["sequence"] if p["sequence"]!="main" else p["instrument"],
                          arrow=ARROWS[p["direction"]],colour=part_colour(p["id"]),ink=ink(part_colour(p["id"]))) for p in parts]
            sections = []
            if e.song:
                data = e.project["song"]
                for i,name in enumerate(e.song.names):
                    cells=[]
                    for p in parts:
                        k=str(p["id"])
                        override=data["timeline"][i].get("overrides",{}).get(k)
                        on=override["enabled"] if override else p["id"] in e.song.scenes[name]
                        text=override["source"] if override else data.get("entryCells",{}).get(name,{}).get(k,"")
                        cells.append(dict(on=on,override=override is not None,label=entry_caption(text)))
                    start,end=e.song.starts[i:i+2]
                    sections.append(dict(name=name,bar=str(1+start/e.song.meter),start=float(start),end=float(end),cells=cells))
            self.song.setProperty("sections",[])
            self.song.setProperty("parts",lanes)
            self.song.setProperty("sections",sections)
            self.song_key=key
        for name,value in (("ruler",view.ruler),("lane",view.lane),("beatScale",getattr(view,"scale",1)),("choice",view.index),
                           ("partId",view.part if view.part is not None else -1),
                           ("gutter",view.chart.winfo_x()-1),("panX",view.chart.canvasx(0)),
                           ("panY",view.chart.canvasy(0)),("limit",float(e.song.end) if e.song else 0)):
            self.song.setProperty(name,value)
        self.song.clock(t.audible,float(e.tempo),t.playing and not t.count_number)
