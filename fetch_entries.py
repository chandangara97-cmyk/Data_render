#!/usr/bin/env python3
"""Pick each entry of a balance sheet or P&L: head, entry, values, ASI schedule head.

Needs:  pip install pillow openpyxl pdfplumber   and the Tesseract OCR program
Run:    python fetch_entries.py statement.jpg [more files] -o entries.xlsx
"""
import argparse
import io
import re
import subprocess
from pathlib import Path

from openpyxl import Workbook

AMOUNT = re.compile(r"\(?-?(?:\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+\.\d{2})\)?|(?<=\s)[-–—](?=\s|$)")
# (words in the entry, ASI head). First match wins.
ASI = [
    (r"revenue from operation", "Blocks G and J (split products, services, trading)"),
    (r"other income", "Block G (split by type of income)"),
    (r"material.*consumed|cost of material", "Blocks H and I (inputs consumed)"),
    (r"changes? in inventor", "Block D items 5 and 6 (stock)"),
    (r"employee", "Block E items 10 to 13 (split salary, bonus, PF, welfare)"),
    (r"finance cost|interest paid", "Block F item 10 (interest paid)"),
    (r"depreciation", "Block C column 9 (depreciation for the year)"),
    (r"other expense", "Block F (split using the note)"),
    (r"trade receivable|debtor", "Block D item 9 (sundry debtors)"),
    (r"trade payable|creditor", "Block D item 12 (sundry creditors)"),
    (r"cash", "Block D item 8 (cash and bank)"),
    (r"short.?term borrow", "Block D item 13 (short-term loans)"),
    (r"other current liabilit", "Block D item 14"),
    (r"other current asset", "Block D item 10"),
    (r"inventor", "Block D item 7 (split using the note)"),
    (r"property|plant|fixed asset|work.in.progress", "Block C (use the fixed asset schedule)"),
    (r"tax|earning|basic|diluted", "Not entered in the schedule"),
]
HEADS = r"^(revenue|income|expenses|tax expense|earnings per|assets|equity and liabilities|" \
        r"shareholder|non.?current (assets|liabilities)|current (assets|liabilities))"
SKIP = r"\btotal (revenue|income|expense|asset|equity|liabilit)|^(total|sub.?total|particulars)|profit.{0,12}(before|for the|from)"


WIDTHS = (2200, 3600)  # photos are read at two sizes


def ocr(image_bytes):
    run = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "6"],
                         input=image_bytes, capture_output=True, check=True)
    return run.stdout.decode("utf-8", "replace").splitlines()


def png(image, width=2200):
    image = image.convert("L")
    if image.width < width:  # enlarge small photos so OCR can read the digits
        image = image.resize((width, int(image.height * width / image.width)), 1)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def lines_of(path, width):
    if path.suffix.lower() != ".pdf":
        from PIL import Image, ImageOps
        return ocr(png(ImageOps.exif_transpose(Image.open(path)), width))
    import pdfplumber
    lines = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            lines += text.splitlines() if len(text) > 80 else ocr(png(page.to_image(resolution=300).original, width))
    return lines


def clean(name):
    name = re.sub(r"[|\[\]{}_=]", " ", name)
    # drop serial numbering: IV.  (2)  a)  3.
    name = re.sub(r"^\W*((?:[IVXl1]{1,5}|\d{1,2}|[a-hA-H])[.)]|\(\w{1,4}\)|[IVX]{2,5}\b|I\b)\s*", "", name.strip())
    name = re.sub(r"(\s+(\d{1,2}[.,]?|[^A-Za-z0-9\s()]{1,3}[.,]?))+\s*$", "", name)  # note number, stray marks
    return " ".join(name.split()).strip(" .:-'\"")


def value(s):
    if s in ("-", "–", "—"):
        return 0.0
    n = float(s.strip("()").replace(",", ""))
    return -n if s.startswith("(") else n


def parse(lines, file):
    head, out, totals = "", [], []
    for line in lines:
        line = line.replace("|", " ").rstrip()
        found = list(AMOUNT.finditer(line))
        name = clean(line[:found[0].start()] if found else line)
        low = name.lower()
        if len(re.findall("[a-z]", low)) < 3:
            continue
        if not found:
            if re.search(HEADS, low):
                head = name
            continue
        if re.search(SKIP, low):
            if "total" in low:
                totals.append((head, [value(m.group()) for m in found][-2:]))
                head = ""
            continue
        values = [value(m.group()) for m in found][-2:]
        if not any(values):
            continue
        group = head or ("Revenue" if re.search(r"revenue|other income", low) else "")
        asi = next((a for p, a in ASI if re.search(p, low)), "Check: no head matched")
        start = found[-len(values)].start()
        broken = start > 0 and not line[start - 1].isspace()  # stray mark touching the number
        out.append([file, group, name, values[0], values[1] if len(values) > 1 else None, asi,
                    "Check: figure may be misread" if broken or len(values) != 2 else ""])
    return out, totals


def check_totals(reads, file):
    """Use the printed totals to prove the figures; repair one from another reading if it then tallies."""
    out, totals = reads[0]
    for group, printed in totals:
        rows = [x for x in out if x[1] == group or (group == "" and x[1] == "Revenue")]
        for col, total in zip((3, 4), printed):
            gap = lambda: round(total - sum(x[col] or 0 for x in rows), 2)
            for row in rows:
                for other, _ in reads[1:]:
                    for alt in other:
                        if (abs(gap()) > 1 and alt[2] == row[2] and alt[col] is not None
                                and abs(gap() - (alt[col] - (row[col] or 0))) <= 1):
                            row[col] = alt[col]
                            row[6] = "Repaired from a second reading; total tallies"
            if rows and abs(gap()) > 1:
                year = "current" if col == 3 else "previous"
                out.append([file, group or "Revenue", f"TOTAL DOES NOT TALLY ({year} year)", None, None,
                            "Compare these figures with the statement", f"Difference {gap():,.2f}"])
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("-o", "--output", default="entries.xlsx")
    args = ap.parse_args()
    wb = Workbook()
    ws = wb.active
    ws.append(["File", "Head", "Entry", "Current year", "Previous year", "ASI schedule head", "Remark"])
    for f in args.files:
        for row in check_totals([parse(lines_of(f, w), f.name) for w in WIDTHS], f.name):
            ws.append(row)
            print(" | ".join(str(v) for v in row[1:5] + row[6:] if v not in ("", None)))
    for col, width in zip("ABCDEFG", (22, 20, 45, 18, 18, 52, 10)):
        ws.column_dimensions[col].width = width
    for r in ws.iter_rows(min_row=2):
        for c in r:
            if c.data_type == "f":
                c.data_type = "s"
        r[3].number_format = r[4].number_format = "#,##0.00"
    wb.save(args.output)


if __name__ == "__main__":
    main()
