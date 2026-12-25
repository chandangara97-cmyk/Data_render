"""One entry point for the web page: pick the script that matches the kind of data."""
from pathlib import Path

import fetch_balance_sheet
import fetch_fixed_assets
import fetch_other
from hr_fetch import parse_manday, parse_register, read_tables

TABLE = {"salary": parse_register, "manday": parse_manday,
         "assets": fetch_fixed_assets.parse, "other": fetch_other.parse}
EXCEL = (".xls", ".xlsx", ".xlsm", ".csv", ".pdf")
PHOTO = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp")


def extract(kind, path):
    path = Path(path)
    ext = path.suffix.lower()
    if kind == "balance" and ext in EXCEL + PHOTO:
        rows = fetch_balance_sheet.from_file(path)
    elif kind in TABLE and ext in EXCEL:
        rows = [r for sheet, table in read_tables(path) for r in TABLE[kind](table, path.name, sheet)]
    else:
        raise ValueError("This file type cannot be used for this kind of data")
    columns = list(dict.fromkeys(k for r in rows for k in r))
    clean = [[None if r.get(c) != r.get(c) else r.get(c) for c in columns] for r in rows]
    return {"columns": columns, "rows": clean}
