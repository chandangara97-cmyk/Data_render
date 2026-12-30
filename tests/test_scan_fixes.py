import json, unittest
import base
from extract import extract, _split_row, _amounts
from asi.blocks import build_totals

def page(*rows): return [{"cells": list(r)} for r in rows]

class T(unittest.TestCase):
    def test_amount_left_in_name(self):
        row = _split_row(["Depreciation and amortization expenses 57,37,48,882", "52,52,84,984"])
        self.assertEqual(_amounts(row), (573748882.0, 525284984.0))

    def test_misread_numbering(self):
        self.assertEqual(_split_row(["(ij Cash and Cash Equivalents", "5"])[0], "Cash and Cash Equivalents")

    def test_cash_flow_skipped_until_notes(self):
        e = extract([page(["Statement of Cash Flows for the year"], ["Interest Income", "(17,42,954)"]),
                     page(["Notes to Financial Statements"], ["Rental Income", "1,14,18,895"])])
        self.assertEqual([r["particulars"] for r in e["pl_rows"]], ["Rental Income"])

    def test_sentence_is_not_a_heading(self):
        e = extract([page(["We audited the Statement of Cash Flows and notes"], ["Rental Income", "1,000"])])
        self.assertIn("Rental Income", [r["particulars"] for r in e["pl_rows"]])

    def test_placement(self):
        with open("data/base.json", encoding="utf-8") as f: place = base.placer(json.load(f))
        self.assertEqual(place("Consumption of Packing Materials"), ("item", "H_14"))
        self.assertEqual(place("Consumption of Stores and Spare Parts"), ("item", "H_21"))
        self.assertEqual(place("Fellow Subsidiary")[0], "skip")
        self.assertEqual(place("Current variable interest rate borrowings")[0], "skip")

    def test_total_employees_kept(self):
        V = {"E_10": 455162470}; build_totals(V)
        self.assertEqual(V["E_10"], 455162470)

if __name__ == "__main__":
    unittest.main()
