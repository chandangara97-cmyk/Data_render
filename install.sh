cd /workspaces/ufs_blocks
cat > index.html <<'END_HTML'
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ASI schedule from scan</title>
<style>
:root{--ink:#14213d;--paper:#fff;--bg:#eef2f0;--rule:#b9c6c0;--green:#1d6b57;--red:#a62b1f}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 "Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--green);color:#fff;padding:16px 24px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;justify-content:space-between}
h1{font-size:20px;margin:0}main{max-width:1000px;margin:auto;padding:16px}
label.btn{background:#fff;color:var(--green);padding:8px 16px;font-weight:600;cursor:pointer;border-radius:4px}
input[type=file]{position:absolute;opacity:0;width:1px}label.btn:focus-within{outline:3px solid #ffcf4a}
h2{font-size:17px;margin:24px 0 6px;border-bottom:2px solid var(--ink)}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;background:var(--paper)}
th,td{border:1px solid var(--rule);padding:5px 8px;text-align:left;vertical-align:top}
.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
#msg{font-weight:600}.bad{color:var(--red)}
</style></head><body>
<header><h1>ASI schedule from scan</h1>
<label class="btn">Upload scan<input id="file" type="file" accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff"></label></header>
<main><p id="msg" role="status">Upload a balance sheet and P&amp;L scan to begin.</p><div id="out"></div></main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const num=v=>typeof v==="number"?v.toLocaleString("en-IN",{maximumFractionDigits:2}):"";
const table=(head,rows)=>`<div class="scroll"><table><tr>${head.map(h=>`<th>${h}</th>`).join("")}</tr>${rows.join("")}</table></div>`;
const tr=(...c)=>`<tr>${c.map(x=>typeof x==="number"?`<td class="n">${num(x)}</td>`:`<td>${esc(x)}</td>`).join("")}</tr>`;
const say=(t,bad)=>{$("msg").textContent=t;$("msg").className=bad?"bad":""};
function show(r){
 say(`${r.file}: ${r.pages} pages read, ${r.items.length} items filled. ${r.note}`);
 const blocks={};r.items.forEach(i=>(blocks[i.code[0]]??=[]).push(i));
 let h=Object.keys(blocks).sort().map(b=>`<h2>Block ${b}</h2>`+table(["Item","Name","Value","Previous year","Read from"],
   blocks[b].map(i=>tr(i.code,i.name,i.value,i.previous,i.source)))).join("");
 if(!r.items.length)h="<p>No schedule items were matched. Check the rows below, or try a clearer scan.</p>";
 if(r.unmatched.length)h+="<h2>Rows to map by hand</h2>"+table(["Row in scan","Reason"],r.unmatched.map(g=>tr(g.item,g.why)));
 if(r.problems.length)h+="<h2>Checks to review</h2>"+table(["Item","Problem"],r.problems.map(g=>tr(g.item,g.why)));
 const pairs=o=>Object.entries(o).map(([k,v])=>tr(k.replace(/_/g," "),v??""));
 h+="<h2>Derived profit and loss</h2><p>Items the scan did not fill count as zero, so verify before use.</p>"+table(["Line","Amount"],pairs(r.pl));
 h+="<h2>Scrutiny (Block R)</h2>"+table(["Item","Value"],pairs(r.scrutiny));
 $("out").innerHTML=h;
}
async function poll(){
 try{const s=await (await fetch("/status")).json();
  if(s.state==="running"){say(`Scanning ${s.file}. The first scan can take several minutes.`);setTimeout(poll,3000)}
  else if(s.state==="error")say("Scan failed: "+s.error,true);
  else if(s.state==="done")show(s.result);
 }catch(e){say("Cannot reach the server. Check the terminal, then refresh.",true)}
}
$("file").onchange=async e=>{
 const f=e.target.files[0];if(!f)return;$("out").innerHTML="";say("Uploading "+f.name);
 try{const res=await fetch("/scan?name="+encodeURIComponent(f.name),{method:"POST",body:f});
  if(!res.ok)return say((await res.json()).error,true);poll();
 }catch(err){say("Upload failed. Check that the server is running.",true)}
 e.target.value="";
};
poll();
</script></body></html>
END_HTML
cat > server.py <<'END_PY'
"""Upload a scan, read it with the scanner, show the result. No typed-in figures."""
import json, os, threading, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, LAST = 8766, "data/results/last.json"
job = {"state": "idle"}
lock = threading.Lock()

def work(path, name):
    try:
        from pipeline import run, ENTRIES
        try:
            r, note = run(path), ""
        except (ImportError, ValueError, OSError) as e:   # clean-up failed: scan the original
            r, note = run(path, refine=False), f"Page clean-up skipped: {e}"
        V, filled, gaps = r["V"], r["fill"]["filled"], r["fill"]["gaps"]
        items = [{"code": c, "name": ENTRIES.get(c.split("_close")[0], {}).get("name", ""),
                  "value": v["value"], "source": v["source"]}
                 for c, v in filled.items() if not c.endswith(("_open", "_close"))]
        for i in items:
            i["previous"] = V.get(i["code"] + "_open") if i["code"].startswith("D_") else None
        unmatched = [g for g in gaps if "no item matched" in g["why"] or "asset schedule" in g["why"]]
        job.update(state="done", result={
            "file": name, "pages": r["pages"], "note": note, "items": items,
            "unmatched": unmatched, "problems": r["fill"]["errors"] + r["fill"]["warnings"],
            "scrutiny": r["scrutiny"], "pl": r["derived"]})
        os.makedirs("data/results", exist_ok=True)
        with open(LAST, "w") as f: json.dump(job["result"], f, default=str)
    except Exception as e:
        traceback.print_exc()
        job.update(state="error", error=str(e))

class H(BaseHTTPRequestHandler):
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
            if job["state"] == "idle" and os.path.exists(LAST):
                with open(LAST) as f: return self.send({"state": "done", "result": json.load(f)})
            return self.send(job)
        self.send({"error": "not found"}, code=404)

    def do_POST(self):
        if not self.path.startswith("/scan"): return self.send({"error": "not found"}, code=404)
        size = int(self.headers.get("Content-Length", 0))
        from urllib.parse import urlparse, parse_qs
        name = os.path.basename(parse_qs(urlparse(self.path).query).get("name", ["scan.pdf"])[0])
        ext = os.path.splitext(name)[1].lower()
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff") or not 0 < size <= 50_000_000:
            return self.send({"error": "Choose a PDF or image under 50 MB."}, code=400)
        with lock:
            if job["state"] == "running":
                return self.send({"error": "A scan is already running."}, code=409)
            job.clear(); job.update(state="running", file=name)
        os.makedirs("data/samples", exist_ok=True)
        path = "data/samples/upload" + ext
        with open(path, "wb") as f: f.write(self.rfile.read(size))
        threading.Thread(target=work, args=(path, name), daemon=True).start()
        self.send(job)

if __name__ == "__main__":
    print(f"ASI Portal running on port {PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
END_PY
sed -i 's/path = refine_pdf(path, reorder=reorder)$/path = refine_pdf(path, reorder=reorder) if path.lower().endswith(".pdf") else path/' pipeline.py
pkill -f start.py; pkill -f server.py; rm -f start.py
pip install -r requirements.txt && python server.py
