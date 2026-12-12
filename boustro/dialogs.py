"""Compact labelled forms for editor commands."""

import tkinter as tk
from tkinter import ttk, simpledialog


class Fields(simpledialog.Dialog):
    def __init__(self, parent, title, fields):
        self.fields = fields
        self.variables = {}
        super().__init__(parent, title)

    def body(self, frame):
        first = None
        for row, (label, default, choices) in enumerate(self.fields):
            ttk.Label(frame, text=label).grid(
                row=row, column=0, sticky="w", padx=5, pady=4
            )
            var = tk.StringVar(value=str(default))
            self.variables[label] = var
            widget = (
                ttk.Combobox(frame, textvariable=var, values=choices, state="readonly")
                if choices
                else ttk.Entry(frame, textvariable=var)
            )
            widget.grid(row=row, column=1, sticky="ew", padx=5, pady=4)
            first = first or widget
        return first

    def apply(self):
        self.result = {
            label: var.get().strip() for label, var in self.variables.items()
        }


def fields(parent, title, *rows):
    return Fields(parent, title, rows).result


def show_phrase_events(parent, phrase):
    window = tk.Toplevel(parent)
    window.title("Captured phrase events")
    window.transient(parent)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)
    strokes = phrase.strokes()
    ttk.Label(window, text=f"{phrase.w * phrase.span} beats · {len(strokes)} events").grid(
        row=0, column=0, sticky="w", padx=10, pady=8
    )
    columns = ("Offset (beats)", "Row", "Instrument", "Degree", "Hold (beats)", "Accent", "Amp")
    table = ttk.Treeview(window, columns=columns, show="headings", height=min(18, max(4, len(strokes))))
    for column in columns:
        table.heading(column, text=column)
        table.column(column, width=115 if column == "Instrument" else 90, anchor="center")
    for offset, row, event in strokes:
        params = dict(event.controls)
        accent = f"{float(params['accent']):.4g}" if "accent" in params else "—"
        amp = f"{float(params['amp']):.4g}" if "amp" in params else "—"
        pitch = str(event.degree)
        if event.semitones:
            pitch += f" ({'+' if event.semitones > 0 else ''}{event.semitones} st)"
        table.insert("", "end", values=(str(offset), row, event.binding, pitch,
                                        str(event.hold), accent, amp))
    scroll = ttk.Scrollbar(window, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.grid(row=1, column=0, sticky="nsew")
    scroll.grid(row=1, column=1, sticky="ns")
    ttk.Button(window, text="Close", command=window.destroy).grid(row=2, column=0, sticky="e", padx=8, pady=8)
    window.bind("<Escape>", lambda event: window.destroy())
