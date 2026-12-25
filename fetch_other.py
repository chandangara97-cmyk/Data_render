#!/usr/bin/env python3
"""Any other table: every non-empty row, column by column, with nothing interpreted."""
from common import run
from hr_fetch import text


def parse(rows, file, sheet):
    out = []
    for n, row in enumerate(rows, 1):
        cells = [text(c) for c in row]
        if any(cells):
            out.append({"file": file, "sheet": sheet, "row": n,
                        **{f"column_{i}": c for i, c in enumerate(cells, 1) if c}})
    return out


if __name__ == "__main__":
    run(__doc__, parse, "other.xlsx")
