import tkinter as tk
from tkinter import ttk


class Panel(tk.Frame):
    """A titled workspace with a persistent outline and a native control surface."""

    def __init__(self, parent, title, *, inspector=False, padding=0):
        super().__init__(parent, background="#cbd4d5", padx=1, pady=1)
        colour = "#edf0f3" if inspector else "#e7efed"
        self.header = tk.Frame(self, background=colour)
        self.header.pack(fill="x")
        self.heading = tk.Label(
            self.header, text=title, anchor="w", padx=10, pady=5,
            background=colour,
            foreground="#263d43", font=("Helvetica Neue", -12, "bold"),
        )
        self.heading.pack(side="left", fill="x", expand=True)
        self.body = ttk.Frame(self, padding=padding)
        self.body.pack(fill="both", expand=True)
