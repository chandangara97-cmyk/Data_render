"""One entry point for the web page: pick the script that matches the kind of data."""
from pathlib import Path

import fetch_balance_sheet
import fetch_fixed_assets
import fetch_other
from fetch_entries import WIDTHS, check_totals, lines_of, ocr, parse, png
from hr_fetch import parse_manday, parse_register, read_tables

TABLE = {"salary": parse_register, "manday": parse_manday,
         "assets": fetch_fixed_assets.parse, "other": fetch_other.parse}
EXCEL = (".xls", ".xlsx", ".xlsm", ".csv", ".pdf")
PHOTO = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp")


def clean(rows):
    return [{k: v for k, v in r.items() if v == v and v is not None} for r in rows]


def balance(path):
    """Yield progress and entries one sheet or page at a time."""
    fb, ext = fetch_balance_sheet, path.suffix.lower()
    if ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                yield {"status": f"Reading page {i} of {len(pdf.pages)}"}
                words = page.extract_text() or ""
                lines = words.splitlines() if len(words) > 80 else ocr(png(page.to_image(resolution=300).original))
                reads = [parse(lines, f"{path.name} p{i}")]
                yield {"rows": [dict(zip(fb.COLUMNS, r)) for r in check_totals(reads, path.name)]}
    elif ext in PHOTO:
        reads = []
        for n, width in enumerate(WIDTHS, 1):
            yield {"status": f"Reading the photo, pass {n} of {len(WIDTHS)}"}
            reads.append(parse(lines_of(path, width), path.name))
        yield {"status": "Checking totals"}
        yield {"rows": [dict(zip(fb.COLUMNS, r)) for r in check_totals(reads, path.name)]}
    else:
        for sheet, table in read_tables(path):
            yield {"status": f"Reading sheet {sheet}"}
            reads = [parse([fb.as_line(r) for r in table], f"{path.name} / {sheet}")]
            yield {"rows": [dict(zip(fb.COLUMNS, r)) for r in check_totals(reads, path.name)]}


def stream(kind, path):
    path = Path(path)
    ext = path.suffix.lower()
    yield {"status": f"Opening {path.name}"}
    if kind == "balance" and ext in EXCEL + PHOTO:
        for event in balance(path):
            yield {"rows": clean(event["rows"])} if "rows" in event else event
    elif kind in TABLE and ext in EXCEL:
        for sheet, table in read_tables(path):
            yield {"status": f"Reading {sheet}"}
            yield {"rows": clean(TABLE[kind](table, path.name, sheet))}
    else:
        raise ValueError("This file type cannot be used for this kind of data")
    yield {"done": True}
