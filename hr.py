"""Man-day return (Excel, or a PDF/image table) -> Block E figures.
Kept apart from the accounts figures so wages are never counted twice."""
import re

def grid(path):
    low = str(path).lower()
    if low.endswith(".xls"):
        import xlrd
        return [r for s in xlrd.open_workbook(path).sheets()
                for r in (s.row_values(i) for i in range(s.nrows))]
    if low.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        return [list(r) for s in wb.worksheets for r in s.iter_rows(values_only=True)]
    from scan_bridge import pages
    from extract import _to_rows
    return [list(r) for p in pages(path) for r in _to_rows(p)]

def num(v):
    s = str("" if v is None else v).replace(",", "").strip()
    try: return float(s)
    except ValueError: return None

def parse(rows):
    section, months, staff, totals = None, {"direct": [], "contract": []}, {}, {}
    for raw in rows:
        r = list(raw) + [None] * 17
        text = " ".join(str(x) for x in raw if x not in (None, "")).lower()
        if "employed directly" in text: section = "direct"; continue
        if "through contractor" in text: section = "contract"; continue
        if "other staff" in text and "year" in text: section = "staff"; continue
        label = str(r[1] or "").strip()
        if section in months:
            if label.lower() == "total": totals[section] = r; continue
            sl, day = num(r[0]), num(r[1])
            if sl and 1 <= sl <= 12 and label and (day is None or day > 100):
                months[section].append(r)
        elif section == "staff" and num(r[0]) and label:
            code = "E_7" if re.search(r"manag|supervis", label, re.I) else "E_8"
            staff[code] = [num(r[c]) for c in (4, 5, 6, 7)]
    if not months["direct"]:
        raise ValueError("No monthly man-day table found. Use the man-day return layout.")

    total = lambda sec, c: round(sum(num(r[c]) or 0 for r in months[sec]), 2)
    out = [["E_1", "Male workers employed directly", None, None, total("direct", 7), total("direct", 5)],
           ["E_2", "Female workers employed directly", None, None, total("direct", 8), total("direct", 6)],
           ["E_5", "Workers through contractors", None, None,
            total("contract", 7) + total("contract", 8), total("contract", 5) + total("contract", 6)]]
    for code, name in (("E_7", "Supervisory and managerial staff"), ("E_8", "Other employees")):
        if code in staff: out.append([code, name] + staff[code])

    checks = []
    warn = lambda item, why: checks.append({"item": item, "why": why})
    n = len(months["direct"])
    if n != 12: warn("Months", f"{n} months read for direct workers, expected 12")
    head = {2: "total days", 3: "male column 4", 4: "female column 5", 5: "male wages",
            6: "female wages", 7: "male days paid", 8: "female days paid"}
    for c, name in head.items():
        stated = num(totals.get("direct", [None] * 17)[c])
        if stated is not None and abs(stated - total("direct", c)) > 1:
            warn(f"Total row, {name}", f"file says {stated:,.1f}, months add to {total('direct', c):,.1f}")
    bad = [i + 1 for i, r in enumerate(months["direct"])
           if num(r[2]) and abs(num(r[2]) - (num(r[7]) or 0) - (num(r[8]) or 0)) > 1]
    if bad: warn("Columns", f"male + female days paid do not match the total in month rows {bad}: check column alignment")
    if n and total("direct", 3) / n < 0.2 * total("direct", 7) / n:
        warn("Working days columns", f"they average {total('direct', 3)/n:.0f} male and "
             f"{total('direct', 4)/n:.0f} female, which looks like worker counts. Days worked not filled.")
    if not total("direct", 11): warn("Absence", "man-days lost is blank or zero for every month")
    for code, name, mfg, non, paid, wage in out:
        if code in ("E_7", "E_8") and not wage:
            warn(code, "salary is blank in the file")
    return {"rows": out, "checks": checks,
            "wages": round(sum(x[5] or 0 for x in out), 2)}

def update(old, new):
    """Mark what changed against the saved HR data; each code is held once."""
    before = {x[0]: x[2:6] for x in (old or {}).get("rows", [])}
    new["status"] = {x[0]: "" if before.get(x[0]) == x[2:6] else "Changed" if x[0] in before else "New"
                     for x in new["rows"]} if before else {}
    return new

def compare(hr, items):
    """Wages in the HR file against wages and salary read from the accounts."""
    books = sum(i["value"] for i in items if i["code"] in ("E_4", "E_5", "E_7", "E_8"))
    hr["checks"] = [c for c in hr["checks"] if c["item"] != "Wages vs accounts"]
    if books and abs(books - hr["wages"]) > 1:
        hr["checks"].append({"item": "Wages vs accounts", "why":
            f"HR {hr['wages']:,.0f}, accounts {books:,.0f}, difference {hr['wages']-books:,.0f}"})
    return hr
