"""Write cleaned copies of the inbox files with duplicate records left out.

A duplicate is a copy of a whole file, or a table row whose every value (serial number
aside) matches an earlier row under the same headings, in this or another file.
"""
import csv
import hashlib
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook

from hr_fetch import is_header, map_header, number, read_tables, text

SERIAL = re.compile(r"^(s\.?\s*(l\.?)?\s*no\.?|sr\.?\s*no\.?|serial.*|#)$", re.I)
ID = re.compile(r"(emp|employee|staff|token|ticket).*(code|id|no\b)|^code$", re.I)


def norm(value):
    s = text(value)
    n = number(s)
    return repr(round(n, 4)) if n is not None else s.lower()


def is_heading(cells):
    filled = [c for c in cells if c]
    return is_header(map_header(cells)) or (len(filled) >= 3 and all(number(c) is None for c in filled))


def find_duplicates(rows, where, seen, ids, report):
    """Return the indexes of duplicate rows in one sheet."""
    head, drop = None, []
    for i, row in enumerate(rows):
        cells = [text(c) for c in row]
        if is_heading(cells) and (head is None or is_header(map_header(cells))):
            head = [c.lower() for c in cells]
            continue
        if head is None or not any(number(c) is not None for c in cells):
            continue
        if any("total" in c.lower() for c in cells):
            continue
        pairs = tuple(sorted((head[j] if j < len(head) else str(j), norm(c))
                             for j, c in enumerate(row) if text(c)
                             and not SERIAL.match(head[j] if j < len(head) else "")))
        if len(pairs) < 2:
            continue
        here = f"{where} row {i + 1}"
        if pairs in seen:
            drop.append(i)
            report.append((where, i + 1, "removed", f"same as {seen[pairs]}"))
            continue
        seen[pairs] = here
        key = tuple(v for h, v in pairs if ID.search(h) or re.search("month|period|date", h))
        if any(ID.search(h) for h, _ in pairs):
            if key in ids:  # same person and period, different figures: a person must decide
                report.append((where, i + 1, "kept, please check", f"same ID as {ids[key]}"))
            else:
                ids[key] = here
    return drop


def clean(names, inbox, out):
    """Make the cleaned copies. Returns {original name: cleaned name} and the report."""
    out.mkdir(parents=True, exist_ok=True)
    hashes, seen, ids, report, made = {}, {}, {}, [], {}
    for name in sorted(names):
        source, ext = inbox / name, Path(name).suffix.lower()
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest in hashes:
            report.append((name, "", "removed", f"whole file is a copy of {hashes[digest]}"))
            continue
        hashes[digest] = name
        target = out / (name + ".xlsx" if ext == ".xls" else name)
        try:
            if ext == ".csv":
                with open(source, newline="", encoding="utf-8-sig", errors="replace") as f:
                    sample = f.read(4096)
                    f.seek(0)
                    delimiter = max(",;\t|", key=sample.count)
                    rows = list(csv.reader(f, delimiter=delimiter))
                for i in find_duplicates(rows, name, seen, ids, report):
                    rows[i] = [""] * len(rows[i])  # blanked, so row numbers stay the same
                with open(target, "w", newline="", encoding="utf-8") as f:
                    csv.writer(f, delimiter=delimiter).writerows(rows)
            elif ext in (".xlsx", ".xlsm", ".xls"):
                if ext == ".xls":
                    book = Workbook()
                    book.remove(book.active)
                    for sheet, rows in read_tables(source):
                        ws = book.create_sheet(sheet[:31])
                        for row in rows:
                            ws.append([None if v != v else v for v in row])
                else:
                    book = load_workbook(source, data_only=True)
                for ws in book.worksheets:
                    rows = list(ws.iter_rows(values_only=True))
                    for i in find_duplicates(rows, f"{name} / {ws.title}", seen, ids, report):
                        for cell in ws[i + 1]:
                            if cell.value is not None:
                                cell.value = None
                book.save(target)
            else:
                target.write_bytes(source.read_bytes())
        except Exception as e:  # pass the file on unchanged, and say so
            target.write_bytes(source.read_bytes())
            report.append((name, "", "not checked", str(e)))
        made[name] = target.name
    return made, report


def write_report(report, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file or sheet", "row", "action", "reason"])
        for line in report:
            w.writerow(["'" + c if isinstance(c, str) and c.startswith(("=", "+", "@", "-")) else c
                        for c in line])
