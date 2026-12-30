"""Logic 2: convert each page to full rupees using its own header."""
import re

_UNITS = [(1000, r"(?:rs\.?|₹|inr)\W{0,4}000\b|in thousands?\b"),
          (100000, r"(?:rs\.?|₹|inr|figures|amounts?)\s*(?:in\s*)?(?:lakh|lac)s?\b"),
          (10000000, r"(?:rs\.?|₹|inr|figures|amounts?)\s*(?:in\s*)?crores?\b")]
_AMOUNT = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{2,3})+(?:[.:]\d\d)?|\d+[.:]\d\d)(?![\d.,%])")
_NOT_MONEY = re.compile(r"per share|\bratios?\b|\(times\)|number of shares", re.I)

def _header(text):
    return next((f for f, p in _UNITS if re.search(p, text, re.I)), None)

def _scale(cell, factor):
    def up(m):
        return f"{float(m[1].replace(',', '').replace(':', '.')) * factor:.2f}"
    return _AMOUNT.sub(up, cell)

def to_rupees(pages):
    """Call once per file: a page with no header keeps the previous page's unit."""
    out, factor = [], 1
    for page in pages:
        text = "\n".join(b.get("text") or " ".join(b["cells"]) for b in page)
        factor = _header(text) or factor
        out.append([b if factor == 1 or "cells" not in b
                    or _NOT_MONEY.search(" ".join(b["cells"]))
                    else {"cells": [_scale(c, factor) for c in b["cells"]]}
                    for b in page])
    return out
