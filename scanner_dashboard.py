"""Presentation-only enhancement for scanner V9.2."""
import csv, json

def enhance_dashboard(style, dashboard, holdings, root):
    groups={}
    path=root/'StockGroups.csv'
    if path.exists():
        with path.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                groups[r['Ticker'].strip().upper()] = [r.get(k,'').strip() or 'Unclassified' for k in ('Sector','Group','Theme')]
    meta=[dict(ticker=str(t), holding=t in holdings, groups=groups.get(t,['Unclassified']*3)) for t in dashboard['Ticker']]
    payload=json.dumps(meta).replace('<','\\u003c')
    return '<!doctype html><html><head><meta charset="utf-8"><title>Melt-up scanner V9.2</title>'+CSS+'</head><body>'+CONTROLS+style.to_html()+'<script>const meta='+payload+';'+JS+'</script></body></html>'

CSS='''<style>body{font:14px Arial,sans-serif;margin:16px;color:#222} #controls{position:sticky;top:0;background:white;padding:12px 0;z-index:3;display:flex;flex-wrap:wrap;gap:10px;align-items:center} input,select,button{font:inherit;padding:7px} th{cursor:pointer} td a{color:white;text-decoration:underline} .group-row td{background:#dce3eb!important;text-align:left!important;font-weight:bold;padding:9px} #summary{margin:10px 0;overflow:auto} #summary table{border-collapse:collapse} #summary td,#summary th{padding:5px 9px;border:1px solid #ddd;text-align:right} #summary th:first-child,#summary td:first-child{text-align:left} #summary tr.active-group td{background:#e8f4e9} #summary td.active-count{font-weight:bold;color:#216b37} caption{font-weight:bold;padding:12px} </style>'''
CONTROLS='''<div id="controls"><label>Find ticker <input id="search" placeholder="e.g. NVDA"></label><label>Stage <select id="stage"></select></label><label>Group by <select id="mode"><option value="-1">Original / flat</option><option value="2">Theme</option><option value="1">Industry group</option><option value="0">Sector</option></select></label><label>Group <select id="group"></select></label><button id="reset">Reset</button><span id="count"></span></div><details id="summary"><summary>Group stage summary (all stocks)</summary><div id="summaryBody"></div></details>'''
JS=r'''
const $=id=>document.getElementById(id), table=document.querySelector('table'), body=table.tBodies[0], headers=[...table.tHead.rows[0].cells];
const names=headers.map(h=>h.textContent.trim()), si=names.indexOf('Stage'), ti=names.indexOf('Ticker');
const rows=[...body.rows].map((node,i)=>({node,i,...meta[i],values:[...node.cells].map(c=>c.textContent.trim())}));
const stages=['WATCH','EARLY','DEVELOPING','CONFIRMED','COOLING','EXHAUSTION','BREAKDOWN','ENDED','NORMAL','INSUFFICIENT','NO DATA'];
let sort=-1, dir=1;
function options(el,values){el.replaceChildren(new Option('All',''),...values.map(v=>new Option(v,v)));}
options($('stage'),[...new Set(rows.map(r=>r.values[si]))].sort());
for(const r of rows){const a=document.createElement('a');a.href='https://finance.yahoo.com/quote/'+encodeURIComponent(r.ticker)+'/chart/';a.target='_blank';a.rel='noopener noreferrer';a.textContent=r.ticker;r.node.cells[ti].replaceChildren(a);}
function groupName(r){return +$('mode').value<0?'All stocks':r.groups[+$('mode').value];}
function refreshGroups(){options($('group'),[...new Set(rows.map(groupName))].sort());$('group').disabled=+$('mode').value<0;}
function cmp(a,b){if(sort<0)return a.i-b.i;const x=a.values[sort],y=b.values[sort];const missing=v=>!v||v==='—'||v==='nan';if(missing(x)||missing(y))return Number(missing(x))-Number(missing(y))||a.i-b.i;const num=v=>Number(v.replace(/[$,%x]/g,''));const numeric=/^[+$\-\d]/.test(x)&&/^[+$\-\d]/.test(y)&&Number.isFinite(num(x))&&Number.isFinite(num(y));return dir*(numeric?num(x)-num(y):x.localeCompare(y,undefined,{numeric:true}))||a.i-b.i;}
function heading(label){const tr=document.createElement('tr');tr.className='group-row';const td=tr.insertCell();td.colSpan=headers.length;td.textContent=label;body.append(tr);}
function summary(){const m=new Map();for(const r of rows){const g=groupName(r);if(!m.has(g))m.set(g,[]);m.get(g).push(r);}const t=document.createElement('table');const h=t.insertRow();for(const v of ['Group','Total',...stages]){const c=document.createElement('th');c.textContent=v;h.append(c);}for(const [g,rs] of [...m].sort((a,b)=>a[0].localeCompare(b[0]))){const tr=t.insertRow();const counts=stages.map(s=>rs.filter(r=>r.values[si]===s).length);if(counts.slice(0,4).some(n=>n>0))tr.classList.add('active-group');[g,rs.length,...counts].forEach((v,i)=>{const c=tr.insertCell();c.textContent=v;if(i>=2&&i<=5&&v>0)c.classList.add('active-count');});}$('summaryBody').replaceChildren(t);}
function render(){const q=$('search').value.trim().toUpperCase(), st=$('stage').value,g=$('group').value;const visible=rows.filter(r=>r.ticker.includes(q)&&(!st||r.values[si]===st)&&(!g||groupName(r)===g));body.replaceChildren();const pinned=visible.filter(r=>r.holding);if(pinned.length&&+$('mode').value>=0)heading('Holdings');for(const r of pinned)body.append(r.node);const rest=visible.filter(r=>!r.holding);if(+$('mode').value<0){for(const r of rest.sort(cmp))body.append(r.node);}else{for(const name of [...new Set(rest.map(groupName))].sort()){const rs=rest.filter(r=>groupName(r)===name).sort(cmp);heading(name+' ('+rs.length+')');for(const r of rs)body.append(r.node);}}$('count').textContent=visible.length+' / '+rows.length+' stocks';headers.forEach((h,i)=>{h.textContent=names[i]+(sort===i?(dir===1?' ▲':' ▼'):'');h.setAttribute('aria-sort',sort===i?(dir===1?'ascending':'descending'):'none');});summary();}
headers.forEach((h,i)=>{h.tabIndex=0;const click=()=>{dir=sort===i?-dir:1;sort=i;render();};h.onclick=click;h.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();click();}};});
$('search').oninput=render;$('stage').onchange=render;$('group').onchange=render;$('mode').onchange=()=>{refreshGroups();render();};$('reset').onclick=()=>{sort=-1;dir=1;$('search').value='';$('stage').value='';$('mode').value='-1';refreshGroups();render();};refreshGroups();render();
'''
