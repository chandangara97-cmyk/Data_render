#!/usr/bin/env python3
"""Balance sheet / profit and loss from Excel, CSV, PDF or photo: head, entry, values, ASI head."""
from pathlib import Path

from fetch_entries import WIDTHS, check_totals, lines_of, parse
from hr_fetch import read_tables, text

COLUMNS = ["file", "head", "entry", "current_year", "previous_year", "asi_head", "remark"]


def as_line(row):
    return "  ".join(f"{c:.2f}" if isinstance(c, (int, float)) and c == c else text(c) for c in row)


def from_file(path, name=None):
    path, name = Path(path), name or Path(path).name
    if path.suffix.lower() in {".xls", ".xlsx", ".xlsm", ".csv"}:
        out = []
        for sheet, rows in read_tables(path):
            out += check_totals([parse([as_line(r) for r in rows], f"{name} / {sheet}")], name)
    else:
        widths = WIDTHS if path.suffix.lower() != ".pdf" else WIDTHS[:1]
        out = check_totals([parse(lines_of(path, w), name) for w in widths], name)
    return [dict(zip(COLUMNS, r)) for r in out]


if __name__ == "__main__":
    import argparse
    import pandas as pd
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+")
    ap.add_argument("-o", "--output", default="balance_sheet.xlsx")
    a = ap.parse_args()
    rows = [r for f in a.files for r in from_file(f)]
    pd.DataFrame(rows, columns=COLUMNS).to_excel(a.output, index=False)
    print(f"{len(rows)} entries saved to {a.output}")
