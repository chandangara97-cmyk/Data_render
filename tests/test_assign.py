import json, unittest
import base
from match import make_matcher
from extract import _split_row

class Assign(unittest.TestCase):
    def test_labels(self):
        d = json.load(open("data/base.json", encoding="utf-8"))
        match = make_matcher(json.load(open("data/blockChecks.json", encoding="utf-8")), "data/synonyms.json", d["synonyms"])
        place = base.placer(d)
        for line in open("tests/labels.tsv", encoding="utf-8"):
            label, want = line.rstrip("\n").split("\t")
            hit, rule = match(label), place(label)
            got = hit["item"] if hit else rule[1] if rule and rule[0] == "item" else None
            self.assertEqual(got, None if want == "-" else want, label)

    def test_to_by(self):
        self.assertEqual(_split_row(["By Sales", "100"])[0], "Sales")
