"""
extract.py — reads mineru_scan output AS-IS.
Shapes (same as test_scanner_adapter.py):
  {'type':'text','page_idx':n,'text':...}
  {'type':'table','page_idx':n,'table_body':'<table>…'}
  {'cells':[...]}
"""
import re, unicodedata
_NUM = re.compile(r'^(?:-?[\d,]+(?:\.\d+)?|\([\d,]+(?:\.\d+)?\))$')

def _cells_from_html(html):
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.S | re.I)
    out = []
    for r in rows:
        cs = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S | re.I)
        out.append([re.sub(r'<[^>]+>', '', c).strip() for c in cs])
    return out

# statement faces (balance sheet, P&L) carry the totals; schedules and notes break them up
_FACE = re.compile(r"\bbalance sheet as (?:at|on)\b|^\s*balance sheet\s*$|^\s*statement of profit (?:and|&) loss", re.I)
_NOTFACE = re.compile(r"^\s*(?:sch(?:edules?|\.)\s*\d|schedules annexed|notes? (?:to|on)\b|cash flow statement)", re.I)

def _blocks(page):
    """(table number or None, rows, text) for each block, in reading order."""
    for n, b in enumerate(page if isinstance(page, list) else [page]):
        if isinstance(b, dict) and b.get("table_body"):
            yield n, _cells_from_html(b["table_body"]), ""
        elif isinstance(b, dict) and b.get("cells"):
            yield None, [b["cells"]], ""
        elif isinstance(b, dict):
            yield None, [], str(b.get("text") or "")
        elif isinstance(b, list):
            yield None, [b], ""

def _to_rows(page):
    page = page if isinstance(page, list) else [page]
    for b in page:
        if isinstance(b, dict):
            if b.get("cells"):        yield b["cells"]
            elif b.get("table_body"): yield from _cells_from_html(b["table_body"])
        elif isinstance(b, list):
            yield b

# amounts the scanner left inside the name cell (comma grouped, so years and note numbers stay)
_TAIL = re.compile(r"\s+(\(?-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?\)?)$")
# "(ij", "(iīi)": roman numbering as the scanner misreads it
_ROMAN = re.compile(r"^\s*\(\s*[ivxījl]{1,4}\)?\s+", re.I)
# a heading, not a sentence that merely mentions the cash flow statement
CASH_FLOW = re.compile(r"^\s*(?:statement of cash flows?\b|cash flow statement)|\bcash flows? from operating", re.I)

def _split_row(cells):
    """Return [name, value cells...]. The name is the first cell holding real words,
    so serial numbers and blank first columns are skipped."""
    cells = [unicodedata.normalize("NFKC", str(c)).strip() for c in cells]
    # an empty current-year cell before last year's figure means nil
    if len(cells) >= 3 and cells[-2] == "" and _NUM.match(cells[-1]):
        cells[-2] = "-"
    if len(cells) == 1:     # text line: peel trailing amounts off the end
        parts, tail = cells[0].split(), []
        while parts and (_NUM.match(parts[-1]) or parts[-1] in ("-", "\u2013", "\u2014")):
            tail.insert(0, parts.pop())
        cells = [" ".join(parts)] + tail
    for i, c in enumerate(cells):
        c = _ROMAN.sub("", c)
        c = re.sub(r"^\s*(?:to|by)\s+(?=\S)", "", c, flags=re.I)
        name = re.sub(r'^\s*(?:(?:\([a-z0-9]{1,4}\)|(?:[a-z]|[ivx]{1,4}|\d{1,3})[).])\s*)+', '', c, flags=re.I)
        name = re.sub(r'^\s*(?:[IVX]{1,5}|\d{1,2})\.?\s+', '', name).strip(" :-")
        if re.search(r'[^\W\d_]{3}', name) and not re.fullmatch(r'[IVXivx]+', name):
            tail = []
            while (m := _TAIL.search(name)):
                tail.insert(0, m.group(1)); name = name[:m.start()].strip(" :-")
            return [name] + tail + cells[i+1:]
    return None

_GLUED = re.compile(r"^\d{1,2}\s+(\(?-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?\)?)$")

def _amounts(cells):
    """(current year, previous year). Indian statements print current year first."""
    # "18 8,03,891.66": note number and amount read into one cell; keep the amount
    found = [_GLUED.sub(r"\1", str(c).strip()).replace(" ", "") for c in (cells or [])[1:]]
    dash = ("-", "\u2013", "\u2014")
    found = [x for x in found if x in dash or _NUM.match(x)]
    note = len(found) > 1 and bool(re.fullmatch(r"\d{1,2}", found[0]))   # a dash is nil, not a note number
    found = ["0" if x in dash else x for x in found]
    # a lone 1-2 digit figure is the note number of a row whose amounts were not read
    if note or (len(found) == 1 and re.fullmatch(r"[1-9]\d?", found[0])):
        found = found[1:]
    vals = [-float(s[1:-1].replace(",", "")) if s.startswith("(")
            else float(s.replace(",", "")) for s in found[-2:]]
    if not vals:
        return None, None
    return vals[0], (vals[1] if len(vals) > 1 else None)

PL_WORDS = ("revenue","income","expenses","materials consumed","employee","depreciation",
            "finance cost","profit","loss","inventories","wages","salary","interest",
            "insurance","rent","repair","freight","power","fuel","consumable","bonus")
BS_WORDS = ("share capital","reserves","borrowings","payable","receivable","inventories",
            "cash","loans","advances","provisions","property","plant","intangible",
            "work in progress","investment")

def _code_in(cells):
    for c in cells or []:
        m = re.fullmatch(r'([A-J])[_\s]?(\d+)(?:[_\s]?([a-z]+))?', str(c).strip())
        if m:
            return f"{m.group(1)}_{m.group(2)}" + (f"_{m.group(3)}" if m.group(3) else "")
    return None

# page furniture, headings, signatures, ageing / related-party lines
_JUNK = re.compile(r"^page\b|membership no|\bm\.\s?no\b|\bdin no|for the year ended|\bas at 3|^notes to|"
                   r"^balance sheet|^statement of profit|^cash flow|undisputed|^ageing|\((?:kmp|relative)\)", re.I)
# real lines with no ASI item: totals whose detail is in the notes, tax, equity, non-operating
_NOT_ASI = re.compile(r"^(?:add:?\s*|less:?\s*)?(?:profit (?:before|after) tax|profit for the year|current tax|"
                      r"deferred tax|earlier year tax|earning|net profit|share capital|reserves and surplus|"
                      r"other expenses$|expenses$|employee benefits? expenses?$|"
                      r"inventories$|other income$|charity|corporate social|fine (?:&|and) penalty|fine on late|bad debts?|"
                      r"preliminary exp|amount written off|weighted average|timing difference|opening balance of deferred)", re.I)

def extract(pages, factor=None):
    pl_rows, bs, notes, raw = [], {}, {}, []
    skipped, cash_flow, face, meta = 0, False, False, {}
    texts = []
    capital, schedule, group = False, "", ""
    for pn, pg in enumerate(pages or []):
        bl = pg if isinstance(pg, list) else [pg]
        ptxt = " ".join(str(b.get("text") or " ".join(map(str, b.get("cells") or [])))
                        for b in bl if isinstance(b, dict)).lower()
        is_pl = "profit" in ptxt or "statement of profit" in ptxt
        is_bs = "balance sheet" in ptxt
        rows = []
        for table, block_rows, text_ in _blocks(pg):
            if text_: texts.append(text_)
            for line in text_.split("\n"):
                if _NOTFACE.search(line): face = False
                elif _FACE.search(line): face = True
            rows += [((len(raw), table) if table is not None else None, table, r) for r in block_rows]
        for _, table, row in rows:
            cells = [str(c).strip().replace("\u2013", "-").replace("\u2014", "-") for c in row]
            raw.extend(cells)
            joined = " ".join(c for c in cells if c)
            if _NOTFACE.search(joined): face = False
            elif _FACE.search(joined): face = True
            tag = {"face": face, "seq": len(raw), "page": pn + 1}   # reading order
            # partners' salary and interest are shown again on the P&L: skip the capital schedule
            if re.match(r"\s*sch\w*[\s.:\-]*\d", joined, re.I):
                capital = bool(re.search(r"partner.{0,3}s?.{0,3}capital", joined, re.I))
            elif re.search(r"balance sheet|profit and loss", joined, re.I): capital = False
            if capital: skipped += 1; continue
            if re.match(r"\s*sch(?:edule)?[\s.:\-]*\d", joined, re.I): schedule, group = joined.lower(), ""
            elif re.match(r"(balance sheet|(statement of )?profit (and|&) loss|for\s*:|notes to)", joined, re.I): schedule, group = "", ""
            elif schedule and joined and not re.search(r"\d", joined): group = joined.lower()
            if schedule: tag["face"] = False
            tag.update(schedule=schedule, group=group)
            code = _code_in(cells)
            cells = _split_row(cells) if cells else None
            if not cells: continue
            cells[0] = re.sub(r"^less\s*:\s*(?=depreciation)", "", cells[0], flags=re.I)
            label, low = cells[0], cells[0].lower()
            # cash flow rows repeat or restate other statements: never add them
            if CASH_FLOW.search(joined): cash_flow = True
            elif re.match(r"notes to|balance sheet|statement of profit", low): cash_flow = False
            if cash_flow or _JUNK.search(label) or _NOT_ASI.search(label):
                skipped += 1; continue
            amt, prev = _amounts(cells)
            if code and amt is not None:
                notes[code] = amt
            elif amt is not None and not is_bs and (is_pl or any(w in low for w in PL_WORDS)):
                pl_rows.append({"particulars": label, "amount": amt,
                                "prev": prev, "key": None, "destination": None, **tag})
            elif amt is not None and (is_bs or any(w in low for w in BS_WORDS)):
                if face or not meta.get(label, {}).get("face"):
                    bs[label], meta[label] = (amt, prev), tag
            elif amt is not None:      # no keyword: still show it for matching
                pl_rows.append({"particulars": label, "amount": amt,
                                "prev": prev, "key": None, "destination": None, **tag})
    text = " ".join(raw + texts).lower()
    unit = factor or next((f for p, f in ((r"in (?:lakh|lac)s?\b|(?:rs\.?|inr|\u20b9|amounts?|figures)\s*(?:in\s*)?(?:lakh|lac)s?\b", 100000), (r"in crores?\b|(?:rs\.?|inr|\u20b9|amounts?|figures)\s*(?:in\s*)?crores?\b", 10000000),
                 (r"in thousands?\b|(?:rs\.?|inr|\u20b9)\s*(?:in\s*)?['\u2018\u2019`\"]\s*000\b", 1000)) if re.search(p, text)), 1)
    if unit != 1:
        up = lambda x: None if x is None else round(x * unit, 2)
        for r in pl_rows:
            r["amount"], r["prev"] = up(r["amount"]), up(r["prev"])
        bs = {k: (up(a), up(b)) for k, (a, b) in bs.items()}
    return {"unit_factor": unit, "pl_rows": pl_rows, "bs": bs, "meta": meta, "notes": notes, "raw_cells": raw, "skipped": skipped}