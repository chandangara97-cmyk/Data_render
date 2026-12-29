import json, os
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

def run(path, unit=None, book_pl=None, scale=1, refine=True, reorder=None):
    # clean-up turns pages into images, which would discard a text layer
    if refine and path.lower().endswith(".pdf"):
        refine = all(p is None for p in textlayer.read(path))
    if refine:
        path = refine_pdf(path, reorder=reorder) if path.lower().endswith(".pdf") else path
    pages = scan_pages(path)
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
    # hold back lines whose printed total does not add up
    held, unit_factor = [], ext["unit_factor"]
    for total, printed, lines in failed_totals(pages):
        doubt = {(l, round(a * unit_factor, 2)) for l, a in lines}
        bad = [r for r in ext["pl_rows"] if (r["particulars"], r["amount"]) in doubt]
        bad += [{"particulars": k, "amount": v[0], "prev": v[1]}
                for k, v in ext["bs"].items() if (k, v[0]) in doubt]
        ext["pl_rows"] = [r for r in ext["pl_rows"] if (r["particulars"], r["amount"]) not in doubt]
        ext["bs"] = {k: v for k, v in ext["bs"].items() if (k, v[0]) not in doubt}
        held += [{"item": r["particulars"], "amount": r["amount"], "previous": r.get("prev"),
                  "why": f"no item matched: held, '{total}' {printed:,.2f} does not add up"} for r in bad]
    V = {}
    def bs_code(label):
        return (match(label) or {}).get("item")
    f = fill(unit or os.path.basename(path), V, ENTRIES, bs_code,
             ext["pl_rows"], ext["bs"], notes=ext["notes"], meta=ext["meta"])
    f["gaps"] += held
    f["warnings"] += [{"item": h["item"], "why": h["why"].split(": ", 1)[1]} for h in held]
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