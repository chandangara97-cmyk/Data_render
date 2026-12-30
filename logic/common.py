"""Shared helper: every scanner shape becomes {'cells': [...]} or {'text': ...}."""
from extract import _blocks, _split_row, _amounts

def normalise(pages):
    out = []
    for page in pages:
        blocks = []
        for _, rows, text in _blocks(page):
            if text:
                blocks.append({"text": text})
            blocks += [{"cells": [str(c) for c in r]} for r in rows]
        out.append(blocks)
    return out

def page_text(page):
    return "\n".join(b.get("text") or " ".join(b["cells"]) for b in page)

def row(block):
    """(label, current year amount) or (None, None)."""
    r = _split_row(block.get("cells") or [])
    return (r[0], _amounts(r)[0]) if r else (None, None)
