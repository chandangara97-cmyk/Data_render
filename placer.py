"""Decide which ASI item each scanned line belongs to, using the Firebase instructions."""
import html
import json
import re
from pathlib import Path

import localdb

DB = 'https://asi-25-26-default-rtdb.asia-southeast1.firebasedatabase.app/asi_2025_26/'
STOP = {'and', 'the', 'of', 'to', 'on', 'for', 'from', 'with', 'expense', 'expenses',
        'account', 'less', 'add', 'opening', 'closing'}


def get(node):
    return localdb.get(node) or {}


def norm(text):
    text = re.sub(r'\([^)]*\)|\ba/c\b', ' ', str(text).lower().replace('&', ' and '))
    words = [w for w in re.findall(r'[a-z]+', text) if len(w) > 1 and w not in STOP]
    return ' '.join(re.sub(r'ies$', 'y', re.sub(r'([^s])s$', r'\1', w)) for w in words)


HEADINGS = [('liability', r'liabilit|borrowing|payable'), ('asset', r'asset|receivable|inventor|loans (and|&) advances|cash and'),
            ('income', r'revenue|income(?! tax)'), ('expense', r'expense|cost of|consumed|purchases')]
AMOUNT = re.compile(r'\d,\d|\d\.\d\d')


def heading(text, current):
    for side, pattern in HEADINGS:
        if re.search(pattern, text, re.I):
            return side
    return current


def lines(blocks):
    """Yield (label, page, side), taking the side from the last heading above the line."""
    side = ''
    for number, block in enumerate(blocks):
        page = block.get('page_idx', 0) + 1
        if not block.get('table_body'):
            text = block.get('text') or ''
            if len(text) < 90:
                side = heading(text, side)
            continue
        for row in re.findall(r'<tr>(.*?)</tr>', block['table_body'], re.S):
            cells = [html.unescape(c).strip() for c in re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)]
            if not cells:
                continue
            if not any(AMOUNT.search(c) for c in cells[1:]):
                side = heading(cells[0], side)
                continue
            label = ' '.join(cells[:2]) if re.fullmatch(r'\d{6,8}', cells[0]) else cells[0]
            yield label, page, side, number


def allowed(item_side, line_side, label):
    if not line_side or item_side == line_side:
        return True
    # stock figures appear among the expenses of the profit and loss account
    return item_side == 'asset' and line_side == 'expense' and 'stock' in label.lower()


def place(blocks):
    """Return {"label|page": {id, why}}. An empty id sends the line to review."""
    items = get('items')
    folder = Path(__file__).parent
    rules = json.loads((folder / 'rules.json').read_text(encoding='utf-8'))
    words = {norm(w): item for item, rule in rules.items() for w in rule['words']}
    # words added from the page override the built-in ones
    added = json.loads((folder / 'synonyms.json').read_text(encoding='utf-8'))
    try:
        extra = get('synonyms')
    except OSError as err:
        print('Firebase added words not read, continuing without them:', err)
        extra = {}
    for source in (added, extra):
        for item, names in source.items():
            for name in (names.values() if isinstance(names, dict) else names):
                words.setdefault(norm(name), item)
    patterns = []
    for item, data in items.items():
        for rule in data.get('placement') or []:
            if rule and rule.get('match'):
                try:
                    patterns.append((rule.get('order', 99), re.compile(rule['match'], re.I), item))
                except re.error:
                    print('Bad placement pattern for', item)
    out, first = {}, {}
    for label, page, side, table in lines(blocks):
        item, why = words.get(norm(label)), 'word rule'
        if not item:
            hits = [(order, i) for order, pattern, i in patterns if pattern.search(label)]
            best = {i for order, i in hits if order == min(h[0] for h in hits)}
            item, why = (best.pop(), 'instruction pattern') if len(best) == 1 else (None, '')
        if not item:
            continue
        kind = rules.get(item, {}).get('side') or ('income' if item[0] in 'GJ' else 'expense' if item[0] in 'EFH' else '')
        if kind and not allowed(kind, side, label):
            item, why = '', f'{side} line, but the rule is for {kind}'
        # the statement comes first; its notes repeat the same money
        if item.startswith('D_') and first.setdefault(item, page) != page:
            item, why = '', 'already counted from an earlier table'
        out[f'{label}|{page}'] = {'id': item, 'why': why}
    return out
