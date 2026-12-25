"""One ordered catalogue for the example menus, app bundle and test runners."""
from typing import NamedTuple


class Example(NamedTuple):
    label: str
    path: str
    view: str = "arrangement"


def study(label, filename, view="grid"):
    return Example(label + " · 4 bars", "showcases/" + filename, view)


# Keep the original paths so relative SynthDef references and saved links still work.
GROUPS = (
    ("Start here", (
        Example("01  First Steps · Notes and rests", "first-steps.json", "grid"),
        Example("02  Afterglow · Chords and holds", "overlap.json", "grid"),
        Example("03  Drum Duet · Playheads and ratchets", "drum-duet.json", "grid"),
        Example("04  Writing in Circles · A self-editing grid", "melody.json", "grid"),
        Example("05  Acid Circuit · Accents and slides", "acid-techno.json", "grid"),
    )),
    ("Rhythm and patterns", (
        study("Late Train · Swing", "study-02-late-train.json", "arrangement"),
        study("Turning Five · Pattern cycles", "study-03-turning-five.json", "arrangement"),
        study("Loaded Dice · Probability", "study-10-loaded-dice.json"),
    )),
    ("Harmony and interaction", (
        study("Side Street · Chord functions", "study-05-side-street.json"),
        study("Answer Line · Playhead responses", "study-06-answer-line.json", "arrangement"),
        Example("Copper Return · Phrase Answers", "copper-return-phrase-answers.json"),
    )),
    ("Routing and flows", (
        Example("Trapdoor · Names, jumps and choices", "showcases/trapdoor.json", "grid"),
        Example("Switchback · Four-direction routing", "switchback.json", "grid"),
        Example("Timed Flows · Launch and return", "showcases/timed-flows.json", "grid"),
        Example("Compass Rose · Four-way flows", "showcases/compass-rose.json", "flows"),
        Example("Borrowed Seconds · Variable-speed flow", "showcases/borrowed-seconds.json", "flows"),
        study("Crossroads · Paths and branches", "study-07-crossroads.json"),
    )),
    ("Sampling", (
        Example("Three Speeds · Grid sampler", "showcases/three-speeds.json", "grid"),
        Example("Loose Hinge · Decimal tape speeds", "showcases/loose-hinge.json", "grid"),
        study("Splice · Slicing and reversal", "study-01-splice.json"),
    )),
    ("Modulation and effects", (
        study("Slow Glass · Filter modulation", "study-04-slow-glass.json"),
        Example("First Reverb · Dry and wet", "showcases/first-reverb.json", "grid"),
        Example("Vacancy Light · Hall comparison", "showcases/vacancy-light-halls.json"),
    )),
    ("Arrangement and composition", (
        Example("Acid Song · Arranging sections", "acid-song.json"),
        study("Second Story · Section development", "study-08-second-story.json", "arrangement"),
        study("One Bell · Reusable functions", "study-09-one-bell.json"),
        Example("Glass Relay · Combined techniques", "showcases/glass-relay.json"),
        Example("Copper Return · Capture and variation", "copper-return.json"),
    )),
    ("Full pieces", (
        Example("Bell Siphon", "showcases/bell-siphon.json"),
        Example("Black Tie Optional", "showcases/black-tie-optional.json"),
        Example("Borrowed Light", "showcases/borrowed-light.json"),
        Example("Carbon Pawl", "showcases/carbon-pawl.json"),
        Example("Cover Charge", "showcases/cover-charge.json"),
        Example("False Landing", "showcases/false-landing.json"),
        Example("Rooms Left Lit", "showcases/rooms-left-lit.json"),
        Example("Shear Register", "shear-register.json"),
        Example("Slip Casting", "showcases/slip-casting.json"),
        Example("Soundings Under Glass", "showcases/soundings-under-glass.json"),
        Example("The Kite String", "showcases/the-kite-string.json"),
        Example("The Sticking Point", "showcases/the-sticking-point.json"),
        Example("Vacancy Light", "showcases/vacancy-light.json"),
        Example("Vinegar Engine", "showcases/vinegar-engine.json"),
    )),
)

# Existing callers use separate lists for the two physical directories.
BUNDLED = tuple(example for _, group in GROUPS for example in group)
DEMOS = tuple((e.label, e.path) for e in BUNDLED if "/" not in e.path)
SHOWCASES = tuple((e.label, e.path.split("/", 1)[1]) for e in BUNDLED if "/" in e.path)
LANGUAGE_STUDIES = tuple(sorted(
    ((label, filename) for label, filename in SHOWCASES if filename.startswith("study-")),
    key=lambda item: item[1],
))
