"""Read a PDF's own text, so printed digits are not re-guessed by OCR."""
import re
import pdfplumber

MIN_CHARS = 100   # fewer than this: treat the page as a scan

def _cells(chars):
    cells, word, last = [], "", None
    for c in sorted(chars, key=lambda c: c["x0"]):
        if last is not None:
            gap = c["x0"] - last
            if gap > 0.6 * c["size"]:
                cells.append(word.strip()); word = ""
            elif gap > 0.15 * c["size"]:
                word += " "
        word += c["text"]; last = c["x1"]
    cells.append(word.strip())
    return [x.replace("\u2013", "-").replace("\u2014", "-") for x in cells if x]

_AMT = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?\)?$|^-$")

def _page(page):
    lines = []
    for l in page.extract_text_lines():
        cells = _cells(l["chars"])
        if cells:
            lines.append((cells, max(c["x1"] for c in l["chars"] if c["text"].strip())))
    two = [x1 for c, x1 in lines if len(c) > 2 and _AMT.match(c[-1]) and _AMT.match(c[-2]) and len(c[-1]) > 4]
    out = []
    for cells, x1 in lines:
        lone = (len(cells) > 1 and _AMT.match(cells[-1]) and len(cells[-1]) > 4
                and not _AMT.match(cells[-2]))
        if lone and any(abs(x1 - edge) < 6 for edge in two):   # only last year's column is filled
            cells = cells[:-1] + ["-", cells[-1]]
        out.append({"cells": cells})
    return out

def read(path):
    """One entry per page: a list of {'cells': [...]} rows, or None for a scanned page."""
    out = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            if len(page.chars) < MIN_CHARS:
                out.append(None); continue
            out.append(_page(page))
    return out
