"""Man-day return (Excel, or a PDF/image table) -> Block E figures.
Kept apart from the accounts figures so wages are never counted twice."""
import re

def digital(path):
    """Rows from a PDF that has real text (saved from Excel or Word): no OCR needed."""
    import pdfplumber
    out = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            tables = page.find_tables()
            found = [(t.bbox[1], [["" if c is None else c for c in r] for r in t.extract()]) for t in tables]
            found += [(l["top"], [[l["text"]]]) for l in page.extract_text_lines()
                      if not any(t.bbox[1] <= l["top"] <= t.bbox[3] for t in tables)]
            out += [r for _, block in sorted(found, key=lambda x: x[0]) for r in block]
    return out

def grid(path):
    low = str(path).lower()
    if low.endswith(".docx"):
        import docx
        d = docx.Document(path)
        return [[p.text] for p in d.paragraphs] + [[c.text for c in r.cells] for t in d.tables for r in t.rows]
    if low.endswith(".xls"):
        import xlrd
        return [r for s in xlrd.open_workbook(path).sheets()
                for r in (s.row_values(i) for i in range(s.nrows))]
    if low.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        return [list(r) for s in wb.worksheets for r in s.iter_rows(values_only=True)]
    if low.endswith(".pdf"):
        rows = digital(path)
        if any(len(r) > 8 for r in rows): return rows
    from scan_bridge import pages
    from extract import _to_rows
    return [list(r) for p in pages(path) for r in _to_rows(p)]

def num(v):
    s = str("" if v is None else v).replace(",", "").strip()
    try: return float(s)
    except ValueError: return None

MONTHS = ("apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "jan", "feb", "mar")
YEAR = "2025-26"

def _clean(v): return " ".join(str("" if v is None else v).split()).lower()

def parse_chart(rows, first):
    """One month per row, columns found by their headings (merged headings repeat in Word)."""
    top = next(i for i, r in enumerate(rows) if any("man days worked" in _clean(c) for c in r))
    while top and len(rows[top - 1]) == len(rows[first]): top -= 1
    group, last = [], ""
    for c in rows[top]:  # a merged heading is blank after its first cell in a PDF
        last = c if _clean(c) else last
        group.append(last)
    rows = rows[:top] + [group] + rows[top + 1:]
    heads = [" ".join(dict.fromkeys(_clean(r[c]) for r in rows[top:first])) for c in range(len(rows[first]))]
    def col(*words, no=()):
        hit = [i for i, h in enumerate(heads) if all(w in h for w in words) and not any(w in h for w in no)]
        return hit[0] if len(hit) == 1 else None
    C = {"sched": col("sch", "min"), "first": col("first day"), "last": col("last day"),
         "absent": col("absent")}
    groups = {"male": ("(male)",), "female": ("(female)",), "manager": ("manager",),
              "other": ("other staff",), "contract": ("contractor",)}
    for g, w in groups.items():
        C[g + "_w"], C[g + "_p"] = col("worked", *w), col("paid", *w)
    months, total = [], None
    for r in rows[first:]:
        label = _clean(r[0]).replace(" ", "")
        if label[:3] in MONTHS: months.append(r)
        elif label.startswith("total"): total = r; break
    checks = []
    warn = lambda item, why: checks.append({"item": item, "why": why})
    for k, i in C.items():
        if i is None: warn("Heading", f"no single column found for {k}; left blank")
    def add(k):
        i = C.get(k)
        v = [num(r[i]) for r in months] if i is not None else []
        v = [x for x in v if x is not None]
        return round(sum(v), 2) if v else None
    if len(months) != 12: warn("Months", f"{len(months)} months read, expected 12")
    for k, i in C.items():
        stated = num(total[i]) if total and i is not None else None
        if stated is not None and add(k) is not None and abs(stated - add(k)) > 1:
            warn(f"Total row, {k}", f"file says {stated:,.1f}, months add to {add(k):,.1f}")
    text = "\n".join(dict.fromkeys(str(c) for r in rows for c in r if c))
    def money(label):
        m = re.search(label + r"[^=\n]*=[ \t]*([\d,]+)", text, re.I)
        return num(m.group(1)) if m else None
    wage = {"E_1": money(r"production workers \(male"), "E_2": money(r"production workers \(female"),
            "E_5": money("contractor workers"), "E_7": money("supervisors"), "E_8": money("other staff")}
    out = []
    for code, name, g in (("E_1", "Male workers employed directly", "male"),
                          ("E_2", "Female workers employed directly", "female"),
                          ("E_5", "Workers through contractors", "contract"),
                          ("E_7", "Supervisory and managerial staff", "manager"),
                          ("E_8", "Other employees", "other")):
        worked, staff = add(g + "_w"), code in ("E_7", "E_8")
        out.append([code, name, None if staff else worked, None, add(g + "_p"), wage[code]])
        if staff and worked: warn(code, f"{worked:,.0f} man-days worked: the file does not split manufacturing and non-manufacturing, enter the split yourself")
        elif worked: warn(code, "put under manufacturing; confirm no repair or non-manufacturing days are inside")
    pf = money("pf/esi contribution paid")
    if pf: warn("E_12", f"PF/ESI {pf:,.0f} is in the file; check it against the accounts, do not add it twice")
    if money("bonus paid") is None: warn("E_11", "bonus is blank in the file")
    get = lambda r, k: num(r[C[k]]) if C[k] is not None else None
    part2 = [[r[0].strip(), get(r, "sched"),
              None if get(r, "male_w") is None else get(r, "male_w") + (get(r, "female_w") or 0),
              get(r, "absent"), get(r, "first"), get(r, "last")] for r in months]
    return {"rows": out, "checks": checks, "part2": part2, "pf": pf,
            "wages": round(sum(x[5] or 0 for x in out), 2)}

def parse(rows):
    start = next((i for i, r in enumerate(rows) if r and _clean(r[0]).replace(" ", "")[:5] in ("apr25", "apr24", "april")), None)
    if start and any("man days worked" in _clean(c) for r in rows[:start] for c in r):
        return parse_chart(rows, start)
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
            staff[code] = [num(v) for v in (raw[-4:] if len(raw) == 6 else r[4:8])]  # 6 cells: a PDF table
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
    found = re.search(r"year\D{0,6}(20\d\d)\s*-\s*(?:20)?(\d\d)", " ".join(str(c) for r in rows for c in r if c), re.I)
    if found and f"{found[1]}-{found[2]}" != YEAR:
        warn("Year", f"this file is for {found[1]}-{found[2]}, the survey is for {YEAR}. Do not use it for this return.")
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
