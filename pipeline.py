import hashlib, json, os
from refine import refine_pdf
from scan_bridge import pages as scan_pages
from extract import extract
from checks import failed_totals, printed_pbt
import textlayer
from match import make_matcher
import base
from asi.filler import fill
from asi.audit import audit
from asi.scrutiny import scrutiny
from asi.derive_pl import derive_pl, reconcile_to_book

ENTRIES  = json.load(open("data/entries.json"))
BLOCKCHK = json.load(open("data/blockChecks.json"))

CACHE = "data/cache"

def read_pages(path, refine, reorder):
    """Pages of a file. A file already read with the same settings is not scanned again."""
    key = hashlib.sha256()
    with open(path, "rb") as f: key.update(f.read())
    key.update(repr((refine, reorder, os.environ.get("MINERU_TIER"), os.environ.get("MINERU_OCR_MODE"))).encode())
    saved = os.path.join(CACHE, key.hexdigest() + ".json")
    if os.path.isfile(saved):
        with open(saved, encoding="utf-8") as f: return json.load(f), path
    # clean-up turns pages into images, which would discard a text layer
    if refine and path.lower().endswith(".pdf") and all(p is None for p in textlayer.read(path)):
        path = refine_pdf(path, reorder=reorder)
    pages = scan_pages(path)
    os.makedirs(CACHE, exist_ok=True)
    with open(saved, "w", encoding="utf-8") as f: json.dump(pages, f)
    return pages, path

def run(path, unit=None, book_pl=None, scale=1, refine=True, reorder=None):
    pages, path = read_pages(path, refine, reorder)
    ext = extract(pages)
    rules, source = base.load()
    match = make_matcher(BLOCKCHK, "data/synonyms.json", rules["synonyms"])
    place = base.placer(rules)
    kept = []
    for r in ext["pl_rows"]:
        hit = match(r["particulars"])
        if hit: r["destination"] = hit["item"]
        else:
            rule = place(r["particulars"])
            if rule and rule[0] == "skip" and r["particulars"].strip().lower() not in ("sale", "sales"):
                ext["skipped"] += 1; continue
            if rule and rule[0] != "skip": r["destination"] = rule[1]
        kept.append(r)
    ext["pl_rows"] = kept
    # a total that does not add up is reported; its lines stay, to be checked
    unit_factor = ext["unit_factor"]
    doubts = [{"item": total, "why": f"printed total {printed:,.2f} does not add up: check "
               f"the {len(lines)} line(s) read above it"} for total, printed, lines in failed_totals(pages)]
    V = {}
    def bs_code(label):
        return (match(label) or {}).get("item")
    f = fill(unit or os.path.basename(path), V, ENTRIES, bs_code,
             ext["pl_rows"], ext["bs"], notes=ext["notes"], meta=ext["meta"])
    f["warnings"] += doubts
    a = audit(unit or "", V, ext["pl_rows"], BLOCKCHK, [], [])
    s = scrutiny(V)
    d = derive_pl(V)
    book = printed_pbt(pages)
    if book is not None and abs(d["pbt"] - book * unit_factor) > max(1000, unit_factor):
        f["warnings"].append({"item": "P&L", "why": f"filled items give profit before tax {d['pbt']:,.0f}, "
                              f"the accounts print {book * unit_factor:,.0f}: check before use"})
    rec = reconcile_to_book(d, book_pl or {}, unit or "", scale) if book_pl else None
    return {"unit": unit, "refined_pdf": path, "pages": len(pages),
            "extracted": ext, "fill": f, "V": V, "audit": a,
            "scrutiny": s, "derived": d, "base": rules, "source": source, "reconcile": rec}