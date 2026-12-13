"""External OSC destination and message editor."""
import tkinter as tk
from tkinter import simpledialog, ttk

from .osc_output import DEFAULTS, FIELDS, Route, validate


class OSCDialog(simpledialog.Dialog):
    def __init__(self, parent, destination, routes, output):
        self.destination = destination
        self.routes = routes
        self.output = output
        super().__init__(parent, "External OSC Output")

    def body(self, frame):
        self.enabled = tk.BooleanVar(value=self.output is not None)
        self.host = tk.StringVar(value=self.destination[0])
        self.port = tk.StringVar(value=str(self.destination[1]))
        top = ttk.Frame(frame)
        top.grid(row=0, columnspan=3, sticky="w", pady=(4,12))
        ttk.Checkbutton(top, text="Send external OSC", variable=self.enabled).pack(side="left")
        ttk.Label(top, text="Host").pack(side="left", padx=(16,4))
        first = ttk.Entry(top, textvariable=self.host, width=23)
        first.pack(side="left")
        ttk.Label(top, text="UDP port").pack(side="left", padx=(12,4))
        ttk.Entry(top, textvariable=self.port, width=7).pack(side="left")
        for col, title in enumerate(("Send event", "OSC address", "Arguments in wire order")):
            ttk.Label(frame,text=title).grid(row=1,column=col,sticky="w")
        self.rows = {}
        self.help = tk.StringVar()
        self.error = tk.StringVar()
        for i,(kind,route) in enumerate(self.routes.items(),2):
            active = tk.BooleanVar(value=route.enabled)
            path = tk.StringVar(value=route.address)
            args = tk.StringVar(value=route.arguments)
            self.rows[kind] = active,path,args
            ttk.Checkbutton(frame,text=kind.replace("_"," ").title(),variable=active).grid(row=i,column=0,sticky="w")
            for col,(var,width) in enumerate(((path,23),(args,45)),1):
                entry=ttk.Entry(frame,textvariable=var,width=width)
                entry.grid(row=i,column=col,padx=3,pady=2,sticky="ew")
                entry.bind("<FocusIn>", lambda _, k=kind:self.show_fields(k))
        self.show_fields("note")
        ttk.Label(frame,textvariable=self.help,wraplength=560).grid(row=len(self.rows)+2,columnspan=3,sticky="w",pady=6)
        ttk.Button(frame,text="Restore standard routes",command=self.defaults).grid(row=len(self.rows)+3,columnspan=2,sticky="w")
        if self.output:
            ttk.Label(frame,text=f"Dropped messages: {self.output.dropped}").grid(row=len(self.rows)+3,column=2,sticky="e")
        ttk.Label(frame,textvariable=self.error,foreground="#a52828").grid(row=len(self.rows)+4,columnspan=3,sticky="w")
        return first

    def show_fields(self,kind):
        names = "  ".join(FIELDS[kind]) or "(no arguments)"
        if kind == "note":
            names += "  param:<control>"
        self.help.set(f"{kind.replace('_',' ').title()} fields: {names}")

    def defaults(self):
        for kind,(active,path,args) in self.rows.items():
            route = DEFAULTS[kind]
            active.set(route.enabled)
            path.set(route.address)
            args.set(route.arguments)

    def validate(self):
        try:
            destination = self.host.get().strip(), int(self.port.get())
            routes = {k:Route(path.get().strip()," ".join(args.get().split()),active.get())
                      for k,(active,path,args) in self.rows.items()}
            validate(*destination,routes)
        except ValueError as exc:
            self.error.set(str(exc))
            return False
        self.result = self.enabled.get(), destination, routes
        return True
