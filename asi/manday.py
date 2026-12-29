import re
def parse(rows):
    return {"months": rows,
            "totals": {"sched":sum(r["sched"] for r in rows),
                       "m_days":sum(r["m_days"] for r in rows),
                       "f_days":sum(r["f_days"] for r in rows),
                       "m_wages":sum(r["m_wages"] for r in rows),
                       "f_wages":sum(r["f_wages"] for r in rows)}}

def validate(md, pl_wages):
    issues = []
    if any(r["sched"] > 60 for r in md["months"]):
        issues.append({"where":"col C scheduled working days","why":"not days - mis-labelled","severity":"error"})
    if any(not re.fullmatch(r'\d{4}-\d{2}', r["month"]) for r in md["months"]):
        issues.append({"where":"month labels","why":"date-parse artifact","severity":"error"})
    if all(r.get("absence") in (None,"",0) for r in md["months"]):
        issues.append({"where":"absence column","why":"blank all months","severity":"gap"})
    if all(r.get("workers_first")==0 for r in md["months"]) and md["totals"]["m_days"]>0:
        issues.append({"where":"workers in employment","why":"0 all months","severity":"error"})
    mw = md["totals"]["m_wages"]+md["totals"]["f_wages"]
    if pl_wages is not None and mw != pl_wages:
        issues.append({"where":"wages vs P&L","got":f"{mw:,}","expected":f"{pl_wages:,}",
                       "diff":f"{mw-pl_wages:,}","why":"manday wages don't reconcile",
                       "severity":"error"})
    return issues