"""ASI base instructions from Firebase Realtime Database, with a bundled copy as fallback."""
import json, os, re, urllib.request
from concurrent.futures import ThreadPoolExecutor

URL  = os.environ.get("FIREBASE_URL", "https://asi-25-26-default-rtdb.firebaseio.com").rstrip("/")
NODE, FILE = "asi_2025_26", "data/base.json"
KEYS = ("synonyms", "nonItemRules", "items",
        "entries", "blockChecks", "finalSchedule", "manualFAQ")   # never units/portal: those hold unit data
# balance-sheet wording: P&L placement patterns must not touch these rows
_BALANCE = re.compile(r"payable|receivable|advance|deposit|accrued|outstanding|prepaid|creditor|debtor|provision for|claim", re.I)

def load():
    try:
        auth = os.environ.get("FIREBASE_AUTH")
        def get(k):
            url = f"{URL}/{NODE}/{k}.json" + (f"?auth={auth}" if auth else "")
            with urllib.request.urlopen(url, timeout=15) as r:
                value = json.load(r)
            if not value: raise ValueError(f"{k} is empty")
            return value
        with ThreadPoolExecutor(len(KEYS)) as pool:   # all parts at once, not one by one
            data = dict(zip(KEYS, pool.map(get, KEYS)))
        with open(FILE, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False)
        return data, "Firebase"
    except (OSError, ValueError) as e:
        print("Firebase not read, using", FILE, "-", e)
        with open(FILE, encoding="utf-8") as f: return json.load(f), "bundled copy"

def placer(data):
    """label -> ('item', code) | ('skip', reason) | None, in the order set in the database."""
    rules = [(v.get("order", 99), "skip", v["name"], v["match"])
             for k, v in data["nonItemRules"].items() if k != "DEP"]
    rules += [(p.get("order", 99), "item", code, p["match"])
              for code, v in data["items"].items() if not code.startswith(("J_", "H_11"))
              for p in v.get("placement", [])]
    rules.sort(key=lambda r: r[0])
    # checked first: the database patterns are too broad for these
    fixed = [(r"consumption of packing", "item", "H_14"),
             (r"consumption of stores", "item", "H_21"),
             (r"subsidiar", "skip", "a group company, not a subsidy"),
             (r"interest rate", "skip", "a borrowing or risk table, not interest paid")]
    def place(label):
        for pattern, kind, out in fixed:
            if re.search(pattern, label.lower()): return kind, out
        if _BALANCE.search(label): return None
        for _, kind, out, pattern in rules:
            if re.search(pattern, label.lower()): return kind, out
    return place

def guide(data, code):
    v = data["items"].get(code) or {}
    return v.get("name", ""), "\n\n".join(v.get("itemRules", []))
