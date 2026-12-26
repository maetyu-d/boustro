"""A small meter for how close the sound server is to missing its deadline."""

import time
import tkinter as tk
from tkinter import ttk

WIDTH, HEIGHT = 54, 8
NARROW = 900
CALM, BUSY, OVER = "#2f8f6b", "#c98a12", "#c8322b"
HOLD = 3.0  # Seconds an overload stays on the meter, so a short one can be seen.


def reading(load, overloaded_at, now):
    """Fraction to fill, caption and colour for the server's latest load."""
    if load is None:
        return 0.0, "Load –", CALM
    peak = max(0.0, load[1])
    over = peak >= 100 or (overloaded_at is not None and now - overloaded_at < HOLD)
    colour = OVER if over else BUSY if peak >= 70 else CALM
    return min(1.0, 1.0 if over else peak / 100), "Overload" if over else f"Load {round(peak)}%", colour


class LoadMeter(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.caption = ttk.Label(self, width=9, anchor="w")
        self.track = tk.Canvas(self, width=WIDTH, height=HEIGHT, highlightthickness=0, background="#d4dddd")
        self.fill = self.track.create_rectangle(0, 0, 0, HEIGHT, width=0)
        self.track.pack(side="left", padx=(0, 6))
        self.caption.pack(side="left")
        parent.bind("<Configure>", self.fit, add="+")
        self.shown = None
        self.show(None)

    def fit(self, event):
        """In a narrow window the caption alone leaves room for the song position."""
        if event.width < NARROW:
            self.track.pack_forget()
        elif not self.track.winfo_manager():
            self.track.pack(side="left", padx=(0, 6), before=self.caption)

    def show(self, server):
        state = (reading(server.load, server.overloaded_at, time.monotonic())
                 if server is not None else reading(None, None, 0))
        if state != self.shown:
            self.shown = state
            fraction, text, colour = state
            self.track.coords(self.fill, 0, 0, round(WIDTH * fraction), HEIGHT)
            self.track.itemconfigure(self.fill, fill=colour)
            self.caption.configure(text=text)
