from __future__ import annotations
import re

def big(v):
    if v is None: return None
    s = str(v).strip().replace(",", "")
    if s in ("", "-", "—", "None"): return None
    try: return int(round(float(s)))
    except ValueError: return None

def dec(v):
    return f"{int(v):,}" if v is not None else ""

_TERM = re.compile(r'([+-]?)\s*(?:Block_([A-J])!([A-J])(\d+)|([A-J])_?(\d+)((?:_?[a-z]+)?))')

class CycleError(RuntimeError): pass

class Engine:
    def __init__(self, V, rules=None):
        self.V, self.rules = V, rules or {}
        self._memo, self._stack = {}, []

    def value(self, ref):
        if ref in self._memo: return self._memo[ref]
        if ref in self._stack: raise CycleError(" -> ".join(self._stack + [ref]))
        self._stack.append(ref)
        try:
            r = self.rules.get(ref)
            if r and r.get("formula"): out = self._eval(r["formula"])
            elif ref in self.V:        out = big(self.V[ref])
            else:
                m = re.fullmatch(r'([A-J])(\d+)([a-z]*)', ref)
                out = self._lookup(*m.groups()) if m else None
        finally:
            self._stack.pop()
        self._memo[ref] = out
        return out

    def _lookup(self, blk, num, suf=""):
        for k in (f"{blk}_{num}{suf}", f"{blk}_{num}"):
            if k in self.V: return big(self.V[k])
        return None

    def _eval(self, formula):
        total, any_ = 0, False
        for m in _TERM.finditer(formula.replace(" ", "")):
            sign, b1, c2, n2, b, n, suf = m.groups()
            v = self.value(f"{b1}_{n2}_{c2}") if b1 else self.value(f"{b}_{n}{suf}")
            if v is not None:
                total += -v if sign == "-" else v; any_ = True
        return total if any_ else None