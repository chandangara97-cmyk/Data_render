import json, unittest
import manual
from match import _key

class Terms(unittest.TestCase):
    def test_synonyms(self):
        known, seen = manual.codes(), {}
        with open("data/synonyms.json", encoding="utf-8") as f: table = json.load(f)
        for code, terms in table.items():
            if code.startswith("_"): continue
            self.assertIn(code, known, code)
            for term in terms:
                self.assertEqual(seen.setdefault(_key(term), code), code, f"{term!r} is under two items")
