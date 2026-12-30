"""Lines typed from the Martin & Brown accounts, run through all logics together."""
import unittest
from run_all import run_all

def c(*cells): return {"cells": list(cells)}

PAGES = [
  [{"text": "STATEMENT OF PROFIT & LOSS (Figures in Rs.'000)"},
   c("Revenue from Operations", "18", "8,03,891.66", "8,82,414.51"),
   c("Other Incomes", "19", "2,279.93", "2,768.16"),
   c("Cost of Materials Consumed", "20", "4,65,612.94", "5,71,162.37"),
   c("Finance Costs", "23", "12,463.42", "12,168.13"),
   c("Profit before Tax", "18,252.94", "20,135.97")],
  [c("Employee Benefit Expenses"),
   c("Director", "10,200.00", "6,000.00"), c("Staff", "1,18,199.28", "97,169.66"),
   c("EPF Employer Contribution", "1,294.06", "1,016.82"),
   c("ESI Employer Contribution", "789.26", "613.04"),
   c("Staff Welfare Expense", "572.77", "676.75"),
   c("Depreciation and Amortization Expenses"), c("Depreciation", "18,213.95", "14,321.29")],
  [c("Value of Raw Materials consumed (Amount in Rs. '000)"), c("Raw Material"),
   c("Indigenous", "452,010.39", "100%", "5,57,968.45", "100%")],
  [{"text": "Particulars of Depreciation allowable as per the Income-Tax Act"},
   c("Tools & Die", "24,46,601"), c("Electric Installation", "12,70,413")],
]

class Logic(unittest.TestCase):
    def test_all_together(self):
        r = run_all(["x.jpg"], scan=lambda p, progress=None: PAGES, refine=False)
        self.assertEqual(r["tax_pages_skipped"], 1)
        self.assertEqual(r["from_notes"], {"F_10": 12463420, "E_10": 128399280, "E_12": 2083320,
            "E_13": 572770, "C_13_dep": 18213950, "H_11": 452010390})
        self.assertEqual(r["V"]["J_1_G"], 803891660)

if __name__ == "__main__":
    unittest.main()
