from .engine import big

def scrutiny(V):
    g = lambda k: big(V.get(k)) or 0
    tin  = (g("F_1")+g("F_2i")+g("F_2ii")+g("F_3")+g("F_4")+g("F_6")+g("F_7")
            +g("F_8")+g("F_11")+g("H_23")+g("I_7"))
    tout = (g("J_12_G")-(g("J_12_H")+g("J_12_I")+g("J_12_J")-g("J_12_K"))
            +(g("D_6_close")-g("D_6_open"))
            +(g("G_1")+g("G_2")+g("G_3")+g("G_4")+g("G_6")
              +g("G_7")+g("G_8")+g("G_11")+g("F_7")))
    gva = tout - tin
    return {"R_1":tin,"R_2":tout,"R_3":gva,"R_4":gva-g("C_13_dep"),
            "R_5":gva-g("C_13_dep")-(g("F_9")+g("F_10")),
            "R_6":g("E_10")+g("E_11")+g("E_12")+g("E_13"),
            "R_7":(gva-g("C_13_dep")-(g("F_9")+g("F_10"))
                   -(g("E_10")+g("E_11")+g("E_12")+g("E_13"))),
            "R_8":(g("J_12_M")+(g("G_1")+g("G_2")+g("G_3")+g("G_4")+g("G_6")
                   +g("G_7")+g("G_8")+g("G_11")+g("F_7"))-tin),
            "R_9":gva-((g("J_12_M")+(g("G_1")+g("G_2")+g("G_3")+g("G_4")+g("G_6")
                    +g("G_7")+g("G_8")+g("G_11")+g("F_7"))-tin)),
            "R_10":(tout/tin) if tin else None,
            "R_11":(g("J_12_J")/g("J_12_G")) if g("J_12_G") else None,
            "R_12":(g("E_11")/g("E_10")) if g("E_10") else None,
            "R_13":g("D_16"),"R_14":g("C_13_add"),"R_15":g("E_15")}