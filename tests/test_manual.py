import unittest, manual

def unit():
    return {"unit": "t", "items": [{"code": "F_3", "name": "", "value": 100, "source": "Audit Fee", "previous": None},
                                   {"code": "J_1_G", "name": "", "value": 1000, "source": "s", "previous": None},
                                   {"code": "J_1_M", "name": "", "value": 1000, "source": "s", "previous": None}],
            "unmatched": [], "problems": []}

class Manual(unittest.TestCase):
    def value(self, r, code):
        return next((i["value"] for i in r["items"] if i["code"] == code), None)

    def test_add_change_remove(self):
        r = manual.assign(unit(), "Warehouse", "F_3", 50)
        self.assertEqual(self.value(r, "F_3"), 150)
        r = manual.assign(r, "Warehouse", "F_3", 70)     # saving again does not add twice
        self.assertEqual(self.value(r, "F_3"), 170)
        r = manual.assign(r, "Rebate", "J_1_J", 40)
        self.assertEqual((self.value(r, "J_1_J"), self.value(r, "J_1_M")), (40, 960))
        r = manual.assign(manual.assign(r, "Rebate", "", 0), "Warehouse", "", 0)
        self.assertEqual((self.value(r, "F_3"), self.value(r, "J_1_J"), self.value(r, "J_1_M")), (100, None, 1000))

    def test_list_keeps_financial_rows_only(self):
        self.assertTrue(manual.relevant("Insurance Claim"))
        for x in ("Rajan Dhir", "Opening Balance", "For The Year (2025-26)", "Add: Purchase"):
            self.assertFalse(manual.relevant(x), x)
