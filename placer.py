"""Decide which ASI item each scanned line belongs to, using the Firebase instructions."""
import html
import json
import re
import urllib.request
from pathlib import Path

DB = 'https://asi-25-26-default-rtdb.asia-southeast1.firebasedatabase.app/asi_2025_26/'
STOP = {'and', 'the', 'of', 'to', 'on', 'for', 'from', 'with', 'expense', 'expenses',
        'account', 'less', 'add', 'opening', 'closing'}


def get(node):
    with urllib.request.urlopen(DB + node + '.json', timeout=20) as r:
        return json.load(r) or {}


def norm(text):
    text = re.sub(r'\([^)]*\)|\ba/c\b', ' ', str(text).lower().replace('&', ' and '))
    words = [w for w in re.findall(r'[a-z]+', text) if len(w) > 1 and w not in STOP]
    return ' '.join(re.sub(r'ies$', 'y', re.sub(r'([^s])s$', r'\1', w)) for w in words)


def labels(blocks):
    for block in blocks:
        for row in re.findall(r'<tr>(.*?)</tr>', block.get('table_body') or '', re.S):
            cells = [html.unescape(c).strip() for c in re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)]
            if cells:
                yield ' '.join(cells[:2]) if re.fullmatch(r'\d{6,8}', cells[0]) else cells[0]


def place(blocks):
    """Return {line label: {id, why}} for lines with exactly one answer."""
    items = get('items')
    words = {}
    local = json.loads(Path(__file__).with_name('synonyms.json').read_text(encoding='utf-8'))
    for source in (local, get('synonyms')):
        for item, names in source.items():
            for name in (names.values() if isinstance(names, dict) else names):
                words[norm(name)] = item
    rules = []
    for item, data in items.items():
        for rule in data.get('placement') or []:
            if rule and rule.get('match'):
                try:
                    rules.append((rule.get('order', 99), re.compile(rule['match'], re.I), item))
                except re.error:
                    print('Bad placement pattern for', item)
    out = {}
    for label in set(labels(blocks)):
        key = norm(label)
        if not key:
            continue
        if key in words:
            out[label] = {'id': words[key], 'why': 'word list'}
            continue
        hits = [(order, item) for order, pattern, item in rules if pattern.search(label)]
        if hits:
            best = {item for order, item in hits if order == min(h[0] for h in hits)}
            if len(best) == 1:
                out[label] = {'id': best.pop(), 'why': 'instruction pattern'}
    return out
