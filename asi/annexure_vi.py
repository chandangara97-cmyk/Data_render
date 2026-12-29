import re
def norm(s): return " ".join(str(s).lower().split())

_END = re.compile(r'(Fixed Asset|Manufacturing|Current Asset|Current Liabilit\w+|'
                  r'P & L Account|Liability Side|Capital Account)(?:\s*\([^)]*\))?'
                  r'\s+([C-J])\s+(\d+(?:\.\d+)?)(?!\d)')

def build(blockchecks):
    idx, clash = {}, set()
    for blk in "CDEFGHIJ":
        text, last = blockchecks.get(blk, ""), 0
        for m in _END.finditer(text):
            name, last = text[last:m.start()].strip(), m.end()
            # text holding a section heading or the page title is not one item name
            if not name or len(name) > 90 or re.search(r'\d\.\s|Annexure|Block', name):
                continue
            num = {"2.1": "2i", "2.2": "2ii"}.get(m.group(3), m.group(3))
            key, code = norm(name), f"{m.group(2)}_{num}"
            if idx.get(key, code) != code: clash.add(key)
            idx[key] = code
    for k in clash: idx.pop(k, None)     # same name under two items: map by hand
    return idx
