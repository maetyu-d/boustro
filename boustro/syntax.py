"""Immutable syntax trees. No host-language evaluation."""

import json
import re
from fractions import Fraction as F
from typing import NamedTuple


class Error(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Error(message)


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
section_clocks = frozenset(("sectionBeat", "sectionLength", "sectionProgress"))
flow_clocks = frozenset(("flowStep", "flowProgress"))
read_only_names = section_clocks | flow_clocks | {"beat", "t", "world", "here", "true", "false"}
effects = set("harmony followHarmony scale chord recordAudio replayAudio note emit wait rest use set ramp gain send fx rampCounter resetCounter cancelReset turn branch flow stop place play replace transpose mask".split())
methods = set(
    "cell region offset instruction get set replace transpose duplicate sliceX sliceY interleaveX interleaveY mirror repeat randomise sustain follow".split()
)
functions = effects - {"replace"} | {"rand", "cell", "region", "capture"}


class Parser:
    def __init__(self, s):
        require(len(s) <= 8192, "cell too long")
        self.ts = []
        end = 0
        for m in token.finditer(s):
            require(m.start() == end, "invalid token at character " + str(end))
            end = m.end()
            if not m[0].isspace():
                self.ts.append(m[0])
        require(end == len(s) and len(self.ts) <= 512, "invalid or oversized cell")
        self.ts += ["", ""]
        self.i = 0

    def peek(self, n=0):
        return self.ts[self.i + n]

    def take(self):
        t = self.peek()
        require(t, "unexpected end")
        self.i += 1
        return t

    def eat(self, t):
        if self.peek() == t:
            self.i += 1
            return True
        return False

    def need(self, t):
        require(self.eat(t), "expected " + t)

    def args(self, end):
        out = []
        names = set()
        if not self.eat(end):
            while True:
                key = ""
                if ident.fullmatch(self.peek()) and self.peek(1) == ":":
                    key = self.take()
                    self.take()
                    require(key not in names, "duplicate " + key)
                    names.add(key)
                else:
                    require(not names, "positional argument after named")
                out.append((key, self.expr()))
                if self.eat(end):
                    break
                self.need(",")
        return tuple(out)

    def cell(self):
        if self.peek() in ("", "}"):
            return node("empty")
        if self.peek() in directions and self.peek(1) in ("", "}", ";"):
            return node("dir", self.take())
        if ident.fullmatch(self.peek()) and self.peek(1) == "=":
            k = self.take()
            self.take()
            require(
                k not in read_only_names,
                "reserved variable " + k,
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
            require(t[0].isdigit() or t[0] == ".", "expected expression")
            require(
                len(t) < 100 and abs(int(t.lower().partition("e")[2] or 0)) < 100,
                "number too large",
            )
            n = node("number", F(t))
        while True:
            if self.eat("."):
                k = self.take()
                require(k in methods, "unknown method " + k)
                n = node("method", n, k, self.args(")") if self.eat("(") else ())
            elif self.eat("("):
                require(n.op == "id" and n.args[0] in functions, "unknown function")
                name, args = n.args[0], self.args(")")
                if name in ("transpose", "mask"):
                    fields = bind(name, args)
                    body = fields["instruction"]
                    require(body.op == "quote", f"{name} expects a quoted cell instruction")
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


def parse(s, *, entry=False):
    try:
        p = Parser(s)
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
        require(not p.peek(), "trailing input")
        return n
    except (RecursionError, IndexError) as e:
        raise Error("invalid or deeply nested syntax") from e


def validate(n, outer=False):
    if isinstance(n, Node):
        if n.op in ("transpose", "mask"):
            require(outer, "nested action " + n.op)
            validate(n.args[0])
            validate(n.args[1], True)
            if n.op == "mask":
                body = base_instruction(n.args[1])
                require(body.op == "call" and body.args[0] in ("note", "chord", "play", "replayAudio"),
                        "mask expects a quoted note or phrase playback")
                validate(n.args[2])
            return
        if n.op == "quote":
            validate(n.args[0], True)
            return
        if n.op in ("call", "method"):
            name, args = n.args[-2:]
            require(outer or name not in effects, "nested action " + name)
            bind(name, args, n.op == "method")
        for a in n.args:
            validate(a)
    elif isinstance(n, tuple):
        for a in n:
            validate(a)


schemas = {
    "harmony": "name root mode",
    "followHarmony": "name",
    "scale": "mode root",
    "chord": "degree voices step hold instrument params hits inversion spread drop voiceLead",
    "recordAudio": "name beats",
    "replayAudio": "name duration beats speed",
    "rampCounter": "counter to beats stepped",
    "resetCounter": "counter every chance",
    "cancelReset": "counter",
    "gain": "to beats",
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
    "branch": "condition yes no",
    "flow": "from direction beats curve",
    "stop": "",
    "play": "phrase",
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


def bind(name, args, method=False):
    fields = ("field value" if method and name == "set" else schemas[name]).split()
    if method and name == "transpose":
        fields = ["semitones"]
    out = {}
    for i, (k, v) in enumerate(args):
        require(k or i < len(fields), "too many arguments")
        k = k or fields[i]
        require(k not in out, "duplicate " + k)
        require(
            k in fields or (not method and name == "fx")
            or (not method and name in ("note", "chord", "emit", "set") and k != "step"),
            "unknown argument " + k,
        )
        out[k] = v
    if name == "replayAudio":
        require(len({"duration", "beats", "speed"} & out.keys()) <= 1, "choose speed, duration or beats for audio replay")
    mandatory = {
        "harmony": "name root mode",
        "followHarmony": "name",
        "scale": "mode",
        "chord": "degree",
        "recordAudio": "name beats",
        "replayAudio": "name",
        "rampCounter": "counter to beats",
        "resetCounter": "counter",
        "cancelReset": "counter",
        "gain": "to",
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
        "use": "instrument",
        "branch": "condition yes no",
        "flow": "from direction beats",
        "capture": "source start end",
        "sustain": "degree",
        "follow": "degrees",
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
        require(k in out, "missing " + k)
    return out


def base_instruction(n):
    while n.op in ("transpose", "mask"):
        n = n.args[1]
    return n


def source(n):
    op, a = n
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
