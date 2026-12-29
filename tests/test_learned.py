import os, tempfile, unittest
import learned

class Learned(unittest.TestCase):
    def setUp(self):
        self.old = learned.FILE, learned.UNITS
        folder = tempfile.mkdtemp()
        learned.FILE, learned.UNITS = os.path.join(folder, "learned.json"), folder

    def tearDown(self):
        learned.FILE, learned.UNITS = self.old

    def scan(self, unit, placed=None, rows=("Cash Discount",), read=()):
        result = {"items": [], "problems": [], "unmatched": [{"item": r, "amount": 50} for r in rows]}
        return learned.reuse(unit, result, placed or {}, set(read))

    def test_reused_by_another_unit(self):
        learned.remember("A", "Cash Discount", "F_3")
        out = self.scan("B")
        self.assertEqual(out["manual"]["Cash Discount"], {"code": "F_3", "value": 50.0})
        self.assertEqual([i["value"] for i in out["items"]], [50.0])

    def test_disagreement_and_removal(self):
        learned.remember("A", "Cash Discount", "F_3")
        learned.remember("B", "Cash Discount", "F_12")
        self.assertEqual(self.scan("C")["manual"], {})
        learned.remember("A", "Cash Discount", "")
        self.assertEqual(self.scan("A")["manual"], {})

    def test_not_counted_twice(self):
        out = self.scan("A", {"Loan X": {"code": "F_3", "value": 9}}, rows=(), read=("Loan X",))
        self.assertEqual(out["manual"], {})
