"""Upload a scan, read it with the scanner, show the result. No typed-in figures."""
import json, os, re, threading, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import scan_bridge
import manual
import learned

# "standard" loads a vision model that needs more memory than a small Codespace has
os.environ.setdefault("MINERU_TIER", "basic")

PORT, LAST = 8766, "data/results/last.json"
UNITS = "data/results/units"

def safe(unit):
    """A unit name usable as a file name; no folders can be reached through it."""
    return re.sub(r"[^\w .&()-]", "_", unit).strip(" .")[:80]
jobs = {}                               # unit name -> its own job
lock = threading.Lock()
slots = threading.BoundedSemaphore(2)   # scans running together; the rest wait
BUSY = ("queued", "running")

def run_job(job, target, *args):
    with slots:
        job["state"] = "running"
        target(job, *args)

def work(job, path, name, unit, factor=None):
    try:
        from pipeline import run, ENTRIES
        import base
        try:
            r, note = run(path, unit=unit, factor=factor, progress=job["progress"]), ""
        except (ImportError, ValueError, OSError) as e:   # clean-up failed: scan the original
            r, note = run(path, unit=unit, refine=False, factor=factor, progress=job["progress"]), f"Page clean-up skipped: {e}"
        V, filled, gaps = r["V"], r["fill"]["filled"], r["fill"]["gaps"]
        items = [{"code": c, "name": ENTRIES.get(c.split("_close")[0], {}).get("name", ""),
                  "value": v["value"], "source": v["source"],
                  "lines": r["fill"]["lines"].get(c, [])}
                 for c, v in filled.items() if not c.endswith(("_open", "_close"))]
        for i in items:
            i["previous"] = V.get(i["code"] + "_open") if i["code"].startswith("D_") else None
        for i in items:
            label, i["guide"] = base.guide(r["base"], i["code"])
            i["name"] = i["name"] or label
        note = f"{note} Instructions: {r['source']}.".strip()
        unmatched = [g for g in gaps if "no item matched" in g["why"] or "asset schedule" in g["why"]]
        n = r["extracted"].get("skipped", 0)
        if n: note = f"{note} {n} heading, total, cash flow and non-ASI rows skipped.".strip()
        result = {
            "unit": unit, "file": name, "pages": r["pages"], "note": note, "items": items,
            "unmatched": unmatched, "excluded": r["fill"]["excluded"], "problems": r["fill"]["errors"] + r["fill"]["warnings"],
            "scrutiny": r["scrutiny"], "pl": r["derived"]}
        os.makedirs(UNITS, exist_ok=True)
        saved = os.path.join(UNITS, unit + ".json")
        read = {r["particulars"] for r in r["extracted"]["pl_rows"]} | set(r["extracted"]["bs"])
        placed = {}
        with lock:
            if os.path.isfile(saved):
                from merge import merge
                with open(saved) as f: old = json.load(f)
                placed = old.get("manual", {})
                fresh = result["unmatched"]
                result = merge(manual.strip(old), result)
                result["unmatched"] = fresh
            result = learned.reuse(unit, result, placed, read)
        with open(saved, "w") as f: json.dump(result, f, default=str)
        job.update(state="done", result=result)
    except Exception as e:
        traceback.print_exc()
        job.update(state="error", error=str(e))

def work_hr(job, path, name, unit):
    """HR upload: only the unit's HR part changes; accounts figures stay as saved."""
    try:
        import hr
        saved = os.path.join(UNITS, unit + ".json")
        old = {}
        if os.path.isfile(saved):
            with open(saved) as f: old = json.load(f)
        with scan_bridge.ENGINE:
            grid = hr.grid(path)
        data = hr.update(old.get("hr"), hr.parse(grid))
        result = {"unit": unit, "pages": 0, "items": [], "unmatched": [], "problems": [],
                  "pl": {}, "scrutiny": {}, **old, "file": name, "note": "HR data loaded."}
        result["hr"] = hr.compare(data, result["items"])
        os.makedirs(UNITS, exist_ok=True)
        with open(saved, "w") as f: json.dump(result, f, default=str)
        job.update(state="done", result=result)
    except Exception as e:
        traceback.print_exc()
        job.update(state="error", error=str(e))

# Local only by default. Opening it to other devices needs a password.
HOST = os.environ.get("ASI_HOST", "127.0.0.1")
PASSWORD = os.environ.get("ASI_PASSWORD", "")

class H(BaseHTTPRequestHandler):
    def parse_request(self):
        if not super().parse_request(): return False
        import base64, hmac
        want = "Basic " + base64.b64encode(f"asi:{PASSWORD}".encode()).decode()
        if not PASSWORD or hmac.compare_digest(self.headers.get("Authorization", "").encode(), want.encode()):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="ASI Portal"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False
    def send(self, body, kind="application/json", code=200):
        if not isinstance(body, bytes): body = json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/":
            with open("index.html", "rb") as f: return self.send(f.read(), "text/html; charset=utf-8")
        if p == "/status":
            from urllib.parse import urlparse, parse_qs
            unit = safe(parse_qs(urlparse(self.path).query).get("unit", [""])[0])
            return self.send(jobs.get(unit, {"state": "idle"}))
        if p == "/codes": return self.send(manual.codes())
        if p == "/units":
            names = sorted(n[:-5] for n in os.listdir(UNITS) if n.endswith(".json")) if os.path.isdir(UNITS) else []
            return self.send(names)
        if p == "/unit":
            from urllib.parse import urlparse, parse_qs
            unit = safe(parse_qs(urlparse(self.path).query).get("name", [""])[0])
            file = os.path.join(UNITS, unit + ".json")
            if unit and os.path.isfile(file):
                with open(file, "rb") as f: return self.send(f.read())
        self.send({"error": "not found"}, code=404)

    def do_map(self):
        """Save one hand-mapped row for a unit."""
        from urllib.parse import urlparse, parse_qs
        unit = safe(parse_qs(urlparse(self.path).query).get("unit", [""])[0])
        saved = os.path.join(UNITS, unit + ".json")
        size = int(self.headers.get("Content-Length", 0))
        if not unit or not os.path.isfile(saved) or not 0 < size <= 10_000:
            return self.send({"error": "Saved unit not found."}, code=400)
        try:
            body = json.loads(self.rfile.read(size))
            with lock:
                if jobs.get(unit, {}).get("state") in BUSY: return self.send({"error": "Wait for the scan to finish."}, code=409)
                with open(saved) as f: result = json.load(f)
                result = manual.assign(result, str(body["row"]), str(body.get("code", "")), body.get("value") or 0)
                learned.remember(unit, str(body["row"]), str(body.get("code", "")))
                for path in (saved, LAST):
                    with open(path, "w") as f: json.dump(result, f, default=str)
                if jobs.get(unit, {}).get("result"): jobs[unit]["result"] = result
        except (ValueError, KeyError, TypeError) as e:
            return self.send({"error": str(e)}, code=400)
        self.send(result)

    def do_POST(self):
        if self.path.startswith("/map?"): return self.do_map()
        if not self.path.startswith("/scan"): return self.send({"error": "not found"}, code=404)
        size = int(self.headers.get("Content-Length", 0))
        from urllib.parse import urlparse, parse_qs
        name = os.path.basename(parse_qs(urlparse(self.path).query).get("name", ["scan.pdf"])[0])
        unit = safe(parse_qs(urlparse(self.path).query).get("unit", [""])[0])
        if not unit: return self.send({"error": "Enter the unit name first."}, code=400)
        ext = os.path.splitext(name)[1].lower()
        is_hr = parse_qs(urlparse(self.path).query).get("kind", [""])[0] == "hr"
        allowed = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff") + ((".xls", ".xlsx", ".docx") if is_hr else ())
        if ext not in allowed or not 0 < size <= 50_000_000:
            return self.send({"error": "Choose a PDF or image (or Excel for HR) under 50 MB."}, code=400)
        factor = parse_qs(urlparse(self.path).query).get("factor", [""])[0]
        factor = int(factor) if factor in ("1", "1000", "100000", "10000000") else None
        with lock:
            if jobs.get(unit, {}).get("state") in BUSY:
                return self.send({"error": "A scan is already running for this unit."}, code=409)
            job = jobs[unit] = {"state": "queued", "file": name, "unit": unit,
                                "progress": {"done": 0, "total": 0}}
        os.makedirs("data/samples", exist_ok=True)
        path = f"data/samples/{'hr' if is_hr else 'up'}-{unit}{ext}"
        with open(path, "wb") as f: f.write(self.rfile.read(size))
        args = (path, name, unit) + (() if is_hr else (factor,))
        threading.Thread(target=run_job, args=(job, work_hr if is_hr else work) + args, daemon=True).start()
        self.send(job)

if __name__ == "__main__":
    print(f"ASI Portal running on port {PORT}")
    if HOST != "127.0.0.1" and len(PASSWORD) < 8:
        raise SystemExit("Set ASI_PASSWORD (8 characters or more) before opening the server to other devices.")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
