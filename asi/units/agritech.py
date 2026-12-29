def build(entries, blockchecks):
    from ..blocks import build_totals
    V = {
        "C_1_open": 2630000, "C_1_dopen": 0,
        "C_3_open": 23982245, "C_3_add": 1918703, "C_3_dopen": 6012881, "C_3_dep": 1392165,
        "C_4_open": 57017701, "C_4_add": 11664738+3019606, "C_4_dopen": 18251715,
        "C_4_dep": 4910440+547243,
        "C_5_open": 4789821, "C_5_dopen": 2146509, "C_5_dep": 479047,
        "C_10_open": 1895655, "C_10_add": 362283, "C_10_dopen": 524613, "C_10_dep": 168774,
        "D_1_open": 18520464+861907, "D_1_close": 34795176+1251585,
        "D_5_open": 7893047+9043800, "D_5_close": 5012064+25443805,
        "D_6_open": 25001948, "D_6_close": 14258051,
        "D_8_open": 259439, "D_8_close": 132293,
        "D_9_open": 12154108, "D_9_close": 16194458,
        "D_10_open": 1320785, "D_10_close": 4186054,
        "D_12_open": 0, "D_12_close": 2249403,
        "D_13_open": 23267880, "D_13_close": 32853542,
        "D_14_open": 17562223+175000, "D_14_close": 7768542+286500,
        "D_17_open": 23129859+51997055, "D_17_close": 51233134+55870000,
        "H_16": 3287165, "H_21": 4009356, "H_11": 64090110, "I_7": 0,
        "J_11_G": 113185581, "J_11_H": 2336796, "J_11_J": 323125, "J_11_M": 100082764,
        "B_1": "Chandigarh Agritech Private Limited",
        "B_3": "U15312PB2010PTC033580",
        "B_6": "2024-04-01 to 2025-03-31", "B_7": 12, "B_8": 2,
        "B_12": "02AADCC9360R1Z9",
    }
    build_totals(V)
    return {"V": V, "pl": [], "bs_checks": [],
            "flags": [{"check":"Reference period","why":"FY 2024-25 used for ASI 2025-26","severity":"error"}],
            "pl_book": {}, "scale": 1}