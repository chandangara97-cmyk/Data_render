def build(entries, blockchecks):
    from ..blocks import build_totals
    V = {
        "D_8_open": 661992.84, "D_8_close": 4402152.58,
        "D_9_open": 36077182.00, "D_9_close": 29161065.21,
        "D_10_open": 8994477.04, "D_10_close": 9935969.58,
        "D_12_open": 9655914.00, "D_12_close": 8182498.36,
        "D_13_open": 7573158.05, "D_13_close": 3138333.61,
        "D_14_open": 9242593.08+7506548.62, "D_14_close": 6704389.00+9162601.56,
        "D_17_open": 0, "D_17_close": 0,
        "C_13_netclose": 13377647.27, "C_13_netopen": 12302995.00,
        "C_13_dep": 2298577.17, "F_10": 585024.73,
        "H_11": 183921275.06, "G_11": 242661753.28,
    }
    build_totals(V)
    return {"V": V, "pl": [], "bs_checks": [],
            "flags": [{"check":"Reference period","why":"FY 2024-25 used for ASI 2025-26","severity":"error"}],
            "pl_book": {}, "scale": 1}