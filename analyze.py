#!/usr/bin/env python3
"""Summarise any Excel or CSV data: every sheet, every column.

Run: python analyze.py data.xlsx -o analysis.xlsx
"""
import argparse
from pathlib import Path

import pandas as pd

from hr_fetch import map_header, is_header, number, read_tables, text


def columns_of(sheet, rows):
    rows = [[text(c) for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    # heading row: a recognised HR heading, else the first row with the most filled cells
    head = next((i for i, r in enumerate(rows[:20]) if is_header(map_header(r))), None)
    if head is None:
        head = max(range(min(len(rows), 10)), key=lambda i: sum(bool(c) for c in rows[i]))
    body = [r for r in rows[head + 1:] if not any("total" in c.lower() for c in r)]
    out = []
    for i, name in enumerate(rows[head]):
        values = [r[i] for r in body if i < len(r) and r[i]]
        nums = [n for n in map(number, values) if n is not None]
        rec = {"sheet": sheet, "column": name or f"column {i + 1}", "filled": len(values),
               "blank": len(body) - len(values), "distinct": len(set(values)),
               "numbers": len(nums)}
        if nums and len(nums) == len(values):  # totals only for wholly numeric columns
            rec |= {"sum": sum(nums), "min": min(nums), "max": max(nums),
                    "average": sum(nums) / len(nums)}
        out.append(rec)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("-o", "--output", default="analysis.xlsx")
    a = ap.parse_args()
    found = [c for sheet, rows in read_tables(a.file) for c in columns_of(sheet, rows)]
    with pd.ExcelWriter(a.output, engine="openpyxl") as xl:
        pd.DataFrame(found).to_excel(xl, sheet_name="Columns", index=False)
        for row in xl.book["Columns"].iter_rows():
            for c in row:
                if c.data_type == "f":
                    c.data_type = "s"
    print(f"{len(found)} columns analysed")
