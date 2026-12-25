import tkinter as tk
from tkinter import ttk

from .syntax import functions, methods, read_only_names, token


class CodeBox(tk.Text):
    """A text box that colours boustro instructions."""

    def __init__(self, parent, **options):
        super().__init__(parent, font=("Menlo", 12), padx=7, pady=6, undo=True, foreground="#203642",
                         background="#fafcfd", insertbackground="#203642", **options)
        for tag, color in (("command", "#005b74"), ("literal", "#784083"), ("number", "#a0441b")):
            self.tag_configure(tag, foreground=color)
        self.tag_raise("sel")

    def text(self):
        return self.get("1.0", "end-1c")

    def colour(self):
        text = self.text()
        for tag in ("command", "literal", "number"):
            self.tag_remove(tag, "1.0", "end")
        if len(text) > 8192:
            return
        for match in token.finditer(text):
            word = match[0]
            if word in functions or word in methods or word == "steps":
                tag = "command"
            elif word in read_only_names or word.startswith(('"', "\\")):
                tag = "literal"
            elif word[0].isdigit() or (word.startswith(".") and len(word) > 1):
                tag = "number"
            else:
                continue
            self.tag_add(tag, f"1.0+{match.start()}c", f"1.0+{match.end()}c")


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
