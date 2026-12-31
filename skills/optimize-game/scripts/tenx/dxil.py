"""Rewrites for shaders of model 6, on the text that `dxc -dumpbin` prints. Every rewrite is written down as a line of data (an "edit"), so that a finished patch ships only these lines
and every PC makes the faster shader from its own copy of the game's. What they do:
  ["unroll"]                         short fixed loops written out flat: no small array, whole vectors read at once
  ["powers"]                         pow with a fixed exponent as products and roots. Not the same bits: `near` only
  ["gate", kind, [factors], [results]]   dear work whose result is multiplied by zero (z) or not picked (t, f) goes behind a branch. z*: all numbers of one texel are zero. +: with the sum it goes into"""
from __future__ import annotations

import hashlib
import re

from . import Fail

NAME = re.compile(r"%[\w.]+")
PURE = {"sampleLevel", "textureLoad", "bufferLoad", "cbufferLoadLegacy", "createHandle", "unary", "binary", "tertiary", "quaternary", "dot2", "dot3", "dot4", "isSpecialFloat", "threadId",
        "threadIdInGroup", "groupId", "flattenedThreadIdInGroup", "sampleCmpLevelZero", "sampleGrad", "textureGather", "unaryBits", "legacyF16ToF32", "legacyF32ToF16", "getDimensions"}
LAST = re.compile(r"\s*(br|ret|switch|unreachable)\b")
ZERO = "0.000000e+00"


def named(t: str) -> str:
    """Numbers become names, so that lines may move and new ones may come in between."""
    i = t.find("define void")
    if i < 0:
        raise Fail("This is not a shader of model 6 (DXIL).")
    j = t.index("\n}", i)
    b = re.sub(r"; <label>:(\d+)[^\n]*", r"v\1:", t[i:j])
    b = re.sub(r"%v0\b", "%entry", re.sub(r"%(\d+)\b", r"%v\1", b))
    return t[:i] + re.sub(r"(define void[^\n]*\n)", r"\1entry:\n", b, count=1) + t[j:]


def blocks(t: str) -> tuple[str, list, str]:
    i = t.index("\n", t.index("define void")) + 1
    j = t.index("\n}", i)
    out = [["entry", []]]
    for line in t[i:j].split("\n"):
        if m := re.match(r"([\w.]+):", line):
            if m[1] != "entry":
                out.append([m[1], []])
        elif line.strip() and not line.strip().startswith(";"):
            out[-1][1].append(line.split("  ;")[0].rstrip())
    return t[:i], out, t[j:]


def joined(head: str, parts: list, tail: str) -> str:
    r = head + "".join(("entry:\n" if i == 0 else f"\n{n}:\n") + "\n".join(L) + "\n" for i, (n, L) in enumerate(parts))
    return r.rstrip("\n") + tail


def unroll(t: str) -> tuple[str, int]:
    """for (i = 0; i < 16 at most; i++) written out. The same sums in the same order."""
    head, parts, tail = blocks(t)
    done = 0
    for top in list(parts):
        name, L = top
        m = re.match(r"\s*br i1 (%[\w.]+), label %([\w.]+), label %([\w.]+)", L[-1]) if L else None
        back = m and next((b for b in parts if b[0] == m[3]), None)
        if not back or m[3] == name or not re.match(rf"\s*br label %{re.escape(name)}\b", back[1][-1]):
            continue
        end = next((e for x in L if (e := re.match(rf"\s*{re.escape(m[1])} = icmp eq i32 (%[\w.]+), (\d+)$", x))), None)
        if not end or int(end[2]) > 16:
            continue
        phis = [re.match(r"\s*(%[\w.]+) = phi (\w+) (.*)$", x) for x in L if " = phi " in x]
        body, first, after = L[len(phis):-1], {}, {}
        for p in phis:
            for value, source in re.findall(r"\[ ([^,]+), %([\w.]+) \]", p[3]):
                (after if source == back[0] else first)[p[1]] = value
        count = [p[1] for p in phis if after.get(p[1]) == end[1]]
        if len(count) != 1 or first.get(count[0]) != "0":
            continue
        # a value of the loop's head that is needed after the loop would be the one of the last round: not done here
        if any(re.search(rf"{re.escape(p[1])}[, )]", x) for p in phis for b in parts if b is not top and b is not back for x in b[1]):
            continue
        out, now, rounds = [], dict(first), int(end[2])
        made = [d[1] for x in body + back[1] if (d := re.match(r"\s*(%[\w.]+) =", x))]
        for k in range(rounds):
            to = {d: d if k == rounds - 1 else f"{d}.u{k}" for d in made} | now
            for x in body + (back[1][:-1] if k < rounds - 1 else []):
                if not x.strip().startswith(f"{m[1]} ="):
                    out.append(re.sub(r"%[\w.]+(?![\w.]*\")", lambda q: to.get(q[0], q[0]), re.sub(r", !tbaa !\d+", "", x)))
            now = {p[1]: to.get(after[p[1]], after[p[1]]) for p in phis}
        top[1][:] = [*out, f"  br label %{m[2]}"]
        parts.remove(back)
        done += 1
    return joined(head, parts, tail), done


# exponent -> steps: a name is squared or multiplied; q = root, r = 1/root, i = 1/x. Read from left to right.
POWERS = {"2": "xx", "3": "xxx", "4": "(xx)2", "5": "(xx)2x", "6": "(xx)3", "8": "(xx)4", "16": "(xx)8", "0.5": "q", "-0.5": "r", "1.5": "qx", "-1.5": "r3", "0.25": "qq", "-1": "i", "-2": "i2"}


def powers(t: str) -> tuple[str, int]:
    """exp2(log2(x) * fixed) as products and roots: the driver keeps the logarithm. The last bit may differ."""
    is_ = {m[1]: m[2] for m in re.finditer(r"^\s*(%[\w.]+) = (.*)$", t, re.M)}
    done = 0

    def number(s):
        try:
            return f"{float(s):g}"
        except ValueError:
            return None
    for m in list(re.finditer(r"^\s*(%[\w.]+) = call float @dx\.op\.unary\.f32\(i32 21, float (%[\w.]+)\).*$", t, re.M)):
        f = re.match(r"fmul (?:\w+ )*?float (\S+), (\S+)", is_.get(m[2], ""))
        if not f:
            continue
        a, b = f[1], f[2]
        fixed, log = (number(b), a) if number(b) else (number(a), b)
        g = re.match(r"call float @dx\.op\.unary\.f32\(i32 23, float (%[\w.]+)\)", is_.get(log, ""))
        if not g or fixed not in POWERS:
            continue
        x, out, p = g[1], [], POWERS[fixed]

        def new(what):
            out.append(what)
            return f"{m[1]}.p{len(out)}"

        def mul(u, v):
            return new(f"fmul fast float {u}, {v}")

        def root(code, u):
            return new(f"call float @dx.op.unary.f32(i32 {code}, float {u})")
        if p[0] == "q":
            q = root(24, x)
            q = mul(q, x) if p == "qx" else root(24, q) if p == "qq" else q
        elif p[0] == "r":
            q = root(25, x)
            q = mul(mul(q, q), q) if p == "r3" else q
        elif p[0] == "i":
            q = new(f"fdiv fast float 1.000000e+00, {mul(x, x) if p == 'i2' else x}")
        else:
            s = q = mul(x, x)
            for _ in range({"(xx)2": 1, "(xx)2x": 1, "(xx)4": 2, "(xx)8": 3}.get(p, 0)):
                q = mul(q, q)
            q = mul(mul(q, s), s) if p == "(xx)3" else mul(q, x) if p in ("xxx", "(xx)2x") else q
        lines = [f"  {m[1] if i == len(out) else f'{m[1]}.p{i}'} = {w}" for i, w in enumerate(out, 1)]
        t = t.replace(m[0], "\n".join(lines), 1)
        done += 1
    return t, done


class Line:
    """One instruction: its name, what it needs, what it roughly costs, and whether it may be moved or left out."""
    __slots__ = ("t", "name", "needs", "pure", "cost", "phi")

    def __init__(self, t: str):
        self.t = t
        m = re.match(r"\s*(%[\w.]+) = (.*)$", t)
        self.name, r = (m[1], m[2]) if m else (None, t)
        self.phi = r.startswith("phi ")
        labels = set(re.findall(r"label (%[\w.]+)", r)) | (set(re.findall(r", (%[\w.]+) \]", r)) if self.phi else set())
        self.needs = [x for x in NAME.findall(re.sub(r'%"[^"]*"', "", r)) if x not in labels and not x.startswith(("%dx.types", "%struct", "%class"))]
        self.pure, self.cost = False, 0.0
        if not m or self.phi:
            return
        d = re.search(r"@dx\.op\.(\w+)", r)
        op = d[1] if d else None
        self.pure = op in PURE if op else not r.startswith(("load", "alloca", "call", "atomicrmw", "cmpxchg", "store"))
        if op == "sampleLevel":
            self.cost = 16 if r.count("undef") < 5 else 10
        elif op == "unary":
            self.cost = {12: 3, 13: 3, 15: 6, 16: 6, 17: 5, 21: 2.5, 23: 2.5, 24: 2.5, 25: 2.5}.get(int(re.search(r"\(i32 (\d+)", r)[1]), 0.7)
        elif op:
            self.cost = {"createHandle": 0, "sampleGrad": 12, "textureGather": 12, "sampleCmpLevelZero": 12, "textureLoad": 6, "bufferLoad": 6, "cbufferLoadLegacy": 0.3, "dot2": 2, "dot3": 2, "dot4": 2}.get(op, 1)
        else:
            self.cost = 2.5 if r.startswith("fdiv") else 0 if r.startswith(("extractvalue", "bitcast", "getelementptr")) else 1


class Shader:
    """Who needs what, which block always runs before which, and what sits in a loop."""

    def __init__(self, t: str):
        self.head, parts, self.tail = blocks(t)
        self.parts = [(n, [Line(x) for x in L]) for n, L in parts]
        self.lines = dict(self.parts)
        self.at = {x.name: n for n, L in self.parts for x in L if x.name}
        self.is_ = {x.name: x for _, L in self.parts for x in L if x.name}
        self.users: dict[str, list] = {}
        for _, L in self.parts:
            for x in L:
                for o in x.needs:
                    if o in self.is_:
                        self.users.setdefault(o, []).append(x)
        names = [n for n, _ in self.parts]
        after = {n: [y[1:] for y in re.findall(r"label (%[\w.]+)", L[-1].t)] for n, L in self.parts}
        before: dict[str, list] = {n: [] for n in names}
        for a, v in after.items():
            for b in v:
                before[b].append(a)
        self.over = {n: set(names) for n in names} | {names[0]: {names[0]}}  # blocks that ran for sure when n runs
        moved = True
        while moved:
            moved = False
            for n in names[1:]:
                d = (set.intersection(*(self.over[p] for p in before[n])) if before[n] else set()) | {n}
                if d != self.over[n]:
                    self.over[n], moved = d, True
        self.loops = {n: frozenset() for n in names}
        for a in names:
            for h in after[a]:
                if h in self.over[a]:
                    body, todo = {h, a}, [a]
                    while todo:
                        x = todo.pop()
                        if x != h:
                            todo += [p for p in before[x] if p not in body]
                            body.update(before[x])
                    for b in body:
                        self.loops[b] |= {h}

    def deps(self, v: str) -> set:
        r, todo = set(), [v]
        while todo:
            o = todo.pop()
            if o not in r and o in self.is_:
                r.add(o)
                todo += self.is_[o].needs
        return r

    def only_for(self, block: str, results: list[Line], keep: set) -> set:
        """Everything that nothing but these results needs, and that may as well be worked out in this block."""
        E, todo = {x.name for x in results}, [o for x in results for o in x.needs]
        while todo:
            o = todo.pop()
            d = self.is_.get(o)
            if o in E or o in keep or not d or not d.pure or self.at[o] not in self.over[block] or self.loops[self.at[o]] != self.loops[block]:
                continue
            if all(u.name in E and not u.phi for u in self.users.get(o, [])):
                E.add(o)
                todo += d.needs
        return E

    def gates(self, least: float = 12) -> list[dict]:
        """Places where dear work ends in a product with something that can be zero, or in a choice that may not take it."""
        G: dict[tuple, list] = {}
        for n, L in self.parts:
            for x in L:
                if m := re.match(r"\s*%[\w.]+ = fmul (?:\w+ )*?float (\S+), (\S+)$", x.t):
                    for f in (m[1], m[2]):
                        if f in self.is_:
                            G.setdefault((n, "z", f), []).append((x, ZERO, f))
                            if e := re.match(r"\s*%[\w.]+ = extractvalue \S+ (%[\w.]+), \d", self.is_[f].t):
                                G.setdefault((n, "z*", e[1]), []).append((x, ZERO, f))  # the numbers of one texel together: a colour that is black
                if m := re.match(r"\s*%[\w.]+ = select i1 (%[\w.]+), float (\S+), float (\S+)$", x.t):
                    G.setdefault((n, "t", m[1]), []).append((x, m[3], m[1]))
                    G.setdefault((n, "f", m[1]), []).append((x, m[2], m[1]))
        for (n, kind, f), v in list(G.items()):  # a product that is added to something: card compilers do both in one step, so the sum goes along, or the last bit would change
            if kind[0] == "z" and (sums := [self._sum(n, x) for x, _, _ in v]) != [None] * len(v):
                G[(n, kind + "+", f)] = [(*s, q[2]) if s else q for s, q in zip(sums, v)]
        out, seen = [], set()
        for (n, kind, _), v in G.items():
            factors = sorted({q[2] for q in v})
            if kind[:2] == "z*" and len(factors) < 2:
                continue
            g = {"block": n, "kind": kind, "factors": factors, "results": [(q[0].name, q[1]) for q in v]}
            keep = self._keep(g)
            if any(q[0].name in keep for q in v):
                continue
            E = self.only_for(n, [q[0] for q in v], keep)
            g.update(cost=sum(self.is_[e].cost for e in E), steps=len(E))
            if g["cost"] >= least:
                out.append(g)
        out.sort(key=lambda g: -g["cost"])
        return [g for g in out if not (k := (g["block"], g["kind"], tuple(g["results"]))) in seen and not seen.add(k)]

    def _sum(self, block: str, x: Line) -> tuple | None:
        """(the sum this product goes into, and into nothing else; the other number in it)"""
        u = self.users.get(x.name, [])
        m = re.match(r"\s*%[\w.]+ = fadd (?:\w+ )*?float (\S+), (\S+)$", u[0].t) if len(u) == 1 and self.at.get(u[0].name) == block else None
        return (u[0], m[2] if m[1] == x.name else m[1]) if m and m[1] != m[2] else None

    def _keep(self, g: dict) -> set:
        return set().union(*(self.deps(x) for x in [*g["factors"], *(a for _, a in g["results"] if a in self.is_)]))

    def gate(self, g: dict) -> str | None:
        """The text with that work behind a branch; None when the order of things does not allow it. g["ask"]: own lines for the question, which end in %$k = "leave it out"."""
        n, results = g["block"], dict(g["results"])
        E = self.only_for(n, [self.is_[r] for r in results], self._keep(g))
        first, late, stuck = [], [], False
        after: set = set()
        for x in self.lines[n]:
            if x.name in E or LAST.match(x.t):
                continue
            if not x.phi and (any(o in after or o in results for o in x.needs) or (stuck and not x.pure)):
                late.append(x)
                after.add(x.name)
                stuck = stuck or not x.pure
            else:
                first.append(x)
        if any(q in after for e in E for q in self.is_[e].needs) or any(f in after for f in g["factors"]) or any(a in after for a in results.values()):
            return None
        tag = "g" + hashlib.sha1(repr((n, g["factors"], g["results"])).encode()).hexdigest()[:8]
        a, b = tag + "a", tag + "b"  # a does the work, b goes on
        ask = [x.replace("$", tag) for x in g.get("ask", [])]
        if ask:
            skip = f"%{tag}k"
        elif g["kind"] in ("t", "f"):
            skip = g["factors"][0]
        else:
            zero = []
            for i, f in enumerate(g["factors"]):
                ask.append(f"  %{tag}c{i} = fcmp oeq float {f}, {ZERO}")
                zero.append(f"%{tag}c{i}")
            while len(zero) > 1:
                ask.append(f"  %{tag}d{len(zero)} = and i1 {zero[-2]}, {zero[-1]}")
                zero[-2:] = [f"%{tag}d{len(zero)}"]
            skip = zero[0]
        yes, no = (a, b) if g["kind"] == "t" else (b, a)
        ask.append(f"  br i1 {skip}, label %{yes}, label %{no}, !dx.controlflow.hints !99999")

        def inner(t):
            name, rest = t.split(" = ", 1)
            name = f"{name}.{tag}" if name.strip() in results else name
            return name + " = " + re.sub(r"%[\w.]+(?!\")", lambda q: f"{q[0]}.{tag}" if q[0] in results else q[0], rest)

        def text(x):
            return re.sub(rf", %{re.escape(n)} \]", f", %{b} ]", x.t) if x.phi else x.t
        out = []
        for m, L in self.parts:
            if m != n:
                out.append((m, [text(x) for x in L if x.name not in E]))
                continue
            out.append((n, [text(x) for x in first] + ask))
            out.append((a, [inner(x) for x in self._in_order(E)] + [f"  br label %{b}"]))
            out.append((b, [f"  {r} = phi float [ {r}.{tag}, %{a} ], [ {other}, %{n} ]" for r, other in results.items()] + [x.t for x in late] + [L[-1].t]))
        t = joined(self.head, out, self.tail)
        return t if "!99999 =" in t else t.rstrip("\n") + '\n!99999 = distinct !{!99999, !"dx.controlflow.hints", i32 1}\n'

    def _in_order(self, E: set) -> list[str]:
        done, out = set(), []
        for _, L in self.parts:
            for x in L:
                todo = [x.name] if x.name in E else []
                while todo:
                    n = todo[-1]
                    if missing := [o for o in self.is_[n].needs if o in E and o not in done]:
                        todo += missing
                        continue
                    todo.pop()
                    if n not in done:
                        done.add(n)
                        out.append(self.is_[n].t)
        return out


def edit_of(g: dict) -> list:
    return ["gate", g["kind"], g["factors"], [r for r, _ in g["results"]]]


def edited(t: str, edits: list, own: dict | None = None) -> str:
    """The faster text from the untouched one. own: rewrites of a recipe, {name: function(text, *the rest of the edit)}."""
    t = named(t)
    for e in edits:
        if e[0] in ("unroll", "powers"):
            t, n = {"unroll": unroll, "powers": powers}[e[0]](t)
            new = t if n else None
        elif e[0] == "gate":
            s = Shader(t)
            g = next((g for g in s.gates(0) if edit_of(g) == list(e)), None)
            new = g and s.gate(g)
        else:
            new = (own or {})[e[0]](t, *e[1:])
        if not new:
            raise Fail("One of the game's shaders is not what this recipe was written for. The game was updated? Nothing was built.")
        t = new
    return t
