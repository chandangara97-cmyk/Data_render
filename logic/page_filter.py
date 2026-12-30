"""Logic 1: drop income-tax depreciation pages (they are not accounts)."""
import re
from .common import page_text

_TAX = re.compile(r"depreciation allowable|as per the income[- ]?tax act"
                  r"|\bblock\s*\d{1,2}\s*%", re.I)

def filter_pages(pages):
    kept = [p for p in pages if not _TAX.search(page_text(p))]
    return kept, len(pages) - len(kept)
