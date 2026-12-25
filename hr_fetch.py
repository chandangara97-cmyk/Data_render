#!/usr/bin/env python3
"""Fetch HR records from Excel, CSV or PDF files into one Excel file.

Install:  pip install pandas openpyxl xlrd pdfplumber
Run:      python hr_fetch.py file1.xls file2.pdf some_folder -o hr_records.xlsx
"""
import argparse
import datetime as dt
import re
from pathlib import Path

import pandas as pd

# field -> heading pattern. Order matters: specific before general.
FIELDS = [
    ("emp_code", r"(emp|employee|staff|token|ticket).*(code|id|no\b)|^code$"),
    ("name", r"name"),
    ("gender", r"gender|^sex$|m/f"),
    ("designation", r"designation|post\b"),
    ("category", r"categor|department|dept|skill|type"),
    ("month", r"month|period"),
    ("days_paid", r"days? *paid|paid *days|payable *days"),
    ("days_worked", r"days? *(worked|present)|present|man.?days|attendance"),
    ("bonus", r"bonus|ex.?gratia"),
    ("pf", r"\b(pf|epf)\b|provident"),
    ("esi", r"\besic?\b"),
    ("welfare", r"welfare"),
    ("wages", r"gross|total *(wage|salary|earning)"),
    ("wages", r"wage|salary|earning|net *pay"),
    ("wages", r"basic"),
]
NUMERIC = {"days_paid", "days_worked", "bonus", "pf", "esi", "welfare", "wages", "workers"}
COLUMNS = ["file", "sheet", "row", "record_type", "emp_code", "name", "gender", "category",
           "designation", "month", "workers", "days_worked", "days_non_mfg", "days_paid", "wages",
           "bonus", "pf", "esi", "welfare"]


def text(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, (dt.date, dt.datetime)):
        return v.strftime("%b-%Y")
    return " ".join(str(v).split())


def number(v):
    s = re.sub(r"[,₹\s]|Rs\.?", "", text(v))
    s = re.sub(r"^\((.*)\)$", r"-\1", s)
    try:
        return float(s)
    except ValueError:
        return None


def map_header(cells):
    """Return {field: column index} for one heading row."""
    found, used = {}, set()
    for field, pattern in FIELDS:
        if field in found:
            continue
        for i, cell in enumerate(cells):
            h = cell.lower()
            if i not in used and h and len(h) < 60 and re.search(pattern, h):
                if field == "wages" and re.search(r"days|rate", h):
                    continue
                found[field] = i
                used.add(i)
                break
    return found


def is_header(m):
    who = {"emp_code", "name", "designation", "category"} & m.keys()
    what = {"wages", "days_paid", "days_worked"} & m.keys()
    return bool(who and what)


def parse_register(rows, file, sheet):
    """Employee-wise registers: any layout with recognisable headings."""
    out, cols, start = [], None, 0
    for n, row in enumerate(rows):
        cells = [text(c) for c in row]
        m = map_header(cells)
        if is_header(m):
            cols, start = m, n + 1
            continue
        if cols is None or n < start:
            continue
        if not any(cells) or re.search(r"\b(grand )?total\b", " ".join(cells), re.I):
            continue
        rec = {"file": file, "sheet": sheet, "row": n + 1, "record_type": "employee"}
        for field, i in cols.items():
            value = cells[i] if i < len(cells) else ""
            rec[field] = number(value) if field in NUMERIC else value
        has_who = rec.get("name") or rec.get("emp_code") or rec.get("designation") or rec.get("category")
        if has_who and any(rec.get(f) is not None for f in ("wages", "days_paid", "days_worked")):
            out.append(rec)
    return out


def parse_manday(rows, file, sheet):
    """Monthly man-day return: direct workers, contractor workers, other staff."""
    out, section = [], None
    for n, row in enumerate(rows):
        cells = [text(c) for c in row] + [""] * 20
        line = " ".join(cells).lower()
        if "employed directly" in line:
            section = "Direct"
        elif "through contractor" in line:
            section = "Contractor"
        elif "other staff" in (cells[0] + " " + cells[2]).lower():
            section = "Other staff"
        base = {"file": file, "sheet": sheet, "row": n + 1}
        sl = number(cells[0])
        if section in ("Direct", "Contractor") and sl and 1 <= sl <= 15 and cells[1]:
            if "total" in cells[1].lower():
                continue
            # male: workers col D, wages F, days H; female: E, G, I
            for gender, w, pay, days in (("Male", 3, 5, 7), ("Female", 4, 6, 8)):
                if number(cells[pay]) or number(cells[days]):
                    out.append({**base, "record_type": "monthly total", "category": section,
                                "gender": gender, "month": cells[1], "workers": number(cells[w]),
                                "wages": number(cells[pay]), "days_paid": number(cells[days])})
        elif section == "Other staff" and sl and re.search("[a-z]{3}", cells[1], re.I):
            made, other = number(cells[4]), number(cells[5])
            out.append({**base, "record_type": "annual total", "category": cells[1],
                        "days_worked": made, "days_non_mfg": other,
                        "days_paid": number(cells[6]), "wages": number(cells[7])})
    return out


def read_tables(path):
    """Yield (sheet or page name, list of rows)."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                rows = [r for t in page.extract_tables() for r in t]
                if not rows:  # no ruled table: split text lines on wide gaps
                    lines = (page.extract_text(layout=True) or "").splitlines()
                    rows = [re.split(r"\s{2,}", ln.strip()) for ln in lines if ln.strip()]
                yield f"page {i}", rows
    elif ext == ".csv":
        yield "csv", pd.read_csv(path, header=None, dtype=object, sep=None,
                                 engine="python").values.tolist()
    else:
        for name, df in pd.read_excel(path, sheet_name=None, header=None).items():
            yield name, df.values.tolist()


def extract(path):
    records, problems = [], []
    try:
        for sheet, rows in read_tables(path):
            if not rows:
                problems.append((path.name, sheet, "No readable text (scanned page? run OCR first)"))
                continue
            joined = " ".join(text(c) for r in rows for c in r).lower()
            parser = parse_manday if "employed directly" in joined else parse_register
            got = parser(rows, path.name, sheet)
            records += got
            if not got:
                problems.append((path.name, sheet, "No HR records recognised"))
    except Exception as e:  # keep going with the other files
        problems.append((path.name, "", f"Could not read: {e}"))
    return records, problems


def main():
    ap = argparse.ArgumentParser(description="Fetch HR records from Excel, CSV or PDF files")
    ap.add_argument("inputs", nargs="+", help="files or folders")
    ap.add_argument("-o", "--output", default="hr_records.xlsx")
    args = ap.parse_args()

    kinds = {".xls", ".xlsx", ".xlsm", ".csv", ".pdf"}
    files = []
    for item in map(Path, args.inputs):
        files += sorted(item.rglob("*")) if item.is_dir() else [item]
    files = [f for f in files if f.suffix.lower() in kinds
             and f.resolve() != Path(args.output).resolve()]

    records, problems = [], []
    for f in files:
        r, p = extract(f)
        records += r
        problems += p
        print(f"{f.name}: {len(r)} records")

    df = pd.DataFrame(records, columns=COLUMNS)
    summary = (df.groupby(["file", "record_type", "category", "gender"], dropna=False)
               [["days_worked", "days_non_mfg", "days_paid", "wages", "bonus", "pf", "esi", "welfare"]]
               .sum(min_count=1).reset_index())
    with pd.ExcelWriter(args.output, engine="openpyxl") as xl:
        df.to_excel(xl, sheet_name="Records", index=False)
        summary.to_excel(xl, sheet_name="Summary", index=False)
        pd.DataFrame(problems, columns=["file", "sheet", "problem"]).to_excel(
            xl, sheet_name="Problems", index=False)
        for ws in xl.book:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = 16
                for c in col[1:]:
                    if isinstance(c.value, str) and c.value.startswith("="):
                        c.data_type = "s"  # never run text from input files as a formula
    print(f"Saved {len(df)} records to {args.output}; {len(problems)} problem(s) listed.")


if __name__ == "__main__":
    main()
