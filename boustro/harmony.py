"""Named scales with zero-based degrees and MIDI roots."""
import re
from .syntax import require, suggest
from .material import integer

SCALES = {
    "major": (0,2,4,5,7,9,11),
    "dorian": (0,2,3,5,7,9,10),
    "phrygian": (0,1,3,5,7,8,10),
    "lydian": (0,2,4,6,7,9,11),
    "mixolydian": (0,2,4,5,7,9,10),
    "minor": (0,2,3,5,7,8,10),
    "locrian": (0,1,3,5,6,8,10),
    "harmonicMinor": (0,2,3,5,7,8,11),
    "melodicMinor": (0,2,3,5,7,9,11),
    "majorPentatonic": (0,2,4,7,9),
    "minorPentatonic": (0,3,5,7,10),
    "wholeTone": (0,2,4,6,8,10),
    "octatonic": (0,1,3,4,6,7,9,10),
    "chromatic": tuple(range(12)),
}
SCALES.update(ionian=SCALES["major"], aeolian=SCALES["minor"], naturalMinor=SCALES["minor"])


def tuning(root, mode):
    require(isinstance(mode, str) and mode in SCALES, lambda: f"There's no scale called {mode}" + suggest(mode, SCALES))
    if isinstance(root, str):
        match = re.fullmatch(r"([A-G])([sb#]?)(-?\d)", root)
        require(match, "expected a MIDI root or pitch such as D3")
        letter, accidental, octave = match.groups()
        root = 12 * (int(octave) + 1) + "C D EF G A B".index(letter)
        root += {"":0, "s":1, "#":1, "b":-1}[accidental]
    require(0 <= integer(root) <= 127, "root outside MIDI range")
    return integer(root), str(mode)


def pitch(scale, degree):
    root, mode = scale
    steps = SCALES[mode]
    octave, index = divmod(integer(degree), len(steps))
    return root + octave * 12 + steps[index]


def stack(degree, voices):
    require(1 <= integer(voices) <= 16, "expected 1 to 16 chord voices")
    return tuple(integer(degree) + 2*i for i in range(int(voices)))


VOICING = ("voices", "inversion", "spread", "drop", "voiceLead", "common")


def validate_voicing(options, dynamic_count=False):
    count = integer(options.get("voices", 3))
    require(1 <= count <= 16, "expected 1 to 16 chord voices")
    require(abs(integer(options.get("inversion", 0))) <= 128, "inversion must be between -128 and 128")
    require(0 <= integer(options.get("spread", 0)) <= 8, "spread must be 0 to 8 octaves")
    require(type(options.get("voiceLead", False)) is bool, "voiceLead expects true or false")
    require(type(options.get("common",False)) is bool, "common expects true or false")
    drop = options.get("drop", ())
    drops = drop if isinstance(drop, tuple) else (drop,)
    require(len(drops) <= 16 and all(1 <= integer(i) <= (16 if dynamic_count else count) for i in drops),
            "drop counts voices from the top, starting at 1")
    require(len(set(drops)) == len(drops), "duplicate drop voice")
    return drops


def voicing(scale, degree, options, previous, shift, tones=None):
    drops = validate_voicing(options)
    notes = tones or list(stack(degree, options.get("voices", 3)))
    octave = len(SCALES[scale[1]])
    inversion = int(options.get("inversion", 0))
    spread = int(options.get("spread", 0))
    count = len(notes)

    def rotate(direction):
        index = 0 if direction > 0 else -1
        notes[index] += direction * octave
        notes.sort()

    for _ in range(abs(inversion)):
        rotate(1 if inversion > 0 else -1)

    def shape():
        result = [d + octave * (spread*i // max(1, count-1)) for i, d in enumerate(notes)]
        for position in drops:
            result[-int(position)] -= octave
        return tuple(sorted(result))

    if not previous or not (options.get("voiceLead") or options.get("common")):
        return shape()

    # For a fixed inversion the median distance minimises total absolute motion.
    # Check both neighbouring octave placements, including the written register on ties.
    best = None
    for turn in range(1 if "inversion" in options else count):
        candidate = shape()
        distances = sorted(old - pitch(scale, d) - shift for old, d in zip(previous, candidate))
        lower = distances[(len(distances)-1)//2] // 12
        upper = distances[len(distances)//2] // 12
        for octaves in (lower, lower+1, upper, upper+1, 0):
            moves = [abs(delta - 12*octaves) for delta in distances]
            retained = 0
            if options.get("common"):
                retained = len(set(previous) & {pitch(scale,d)+shift+12*octaves for d in candidate})
            rank = (-retained,sum(moves), max(moves), abs(octaves), turn)
            if best is None or rank < best[0]:
                best = rank, tuple(d + octave*octaves for d in candidate)
        rotate(1)
    return best[1]


def functional(scale, label):
    """Return chromatic offsets relative to the current tonic."""
    match = re.fullmatch(r"(b|s|#)?(VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(maj|Minor|min|dim|aug|sus2|sus4)?(7|9|11|13)?(b5|s5|b9|s9|s11|b13)?(?:of([IViv]+))?", label)
    require(match, "unknown chord function")
    accidental, roman, quality, extension, alteration, target = match.groups()
    degrees = ("I","II","III","IV","V","VI","VII")
    require(len(SCALES[scale[1]]) == 7,"Roman chords need a seven-note scale")
    root = pitch(scale,degrees.index(roman.upper())) - scale[0]
    if target:
        require(target.upper() in degrees, "unknown secondary target")
        root = (pitch(scale,degrees.index(target.upper())) - scale[0]
                + SCALES["major"][degrees.index(roman.upper())]) % 12
    root += {None:0,"b":-1,"s":1,"#":1}[accidental]
    quality = quality or ("min" if roman.islower() else "major")
    third,fifth = {"major":(4,7),"maj":(4,7),"Minor":(3,7),"min":(3,7),
                   "dim":(3,6),"aug":(4,8),"sus2":(2,7),"sus4":(5,7)}[quality]
    seventh = 11 if quality=="maj" else 9 if quality=="dim" else 10
    intervals = [0,third,fifth,seventh,14,17,21]
    intervals = intervals[:(int(extension or 5)+1)//2]
    if alteration:
        index = (int(alteration[1:])-1)//2
        require(index<len(intervals),"alteration needs an existing chord member")
        intervals[index] += 1 if alteration[0]=="s" else -1
    return [root+i for i in intervals]


def nearest(midi, scale, label):
    """Nearest chord member, breaking ties downwards."""
    tones = functional(scale,label)
    candidates = []
    for tone in tones:
        base = scale[0] + tone
        lower = base + 12*((midi-base)//12)
        candidates.extend((lower,lower+12))
    return min(candidates,key=lambda x:(abs(x-midi),x))
