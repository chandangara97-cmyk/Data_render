"""Shared by the four fetch scripts: find files, read them, save results."""
import argparse
import re
from pathlib import Path

import pandas as pd

from hr_fetch import number, read_tables, text

UNITS = {"lakh": 100000, "lac": 100000, "crore": 10000000, "thousand": 1000, "hundred": 100}


def unit_of(rows):
    """Unit stated near the top of a sheet or page, e.g. 'Rs. in Lakhs'."""
    head = " ".join(text(c) for r in rows[:15] for c in r).lower()
    m = re.search(r"(?:in|rs\.?|₹|amount)\W{0,6}(lakh|lac|crore|thousand|hundred)", head)
    return m.group(1) if m else "not stated"


def amount_lines(rows, least):
    """Yield (row number, item name, amounts) for rows with at least `least` figures."""
    for n, row in enumerate(rows, 1):
        cells = [text(c) for c in row]
        start = next((i for i, c in enumerate(cells) if re.search("[A-Za-z]{3}", c)), None)
        if start is None:
            continue
        values = [0.0 if c in ("-", "–") else number(c) for c in cells[start + 1:]]
        values = [v for v in values if v is not None]
        if len(values) >= least:
            yield n, cells[start], values


def run(title, parse, default_output):
    """parse(rows, file, sheet) returns a list of dicts."""
    ap = argparse.ArgumentParser(description=title)
    ap.add_argument("inputs", nargs="+", help="Excel, CSV or PDF files, or folders")
    ap.add_argument("-o", "--output", default=default_output)
    args = ap.parse_args()
    files = []
    for item in map(Path, args.inputs):
        files += sorted(item.rglob("*")) if item.is_dir() else [item]
    records, problems = [], []
    for f in files:
        if f.suffix.lower() not in {".xls", ".xlsx", ".xlsm", ".csv", ".pdf"}:
            continue
        try:
            for sheet, rows in read_tables(f):
                got = parse(rows, f.name, sheet)
                records += got
                if not got:
                    problems.append({"file": f.name, "sheet": sheet, "problem": "Nothing recognised"})
        except Exception as e:
            problems.append({"file": f.name, "sheet": "", "problem": f"Could not read: {e}"})
    with pd.ExcelWriter(args.output, engine="openpyxl") as xl:
        pd.DataFrame(records).to_excel(xl, sheet_name="Records", index=False)
        pd.DataFrame(problems, columns=["file", "sheet", "problem"]).to_excel(
            xl, sheet_name="Problems", index=False)
        for ws in xl.book:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and c.value.startswith("="):
                        c.data_type = "s"  # input text is never run as a formula
    print(f"{len(records)} records saved to {args.output}; {len(problems)} problem(s).")
