from .engine import big
from .blocks import PL_KEYS, build_totals
from .annexure_vi import build as build_av, norm

def fill_from_pl(unit, V, pl_rows, bs, blockchecks, entries, notes=None):
    out = {"unit": unit, "filled": {}, "gaps": [], "warnings": []}
    av = build_av(blockchecks)
    for r in pl_rows:
        key = r.get("key")
        if key in PL_KEYS.values():
            code = [c for c, k in PL_KEYS.items() if k == key][0]
            V[code] = (big(V.get(code)) or 0) + (big(r["amount"]) or 0)
            out["filled"][code] = {"value": V[code], "from": r["particulars"]}
        elif key:
            out["gaps"].append({"item": r["particulars"],
                                "why": f"key {key} has no PL_KEYS mapping"})
    for caption, amt in (bs or {}).items():
        code = av.get(norm(caption))
        if code:
            V[code] = (big(V.get(code)) or 0) + (big(amt) or 0)
            out["filled"][code] = {"value": V[code], "from": f"BS:{caption}"}
        else:
            out["gaps"].append({"item": caption,
                                "why": "BS caption not in Annexure VI - map manually"})
    for code, amt in (notes or {}).items():
        V[code] = (big(V.get(code)) or 0) + (big(amt) or 0)
        out["filled"][code] = {"value": V[code], "from": "note"}
    build_totals(V)
    for code, meta in (entries or {}).items():
        if meta.get("block") == "A": continue
        if V.get(code) in (None, ""):
            out["gaps"].append({"item": code, "why": meta.get("guideline", "not filled")})
    return out