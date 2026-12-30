"""Logic 3: take staff cost, depreciation and raw material from the notes."""
import re
from .common import row

# (section heading, line label, ASI item)
RULES = [
    ("employee benefit", r"director|staff|salaries.*", "E_10"),
    ("employee benefit", r"(epf|esi|pf).*contribution", "E_12"),
    ("employee benefit", r"staff welfare.*", "E_13"),
    ("depreciation and amorti", r"depreciation", "C_13_dep"),
    ("raw material", r"indigenous", "H_11"),
]
_HEADS = re.compile(r"employee benefit|financial? cost|depreciation and amorti|other expenses"
                    r"|value of raw material|value of imports|change in inventor", re.I)

def read_notes(pages):
    found, section = {}, ""
    for page in pages:
        for block in page:
            text = block.get("text") or " ".join(block.get("cells", []))
            label, amount = row(block)
            head = _HEADS.search(text)
            if head and not amount:
                section = head[0].lower()
                if "raw material" in section:
                    section = "raw material"
                continue
            if not label or amount is None:
                continue
            if re.fullmatch(r"finance costs?", label.strip(), re.I):
                found.setdefault(("F_10", -1, "finance"), amount)
            for i, (sec, pattern, code) in enumerate(RULES):
                if section.startswith(sec) and re.fullmatch(pattern, label.strip(), re.I):
                    found.setdefault((code, i, label.lower()), amount)   # first reading only
    V = {}
    for (code, _, _), amount in found.items():
        V[code] = V.get(code, 0) + amount
    return {c: round(v) for c, v in V.items()}

def used(label):
    """True if the notes already supplied this line."""
    return any(re.fullmatch(p, label.strip(), re.I) for _, p, _ in RULES)

def apply(result, values):
    from asi.blocks import build_totals
    from asi.derive_pl import derive_pl
    from asi.scrutiny import scrutiny
    V = result["V"]
    for code, value in values.items():
        V[code] = value
        result["fill"]["filled"][code] = {"value": value, "source": "notes to accounts"}
    build_totals(V)
    if "E_10" in values:   # build_totals resets E_10 to the sum of E_1..E_9 rows
        V["E_10"] = values["E_10"] + sum(V.get(f"E_{i}", 0) for i in (3, 4, 5))
        build = result["fill"]["filled"]
        build["E_10"] = {"value": V["E_10"], "source": "notes + contract/other rows"}
    result["fill"]["warnings"] = [w for w in result["fill"]["warnings"] if w["item"] != "P&L"]
    result["derived"], result["scrutiny"] = derive_pl(V), scrutiny(V)
