"""Logic 4: filled schedule must give the audited profit before tax."""
from .notes_map import used

def check(result, audited, tolerance=1000):
    if audited is None:
        return {"ok": False, "why": "profit before tax was not read from the P&L"}
    got = result["derived"]["pbt"]
    diff = got - audited
    unplaced = {g["item"]: g.get("amount") for g in result["fill"]["gaps"]
                if "map manually" in g["why"] and not used(g["item"])}
    return {"ok": abs(diff) <= tolerance, "schedule": got, "audited": audited, "difference": diff, "lines_to_map": unplaced}
