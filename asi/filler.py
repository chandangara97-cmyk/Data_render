import re
from .engine import big
from .blocks import build_from_pl, build_totals
from .rules import RULES

def _place(rows, gap, warn):
    """Decide where each row belongs so that no amount is counted twice."""
    rows = [dict(r) for r in rows]
    dest = lambda r: r.get("destination") or ""
    name = lambda r: r["particulars"].strip().lower()
    # expense schedule = several Block F lines close by. Read by position, because the
    # scanner may return one table, several tables or separate lines.
    order = sorted((r for r in rows if "seq" in r), key=lambda r: r["seq"])
    f_line = [dest(r).startswith("F_") and dest(r) != "F_10" for r in order]
    in_expense = {id(r) for i, r in enumerate(order) if sum(f_line[max(0, i-6):i+7]) >= 3}
    for r in rows:
        expense = id(r) in in_expense
        if re.match(r"security\s*([-\u2013\u2014]|deposit\b)", name(r)):   # a deposit is an asset, not an expense
            r["destination"] = None
        elif name(r).startswith("leave encashment") and dest(r) == "E_10":
            r["destination"] = None     # one benefit line, not total employee cost
        elif name(r) == "fuel":
            r["destination"] = "H_20"
            warn("H_20", "'Fuel' taken as other fuel: split into H_17 to H_20 if the unit gives details")
        elif re.fullmatch(r"electricity( expenses?| charges)?", name(r)) and expense:
            r["destination"] = "H_16"
        elif re.fullmatch(r"packing materials?", name(r)) and expense:
            r["destination"] = "H_14"
        elif re.fullmatch(r"rebate (&|and) discount", name(r)) and expense:
            r["destination"] = None
        elif expense and dest(r).startswith(("D_", "G_")):
            r["destination"] = None
    rows = _by_schedule(rows, warn)
    name = lambda r: r["particulars"].strip().lower()
    dest = lambda r: r.get("destination") or ""
    # materials consumed: one total only, the statement face first
    raw = [r for r in rows if re.match(r"raw materials? consumed", name(r))]
    if raw:     # the consumed total also holds the finished stock change, which belongs to D_6
        raw[0]["destination"] = "H_11"
        warn("H_11", "raw material consumed: split into H_1 to H_10 and imports (Block I) by hand")
        rows = [r for r in rows if not re.match(r"(total )?(net )?cost of (raw )?materials? consumed", name(r))]
    used = [r for r in rows if re.match(r"(net )?cost of (raw )?materials? consumed", name(r))]
    if used:
        best = next((r for r in used if r.get("face")), used[0])
        best["destination"] = "H_11"
        rows = [r for r in rows if r is best or all(r is not u for u in used)]
        warn("H_11", "total material consumed: split into H_1 to H_10 and imports (Block I) by hand")
    # sales: no product details in accounts, so one total
    if not any(dest(r).startswith("J_") for r in rows):
        sales = [r for r in rows if name(r).startswith("revenue from operations") or name(r) in ("sale", "sales")]
        if sales:
            best = next((r for r in sales if r.get("face")), sales[0])
            best["destination"] = "J_1"
            rows = [r for r in rows if r is best or all(r is not s for s in sales)]
            warn("J_1", "total revenue: split product-wise (Block J) by hand")
    # balance sheet items: the face total replaces its schedule lines
    rows = [r for r in rows if not (dest(r).startswith("D_") and re.search(r"non[ -]?current", name(r)))]
    faces = {dest(r) for r in rows if r.get("face") and dest(r).startswith("D_")}
    keep = [r for r in rows if not (dest(r) in faces and not r.get("face"))]
    for code in sorted(faces):
        n = sum(dest(r) == code for r in rows) - sum(dest(r) == code for r in keep)
        if n: warn(code, f"balance sheet total used; {n} schedule line(s) not added again")
    # interest: the interest line replaces the finance cost total
    total = lambda r: re.match(r"finance (costs?|charges?)", name(r))
    if any(dest(r) == "F_10" and not total(r) for r in keep):
        keep = [r for r in keep if not (dest(r) == "F_10" and total(r))]
    if rows and not any(r.get("face") for r in rows):
        warn("D", "balance sheet page not recognised: check Block D for double counting", "error")
    return keep

# face captions that are only totals of lines read elsewhere
_TOTALS = re.compile(r"^(partner.?s.? capital|current liabilities and provisions|fixed assets|manufacturing overheads|"
                     r"administrative overheads?|financial overheads?|(current assets:? )?closing stock)$", re.I)

def _by_schedule(rows, warn):
    """A schedule line's heading says where it belongs. Lines a total already covers are dropped."""
    name = lambda r: r["particulars"].strip().lower()
    sch = lambda r: r.get("schedule") or ""
    face = {r.get("destination") for r in rows if not sch(r)}
    # finished stock: the movement shown under cost of materials gives the opening figure
    opening = next((r for r in rows if "material" in sch(r) and "finished" in (r.get("group") or "")
                    and name(r).startswith("opening stock")), None)
    out = []
    for r in rows:
        s, n = sch(r), name(r)
        if _TOTALS.match(n) or re.match(r"(village|parwanoo)\b.*,", n): continue
        if not s: out.append(r); continue
        if "capital" in s and "partner" in s: continue
        if "fixed asset" in s: continue
        if "loan funds" in s or "borrowing" in s:
            if re.search(r"\bcc\b|cash credit|overdraft|\bod\b", n): r["destination"] = "D_13"
            elif "D_17" in face: continue
            else: r["destination"] = "D_17"
        elif "current liabilit" in s:
            r["destination"] = "D_12" if "creditor" in n else "D_14"
        elif re.search(r"cash (and|&) bank", s) and "D_8" in face: continue
        elif re.search(r"other current assets|loans (and|&) advances", s) and "D_10" in face: continue
        elif "material" in s and "consumed" in s:
            if re.match(r"(raw materials? consumed|(total )?cost of)", n): pass
            else: continue
        elif "closing stock" in s and "finished" in n:
            r["destination"] = "D_6"
            if opening:
                if r.get("prev") != opening["amount"]:
                    warn("D_6", f"opening stock taken as {opening['amount']:,.2f} from the materials schedule; "
                                f"last year's closing shows {r.get('prev') or 0:,.2f}: confirm with the auditor")
                r["prev"] = opening["amount"]
        out.append(r)
    return out

def fill(unit, V, entries, annexure_vi, pl_rows, bs, notes=None,
         asset_register=None, hr=None, products=None, imports=None, meta=None):
    out = {"unit": unit, "filled": {}, "lines": {}, "gaps": [], "warnings": [], "errors": []}
    def put(c, v, src): V[c]=v; out["filled"][c]={"value":v,"source":src}
    def gap(c, why, **extra): out["gaps"].append({"item":c,"why":why, **extra})
    def warn(c, why, sev="warn"):
        out["errors" if sev=="error" else "warnings"].append({"item":c,"why":why})

    build_from_pl(V, pl_rows)
    # rows matched by match.py (Annexure VI / synonyms / fuzzy)
    rows = list(pl_rows or []) + [
        {"particulars": k, "amount": v[0], "prev": v[1], "destination": annexure_vi(k), **(meta or {}).get(k, {})}
        for k, v in (bs or {}).items()]
    skip = re.compile(r"^(?:(?:sub|grand)[ -]?total|total(?! outstanding))|ratio$|turnover$|"
                      r"earnings? per share|equity shares|return on", re.I)
    rows = [r for r in rows if not skip.search(r["particulars"].strip())]
    for n, r in enumerate(rows): r.update(uid=n, first=r.get("destination"))
    read_in = rows
    rows = _place(rows, gap, warn)
    by_code = {}
    for r in rows:
        if r.get("destination") and big(r.get("amount")):
            by_code.setdefault(r["destination"], []).append(r)
    for code, group in by_code.items():
        for r in sorted(group, key=lambda x: -abs(big(x["amount"]))):
            rest = sum(big(x["amount"]) for x in group if x is not r)
            if len(group) > 1 and abs(big(r["amount"]) - rest) <= 1000:
                rows = [x for x in rows if x is not r]
                warn(code, f"'{r['particulars']}' equals the other lines, counted once")
                break
    used = {r["uid"] for r in rows if r.get("destination")}
    out["excluded"] = [{"name": r["particulars"], "amount": big(r["amount"]), "code": r["first"], "page": r.get("page"),
                        "why": "Left out by a total or double-counting rule in the code"}
                       for r in read_in if r["first"] and r["uid"] not in used and big(r.get("amount"))]
    added, read = {}, {}
    for r in rows:
        code, amt = r.get("destination"), big(r.get("amount"))
        if not code or amt is None:
            gap(r["particulars"], "no item matched - map manually", amount=amt, previous=big(r.get("prev"))); continue
        if code.startswith("C_") and code != "C_13_dep":
            gap(r["particulars"], f"{code}: fixed asset columns need the asset schedule"); continue
        targets = {code: amt}
        if code.startswith("D_"):
            targets[f"{code}_close"] = amt
            if big(r.get("prev")) is not None: targets[f"{code}_open"] = big(r["prev"])
        if code.startswith("J_"):
            targets = {f"{code}_G": amt}
        for c, v in targets.items():
            added[c] = added.get(c, 0) + v
            read.setdefault(c, []).append(r["particulars"])
            out["lines"].setdefault(c, []).append({
                "name": r["particulars"], "amount": v, "page": r.get("page"),
                "why": (r.get("why") or "Matched by item name") if r["destination"] == r.get("first")
                       else "Placed by a schedule or expense-group rule in the code",
                "from": r.get("schedule") or ("statement face" if r.get("face") else "")})
            put(c, added[c], ", ".join(read[c]))
    for code, r in RULES.items():
        if r.get("source")=="pl_map" and code not in V:
            V[code] = sum(big(x["amount"]) or 0 for x in pl_rows if x.get("key")==r["key"])
        if r.get("source")=="bs" and code not in V:
            gap(code, f"no BS caption matched ({r.get('guideline')})")
    # ex-factory value of production = sales + change in finished stock
    if "J_1_G" in out["filled"]:
        sales = out["filled"]["J_1_G"]
        change = V.get("D_6_close", 0) - V.get("D_6_open", V.get("D_6_close", 0))
        put("J_1_M", sales["value"] + change, sales["source"] + " + finished stock change")
        warn("J_1", "ex-factory value (col. M) is an estimate: check against production records")
    build_totals(V)

    if V.get("D_16") is not None:
        wc = V["D_11"] - V["D_15"]
        if wc != V["D_16"]: warn("D_16", "CA-CL vs manual 2.13 working capital mismatch")
    e15 = V.get("E_15")
    e15o = (V.get("E_10",0)+V.get("E_11",0)+V.get("E_12",0)+V.get("E_13",0)
            + sum(V.get(f"F_{k}",0) for k in ["1","2i","2ii","3","4","5","6","7","8","9","10"])
            + V.get("H_23",0)+V.get("I_7",0))
    if e15 is not None and e15 != e15o:
        warn("E_15", f"E15={e15} vs official(incl F5,F7)={e15o}", "error")
    if V.get("B_6") and V["B_6"] != "2025-04-01 to 2026-03-31":
        warn("B_6", "accounting year != ASI 2025-26 reference period (1.4)", "error")
    for code, meta in entries.items():
        if meta.get("block")=="A": continue
        if V.get(code) in (None,""):
            gap(code, meta.get("guideline","not filled - needs source register/Note"))
    return out