"""Run every logic together:  python run_all.py balance_sheet.pdf 3cd.pdf [--unit NAME]"""
import argparse, json
import pipeline
from checks import printed_pbt
from logic import common, page_filter, units, notes_map, reconcile, fresh_run

def run_all(paths, unit="unit", scan=None, refine=True):
    scan = scan or pipeline.scan_pages
    seen = {}

    def prepared(path, progress=None):
        pages = []
        for p in [path] if len(paths) == 1 else paths:
            found = common.normalise(scan(p, progress))
            kept, dropped = page_filter.filter_pages(found)
            seen["skipped"] = seen.get("skipped", 0) + dropped
            pages += units.to_rupees(kept)
        seen["pages"] = pages
        return pages

    original, pipeline.scan_pages = pipeline.scan_pages, prepared
    try:   # factor=1: pages are already in rupees
        result = pipeline.run(paths[0], unit=unit, factor=1,
                              refine=refine and len(paths) == 1)
    finally:
        pipeline.scan_pages = original
    notes = notes_map.read_notes(seen["pages"])
    notes_map.apply(result, notes)
    result["check"] = reconcile.check(result, printed_pbt(seen["pages"]))
    result["tax_pages_skipped"], result["from_notes"] = seen["skipped"], notes
    return result

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", nargs="+")
    ap.add_argument("--unit", default="unit")
    ap.add_argument("--clear", metavar="FOLDER", help="saved-results folder used by server.py")
    a = ap.parse_args()
    if a.clear:
        print("Old result cleared:", fresh_run.clear(a.unit, a.clear))
    r = run_all(a.pdf, a.unit)
    out = {k: r[k] for k in ("tax_pages_skipped", "from_notes", "derived", "check")}
    out["items"], out["warnings"] = r["fill"]["filled"], r["fill"]["warnings"]
    with open(a.unit + "_result.json", "w") as f:
        json.dump(out, f, indent=2, default=str)
    print(json.dumps({"check": r["check"], "from_notes": r["from_notes"]}, indent=2))
    raise SystemExit(0 if r["check"]["ok"] else 1)
