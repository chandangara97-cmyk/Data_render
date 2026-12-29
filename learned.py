"""Remember hand mappings by row name and reuse them for every unit.
They go in as ordinary hand mappings, so they can be changed or removed on the page."""
import glob, json, os
import manual
from match import _key

FILE, UNITS = "data/results/learned.json", "data/results/units"
# names too general to mean the same thing in two sets of accounts
_VAGUE = {_key(x) for x in ("other", "others", "balance", "total", "opening stock", "closing stock",
          "less: closing stock", "add: purchases", "purchases", "opening balance", "round off")}

def _load():
    """{row key: {unit: code}}; an empty code means this unit removed it."""
    if os.path.isfile(FILE):
        with open(FILE, encoding="utf-8") as f: return json.load(f)
    data = {}      # first use: learn from the units already saved
    for path in glob.glob(os.path.join(UNITS, "*.json")):
        with open(path, encoding="utf-8") as f: placed = json.load(f).get("manual") or {}
        for row, m in placed.items():
            if _key(row) not in _VAGUE:
                data.setdefault(_key(row), {})[os.path.basename(path)[:-5]] = m["code"]
    return data

def remember(unit, row, code):
    key = _key(row)
    if key in _VAGUE: return
    data = _load()
    data.setdefault(key, {})[unit] = code
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE + ".tmp", "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(FILE + ".tmp", FILE)

def suggest(unit, row, data):
    """This unit's own choice first; otherwise only a code every other unit agrees on."""
    seen = data.get(_key(row), {})
    if unit in seen: return seen[unit] or None
    codes = {c for c in seen.values() if c}
    return codes.pop() if len(codes) == 1 else None

def reuse(unit, result, placed, read):
    """Hand mappings for a new scan. `placed`: saved for this unit; `read`: row names in this scan."""
    open_rows = {g["item"]: g.get("amount") for g in result.get("unmatched", [])}
    kept = {}
    for row, m in placed.items():
        if row in read and row not in open_rows:    # now read automatically: adding it again would double it
            result["problems"].append({"item": m["code"], "why": f"'{row}' is now read from the scan, "
                                       "so its old hand mapping was removed: check the figure"})
        else:
            kept[row] = m
    data, known = _load(), manual.codes()
    for row, amount in open_rows.items():
        code = suggest(unit, row, data)
        if row not in kept and code in known and amount:
            kept[row] = {"code": code, "value": float(amount)}
            result["problems"].append({"item": code, "why": f"'{row}' filled from an earlier hand mapping: check it"})
    result["manual"] = kept
    return manual.apply(result)
