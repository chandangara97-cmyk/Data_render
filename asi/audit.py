from .engine import big, dec
from .annexure_vi import build as build_av, norm
from .scrutiny import scrutiny

def audit(unit, V, pl_rows, blockchecks, bs_checks, manual_flags):
    wrong = []
    for name, got, exp in bs_checks:
        d = None if big(got) is None or big(exp) is None else big(got)-big(exp)
        if d not in (None,0) and abs(d) > 1:
            wrong.append({"check":name,"got":dec(got),"expected":dec(exp),
                          "diff":dec(d),"severity":"error"})
    av = build_av(blockchecks)
    for r in pl_rows:
        hit = av.get(norm(r["particulars"]))
        if hit and hit != r.get("destination"):
            wrong.append({"where":f"PL_Mapping: {r['particulars']}",
                          "mapped_to":r.get("destination"),"annexure_vi":hit,
                          "why":"mapping disagrees with Annexure VI","severity":"warn"})
    wrong.extend(manual_flags)
    s = scrutiny(V)
    if s["R_9"] not in (0, None):
        wrong.append({"check":"GVA direct vs ex-factory","got":dec(s["R_9"]),
                      "why":"must be nil","severity":"error"})
    return {"unit":unit,"wrong":wrong,"scrutiny":s}