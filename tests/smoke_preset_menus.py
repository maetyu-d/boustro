"""Check every factory preset menu route and the actual browser selection on macOS."""
import sys
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.editor import Editor
from boustro.files import EXAMPLES
from boustro.instruments import standard_banks
from boustro.voice_browser import VoiceBrowser

root = tk.Tk()
ui = Editor(root, EXAMPLES / "first-steps.json")
bar = root.nametowidget(root.cget("menu"))
instruments = root.nametowidget(bar.entrycget("Instruments", "menu"))
try:
    for family, bank in standard_banks(EXAMPLES).items():
        presets = root.nametowidget(instruments.entrycget(f"{family} presets", "menu"))
        with patch("boustro.editor.VoiceBrowser") as browse:
            for index in range(presets.index("end") + 1):
                presets.invoke(index)
            routes = [call.kwargs["preset"] for call in browse.call_args_list]
            assert routes == [(family, key) for key in sorted(bank, key=str.casefold)], routes

    selected = []
    def inspect():
        browser = next(w for w in root.winfo_children() if isinstance(w, VoiceBrowser))
        try:
            row, = browser.listing.selection()
            selected.extend(browser.listing.item(row, "values"))
        finally:
            browser.cancel()

    root.after(100, inspect)
    galdr = root.nametowidget(instruments.entrycget("Galdr presets", "menu"))
    galdr.invoke("Court Of Icicles")
    assert selected == ["Galdr", "galdrCourtOfIcicles"], selected
finally:
    root.destroy()
print("All factory preset routes and the selected browser voice passed.")
