def text(res):
    out = [f"UNIT: {res.get('unit','')}", ""]
    out.append(f"GAPS: {len(res.get('gaps',[]))}  WRONG: {len(res.get('wrong',[]))}")
    out.append("\n== DATA GAPS ==")
    for g in res.get("gaps",[]):
        out.append(f"  [{g.get('item')}] {g.get('why')}")
    out.append("\n== WRONG DATA ==")
    for w in res.get("wrong",[]):
        out.append(f"  ({w.get('severity','error')}) {w.get('check') or w.get('where')}: {w.get('why') or w.get('diff')}")
    return "\n".join(out)