#!/usr/bin/env python3
"""Keep a folder of Excel, CSV and PDF files in step with the ASI mapping page.

Run: python sync.py            (then put files in the 'inbox' folder)
The page's current values are saved to synced_values.csv.
"""
import argparse
import csv
import json
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from urllib.parse import unquote

from decide import decide
from dedupe import clean, write_report

HERE = Path(__file__).resolve().parent
CLEAN = HERE / ".clean"  # copies without duplicates; originals are never changed
TYPES = {".pdf", ".xls", ".xlsx", ".xlsm", ".csv", ".json"}
STATE = {"version": 0, "files": []}

CLIENT = """<div id="syncnote" class="box">Waiting for files…</div>
<details class="box" id="itembox" open><summary>Item-by-item status</summary><div id="itemrules"></div><div class="sc" style="max-height:40vh;overflow:auto"><table id="itemlog"></table></div></details><script>
(()=>{let seen=-1,busy=false,last='',notes=[];
window.alert=m=>{if(!/ row |looks like a staff sheet/.test(m))notes.push(m)};
const LABEL={Matched:'Added',Review:'Needs review, not added',Excluded:'Excluded',Unmapped:'No item found, not added'};
// take one schedule item at a time, add its entries one by one and show what happened to each
async function itemise(queue){
 const log=$('itemlog');log.innerHTML='<tr><th>Item<th>Entry<th>Amounts<th>Status</tr>';rows=[];
 const items=Object.keys(S),wait=Math.min(200,20000/Math.max(queue.length,1));
 for(const it of [...items,'']){
  const mine=queue.filter(r=>it?r.item===it:!items.includes(r.item));
  if(!mine.length)continue;
  $('itemrules').innerHTML='<p><b>Working on: '+esc(it?nm(it):'entries with no schedule item')+'</b></p>'+(it?rules(it):'');
  if(it){cur=it[0]}
  for(const r of mine){rows.push(r);
   const st=r.dup&&r.status==='Excluded'?'Duplicate, left out':LABEL[r.status]||r.status;
   log.insertAdjacentHTML('beforeend',`<tr class="${esc(r.status)}"><td>${esc(it?nm(it):'-')}<td>${esc(r.name)}<br><small>${esc(r.src)}</small><td>${esc(r.nums.join(' / '))}<td>${esc(st)}<br><small>${esc(r.why||'')}</small></tr>`);
   await new Promise(d=>setTimeout(d,wait))}
  draw()}
 $('itemrules').innerHTML='<p><b>Finished: '+queue.length+' entries</b></p>';draw()}
// staff registers: one entry per employee row, not one lump total per sheet
const staffAll=staff,totalsAll=totals,round=Math.round,isStaff=new Set();
staff=function(A,h,hi,src){
 const who=h.findIndex(c=>/name/.test(c)),code=h.findIndex(c=>/code|emp/.test(c));
 for(let i=hi+1;i<A.length;i++){
  if(!A[i].some(x=>x!==''))continue;
  const n=rows.length;Math.round=x=>round(x*100)/100;
  try{staffAll([...A.slice(0,hi+1),A[i]],h,hi,src)}finally{Math.round=round}
  for(const r of rows.slice(n)){r.staff=1;isStaff.add(r.col);
   r.name=(A[i][who>=0?who:code]||'Employee')+' (row '+(i+1)+'): '+r.name.replace(/^Staff total: /,'').replace(/ \\(1 rows(, category not recognised)?\\)$/,(m,x)=>x?' (category not recognised)':'')}}}
// totals of employee entries are rounded once, on the sum
totals=function(){return totalsAll().map(t=>(isStaff.has(t.code)&&(t.sum=round(t.sum)),t))};
// judgement step: apply each item's written instructions to the entries
async function judge(list){
 const todo=list.map((r,id)=>({r,id})).filter(({r})=>!r.fixed&&!r.dup&&!r.done&&!mem[key(r.name)]&&r.status!=='Excluded');
 if(!todo.length)return '';
 const find=k=>Object.keys(I).find(i=>i.replace('_','').toLowerCase()===k.replace('_','').toLowerCase());
 const instructions={items:Object.keys(S).map(k=>({item:k,name:S[k].name||'',rules:I[find(k)]||null})),exclusions:N};
 const entries=todo.map(({r,id})=>({id,name:r.name,amounts:r.nums,source:r.src}));
 $('itemrules').textContent='Applying item instructions to '+todo.length+' entries…';
 const out=await(await fetch('/decide',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({instructions,entries})})).json();
 const got=new Map((out.decisions||[]).map(d=>[d.id,d]));
 for(const{r,id}of todo){const d=got.get(id);
  if(!d){if(!out.nokey&&r.status==='Matched')r.status='Review';r.why='Not judged: keyword rule only';continue}
  r.why=d.reason;r.col='';r.item=d.item==='?'?'':d.item;
  r.status=d.item==='-'?'Excluded':d.item==='?'?'Unmapped':!d.sure||d.item[0]==='C'?'Review':'Matched'}
 return out.error||''}
const file=async n=>new File([await(await fetch('/file/'+encodeURIComponent(n))).blob()],n);
async function pull(){
 if(busy)return;busy=true;
 try{const s=await(await fetch('/state')).json();
  if(s.version!==seen){const data=[];notes=[];
   for(const n of s.files){const f=await file(n);
    if(/json$/i.test(n)){const j=JSON.parse(await f.text()),a=j.asi_2025_26||j;if(a.finalSchedule){load(a);continue}}
    data.push(f)}
   if(!S)await $('fb').onclick();
   // keep typed values, and your choices on entries whose figures have not changed
   const id=r=>JSON.stringify([r.name,r.src.replace(/ \\[duplicate of .*$/,''),r.nums]),kept=rows.filter(r=>r.src==='manual'),old=new Map();
   for(const r of rows)if(r.src!=='manual')(old.get(id(r))||old.set(id(r),[]).get(id(r))).push(r);
   rows=[];manNotes=[];
   const show=draw;draw=()=>{};
   try{if(data.length)await $('f').onchange({target:{files:data,value:''}})}finally{draw=show}
   for(const r of rows){const o=(old.get(id(r))||[]).shift();if(!o)continue;
    if(!o.dup){if(o.status==='Matched')Object.assign(r,{item:o.item,col:o.col,status:o.status,why:o.why,done:true})}
    else if(o.status!=='Excluded')Object.assign(r,{item:o.item,col:o.col,status:o.status,keep:true})}
   // same entry with the same amounts on another sheet, page or file: count it once
   const first=new Map();let dups=0;
   for(const r of rows){if(r.staff||!r.nums.some(n=>n))continue;
    const k=JSON.stringify([key(r.name),r.col||'',r.nums]),src=srcName(r).replace(/ row \\d+$/,''),f=first.get(k);
    if(!f)first.set(k,src);
    else if(f!==src&&!r.keep){r.status='Excluded';r.dup=true;dups++;r.src+=' [duplicate of '+f+']'}}
   rows.push(...kept);const problem=await judge(rows);if(problem)notes.push(problem);await itemise(rows);
   seen=s.version;
   $('syncnote').textContent='Synced '+data.length+' file(s) at '+new Date().toLocaleTimeString()+'. Duplicates left out: '+(s.removed+dups)+(s.check?', '+s.check+' to check in duplicates.csv':'')+(notes.length?'. '+notes.join(' | '):'')}
  if(S){const v=Object.keys(MAP).map(c=>[c,val(c)]).filter(x=>x[1]!=='');
   const body=JSON.stringify(v);
   if(body!==last&&(await fetch('/values',{method:'POST',headers:{'Content-Type':'application/json'},body})).ok)last=body}
 }catch(e){$('syncnote').textContent='Sync problem: '+e.message}
 busy=false}
setInterval(pull,2000);pull()})();
</script>"""


def handler(inbox, port):
    origin = f"http://127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def send(self, body, kind, code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{port}":
                return self.send(b"", "text/plain", 403)
            if self.path == "/":
                page = (HERE / "asi_page.html").read_text(encoding="utf-8")
                return self.send((page + CLIENT).encode(), "text/html; charset=utf-8")
            if self.path == "/state":
                return self.send(json.dumps(STATE).encode(), "application/json")
            name = unquote(self.path.removeprefix("/file/"))
            if name in STATE["files"] and (CLEAN / name).is_file():
                return self.send((CLEAN / name).read_bytes(), "application/octet-stream")
            self.send(b"", "text/plain", 404)

        def do_POST(self):
            if self.path not in ("/values", "/decide") or self.headers.get("Origin") != origin:
                return self.send(b"", "text/plain", 403)
            rows = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/decide":
                try:
                    result = decide(rows)
                except Exception as e:  # keyword results stay, marked for review
                    result = {"error": f"Decision step failed: {e}"}
                return self.send(json.dumps(result).encode(), "application/json")
            with open(HERE / "synced_values.csv", "w", newline="", encoding="utf-8") as f:
                out = csv.writer(f)
                out.writerow(["code", "value"])
                for code, value in rows:  # typed text is never run as a formula
                    if isinstance(value, str) and value.startswith(("=", "+", "@")):
                        value = "'" + value
                    out.writerow([code, value])
            self.send(b"ok", "text/plain")

        def log_message(self, *args):
            pass

    return Handler


def analyse(queue, results):
    """Runs beside the page sync, so the page never waits for the scripts."""
    while True:
        name = queue.get()
        out = results / name
        out.mkdir(parents=True, exist_ok=True)
        jobs = [[str(HERE / "run_all.py"), str(CLEAN / name), "-o", str(out)]]
        if Path(name).suffix.lower() != ".pdf":
            jobs.append([str(HERE / "analyze.py"), str(CLEAN / name), "-o", str(out / "analysis.xlsx")])
        running = [subprocess.Popen([sys.executable, *j]) for j in jobs]
        failed = sum(p.wait() != 0 for p in running)
        print(f"{name}: results in {out}" + (" (some scripts failed, see logs)" if failed else ""), flush=True)


def scan(inbox):
    found = {}
    for f in sorted(inbox.iterdir()):
        if f.is_file() and f.suffix.lower() in TYPES and not f.name.startswith(("~$", ".")):
            s = f.stat()
            found[f.name] = (s.st_mtime_ns, s.st_size)
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inbox", type=Path, default=HERE / "inbox")
    ap.add_argument("--port", type=int, default=8100)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    inbox = a.inbox.resolve()
    inbox.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), handler(inbox, a.port))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    queue = Queue()
    threading.Thread(target=analyse, args=(queue, HERE / "results"), daemon=True).start()
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Page: {url}\nPut files in: {inbox}\nCtrl+C to stop", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    previous, current, hashes = {}, {}, {}
    try:
        while True:
            try:
                now = scan(inbox)
            except OSError:
                now = previous
            if now == previous and now != current:  # unchanged for one round: copy has finished
                made, report = clean(now, inbox, CLEAN)
                write_report(report, HERE / "duplicates.csv")
                removed = sum(r[2] == "removed" for r in report)
                check = len(report) - removed
                for name in made.values():
                    # workbook bytes carry a save time, so compare the source and what was removed
                    original = next(k for k, v in made.items() if v == name)
                    sig = (now[original], tuple(str(r) for r in report if str(r[0]).startswith(original)))
                    if hashes.get(name) != sig and not name.lower().endswith(".json"):
                        queue.put(name)
                    hashes[name] = sig
                current = now
                STATE.update(files=list(made.values()), removed=removed, check=check,
                             version=STATE["version"] + 1)
                print(f"Duplicates removed: {removed}; to check: {check} (see duplicates.csv)", flush=True)
            previous = now
            time.sleep(2)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
