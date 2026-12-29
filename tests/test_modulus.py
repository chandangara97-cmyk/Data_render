import json, unittest
from extract import extract
from match import make_matcher
from asi.filler import fill
from asi.derive_pl import derive_pl
import base

def table(rows):
    return {"type": "table", "table_body": "<table>" + "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in r.split("|")) + "</tr>"
        for r in rows.strip().split("\n")) + "</table>"}
def head(t): return {"type": "text", "text": t}

PAGES = [
 [head("BALANCE SHEET AS AT 31ST MARCH, 2026 (Rs. In Lakhs)"), table("""Long Term Borrowings|5|947.10|953.63
Short Term Borrowings|7|9,418.89|9,341.77
Total outstanding dues of creditors other than MSME|8|4,890.43|5,777.04
Other Current Liabilities|9|690.77|754.31
Short-term provisions|10|13.04|416.97
Other Non Current Assets|12|44.18|44.28
Trade Receivables|14|7,538.83|10,654.60
Cash and cash equivalents|15|432.59|746.64
Short-term loans and advances|16|1,908.12|3,910.36""")],
 [head("STATEMENT OF PROFIT & LOSS ACCOUNT FOR THE YEAR ENDED 31ST MARCH, 2026"), table("""Revenue from operations|17|48,175.46|54,492.70
Other Income|18|895.95|138.99
Cost of Material Consumed|19|40,191.77|44,049.21
Changes in inventories of finished goods|20|2,347.89|143.69
Employee Benefits Expenses|21|656.35|992.78
Finance Costs|22|991.34|988.89
Depreciation|11|438.77|366.08
Other Expenses|23|4,361.86|6,400.29""")],
 [head("Schedule 5 — Long Term Borrowings"), table("""Term Loan from Bank|-|90.43
Vehicle Loans|81.37|131.46
From Directors|892.10|845.00"""),
  head("Schedule 7"), table("""Working Capital Loans from Bank *|9,392.51|9,228.52
Current maturities of long-term debt|26.37|113.25"""),
  head("Schedule 9"), table("""Advance from Customers|171.18|314.69
Employee benefits|14.93|150.49
Other Liabilities|385.67|284.73
Provision for Income Tax|13.04|416.97"""),
  head("Schedule 13"), table("""Raw Material|9,651.33|3,887.89
Work in Process|411.37|438.69
Finished Goods|806.49|3,127.05
Stores & Spares|236.32|224.83"""),
  head("Schedule 15"), table("""Cash Balance in Hand including Imprest|4.54|6.49
Balance with Banks in Current Accounts|8.97|11.00
FDR (LC Margin with HDFC Bank)|419.09|729.15
Other Advances|509.62|541.53
Advance to Suppliers|1,398.50|3,368.83
Security Deposits|44.18|44.18"""),
  head("Schedules 18, 21, 22"), table("""Interest Received - FDR|29.46|29.28
Interest Others|5.48|2.68
Subsidy on GST|670.47|90.78
Salary and other Allowances|600.09|937.28
Bonus & Leave Encashment|10.88|15.87
Gratuity|12.70|5.63
ESI, Provident Fund & Others|25.55|19.28
Employee Welfare|7.13|14.73
Bank & Processing Charges|44.76|50.46
Interest Expenses|946.58|938.43""")],
 [head("Schedule 23 — Other Expenses"), table("""Fuel|703.41|1,405.88
Consumable Store|139.80|318.71
Packing Material|162.65|276.81
Machine Rent|14.88|17.04
Shipping, Clearing & Forwarding|373.08|851.40
Repair & Maintenance - Plant|125.43|282.80
Freight, Loading & Unloading|699.50|833.32
Electricity Expenses|623.65|570.95
Audit Fee|3.00|3.00
Insurance Charges|37.79|59.92
Rent|13.70|30.15
Repair & Maint. - Building|0.76|4.42
Repair & Maint. - Vehicle|88.06|109.45
Repair & Maintenance - Others|15.17|8.03
Rebate & Discount|551.44|560.23
Freight|434.03|698.97""")],
]

def as_lines(pages):
    """The same rows as separate blocks, as some scans return them."""
    out = []
    for page in pages:
        blocks = []
        for b in page:
            if b["type"] == "text": blocks.append(b); continue
            for row in b["table_body"][len("<table><tr><td>"):-len("</td></tr></table>")].split("</td></tr><tr><td>"):
                blocks.append({"cells": row.split("</td><td>")})
        out.append(blocks)
    return out

def run(pages=PAGES):
    e = extract(pages)
    d = json.load(open("data/base.json", encoding="utf-8"))
    m = make_matcher(json.load(open("data/blockChecks.json", encoding="utf-8")), "data/synonyms.json", d["synonyms"])
    place = base.placer(d)
    kept = []
    for r in e["pl_rows"]:
        hit = m(r["particulars"])
        if hit: r["destination"] = hit["item"]
        else:
            rule = place(r["particulars"])
            if rule and rule[0] == "skip": continue
            if rule: r["destination"] = rule[1]
        kept.append(r)
    V = {}
    f = fill("modulus", V, {}, lambda l: (m(l) or {}).get("item"), kept, e["bs"], meta=e["meta"])
    return V, f

class Modulus(unittest.TestCase):
    def test_no_double_counting(self):
        V, _ = run()
        lakh = {"D_1": 9651.33, "D_8": 432.59, "D_9": 7538.83, "D_10": 1908.12, "D_12": 4890.43,
                "D_13": 9418.89, "D_14": 703.81, "D_17": 947.10, "F_10": 946.58, "G_10": 34.94,
                "G_12": 670.47, "H_11": 40191.77, "H_14": 162.65, "J_1_G": 48175.46}
        for code, want in lakh.items():
            self.assertEqual(V[code], round(want * 100000), code)
        self.assertFalse(V.get("G_2"))

    def test_separate_lines(self):
        V, _ = run(as_lines(PAGES))
        self.assertEqual((V["D_1"], V["H_14"], V["H_20"]), (965133000, 16265000, 70341000))
        self.assertFalse(V.get("G_2"))
        self.assertEqual(V["J_1_M"], 4585490000)

    def test_stock_fall_is_an_expense(self):
        self.assertEqual(derive_pl({"D_6_open": 10, "D_6_close": 4})["chg_inventory"], 6)

    def test_no_false_e15_error(self):
        self.assertNotIn("E_15", [x["item"] for x in run()[1]["errors"]])
