from .engine import big

def sumif(pl_rows, key):
    return sum(big(r["amount"]) or 0 for r in pl_rows if r.get("key") == key)

PL_KEYS = {
    "E_4":"E_DIRECT","E_5":"E_CONTRACT","E_7":"E_MGR","E_8":"E_OTHER",
    "E_11":"E11","E_12":"E12","E_13":"E13",
    "F_2i":"F2I","F_2ii":"F2II","F_3":"F3","F_5":"F5","F_8":"F8",
    "F_10":"F10","F_12":"F12","F_15":"F15",
    "H_11":"H_BASIC","H_16":"H16","H_21":"H21",
    "J_DIST":"J_DIST","C_13_dep":"DEP",
}

def build_from_pl(V, pl_rows):
    for dst, key in PL_KEYS.items(): V[dst] = sumif(pl_rows, key)
    return V

def build_totals(V):
    z = lambda k: big(V.get(k)) or 0
    for n in range(1, 15):
        V[f"C_{n}_gross"] = z(f"C_{n}_open")+z(f"C_{n}_reval")+z(f"C_{n}_add")-z(f"C_{n}_ded")
        V[f"C_{n}_dend"]  = z(f"C_{n}_dopen")+z(f"C_{n}_dep")-z(f"C_{n}_dadj")
        V[f"C_{n}_netopen"]  = z(f"C_{n}_open")-z(f"C_{n}_dopen")
        V[f"C_{n}_netclose"] = V[f"C_{n}_gross"]-V[f"C_{n}_dend"]
    V["C_11_gross"] = sum(V[f"C_{n}_gross"] for n in range(2, 11))
    V["C_13_gross"] = V["C_1_gross"]+V["C_11_gross"]+V["C_12_gross"]
    V["D_4"]  = z("D_1")+z("D_2")+z("D_3")
    V["D_7"]  = z("D_4")+z("D_5")+z("D_6")
    V["D_11"] = z("D_7")+z("D_8")+z("D_9")+z("D_10")
    V["D_15"] = z("D_12")+z("D_13")+z("D_14")
    V["D_16"] = V["D_11"]-V["D_15"]
    V["E_6"]  = z("E_4")+z("E_5")
    V["E_10"] = V["E_6"]+z("E_7")+z("E_8")+z("E_9") or z("E_10")   # keep a directly read total
    V["G_5"] = z("G_11")-z("F_11")
    V["G_7"] = z("D_5_close")-z("D_5_open")
    V["H_12"] = sum(z(f"H_{n}") for n in range(1, 12))
    V["H_22"] = sum(z(f"H_{n}") for n in range(13, 22))
    V["H_23"] = V["H_12"]+V["H_22"]
    V["I_7"]  = sum(z(f"I_{n}") for n in range(1, 7))
    V["E_15"] = (z("E_10")+z("E_11")+z("E_12")+z("E_13")
                 + sum(z(f"F_{k}") for k in ["1","2i","2ii","3","4","5","6","7","8","9","10"])
                 + z("H_23")+z("I_7"))
    V["J_12_G"] = sum(z(f"J_{n}_G") for n in range(1, 12))
    V["J_12_H"] = sum(z(f"J_{n}_H") for n in range(1, 12))
    V["J_12_I"] = sum(z(f"J_{n}_I") for n in range(1, 12))
    V["J_12_J"] = sum(z(f"J_{n}_J") for n in range(1, 12))
    V["J_12_K"] = sum(z(f"J_{n}_K") for n in range(1, 12))
    V["J_12_M"] = sum(z(f"J_{n}_M") for n in range(1, 12))
    return V