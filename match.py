import json, re
from asi.annexure_vi import build as build_av, norm

# the ways accountants shorten or misspell the same word
_WORDS = [(r"\ba/c\b", " "), (r"\br ?& ?m\b", "repair and maintenance "), (r"\bint\b\.?", "interest"),
          (r"\bintrest\b", "interest"), (r"\binsurence\b", "insurance"), (r"\bstationary\b", "stationery"),
          (r"\btravell?ing\b", "travelling"), (r"\blabor\b", "labour"), (r"\blicense\b", "licence"),
          (r"\bexp(?:s|\.|enses?)?(?!\w)", "expense"), (r"\bch(?:gs?|arges?)\b\.?", "expense"),
          (r"\bmaint\b\.?", "maintenance"), (r"\bmisc\b\.?", "miscellaneous"), (r"\bjobwork\b", "job work")]

# captions that carry a party or qualifier, so no fixed list can hold them all. First match wins.
_PATTERNS = [
    (r"^(creditors?|liabilit\w+) for (expense|capital)", "D_14"),
    (r"\b(salary|wages?|rent|bonus|interest|expense|audit fees?|electricity|gst|tds|tcs|e?pf|esic?)\b.*\bpayable\b", "D_14"),
    (r"^advances? from (customer|part|debtor)", "D_14"),
    (r"^(security )?deposit with |^advances? to (staff|employee|supplier)|\baccrued\b.*\binterest\b|\binterest accrued\b", "D_10"),
    (r"^(trade|sundry) debtors?\b", "D_9"),
    (r"^(trade|sundry) creditors?\b", "D_12"),
    (r"^bank (od|overdraft)\b|\b(cc|cash credit) (limit|a/?c)\b", "D_13"),
    (r"^term loan (from|with)\b", "D_17"),
    (r"^(closing )?stock of finished", "D_6"),
    (r"^(closing )?stock of stores", "D_3"),
]

def _key(s):
    """Ignore plurals: 'Finance Costs' is the same caption as 'Finance Cost'."""
    s = str(s).lower()
    for pattern, word in _WORDS: s = re.sub(pattern, word, s)
    s = s.replace("&", " and ").replace("-", " ").replace("*", " ")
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
        low = " ".join(str(label).lower().replace("-", " ").split())
        for pattern, code in _PATTERNS:
            if re.search(pattern, low):
                return {"item": code, "via": "pattern"}
        best, best_s, tie = None, 0.0, 0.0
        for k, v in av.items():
            s = _overlap(n, k)
            if s > best_s: best, best_s = v, s
            elif s == best_s and v != best: tie = s
        if best and best_s >= 0.75 and best_s > tie:
            return {"item": best, "via": f"fuzzy({best_s:.2f})"}
        return None
    return match

def _overlap(a, b):
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb: return 0.0
    return len(sa & sb) / max(len(sa), len(sb))