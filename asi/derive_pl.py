from .engine import big, dec

def derive_pl(V):
    g = lambda k: big(V.get(k)) or 0
    revenue = g("J_12_G") - (g("J_12_H")+g("J_12_I")+g("J_12_J")-g("J_12_K"))
    other_income = (g("G_2")+g("G_3")+g("G_4")+g("G_6")+g("G_8")
                    +g("G_10")+g("G_12"))
    total_income = revenue + other_income
    cost_materials = (g("H_23") + g("I_7")
                      - (g("H_11_open")+g("H_21_open")
                         - g("H_11_close")-g("H_21_close")))
    chg_inventory = (g("D_6_open")-g("D_6_close")) + (g("D_5_open")-g("D_5_close"))
    employee_benefits = g("E_10")+g("E_11")+g("E_12")+g("E_13")
    finance_cost = g("F_10")
    depreciation = g("C_13_dep")
    other_exp = sum(g(f"F_{k}") for k in
                    ["1","2i","2ii","3","4","5","6","7","8","9","11","12","13","14","15"])
    total_exp = (cost_materials + chg_inventory + employee_benefits
                 + finance_cost + depreciation + other_exp)
    pbt = total_income - total_exp
    return {"revenue":revenue,"other_income":other_income,"total_income":total_income,
            "cost_materials":cost_materials,"chg_inventory":chg_inventory,
            "employee_benefits":employee_benefits,"finance_cost":finance_cost,
            "depreciation":depreciation,"other_expenses":other_exp,
            "total_expenses":total_exp,"pbt":pbt}

def reconcile_to_book(derived, book, unit="", scale=1):
    rows, deltas = [], []
    for k in ["revenue","other_income","cost_materials","chg_inventory",
              "employee_benefits","finance_cost","depreciation","other_expenses",
              "total_income","total_expenses","pbt"]:
        d = (derived.get(k) or 0) - (book.get(k) or 0)*scale
        rows.append({"line":k,"asi":dec(derived.get(k)),
                     "book":dec((book.get(k) or 0)*scale),"diff":dec(d)})
        if d: deltas.append({"line":k,"diff":dec(d)})
    reasons = []
    if abs(derived["pbt"] - (book.get("pbt") or 0)*scale) > 1:
        reasons.append("ASI profit excludes freight (F_12-F_15) from input; excludes "
                       "non-ASI items; emoluments = E_10+E_11+E_12+E_13 (incl. 2.26 supplements)")
    return {"unit":unit,"rows":rows,"deltas":deltas,"reasons":reasons}