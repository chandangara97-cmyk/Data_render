import unittest, os, json
from asi.engine import Engine, CycleError
from asi.blocks import build_totals
from asi.derive_pl import derive_pl
from scan_bridge import pages as scan_pages
from extract import extract
from match import make_matcher

class T(unittest.TestCase):
    def test_cycle(self):
        e = Engine({"A_1":1},{"A_1":{"formula":"A_2"},"A_2":{"formula":"A_1"}})
        with self.assertRaises(CycleError): e.value("A_1")

    def test_c_gross(self):
        V={"C_1_open":2630000,"C_1_reval":0,"C_1_add":0,"C_1_ded":0}; build_totals(V)
        self.assertEqual(V["C_1_gross"],2630000)

    def test_modulus_pbt(self):
        V={"J_12_G":4817546*100,"J_12_H":0,"J_12_I":0,"J_12_J":0,"J_12_K":0,
           "H_23":4019177*100,"I_7":0,"D_5_open":43869*100,"D_5_close":41137*100,
           "D_6_open":312705*100,"D_6_close":80649*100,
           "E_10":65635*100,"F_10":99134*100,"C_13_dep":43877*100}
        d = derive_pl(V)
        self.assertIsNotNone(d["pbt"])

    def test_scan_optional(self):
        p = os.path.join("data","samples","modulus.pdf")
        if not os.path.exists(p): self.skipTest("no sample PDF")
        pages = scan_pages(p)
        ext = extract(pages)
        self.assertIn("pl_rows", ext)
        self.assertTrue(len(ext["pl_rows"]) > 0)

    def test_match(self):
        blk = json.load(open("data/blockChecks.json"))
        m = make_matcher(blk, "data/synonyms.json")
        self.assertEqual((m("Trade Receivables") or {}).get("item"), "D_9")

if __name__ == "__main__":
    unittest.main()