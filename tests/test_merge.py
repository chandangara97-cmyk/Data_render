import unittest
from merge import merge

def res(*items):
    return {"note": "", "items": [{"code": c, "value": v, "previous": p} for c, v, p in items]}

class T(unittest.TestCase):
    def test_update(self):
        old = res(("D_8", 10, 5), ("F_3", 100, None), ("F_5", 7, None))
        new = merge(old, res(("D_8", 10, 5), ("F_3", 120, None), ("F_8", 9, None)))
        got = {i["code"]: (i["value"], i["status"]) for i in new["items"]}
        self.assertEqual(got, {"D_8": (10, ""), "F_3": (120, "Changed"),
                               "F_5": (7, "Not in this scan"), "F_8": (9, "New")})
        self.assertEqual(new["pl"]["other_expenses"], 136)
        again = merge(new, res(("F_3", 120, None)))
        self.assertEqual(len(again["items"]), 4)

if __name__ == "__main__": unittest.main()
