"""Every printed 'Total' must equal the lines above it."""
import re
from extract import _split_row, _amounts, CASH_FLOW

_TOTAL = re.compile(r"^(?:grand |sub[ -]?|net )?total\b(?! outstanding)", re.I)

def printed_pbt(pages):
    """Profit before tax as printed on the P&L, in the statement's own units."""
    for page in pages:
        for block in page:
            row = _split_row(block.get("cells") or []) if isinstance(block, dict) else None
            if row and re.match(r"(net )?profit ?[/(]?(loss\)? )?before tax|net profit ?(\(loss\))? after depreciation", row[0], re.I):
                return _amounts(row)[0]

def failed_totals(pages):
    """[(total label, printed, [(line label, amount), ...])] for totals that do not add up."""
    bad, stack, open_rows, cash_flow, working = [], [], [], False, False
    for page in pages:
        for block in page:
            cells = block.get("cells") if isinstance(block, dict) else None
            if not cells: continue
            joined = " ".join(map(str, cells)).lower()
            if CASH_FLOW.search(joined): cash_flow = True
            elif re.match(r"\s*(notes to|schedules? annexed|balance sheet)", joined): cash_flow = False
            if cash_flow: continue
            if re.match(r"\s*sch\w*[\s.:\-]*\d", joined): stack, open_rows, working = [], [], "consumed" in joined   # a movement schedule is not a plain sum
            numbers = [c for c in map(str, cells) if re.fullmatch(r"\(?-?[\d,]+\.\d\d\)?|-", c)]
            if len(numbers) > 2: working = True   # inner and outer columns: cannot be added down
            row = _split_row(cells)
            if len(numbers) == len(cells) and numbers: row = ["Total (unlabelled)"] + numbers
            if not row or len(row) < 2: continue
            label, (amt, _) = row[0], _amounts(row)
            if amt is None: continue
            if not _TOTAL.match(label):
                stack.append(-abs(amt) if re.match(r"\s*less\b", str(cells), re.I) or re.match(r"less\b", joined) else amt); open_rows.append((label, amt))
                continue
            run, found = 0, None
            for n, value in enumerate(reversed(stack), 1):
                run += value
                if abs(run - amt) <= max(0.02, abs(amt) * 1e-6):
                    found = n; break
            if found:      # later, larger totals add this one as a single line
                del stack[-found:]
            elif open_rows and not working:
                bad.append((label, amt, open_rows))
                stack.clear()
            stack.append(amt); open_rows = []
    return bad
