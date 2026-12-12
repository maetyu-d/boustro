import tkinter as tk
from tkinter import ttk


class Panel(tk.Frame):
    """A titled workspace with a persistent outline and a native control surface."""

    def __init__(self, parent, title, *, inspector=False, padding=0):
        super().__init__(parent, background="#c1cdce", padx=1, pady=1)
        colour = "#e5eaef" if inspector else "#e0eeeb"
        self.header = tk.Frame(self, background=colour)
        self.header.pack(fill="x")
        self.heading = tk.Label(
            self.header, text=title, anchor="w", padx=8, pady=3,
            background=colour,
            foreground="#263d43", font="TkHeadingFont",
        )
        self.heading.pack(side="left", fill="x", expand=True)
        self.body = ttk.Frame(self, padding=padding)
        self.body.pack(fill="both", expand=True)
