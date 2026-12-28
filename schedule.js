// Final schedule report, driven by finalSchedule in the instruction data
let FS=null;
const fsCols=b=>b=='D'?['Opening','Closing']:sumCols(b);
// Re-works a total from the written formula, independently of the page's own totals
function fsCalc(id,col){const [b,n]=id.split('_'),f=(FS[id]||{}).formula||'';
if(/^[A-J]\d+([+-][A-J]\d+)+$/.test(f)){let t=0n,any=false;for(const m of f.matchAll(/([+-]?)([A-J])(\d+)/g)){const v=fsCalc(m[2]+'_'+m[3],col);if(v!==null){t+=m[1]=='-'?-v:v;any=true}}return any?t:null}
let t=0n,any=false;for(const e of D.E)if(e[1]==b&&e[3]==col&&parseInt(e[2],10)==n){const v=String(V[e[0]]??'').trim();if(v&&big(v)!==null){t+=big(v);any=true}}return any?t:null}
function fsRows(){const rows=[];
for(const[id,r]of Object.entries(FS)){const out={id,r,values:[],sources:[],issues:[],status:''};
if(r.entryCodes){let filled=0;for(const k of r.entryCodes){const e=D.E.find(e=>e[0]==k),v=String(V[k]??'').trim();if(!e)continue;
 if(v){filled++;out.values.push(e[3]+': '+v)}
 const subs=((V._sub||{})[k]||[]).filter(s=>s.on);
 for(const s of subs){out.sources.push(e[3]+' ← '+s.l+': '+s.v);const x=excluded(s.l.replace(/ \(page \d+\)$/,''));if(x)out.issues.push(s.l+' feeds this line but the instructions leave it out ('+x.name+')')}
 if((V._src||{})[k])out.sources.push(e[3]+' ← '+V._src[k]);
 if(subs.length&&subs.every(s=>big(s.v)!==null)&&big(v||'0')!==subs.reduce((t,s)=>t+big(s.v),0n))out.issues.push(e[3]+': the box does not equal the sum of its ticked sub-entries')}
 out.status=!filled?'Not filled':filled<r.entryCodes.length?'Partly filled ('+filled+' of '+r.entryCodes.length+')':'Filled'}
else{const[b,n]=id.split('_');
 if(b=='R')out.status='See Checks';
 else{if(n=='total'){const sum=(blk,col,num)=>{const x=num?cell(blk,num,col):cell(blk,undefined,col);return x.v===''?null:big(x.v)};
  const all=blk=>D.E.filter(e=>e[1]==blk&&/^(Rs|Value \(Rs\))$/.test(e[3])).map(e=>String(V[e[0]]??'').trim()).filter(v=>v&&big(v)!==null).map(big);
  const parts=b=='E'?[sum('E','Wages (Rs)',10),...[11,12,13].map(i=>sum('E','Amount (Rs)',i))]:b=='HI'?[sum('H','Value (Rs)',23),sum('I','Value (Rs)',7)]:all(b);
  const got=parts.filter(v=>v!==null);if(got.length)out.values.push('Total (Rs): '+dec(got.reduce((t,v)=>t+v,0n)))}
 else for(const col of fsCols(b)){const x=cell(b,Number(n),col);if(x.v==='')continue;out.values.push(col+': '+x.v);
  if(/^[A-J]\d+[+-]/.test(r.formula)){const c=fsCalc(id,col);if(c!==null&&c!==big(x.v))out.issues.push(col+': formula '+r.formula+' does not agree with the total shown')}}
  out.status=out.values.length?'Calculated':'No figures'}}
rows.push(out)}return rows}
function fsCsv(rows){const q=v=>{let s=String(v);if(/^[=+@]|^-(?![\d.]+$)/.test(s))s="'"+s;return'"'+s.replace(/"/g,'""')+'"'};
const text=[['Block','Line','Name','Status','Values','Formula','Sources','Issues'],...rows.map(x=>[x.r.block,x.r.line,x.r.name,x.status,x.values.join('; '),x.r.formula,x.sources.join('; '),x.issues.join('; ')])].map(r=>r.map(q).join(',')).join('\r\n');
const a=el('a',{href:URL.createObjectURL(new Blob(['\ufeff'+text],{type:'text/csv'})),download:'ASI_schedule_'+unit().replace(/\W+/g,'_')+'.csv'},document.body);a.click();a.remove()}
async function fsOpen(){if(!unit())return say('Enter Unit ID first');
try{FS=FS||await getDB('finalSchedule')}catch(e){return say('Final schedule rules not loaded: '+e.message)}
if(!Object.keys(FS).length)return say('Final schedule rules are empty');
$('fs')?.remove();const box=el('div',{id:'fs'},document.body);box.style.cssText='position:fixed;inset:0;z-index:998;overflow:auto;background:var(--card);color:var(--ink);padding:env(safe-area-inset-top,0) 12px 24px';
const rows=fsRows(),bar=el('div',{},box);bar.style.cssText='position:sticky;top:0;background:var(--card);padding:8px 0';
el('button',{textContent:'Close',onclick:()=>box.remove()},bar);el('button',{textContent:'Download CSV',onclick:()=>fsCsv(rows)},bar);
const only=el('input',{type:'checkbox'},el('label',{textContent:' Only missing or wrong '},bar));
const count=f=>rows.filter(f).length;
el('p',{textContent:'Unit '+unit()+': '+rows.length+' lines, '+count(x=>/Not|Partly/.test(x.status))+' not fully filled, '+count(x=>x.issues.length)+' with discrepancies'+(QUEUE.length?'. '+QUEUE.length+' scanned figures are still unverified.':'.')+' A blank column can be correct; check it against the instruction.'},box);
const list=el('div',{},box);
const show=()=>{list.textContent='';let block='';for(const x of rows){if(only.checked&&!x.issues.length&&!/Not|Partly/.test(x.status))continue;
if(x.r.block!=block){block=x.r.block;el('h3',{textContent:'Block '+block},list)}
const d=el('details',{},list);d.style.cssText='border-bottom:1px solid var(--line);padding:6px 0';
el('summary',{textContent:(x.issues.length?'⚠ ':'')+x.r.line+'. '+x.r.name+' — '+x.status},d);
for(const t of [...x.values,x.r.formula&&'Formula: '+x.r.formula,...x.sources,...x.issues.map(i=>'⚠ '+i),x.r.guideline].filter(Boolean))el('div',{textContent:t},d).style.whiteSpace='pre-line'}};
only.onchange=show;show()}
el('button',{type:'button',textContent:'Final schedule',onclick:fsOpen},$('t'));
