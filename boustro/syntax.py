"""Immutable syntax trees. No host-language evaluation."""

import difflib
import json
import re
from fractions import Fraction as F
from typing import NamedTuple


class Error(ValueError):
    pass


def require(ok, message):
    """Stop with this message, or with one made by a function if it takes work to build."""
    if not ok:
        raise Error(message() if callable(message) else message)


def suggest(name, known):
    """A closing hint for a misspelled name, or nothing."""
    known = {str(k).lower(): str(k) for k in known}
    close = difflib.get_close_matches(str(name).lower(), known, 1, 0.7)
    return f". Did you mean {known[close[0]]}?" if close else ""


class Node(NamedTuple):
    op: str
    args: tuple = ()


def node(op, *args):
    return Node(op, args)


ops = ["||", "&&", "|", "^", "&", "== !=", "< > <= >=", "<< >>", "+ -", "* / %"]
rank = {op: i + 1 for i, group in enumerate(ops) for op in group.split()}
token = re.compile(
    r'\s+|"(?:\\.|[^"\\])*"|\\?[A-Za-z_]\w*|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|<<|>>|<=|>=|==|!=|&&|\|\||[(){}\[\],;.:=+*/%<>!~&^|\-]',
    re.ASCII,
)
ident = re.compile(r"[A-Za-z_]\w*\Z", re.ASCII)
directions = (">", "<", "^", "v")
reserved_places = frozenset("left right up down v def steps _".split())
section_clocks = frozenset(("sectionBeat", "sectionLength", "sectionProgress"))
MAX_CELL_TOKENS = 512
MAX_PHRASE_TOKENS = 4096
MAX_PHRASE_EVENTS = 1024
flow_clocks = frozenset(("flowStep", "flowProgress"))
read_only_names = section_clocks | flow_clocks | {"beat", "t", "world", "here", "true", "false"}
effects = set("section evolve splitFlow when follow playWhenSilent mod modulate unmod groove useGroove harmony followHarmony scale chord recordAudio replayAudio chop note emit wait rest use set ramp gain send spectral vocode fx rampCounter resetCounter cancelReset turn jump branch if flow stop place play replace transpose mask".split())
methods = {"reharmonise","next","reverse","rotate","shuffle","palindrome","stutter","every"} | set(
    "cell region offset instruction get set replace transpose duplicate sliceX sliceY interleaveX interleaveY mirror repeat randomise sustain follow with without".split()
)
functions = effects - {"replace"} | {"last","density","silent","attract","choose","walk","markov","sine","triangle","smoothRandom","pattern", "rand", "cell", "region", "capture", "phrase"}


def unreadable(s, at):
    if s[at] == '"':
        return 'This text is missing its closing "'
    if s[at] == "\\":
        return "A name must follow \\, as in \\down"
    return f"boustro doesn't use the character {s[at]}"


class Parser:
    def __init__(self, s, custom=()):
        self.custom = custom
        require(len(s) <= 8192, "cell too long")
        self.ts = []
        end = 0
        for m in token.finditer(s):
            require(m.start() == end, lambda: unreadable(s, end))
            end = m.end()
            if not m[0].isspace():
                self.ts.append(m[0])
        phrase = any(pair in (("phrase", "("), ("steps", "(")) for pair in zip(self.ts, self.ts[1:]))
        require(end == len(s), lambda: unreadable(s, end))
        require(len(self.ts) <= (MAX_PHRASE_TOKENS if phrase else MAX_CELL_TOKENS),
                "invalid or oversized cell")
        self.ts += ["", ""]
        self.i = 0

    def peek(self, n=0):
        return self.ts[self.i + n]

    def take(self):
        t = self.peek()
        require(t, "Something is missing at the end of the cell")
        self.i += 1
        return t

    def eat(self, t):
        if self.peek() == t:
            self.i += 1
            return True
        return False

    def need(self, t):
        if self.eat(t):
            return
        found = self.peek()
        raise Error(f"Expected {t} before {found}" if found else f"A closing {t} is missing" if t in ")]}"
                    else f"Expected {t} at the end")

    def separator(self, end, name):
        """Read the comma between two values, or explain what is there instead."""
        if self.eat(","):
            return
        found, last = self.peek(), self.ts[self.i - 1]
        opening = name + "(" if end == ")" else "The list"
        if not found or found in ")]}" or found == ";":
            raise Error(f"{opening} is missing its closing {end}")
        if found == "=":
            raise Error(f"Use == to compare two values, or a colon for a setting, as in {last}: 1"
                        if ident.fullmatch(last) else "Use == to compare two values")
        if ident.fullmatch(last) and last not in ("true", "false") and not ident.fullmatch(found):
            raise Error(f"Write a colon after {last}, as in {last}: {found}")
        raise Error(f"Add a comma before {found}")

    def args(self, end, name=""):
        out = []
        names = set()
        if not self.eat(end):
            while True:
                key = ""
                if ident.fullmatch(self.peek()) and self.peek(1) == ":":
                    key = self.take()
                    self.take()
                    require(key not in names, f"{key} is given twice")
                    names.add(key)
                else:
                    require(not names, lambda: "A value without a name must come before named ones such as " +
                            next(k for k, _ in reversed(out) if k) + ":")
                out.append((key, self.expr()))
                if self.eat(end):
                    break
                self.separator(end, name)
        return tuple(out)

    def phrase_event(self, usage, *, pitch=True):
        """Read [beat, pitch, name: value] after its opening bracket."""
        fields = self.args("]")
        count = next((i for i, (k, _) in enumerate(fields) if k), len(fields))
        require(count == 2 or count == 1 and not pitch and len(fields) > 1, usage)
        for key, _ in fields:
            require(key not in ("at", "degree"), f"{key} belongs at the start of a phrase event")
            require(key not in ("beats", "column"), "beats and column belong to the whole phrase")
        return tuple(zip(("at", "degree"), (v for _, v in fields[:count]))) + fields[count:]

    def phrase_changes(self, method):
        """Read the events of with(...) or the beats of without(...)."""
        if method == "without":
            beats = self.args(")")
            require(beats and not any(k for k, _ in beats), "write the beats to drop, such as without(4, 6)")
            return tuple(v for _, v in beats)
        events = []
        usage = "write changes as [beat, pitch] or [beat, name: value]"
        while not self.eat(")"):
            if events:
                self.need(",")
            require(self.eat("["), usage)
            events.append(self.phrase_event(usage, pitch=False))
        require(events, usage)
        return tuple(events)

    def phrase(self):
        """Read events and shared parameters after phrase(."""
        events, options = [], []
        while not self.eat(")"):
            if events or options:
                self.need(",")
            if self.eat("["):
                require(not options, "phrase events come before beats and shared parameters")
                events.append(self.phrase_event("write phrase events as [beat, pitch, name: value]"))
                require(len(events) <= MAX_PHRASE_EVENTS, f"a phrase holds at most {MAX_PHRASE_EVENTS} events")
            else:
                key = self.take()
                require(ident.fullmatch(key) and self.eat(":"),
                        "write phrase events as [beat, pitch, name: value]")
                require(key not in dict(options), "duplicate " + key)
                require(key not in ("at", "degree"), f"{key} belongs at the start of a phrase event")
                options.append((key, self.expr()))
        require("beats" in dict(options), "phrase needs a length, such as beats:4")
        return node("phrase", tuple(events), tuple(options))

    def steps(self):
        """Read pitches, a step length and parameters after steps(."""
        usage = "write steps as steps([pitch, _, pitch], step: 1/2)"

        def items(name):
            values = []
            while not self.eat("]"):
                if values:
                    self.need(",")
                value = self.expr()
                values.append(None if value == node("id", "_") else value)
            require(values, f"{name} needs at least one value")
            return tuple(values)

        require(self.eat("["), usage)
        pitches = items("steps")
        options = {}
        while not self.eat(")"):
            self.need(",")
            key = self.take()
            require(ident.fullmatch(key) and self.eat(":"), usage)
            require(key not in options, "duplicate " + key)
            require(key not in ("at", "degree"), f"{key} does not belong in steps")
            require(key != "beats", "steps sets its own length. Use play(name, beats: 8) to fill a time")
            options[key] = items(key) if self.eat("[") else self.expr()
        return stepped(pitches, tuple(options.items()))

    def cell(self):
        if self.peek()=="def" and ident.fullmatch(self.peek(1)) and self.peek(2)=="=":
            self.take()
            name = self.take()
            self.take()
            require(name not in functions and name not in read_only_names and name not in ("v", "here", "def"),
                    "reserved name " + name)
            body = self.expr()
            require(body.op in ("phrase", "vary", "method", "id"),
                    "def name = expects phrase(...), steps(...) or a variation of a named phrase, such as riff.without(1)")
            return node("definition", name, None, body)
        if self.peek()=="def" and ident.fullmatch(self.peek(1)):
            self.take()
            name = self.take()
            require(name not in functions and name not in read_only_names, "reserved function")
            self.need("(")
            params = []
            if not self.eat(")"):
                while True:
                    arg = self.take()
                    require(ident.fullmatch(arg) and arg not in params and arg not in read_only_names and len(params)<32,"invalid parameter")
                    params.append(arg)
                    if self.eat(")"):
                        break
                    self.need(",")
            self.need("{")
            body = self.cell()
            self.need("}")
            return node("definition",name,tuple(params),body)
        if self.peek() in ("", "}"):
            return node("empty")
        if self.peek() in directions and self.peek(1) in ("", "}", ";"):
            return node("dir", self.take())
        if ident.fullmatch(self.peek()) and self.peek(1) == "=":
            k = self.take()
            self.take()
            require(
                k not in read_only_names,
                f"{k} is a reserved variable that boustro sets itself. Choose another name",
            )
            return node("assign", k, self.expr())
        return self.expr()

    def expr(self, p=0):
        t = self.take()
        if t in ("+", "-", "~", "!"):
            n = node("unary", t, self.expr(11))
        elif t == "{":
            n = node("quote", self.cell())
            self.need("}")
        elif t == "[":
            args = self.args("]")
            require(all(not k for k, v in args), "array expects values")
            n = node("array", *(v for k, v in args))
        elif t == "(":
            if self.peek(1) == ":":
                n = node("record", self.args(")"))
            else:
                n = self.expr()
                self.need(")")
        elif t.startswith('"'):
            n = node("string", json.loads(t))
        elif t.startswith("\\"):
            n = node("symbol", t[1:])
        elif t in ("true", "false"):
            n = node("bool", t == "true")
        elif ident.fullmatch(t):
            n = node("id", t)
        else:
            require(t[0].isdigit() or t[0] == ".", f"A value is missing before {t}")
            require(
                len(t) < 100 and abs(int(t.lower().partition("e")[2] or 0)) < 100,
                "number too large",
            )
            n = node("number", F(t))
        while True:
            if self.eat("."):
                k = self.take()
                require(k in methods, lambda: f"There's no .{k} to use here" + suggest(k, methods))
                if k in ("with", "without"):
                    self.need("(")
                    n = node("vary", n, k, self.phrase_changes(k))
                    continue
                n = node("method", n, k, self.args(")", k) if self.eat("(") else ())
            elif self.eat("("):
                if n == node("id", "phrase"):
                    n = self.phrase()
                    continue
                if n == node("id", "steps") and "steps" not in self.custom:
                    n = self.steps()
                    continue
                require(n.op == "id", "Add a comma or a sign such as * before (")
                require(n.args[0] in functions or n.args[0] in self.custom,
                        lambda: f"There's no instruction called {n.args[0]}" + suggest(n.args[0], functions | set(self.custom) | {"steps"}))
                if n.args[0] in self.custom:
                    n = node("invoke",n.args[0],self.args(")", n.args[0]))
                    continue
                name, args = n.args[0], self.args(")", n.args[0])
                if name in ("transpose", "mask"):
                    fields = bind(name, args)
                    body = fields["instruction"]
                    require(body.op == "quote", f"{name} needs its instruction in curly brackets, such as {{ note(0) }}")
                    if name == "transpose":
                        n = node(name, fields["semitones"], body.args[0])
                    else:
                        n = node(name, fields["pattern"], body.args[0], fields.get("rotate"))
                else:
                    n = node("call", name, args)
            elif self.eat("["):
                n = node("index", n, self.expr())
                self.need("]")
            elif rank.get(self.peek(), 0) > p:
                op = self.take()
                n = node("binary", op, n, self.expr(rank[op]))
            else:
                return n


def stepped(pitches, options):
    """A phrase written as equal steps. None is a rest, and a tuple holds one value per note.

    The phrase keeps the written form as a third part, so it is printed as it was typed.
    """
    fields = dict(options)
    require("step" in fields and isinstance(fields["step"], Node), "steps needs one step length, such as step: 1/2")
    require("column" not in fields or isinstance(fields["column"], Node), "column takes one value")
    require(len(pitches) <= MAX_PHRASE_EVENTS, f"steps holds at most {MAX_PHRASE_EVENTS} steps")
    step = fields["step"]
    fixed = None
    if step.op == "number":
        fixed = F(step.args[0])
    elif step.op == "binary" and step.args[0] == "/" and all(v.op == "number" for v in step.args[1:]) and step.args[2].args[0]:
        fixed = F(step.args[1].args[0]) / F(step.args[2].args[0])

    def time(count):
        return node("binary", "*", node("number", F(count)), step) if fixed is None else node("number", fixed * count)

    notes = [(i, pitch) for i, pitch in enumerate(pitches) if pitch is not None]
    lists = {k: v for k, v in options if not isinstance(v, Node)}
    for key, values in lists.items():
        require(len(values) <= len(notes), f"{key} has {len(values)} values for {len(notes)} note{'s' * (len(notes) != 1)}")
    events = tuple(
        (("at", time(i)), ("degree", pitch),
         *((k, v) for k, values in lists.items() if (v := values[n % len(values)]) is not None))
        for n, (i, pitch) in enumerate(notes))
    shared = tuple((k, v) for k, v in options if isinstance(v, Node))
    return node("phrase", events, (("beats", time(len(pitches))), *shared), (tuple(pitches), tuple(options)))


def declarations(texts):
    names = set()
    for text in texts:
        if isinstance(text,str):
            match = re.match(r"\s*def\s+([A-Za-z_]\w*)\s*\(", text)
            if match:
                names.add(match[1])
    return names


def parse(s, *, entry=False, custom=()):
    require(not split_name(s)[0], "Only a cell in the grid can have a place name")
    try:
        p = Parser(s,custom)
        n = p.cell()
        validate(n, True)
        if entry and p.peek() == ";":
            actions = [n]
            while p.eat(";"):
                action = p.cell()
                require(action.op != "empty", "expected section entry instruction")
                validate(action, True)
                actions.append(action)
            n = node("entry_list", *actions)
        require(not p.peek(), lambda: leftover(p, n, entry))
        return n
    except (RecursionError, IndexError) as e:
        raise Error("invalid or deeply nested syntax") from e


place_name = re.compile(r"\s*([A-Za-z_]\w*)\s*:", re.ASCII)


def split_name(text):
    """Separate a place's name from its instruction, as in fill: note(4)."""
    match = place_name.match(text)
    return (match[1], text[match.end():].strip()) if match else ("", text)


def parse_cell(text, *, custom=()):
    """Read a grid cell as its place name, if it has one, and its instruction."""
    name, text = split_name(text)
    instruction = parse(text, custom=custom)
    if name:
        require(name not in reserved_places and name not in functions and name not in read_only_names,
                f"{name} already means something in boustro. Choose another name for this place")
        require(instruction.op != "definition", "A def cell can't be named as a place, because playheads don't play it")
    return name, instruction


def cell_source(name, instruction):
    return f"{name}: {source(instruction)}".rstrip() if name else source(instruction)


def leftover(p, n, entry):
    found = p.peek()
    if found and found in ")]}":
        return f"There's an extra {found}"
    if n.op == "id" and n.args[0] in functions | set(p.custom) and found != ";":
        return f"{n.args[0]} needs brackets, as in {n.args[0]}({found})"
    if entry:
        return f"Start a new line, or type a semicolon, before {found}"
    return "A grid cell holds one instruction. Put the next one in its own cell"


def validate(n, outer=False):
    if isinstance(n, Node):
        if n.op == "definition":
            require(outer and n.args[2].op!="definition","invalid function body")
            validate(n.args[2],n.args[1] is not None)
            return
        if n.op == "invoke":
            require(outer,"user functions are cell instructions")
        if n.op in ("transpose", "mask"):
            require(outer, f"{n.op} is an instruction, so it can't be used as a value")
            validate(n.args[0])
            validate(n.args[1], True)
            if n.op == "mask":
                body = base_instruction(n.args[1])
                require(body.op == "call" and body.args[0] in ("note", "chord", "play", "replayAudio", "chop"),
                        "mask expects a quoted note or phrase playback")
                validate(n.args[2])
            return
        if n.op == "quote":
            validate(n.args[0], True)
            return
        if n.op in ("call", "method"):
            name, args = n.args[-2:]
            # A phrase can be transposed inside an expression. Rewriting a cell is an action.
            value = n.op == "method" and (name == "follow" or name == "transpose" and not (
                n.args[0].op in ("call", "method") and n.args[0].args[-2] in ("cell", "offset")))
            require(outer or name not in effects or value, f"{name} is an instruction, so it can't be used as a value")
            bind(name, args, n.op == "method")
        for a in n.args:
            validate(a)
    elif isinstance(n, tuple):
        for a in n:
            validate(a)


schemas = {
    "attract":"midi chord amount", "reharmonise":"chord amount",
    "choose":"values weights avoidRepeat seed name",
    "walk":"min max step start seed name",
    "markov":"name transitions start seed avoidRepeat",
    "section":"name inherit transpose density",
    "evolve":"over",
    "last":"part field default", "density":"part beats", "silent":"part",
    "when":"part trigger instruction", "playWhenSilent":"part instruction",
    "mod":"name wave", "modulate":"control name min max", "unmod":"control",
    "sine":"period", "triangle":"period", "smoothRandom":"period seed",
    "pattern":"values", "next":"", "rotate":"n", "reverse":"", "shuffle":"",
    "palindrome":"", "stutter":"n", "every":"n action",
    "groove": "name swing division offsets phrase",
    "useGroove": "name amount",
    "harmony": "name root mode",
    "followHarmony": "name",
    "scale": "mode root",
    "chord": "degree voices step hold instrument params hits inversion spread drop voiceLead",
    "recordAudio": "name beats",
    "replayAudio": "name duration beats speed reverse slice slices from to hits step",
    "chop": "name slices order step reverse",
    "rampCounter": "counter to beats stepped",
    "resetCounter": "counter every chance",
    "cancelReset": "counter",
    "gain": "to beats",
    "vocode": "mode source amount bands attack release width low high shift tilt mapping rotate seed alternate size smear bins drive freeze",
    "spectral": "mode source amount decay after",
    "send": "effect to beats",
    "fx": "effect",
    "ramp": "control to beats from",
    "mask": "pattern instruction rotate",
    "transpose": "semitones instruction",
    "note": "degree step hold instrument params hits",
    "emit": "degree hold instrument params",
    "rest": "beats",
    "wait": "beats",
    "rand": "n",
    "cell": "x y",
    "offset": "dx dy",
    "region": "x y width height",
    "use": "instrument",
    "turn": "direction",
    "jump": "to direction",
    "branch": "condition yes no",
    "if": "condition then else",
    "flow": "from direction beats curve path cells transpose reverse",
    "splitFlow":"directions beats from curve transpose cells collision",
    "stop": "",
    "play": "phrase beats",
    "place": "patch into clear",
    "capture": "source start end lanes column",
    "set": "step hold params",
    "replace": "instruction",
    "get": "field",
    "instruction": "",
    "sustain": "degree",
    "follow": "degrees from to hold",
    "duplicate": "",
    "sliceX": "start end width",
    "sliceY": "start end height",
    "interleaveX": "strip strict",
    "interleaveY": "strip strict",
    "mirror": "axis",
    "repeat": "x y",
    "randomise": "target method amount seed values min max step param strip",
}


needs = {
    "degree": "a note number, as in note(0)",
    "beats": "a length, as in beats: 4",
    "condition": "a question, as in t % 4 == 0",
    "to": "a value to go to",
    "then": "an instruction in curly brackets, as in if(t % 4 == 0, { note(7) })",
    "x": "a column (x)", "y": "a row (y)",
}


def bind(name, args, method=False):
    fields = ("field value" if method and name == "set" else schemas[name]).split()
    if not method and name == "follow":
        fields = "part pitch rhythm transpose".split()
    if method and name == "transpose":
        fields = ["semitones"]
    if name == "flow" and not method and len(args) > 1 and not args[1][0] and "beats" not in dict(args) and (
            len(args) == 2 or args[2][0]) and args[1][1].op not in ("symbol", "string"):
        args = (args[0], ("beats", args[1][1]), *args[2:])  # flow(place, 4)
    out = {}
    for i, (k, v) in enumerate(args):
        if not k and i >= len(fields):
            raise Error(f"{name} takes no values" if not fields else
                        f"{name} takes at most {len(fields)} value{'s' * (len(fields) != 1)}: {', '.join(fields)}")
        k = k or fields[i]
        require(k not in out, f"{k} is given twice")
        require(
            k in fields or (not method and name in ("fx","evolve"))
            or (not method and name in ("note", "chord", "emit", "set") and k != "step"),
            lambda: f"{name} has no setting called {k}" + suggest(k, fields),
        )
        out[k] = v
    if name in ("flow","splitFlow"):
        def direction(item):
            if item.op=="id" and item.args[0] in ("left","right","up","down"):
                return node("symbol",item.args[0])
            return item

        key = "path" if name=="flow" else "directions"
        if key in out and out[key].op=="array":
            out[key] = node("array",*(direction(item) for item in out[key].args))
        if name=="flow" and "direction" not in out and "from" in out:
            first = direction(out["from"])
            if first.op=="symbol" and first.args[0] in ("left","right","up","down"):
                out["direction"] = first
                out["from"] = node("id","here")
    if name == "flow" and "path" in out:
        path = out["path"]
        if "direction" not in out:
            require(path.op=="array" and path.args, "supply direction for dynamic path")
            out["direction"] = path.args[0]
        if "from" not in out:
            out["from"] = node("id","here")
    if name == "flow" and "from" in out and "direction" not in out:
        out["direction"] = node("symbol","right")
    if name == "replayAudio":
        require(("slice" in out) == ("slices" in out) and not ("slice" in out and {"from","to"} & out.keys()), "choose slice with slices or from/to")
        require(len({"duration", "beats", "speed", "step"} & out.keys()) <= 1, "choose speed, duration, step or beats for audio replay")
    mandatory = {
        "attract":"midi chord", "reharmonise":"chord",
        "choose":"values","walk":"min max","markov":"name transitions",
        "last":"part field","density":"part beats","silent":"part",
        "when":"part trigger instruction","playWhenSilent":"part instruction",
        "mod":"name wave", "modulate":"control name min max", "unmod":"control",
        "sine":"period", "triangle":"period", "smoothRandom":"period",
        "pattern":"values","rotate":"n","stutter":"n","every":"n action",
        "groove": "name", "useGroove": "name",
        "harmony": "name root mode",
        "followHarmony": "name",
        "scale": "mode",
        "chord": "degree",
        "recordAudio": "name beats",
        "replayAudio": "name",
        "chop": "name slices order step",
        "rampCounter": "counter to beats",
        "resetCounter": "counter",
        "cancelReset": "counter",
        "gain": "to",
        "vocode": "mode",
        "spectral": "mode",
        "send": "effect to",
        "fx": "effect",
        "ramp": "control to beats",
        "mask": "pattern instruction",
        "transpose": " ".join(fields),
        "note": "degree",
        "emit": "degree",
        "wait": "beats",
        "rand": "n",
        "cell": "x y",
        "offset": "dx dy",
        "region": "x y width height",
        "turn": "direction",
        "jump": "to",
        "use": "instrument",
        "branch": "condition yes no",
        "if": "condition then",
        "flow": "from direction",
        "splitFlow":"directions beats",
        "capture": "source start end",
        "sustain": "degree",
        "follow": "degrees" if method else "part",
        "play": "phrase",
        "place": "patch into",
        "replace": "instruction",
        "get": "field",
        "mirror": "axis",
        "randomise": "target",
    }
    for k in (
        "field value" if name == "set" and method else mandatory.get(name, "")
    ).split():
        require(k in out, lambda: f"{name} is missing {needs.get(k, k)}")
    if name == "if" and not method:
        require(all(out[k].op == "quote" for k in ("then", "else") if k in out),
                "if needs its instructions in curly brackets, as in if(t % 4 == 0, { note(7) }, { note(0) })")
    return out


def base_instruction(n):
    while n.op in ("transpose", "mask"):
        n = n.args[1]
    return n


def decimals(n):
    """Print exact decimals inside phrases, so long ones stay within the cell limits."""
    if isinstance(n, Node) and n.op == "number":
        value = F(n.args[0])
        for places in range(1, 31):
            if value.denominator > 1 and 10 ** places % value.denominator == 0:
                digits = str(int(value * 10 ** places)).zfill(places + 1)
                return node("id", digits[:-places] + "." + digits[-places:])
        return n
    if isinstance(n, Node):
        return Node(n.op, decimals(n.args))
    return tuple(map(decimals, n)) if isinstance(n, tuple) else n


def event_source(event):
    return "[" + ", ".join(("" if k in ("at", "degree") else k + ": ") + source(v) for k, v in event) + "]"


def source(n):
    op, a = n
    if op == "vary":
        write = source if a[1] == "without" else event_source
        return f"{source(a[0])}.{a[1]}(" + ", ".join(map(write, decimals(a[2]))) + ")"
    if op == "phrase":
        a = decimals(a)
        if len(a) > 2:
            def items(values):
                return "[" + ", ".join("_" if v is None else source(v) for v in values) + "]"

            pitches, options = a[2]
            return "steps(" + ", ".join([items(pitches), *(
                k + ": " + (source(v) if isinstance(v, Node) else items(v)) for k, v in options)]) + ")"
        events = list(map(event_source, a[0]))
        return "phrase(" + ", ".join(events + [k + ": " + source(v) for k, v in a[1]]) + ")"
    if op == "definition" and a[1] is None:
        return f"def {a[0]} = {source(a[2])}"
    if op == "definition":
        return "def "+a[0]+"("+", ".join(a[1])+") { "+source(a[2])+" }"
    if op == "entry_list":
        return "; ".join(map(source, a))
    if op == "empty":
        return ""
    if op == "number" and F(a[0]).denominator != 1:
        return "(" + str(a[0]) + ")"
    if op in ("id", "dir", "number"):
        return str(a[0])
    if op == "symbol":
        return chr(92) + a[0]
    if op == "string":
        return json.dumps(a[0])
    if op == "bool":
        return str(a[0]).lower()
    if op == "binary":
        return "(" + source(a[1]) + " " + a[0] + " " + source(a[2]) + ")"
    if op == "unary":
        return a[0] + "(" + source(a[1]) + ")"
    if op == "assign":
        return a[0] + " = " + source(a[1])
    if op == "index":
        return source(a[0]) + "[" + source(a[1]) + "]"
    if op == "quote":
        return "{ " + source(a[0]) + " }"
    if op == "transpose":
        return f"transpose({source(a[0])}, {{ {source(a[1])} }})"
    if op == "mask":
        rotation = "" if a[2] is None else ", rotate: " + source(a[2])
        return f"mask({source(a[0])}, {{ {source(a[1])} }}{rotation})"
    if op == "array":
        return "[" + ", ".join(map(source, a)) + "]"
    fields = a[-1]
    args = ", ".join((k + ": " if k else "") + source(v) for k, v in fields)
    if op == "record":
        return "(" + args + ")"
    return (source(a[0]) + "." if op == "method" else "") + a[-2] + "(" + args + ")"
