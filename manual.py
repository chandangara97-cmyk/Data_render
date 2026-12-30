"""Hand mapping of rows the scan could not place. Saved per unit and kept across rescans."""
import json, re
from asi.blocks import build_totals
from asi.derive_pl import derive_pl
from asi.scrutiny import scrutiny

_FIN = re.compile(r"income|expense|charge|fee|rent|rebate|discount|claim|subsid|fuel|freight|commission|repair|fdr|"
                  r"deposit|advance|loan|salar|wage|bonus|interest|tax|insurance|power|electric|store|packing|"
                  r"material|sale|revenue|import|export|stock|receivable|payable|liabilit|cash|bank|storage|welfare|consumable", re.I)
# memo lines: movements, sub-workings and disclosures that the totals already cover
_MEMO = re.compile(r"^(?:add|less)\b|opening|closing|balance$|as at|for the year|net change|related parties|from others|"
                   r"capital(?:ised| work)|property, plant|investments|amount (?:required|of expenditure)|"
                   r"foreign exchange|statutory liabilities|current maturities|changes in inventories|addition", re.I)

def relevant(label):
    return bool(_FIN.search(label)) and not _MEMO.search(label)

def _entries():
    with open("data/entries.json", encoding="utf-8") as f: return json.load(f)

def codes():
    """Items that can be chosen: {code: name}. Totals are calculated, so they are not offered."""
    cols = {"G": "gross sale value (col 7)", "H": "distributive expense (col 8)", "I": "distributive expense (col 9)",
            "J": "other distributive expense (col 10)", "K": "subsidy (col 11)"}
    out = {"C_13_dep": "Depreciation"}
    for c, v in _entries().items():
        name = v.get("name", "")
        if c[0] not in "DEFGHI" or name.startswith("Total") or c in ("D_4", "D_7", "D_11", "D_15", "D_16"): continue
        out[c] = name
    for n in range(1, 12):
        for col, text in cols.items(): out[f"J_{n}_{col}"] = f"Product {n}: {text}"
    return out

def _recalc(result):
    V = {}
    for i in result["items"]:
        c = i["code"]
        V[c] = i["value"]
        if c.startswith("D_"):
            V[c + "_close"] = i["value"]
            if i.get("previous") is not None: V[c + "_open"] = i["previous"]
    # estimated ex-factory value follows the distributive expenses and finished stock
    for i in result["items"]:
        if i["code"] == "J_1_M":
            g = lambda k: V.get(k) or 0
            i["value"] = V["J_1_M"] = (g("J_1_G") - g("J_1_H") - g("J_1_I") - g("J_1_J") + g("J_1_K")
                                      + g("D_6_close") - V.get("D_6_open", g("D_6_close")))
    build_totals(V)
    result["pl"], result["scrutiny"] = derive_pl(V), scrutiny(V)
    return result

def strip(result):
    """Take hand-mapped amounts out, leaving what the scans read."""
    items = []
    for i in result.get("items", []):
        if i.get("manual_only"): continue
        if "scan_value" in i:
            i = dict(i, value=i["scan_value"]); i.pop("scan_value")
        if "lines" in i:
            i = dict(i, lines=[x for x in i["lines"] if not x.get("hand")])
        items.append(i)
    return dict(result, items=items)

def apply(result):
    manual = result.get("manual") or {}
    if not manual and not any("scan_value" in i or i.get("manual_only") for i in result.get("items", [])):
        return result
    result = strip(result)
    items = {i["code"]: i for i in result["items"]}
    names = codes()
    for row, m in manual.items():
        c = m["code"]
        i = items.get(c)
        if not i:
            i = items[c] = {"code": c, "name": names.get(c, ""), "value": 0, "source": "",
                            "previous": None, "status": "", "manual_only": True}
            result["items"].append(i)
        if not i.get("manual_only"): i.setdefault("scan_value", i["value"])
        i["value"] += m["value"]
        i["lines"] = i.get("lines", []) + [{"name": row, "amount": m["value"], "from": "mapped by hand", "why": "Chosen by hand", "hand": True}]
        i["source"] = ", ".join(x for x in (i["source"], f"{row} (by hand)") if x)
    return _recalc(result)

def assign(result, row, code, value):
    """Place a row under an item; an empty code removes the placing."""
    manual = dict(result.get("manual") or {})
    if code:
        if code not in codes(): raise ValueError("Choose an item from the list.")
        manual[row] = {"code": code, "value": float(value)}
    else:
        manual.pop(row, None)
    result = strip(result)
    result["manual"] = manual
    return apply(_recalc(result))
