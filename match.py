import json, re
from asi.annexure_vi import build as build_av, norm

def _key(s):
    """Ignore plurals: 'Finance Costs' is the same caption as 'Finance Cost'."""
    s = str(s).replace("&", " and ").replace("-", " ").replace("*", " ")
    s = re.sub(r"\([^)]*\)\s*$", "", s)
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                    for w in norm(s).split())

def make_matcher(blockchecks, synonyms_path=None, extra=None):
    av = build_av(blockchecks)
    syn = json.load(open(synonyms_path)) if synonyms_path else {}
    for code, labels in (extra or {}).items():
        if not code.startswith("_"): syn[code] = syn.get(code, []) + list(labels)
    def match(label):
        n = norm(label)
        for code, labels in syn.items():
            if code.startswith("_"): continue
            for l in labels:
                if _key(l) == _key(label):
                    return {"item": code, "via": "synonyms"}
        if n in av:
            return {"item": av[n], "via": "annexure_vi"}
        for k, v in av.items():
            if _key(k) == _key(label):
                return {"item": v, "via": "annexure_vi"}
        best, best_s = None, 0.0
        for k, v in av.items():
            s = _overlap(n, k)
            if s > best_s: best, best_s = v, s
        if best and best_s >= 0.75:
            return {"item": best, "via": f"fuzzy({best_s:.2f})"}
        return None
    return match

def _overlap(a, b):
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb: return 0.0
    return len(sa & sb) / max(len(sa), len(sb))