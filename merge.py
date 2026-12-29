"""Update a saved unit result from a new scan: each item code is held once."""
from asi.blocks import build_totals
from asi.derive_pl import derive_pl
from asi.scrutiny import scrutiny

def _order(code):
    return [(int(p), "") if p.isdigit() else (0, p) for p in code.split("_")]

def merge(old, new):
    """Matching entries stay, changed ones update, new ones are added.
    Entries the new scan did not find are kept and marked."""
    if not old:
        return new
    if "hr" in old and "hr" not in new:
        import hr
        new["hr"] = hr.compare(old["hr"], new["items"])
    items = {i["code"]: dict(i, status="", was=None) for i in old.get("items", [])}
    for c in items: items[c]["status"] = "Not in this scan"
    for n in new["items"]:
        c, o = n["code"], items.get(n["code"])
        if not o:
            items[c] = dict(n, status="New", was=None); continue
        prev = n.get("previous") if n.get("previous") is not None else o.get("previous")
        changed = [f"{name} {a}" for name, a, b in
                   (("value", o.get("value"), n["value"]), ("previous year", o.get("previous"), prev))
                   if a != b]
        if changed:
            items[c] = dict(n, previous=prev, status="Changed", was=", ".join(changed))
        else:
            items[c] = dict(o, status="", was=None)
    new["items"] = sorted(items.values(), key=lambda i: _order(i["code"]))
    # totals, profit and loss and scrutiny must follow the merged figures
    V = {}
    for i in new["items"]:
        V[i["code"]] = i["value"]
        if i["code"].startswith("D_"):
            V[i["code"] + "_close"] = i["value"]
            if i.get("previous") is not None: V[i["code"] + "_open"] = i["previous"]
    build_totals(V)
    new["pl"], new["scrutiny"] = derive_pl(V), scrutiny(V)
    count = lambda s: sum(i["status"] == s for i in new["items"])
    new["note"] = (f"{new.get('note','')} Update: {count('New')} new, {count('Changed')} changed, "
                   f"{count('')} unchanged, {count('Not in this scan')} kept from before.").strip()
    return new
