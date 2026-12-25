#!/usr/bin/env python3
"""Fixed asset schedule lines: asset name and every figure in column order."""
from common import amount_lines, run, unit_of


def parse(rows, file, sheet):
    unit = unit_of(rows)
    return [{"file": file, "sheet": sheet, "row": n, "asset": item, "unit": unit,
             **{f"column_{i}": x for i, x in enumerate(v, 1)}}
            for n, item, v in amount_lines(rows, 5)]


if __name__ == "__main__":
    run(__doc__, parse, "fixed_assets.xlsx")
