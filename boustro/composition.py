"""Bounded, beat-domain composition tools. No wall clock or global RNG."""
from dataclasses import dataclass, replace
from fractions import Fraction as F
import math
import random

from .syntax import require
from .material import Material, integer


def groove(p):
    from .core import positive, num
    d = num(positive(p.get("division", F(1,4))))
    require(len({"swing","offsets","phrase"} & p.keys()) == 1, "choose swing, offsets or phrase")
    if "phrase" in p:
        phrase = p["phrase"]
        require(isinstance(phrase,Material) and phrase.span, "expected captured phrase")
        count = integer(phrase.w * phrase.span / d)
        require(1 <= count <= 512, "invalid groove length")
        offsets = [F(0)] * count
        for onset, _, _ in reversed(phrase.strokes()):
            i = round(onset/d)
            offsets[i%count] = onset - i*d
    elif "swing" in p:
        offsets = (0, (2*num(p["swing"])-1)*d)
    else:
        offsets = p["offsets"]
        require(isinstance(offsets,tuple) and 0 < len(offsets) <= 512, "invalid offsets")
    lo = min(0, min(map(num,offsets)))
    require(max(offsets)-lo < d, "groove displacement must be shorter than division")
    return d, tuple(num(x-lo) for x in offsets)


def displaced(beat, setting, amount):
    division, offsets = setting
    n, rem = divmod(beat, division)
    a, b = offsets[n%len(offsets)], offsets[(n+1)%len(offsets)]
    return beat + amount*(a+(b-a)*rem/division)


def perform(e, h, events):
    if not h.groove:
        return events
    key, amount = h.groove
    def move(t):
        return displaced(t,e.grooves[key],amount)
    return [replace(v,start=move(v.start)) if hasattr(v,"take") else
            replace(v,beat=move(v.beat),hold=move(v.beat+v.hold)-move(v.beat)) for v in events]


def execute(e,h,name,p,receiver):
    from .core import num
    if name == "groove":
        key = p["name"]
        require(isinstance(key,str) and key != "off" and (key in e.grooves or len(e.grooves)<128), "invalid groove")
        e.grooves[key] = groove(p)
    elif name == "useGroove":
        key, amount = p["name"], num(p.get("amount",1))
        require((key == "off" or key in e.grooves) and 0 <= amount <= 1, "invalid groove or amount")
        h.groove = None if key == "off" else (key,amount)
    elif name in PATTERNS:
        if name == "pattern":
            values = p["values"]
            require(isinstance(values,tuple) and 0<len(values)<=1024, "expected a nonempty pattern")
            require(all(not isinstance(v,Pattern) for v in values),"use pattern values rather than nested cursors")
            e.measure(values)
            return Pattern(values)
        require(isinstance(receiver,Pattern), "expected pattern")
        return receiver.transform(name,p,h.rng)


PATTERNS = {"pattern","next","rotate","reverse","shuffle","palindrome","stutter","every"}


@dataclass
class Pattern:
    values: tuple
    index: int = 0
    every: int = 0
    action: str = ""
    cycle: tuple = ()

    def transform(self,name,p,rng):
        v = self.values
        if name == "next":
            lap,i = divmod(self.index,len(v))
            if i == 0:
                self.cycle = v
                if self.every and (lap+1)%self.every == 0:
                    self.cycle = self.transform(self.action,{},rng).values
            self.index += 1
            return self.cycle[i]
        if name == "every":
            n,action = integer(p["n"]),p["action"]
            require(n>0 and action in ("reverse","shuffle"),"expected period and reverse or shuffle")
            return Pattern(v,every=n,action=action)
        if name == "reverse":
            v = v[::-1]
        if name == "shuffle":
            v = tuple(rng.sample(v,len(v)))
        if name == "rotate":
            i = integer(p["n"])%len(v)
            v = v[i:]+v[:i]
        if name == "stutter":
            n = integer(p["n"])
            require(n>0 and n*len(v)<=1024, "invalid stutter length")
            v = tuple(x for x in v for _ in range(n))
        if name == "palindrome":
            v += v[-2:0:-1]
        require(len(v)<=1024,"pattern too long")
        return Pattern(v)


@dataclass(frozen=True)
class Wave:
    kind: str
    start: F
    period: F
    seed: int

    def at(self, beat):
        n, t = divmod(beat-self.start,self.period)
        t = float(t/self.period)
        if self.kind == "sine":
            v = (1-math.cos(2*math.pi*t))/2
        elif self.kind == "triangle":
            v = 1-abs(2*t-1)
        else:
            a,b = (random.Random(self.seed+i).random() for i in (n,n+1))
            v = a+(b-a)*t*t*(3-2*t)
        return F(round(v*1000000),1000000)


def automate(engine,h,spec):
    wave, control, low, high = spec
    interval = max(F(1,16),wave.period/32)
    def level(t):
        return low+(high-low)*wave.at(t)
    engine.start_ramp(h,{"control":control, "from":level(engine.now),
                          "to":level(engine.now+interval),"beats":interval})
    engine.automation[h.id,h.binding,control] = spec


def matches(v,part):
    return v.audible and (v.sequence == part or v.lane[0] == part)


def latest(e,part):
    return next((v for v in reversed(e.history) if matches(v,part)),None)


def relation(e,h,name,p,shift,sounding):
    from .core import boolean, num, positive, node, base_instruction, Node
    part = p["part"]
    if part == "off" and name == "follow":
        h.listener = h.follow_pitch = ()
        return
    require(any(part in (a.id,a.sequence) for a in e.heads.values()),"unknown source part")
    if name == "density":
        window = positive(p["beats"])
        require(e.now-window >= e.history_floor or e.history_floor==0,"window outside retained history")
        return F(sum(matches(v,part) and v.beat>e.now-window for v in e.history))/window
    if name == "last":
        v = latest(e,part)
        if v is None:
            return p.get("default",F(0))
        info = dict(v.controls)
        info.update(degree=v.degree,hold=v.hold,beat=v.beat,age=e.now-v.beat)
        return info.get(p["field"],p.get("default",F(0)))
    if name == "follow":
        interval = num(p.get("transpose",0))
        pitch = boolean(p.get("pitch",True))
        rhythm = boolean(p.get("rhythm",True))
        h.follow_pitch = (part,interval) if pitch and not rhythm else ()
        degree = node("id","triggerDegree") if pitch else node("number",F(0))
        body = node("call","note",(("degree",degree),("hold",node("id","triggerHold"))))
        h.listener = (part,node("transpose",node("number",interval),body)) if rhythm else ()
        return
    if name == "silent":
        return not any(matches(v,part) and v.beat+v.hold>e.now for v in reversed(e.history))
    body = p["instruction"]
    require(isinstance(body,Node) and base_instruction(body).op=="call" and
            base_instruction(body).args[0] in ("note","chord","emit","replayAudio","chop"),"quote a sounding cell")
    if name == "when":
        require(p["trigger"]=="onset","expected onset trigger")
        h.listener = (part,body)
    else:
        quiet = relation(e,h,"silent",p,shift,sounding)
        return e.eval(body,h,semitones=shift,sounding=sounding and quiet)


def definitions(grid):
    result = {}
    for instr in grid.values():
        if instr.op == "definition":
            key,params,body = instr.args
            require(key not in result and len(result)<128,"duplicate function or definition limit")
            result[key] = params,body
    for instr in grid.values():
        command = instr.args[2] if instr.op=="definition" else instr
        if command.op=="invoke":
            require(command.args[0] in result,"function still in use")
            require(len(result[command.args[0]][0])==len(command.args[1]),"argument count mismatch")
    return result


def draw(h,name,p):
    from .core import num, positive, boolean
    label = p.get("name",(h.x,h.y))
    require(isinstance(label,str) or "name" not in p,"expected process name")
    key = name,label
    require(key in h.processes or len(h.processes)<128,"random process limit")
    rng,prev = h.processes.get(key,(None,None))
    if rng is None:
        rng = random.Random(integer(p["seed"])) if "seed" in p else h.rng
    if name == "walk":
        lo,hi = num(p["min"]),num(p["max"])
        step = positive(p.get("step",1))
        start = num(p.get("start",lo)) if prev is None else prev
        require(lo<=start<=hi,"walk outside bounds")
        choices = [x for x in (start-step,start+step) if lo<=x<=hi]
        result = rng.choice(choices) if choices else start
    else:
        if name == "markov":
            table = p["transitions"]
            require(isinstance(table,tuple) and 0<len(table)<=256 and
                    all(isinstance(row,tuple) and 2<=len(row)<=256 for row in table),"expected transition rows")
            edges = {row[0]:row[1:] for row in table}
            require(len(edges)==len(table) and all(v in edges for row in edges.values() for v in row),
                    "duplicate or missing Markov states")
            state = prev if prev is not None else p.get("start",table[0][0])
            values = edges[state]
            prev = state
        else:
            values = p["values"]
        require(isinstance(values,tuple) and 0<len(values)<=1024,"expected choices")
        weights = p.get("weights",(1,)*len(values))
        require(isinstance(weights,tuple) and len(values)==len(weights),"weight count mismatch")
        avoid = boolean(p.get("avoidRepeat",False))
        pairs = [(v,num(w)) for v,w in zip(values,weights)]
        require(all(w>=0 for _,w in pairs),"negative weight")
        pairs = [(v,w) for v,w in pairs if w and not (avoid and v==prev)]
        require(pairs,"no eligible choices")
        result = rng.choices([v for v,_ in pairs],weights=[float(w) for _,w in pairs])[0]
    h.processes[key] = (None if rng is h.rng else rng,result)
    return result
