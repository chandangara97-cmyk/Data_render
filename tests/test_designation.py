import unittest
from asi.filler import _by_schedule, _place

def row(name, amount, schedule="", dest=None):
    return {"particulars": name, "amount": amount, "destination": dest, "schedule": schedule, "group": ""}

class Designation(unittest.TestCase):
    def test_loans(self):
        out = _by_schedule([row("Loan Funds", 10, dest="D_17"), row("SBI - CC Limit", 6, "schedule - 2: loan funds"),
                            row("Car Loan", 4, "schedule - 2: loan funds")], lambda *a: None)
        self.assertEqual([r["destination"] for r in out], ["D_17", "D_13"])

    def test_materials_exclude_stock_change(self):
        s = "schedule - 10: cost of material consumed"
        out = _place([row("Cost of Material Consumed", 110, dest="H_11"), row("Raw Material Consumed", 100, s),
                      row("Increase / (Decrease) in Stock", 10, s)], None, lambda *a: None)
        self.assertEqual([(r["destination"], r["amount"]) for r in out], [("H_11", 100)])

    def test_deposit_with_long_dash(self):
        out = _place([row("Security \u2013 Electricity", 5, dest="H_16")], None, lambda *a: None)
        self.assertIsNone(out[0]["destination"])
