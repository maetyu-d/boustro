from dataclasses import dataclass, replace
from fractions import Fraction as F
import random
from .syntax import Error, Node, node, require, validate, directions


def described(v):
    """A value in the words a reader would use."""
    if type(v) in (int, F, bool):
        return str(v).lower()
    if isinstance(v, str):
        return "text" if type(v) is str else "\\" + v
    if type(v) is tuple:
        return "a list"
    if isinstance(v, Material):
        return "a phrase" if v.span else "a block of cells"
    return "an instruction" if type(v).__name__ == "Node" else "this"


def integer(v):
    if type(v) not in (int, F) or v != int(v):
        raise Error(f"Expected a whole number, not {described(v)}")
    return int(v)


@dataclass(frozen=True)
class Material:
    rows: tuple
    span: F = F(0)  # Zero identifies executable code.

    def strokes(self):
        """Phrase-relative onsets in time order, then row and bundle order."""
        return sorted(
            ((column * self.span + offset, lane, event)
             for lane, row in enumerate(self.rows)
             for column, bundle in enumerate(row)
             for offset, event in bundle),
            key=lambda stroke: stroke[0],
        )

    def reversed_rows(self):
        """Rows with their columns in reverse order."""
        return tuple(row[::-1] for row in self.rows)

    @property
    def w(self):
        return len(self.rows[0])

    @property
    def h(self):
        return len(self.rows)


@dataclass(frozen=True)
class WrittenPhrase(Material):
    """Authored events. A one-lane written phrase sounds on its part's own voice."""
    shared: tuple = ()  # Parameters for events added later by with(...).
    step: F = F(0)  # The length of each step in a phrase written with steps, unless it chose a column.

    def reversed_rows(self):
        """Reverse whole steps, so notes stay on the beat when a step is not one column long."""
        if not self.step:
            return super().reversed_rows()
        last = self.w * self.span - self.step
        rows = []
        for row in self.rows:
            columns = [[] for _ in row]
            for x, bundle in enumerate(row):
                for offset, event in bundle:
                    at = x * self.span + offset
                    inside = at % self.step
                    column, offset = divmod(last - (at - inside) + inside, self.span)
                    columns[int(column)].append((offset, event))
            rows.append(tuple(tuple(sorted(b, key=lambda e: e[0])) for b in columns))
        return tuple(rows)

    @property
    def pending(self):
        return any(isinstance(event, WrittenEvent) for row in self.rows for bundle in row for _, event in bundle)


@dataclass(frozen=True)
class WrittenEvent:
    """Note fields waiting for the instrument and defaults of the part that plays them."""
    fields: tuple
    semitones: F = F(0)


def transformed(op, items, a, rng, charge, check_event=lambda e: None):
    m = items[0]
    span = m.span
    require(all(p.span == span for p in items), "incompatible materials")

    def tree_size(value):
        if isinstance(value, tuple):
            return 1 + sum(tree_size(v) for v in value)
        return 1

    def cost(p):
        if span:
            return p.w * p.h + sum(len(bundle) for row in p.rows for bundle in row)
        return sum(tree_size(instr) for row in p.rows for instr in row)

    for p in items:
        charge(cost(p))
    rows = m.rows
    w = m.w
    h = m.h

    kind = WrittenPhrase if all(isinstance(p, WrittenPhrase) for p in items) else Material

    step = m.step if kind is WrittenPhrase and all(p.step == m.step for p in items) else F(0)

    def make(rows, whole=True):
        """New material. It keeps its step length if it is still made of whole steps."""
        rows = tuple(tuple(r) for r in rows)
        if kind is Material:
            return Material(rows, span)
        return WrittenPhrase(rows, span, m.shared if all(p.shared == m.shared for p in items) else (),
                             step if whole else F(0))

    def whole_steps(*columns):
        return bool(step) and all(n * span % step == 0 for n in columns)

    def transpose(r):
        return tuple(zip(*r))

    if op == "duplicate":
        return m
    if op == "repeat":
        x = integer(a.get("x", 1))
        y = integer(a.get("y", 1))
        require(min(x, y) > 0, "invalid repeat")
        charge(cost(m) * x * y)
        return make([r * x for r in rows] * y)
    if op == "mirror":
        axis = a["axis"]
        require(axis in ("x", "y", "both"), "invalid axis")
        if axis != "y":
            rows = m.reversed_rows()
        return make(rows[::-1] if axis != "x" else rows)
    if op.startswith("slice"):
        x = op == "sliceX"
        size = w if x else h
        key = "width" if x else "height"

        def cut(i, j):
            return make([r[i:j] for r in rows], whole_steps(i, min(j, w))) if x else make(rows[i:j])

        if key in a:
            n = integer(a[key])
            require(len(a) == 1 and n > 0, "invalid partition")
            return tuple(cut(i, i + n) for i in range(0, size, n))
        i = integer(a["start"])
        j = integer(a["end"])
        require(0 <= i < j <= size, "invalid slice")
        return cut(i, j)
    if op.startswith("interleave"):
        x = op == "interleaveX"
        n = integer(a.get("strip", 1))
        require(n > 0, "invalid strip")
        sizes = [p.h if x else p.w for p in items]
        size = max(sizes)
        require(type(a.get("strict", False)) is bool, "strict expects a boolean")
        require(not a.get("strict") or min(sizes) == size, "incompatible dimensions")
        charge(size * sum(p.w if x else p.h for p in items))
        strips = [transpose(p.rows) if x else p.rows for p in items]
        empty = () if span else node("empty")
        result = [
            r + (empty,) * (size - len(r))
            for i in range(0, max(map(len, strips)), n)
            for s in strips
            for r in s[i : i + n]
        ]
        return make(transpose(result), whole_steps(n)) if x else make(result)
    require(op == "randomise", "unknown transform")
    target = a["target"]
    method = a.get("method", "shuffle")
    amount = a.get("amount", 100)
    require(
        type(amount) in (int, F)
        and 0 <= amount <= 100
        and method in ("shuffle", "replace"),
        "invalid randomisation",
    )
    if "seed" in a:
        rng = random.Random(integer(a["seed"]))
    values = a.get("values")
    if method == "replace" and values is None:
        lo, hi, step = (a[k] for k in ("min", "max", "step"))
        require(step > 0 and hi >= lo, "invalid replacement range")
        size = int((hi - lo) // step) + 1
        charge(size)
        values = tuple(lo + i * step for i in range(size))

    def mix(seq, check=lambda v: True):
        seq = list(seq)
        if method == "replace":
            require(
                values and all(check(v) for v in values), "invalid replacement values"
            )
        idx = rng.sample(range(len(seq)), int(len(seq) * amount // 100))
        picks = [seq[i] for i in idx]
        if method == "shuffle":
            rng.shuffle(picks)
        else:
            picks = [rng.choice(values) for i in idx]
        for i, v in zip(idx, picks):
            seq[i] = v
        return seq

    if target in ("columns", "rows"):
        seq = transpose(rows) if target == "columns" else rows
        n = integer(a.get("strip", 1))
        require(n > 0, "invalid strip")
        groups = [seq[i : i + n] for i in range(0, len(seq), n)]
        if method == "replace":
            require(
                values
                and all(isinstance(v, Material) and v.span == span for v in values),
                "expected replacement strips",
            )
            replacements = [
                transpose(v.rows) if target == "columns" else v.rows for v in values
            ]
            selected = set(
                rng.sample(range(len(groups)), int(len(groups) * amount // 100))
            )
            for i in range(len(groups)):
                choices = [
                    r
                    for r in replacements
                    if len(r) == len(groups[i]) and len(r[0]) == len(groups[i][0])
                ]
                require(choices, "incompatible replacement strip")
                if i in selected:
                    groups[i] = rng.choice(choices)
        else:
            groups = mix(groups)
        flat = [r for group in groups for r in group]
        return make(transpose(flat), whole_steps(n)) if target == "columns" else make(flat)
    if span and target == "bundles":
        if method == "replace":
            require(
                values
                and all(
                    isinstance(v, Material) and v.span == span and v.w == v.h == 1
                    for v in values
                ),
                "expected one-slot phrase values",
            )
            values = [v.rows[0][0] for v in values]
        return make([mix(r) for r in rows], whole_steps(1))
    if not span and target == "cells":
        cells = iter(mix([v for r in rows for v in r], lambda v: isinstance(v, Node)))
        return make([[next(cells) for v in r] for r in rows])
    vals = []

    def visit(v, fn):
        if isinstance(v, Node):
            if v.op == ("number" if target == "numeric" else "dir"):
                return node(v.op, fn(v.args[0]))
            return Node(v.op, visit(v.args, fn))
        if isinstance(v, tuple):
            return tuple(visit(i, fn) for i in v)
        return v

    if not span:
        require(target in ("numeric", "direction"), "unknown code target")
        visit(rows, vals.append)
        out = iter(
            mix(
                vals,
                lambda v: type(v) in (F, int)
                if target == "numeric"
                else v in directions,
            )
        )
        result = make(visit(rows, lambda _: next(out)))
        for r in result.rows:
            for n in r:
                validate(n, True)
        return result
    require(
        target in ("pitch", "hold", "instrument", "parameter"), "unknown event target"
    )
    key = {"pitch": "degree", "instrument": "binding"}.get(target, target)

    def value(e):
        return (
            dict(e.controls)[a["param"]] if target == "parameter" else getattr(e, key)
        )

    events = [e for r in rows for b in r for offset, e in b]

    def changed(e, v):
        if target == "parameter":
            return replace(
                e, controls=tuple(dict(dict(e.controls), **{a["param"]: v}).items())
            )
        return replace(e, **{key: v})

    if method == "replace":
        for v in values:
            for e in events:
                charge(1)
                check_event(changed(e, v))
    out = iter(mix([value(e) for e in events]))

    def update(e):
        changed_event = changed(e, next(out))
        check_event(changed_event)
        return changed_event

    return make([[tuple((off, update(e)) for off, e in b) for b in r] for r in rows])
