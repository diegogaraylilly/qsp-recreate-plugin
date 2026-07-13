"""Shared HTML writer for review.html.

Every phase calls update_section() then render() to regenerate the page.
No other module writes review.html directly.

_review_data.json is the source of truth — review.html is always generated from it.

Usage:
    from tools.report import update_section, render
    update_section(output_dir, "phase1", "odes", [...])
    render(output_dir)
"""
from __future__ import annotations

import base64
import csv as csv_mod
import json
from pathlib import Path
from typing import Any

_SIDECAR = "_review_data.json"

_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>QSP Review</title>
<style>
:root{--bg:#f5f7fa;--card:#fff;--border:#e2e8f0;--text:#1a202c;--text-muted:#64748b;--accent:#3b82f6;--accent-dark:#1e40af;--success:#10b981;--warning:#f59e0b;--danger:#ef4444;--radius:10px;--shadow:0 1px 3px rgba(0,0,0,.08),0 1px 2px rgba(0,0,0,.04)}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text);font-size:14px;line-height:1.6}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
code{background:#f1f5f9;padding:2px 6px;border-radius:4px;font-size:12px;font-family:'JetBrains Mono','Fira Code',monospace;color:#334155}
.header{background:linear-gradient(135deg,#1e293b 0%,#334155 100%);color:#fff;padding:20px 32px;border-bottom:3px solid var(--accent)}
.header h1{font-size:20px;font-weight:700;letter-spacing:-.3px}
.header .subtitle{font-size:12px;color:#94a3b8;margin-top:4px}
.summary-bar{background:var(--card);border-bottom:1px solid var(--border);padding:16px 32px;display:flex;gap:36px;flex-wrap:wrap;box-shadow:var(--shadow)}
.summary-item{display:flex;flex-direction:column;gap:2px}
.summary-label{font-size:10px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.8px;font-weight:600}
.summary-value{font-size:22px;font-weight:800;color:var(--text)}
.container{max-width:1280px;margin:0 auto;padding:24px 32px}
.phase-section{background:var(--card);border:1px solid var(--border);border-radius:var(--radius);margin-bottom:16px;overflow:hidden;box-shadow:var(--shadow);transition:box-shadow .2s}
.phase-section:hover{box-shadow:0 4px 12px rgba(0,0,0,.08)}
.phase-header{padding:14px 20px;cursor:pointer;display:flex;align-items:center;justify-content:space-between;background:linear-gradient(to right,#f8fafc,#fff);border-bottom:1px solid var(--border);user-select:none;transition:background .15s}
.phase-header:hover{background:linear-gradient(to right,#f1f5f9,#f8fafc)}
.phase-header h2{font-size:15px;font-weight:700;color:var(--text)}
.phase-header .phase-badge{font-size:10px;background:var(--accent);color:#fff;padding:2px 8px;border-radius:12px;font-weight:600;margin-left:10px}
.chevron{transition:transform .2s;display:inline-block;color:var(--text-muted);font-size:12px}
.phase-header.collapsed .chevron{transform:rotate(-90deg)}
.phase-body{padding:24px}
.phase-body.hidden{display:none}
.subsection{margin-bottom:28px}
.subsection:last-child{margin-bottom:0}
.section-title{font-size:11px;font-weight:700;color:var(--accent-dark);text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;padding-bottom:8px;border-bottom:2px solid #e2e8f0;display:flex;align-items:center;gap:8px}
.section-title::before{content:'';display:inline-block;width:3px;height:14px;background:var(--accent);border-radius:2px}
table{width:100%;border-collapse:separate;border-spacing:0;font-size:13px;border:1px solid var(--border);border-radius:8px;overflow:hidden}
th{background:#f8fafc;color:var(--text);font-weight:600;text-align:left;padding:10px 14px;border-bottom:2px solid var(--border);font-size:11px;text-transform:uppercase;letter-spacing:.5px}
td{padding:10px 14px;border-bottom:1px solid #f1f5f9;vertical-align:middle}
tr:last-child td{border-bottom:none}
tr:hover td{background:#f8fafc}
.badge{display:inline-flex;align-items:center;padding:3px 10px;border-radius:20px;font-size:11px;font-weight:600;gap:4px}
.badge-high{background:#d1fae5;color:#065f46}
.badge-medium,.badge-med{background:#fef3c7;color:#92400e}
.badge-low{background:#fee2e2;color:#991b1b}
.badge::before{content:'';width:6px;height:6px;border-radius:50%;display:inline-block}
.badge-high::before{background:#10b981}
.badge-medium::before,.badge-med::before{background:#f59e0b}
.badge-low::before{background:#ef4444}
.badge:hover{cursor:help}
.figure-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(480px,1fr));gap:16px}
.figure-panel{border:1px solid var(--border);border-radius:8px;overflow:hidden;transition:box-shadow .2s}
.figure-panel:hover{box-shadow:0 4px 12px rgba(0,0,0,.06)}
.figure-panel-header{padding:10px 16px;background:#f8fafc;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between}
.figure-panel-label{font-weight:700;font-size:13px}
.figure-panel-body{padding:16px}
.figure-comparison{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.figure-comparison img{max-width:100%;height:auto;border:1px solid var(--border);border-radius:6px;display:block}
.figure-comparison-label{font-size:11px;color:var(--text-muted);text-align:center;margin-top:6px;font-weight:500}
.fallback-banner{background:#fffbeb;border:1px solid #fcd34d;border-radius:6px;padding:12px 16px;margin-top:12px;font-size:12px;color:#92400e;display:flex;align-items:flex-start;gap:8px}
.fallback-banner::before{content:'⚠️';font-size:14px}
.prov-cell{position:relative;cursor:help;border-bottom:1px dashed #94a3b8}
.prov-cell:hover .prov-tip{display:block}
.prov-tip{display:none;position:absolute;z-index:200;left:0;top:100%;min-width:320px;max-width:480px;background:#1e293b;color:#e2e8f0;font-size:12px;border-radius:8px;padding:12px 14px;box-shadow:0 8px 24px rgba(0,0,0,.35);white-space:normal;line-height:1.55;pointer-events:none}
.prov-tip .pt-loc{font-weight:700;color:#93c5fd;margin-bottom:6px;font-size:11px;text-transform:uppercase;letter-spacing:.5px}
.prov-tip .pt-quote{font-family:"JetBrains Mono","Fira Code",monospace;font-size:11px;background:#0f172a;padding:6px 8px;border-radius:4px;margin:6px 0;color:#a5f3fc;border-left:3px solid #3b82f6;word-break:break-all}
.prov-tip .pt-note{color:#fcd34d;font-size:11px;margin-top:6px}
.prov-tip .pt-bound{color:#86efac;font-size:11px;margin-top:4px}

.gap-item{background:#fffbeb;border-left:4px solid var(--warning);padding:10px 16px;margin-bottom:8px;border-radius:0 6px 6px 0;transition:background .15s}
.gap-item:hover{background:#fef3c7}
.gap-field{font-weight:700;color:var(--text);font-size:13px}
.gap-reason{color:#475569;margin-top:3px;font-size:12px}
.gap-action{color:var(--accent);margin-top:3px;font-size:12px;font-style:italic}
.ode-rhs{font-family:'JetBrains Mono','Fira Code',monospace;font-size:11px;background:#f8fafc;padding:4px 8px;border-radius:4px;display:block;max-width:500px;overflow-x:auto;white-space:pre-wrap;word-break:break-all;line-height:1.5}
html,body{overflow-x:hidden;max-width:100vw}
table{table-layout:auto;word-wrap:break-word}
.container{overflow-x:auto}
.img-wrap{position:relative;display:inline-block;width:100%}
.img-wrap img{cursor:zoom-in;transition:opacity .15s;width:100%}
.img-wrap:hover img{opacity:.9}
.img-dl-btn{position:absolute;bottom:6px;right:6px;background:rgba(0,0,0,.6);color:#fff;font-size:11px;padding:3px 8px;border-radius:4px;text-decoration:none;opacity:0;transition:opacity .15s;white-space:nowrap}
.img-wrap:hover .img-dl-btn{opacity:1}
#lb{position:fixed;inset:0;z-index:9999;display:none;align-items:center;justify-content:center}
#lb-back{position:absolute;inset:0;background:rgba(0,0,0,.85);cursor:pointer}
#lb-box{position:relative;z-index:1;display:flex;flex-direction:column;align-items:center;gap:12px;max-width:92vw}
#lb-img{max-width:92vw;max-height:80vh;object-fit:contain;border-radius:6px;box-shadow:0 8px 40px rgba(0,0,0,.5)}
#lb-bar{display:flex;gap:10px;align-items:center}
.lb-btn{background:rgba(255,255,255,.15);color:#fff;padding:6px 16px;border-radius:6px;font-size:13px;text-decoration:none;border:none;cursor:pointer;transition:background .15s}
.lb-btn:hover{background:rgba(255,255,255,.28)}
#lb-label{color:rgba(255,255,255,.7);font-size:12px}
.corr-row-td{padding:0!important;background:#f0f7ff;border-bottom:1px solid #bfdbfe!important}
.corr-form{display:flex;align-items:center;gap:8px;padding:10px 14px;flex-wrap:wrap}
.corr-form input,.corr-form select{font-size:12px;padding:5px 8px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;color:var(--text);outline:none}
.corr-form input:focus,.corr-form select:focus{border-color:var(--accent)}
.corr-val{width:120px}
.corr-type{width:170px}
.corr-src{flex:1;min-width:180px}
.corr-notes{flex:1;min-width:120px}
.corr-save{background:var(--accent);color:#fff;border:none;border-radius:5px;padding:5px 14px;font-size:12px;font-weight:600;cursor:pointer;white-space:nowrap}
.corr-save:hover{background:var(--accent-dark)}
.corr-cancel{background:none;color:var(--text-muted);border:1px solid var(--border);border-radius:5px;padding:5px 10px;font-size:12px;cursor:pointer}
.corr-cancel:hover{background:#f1f5f9}
.corr-btn{background:none;color:#94a3b8;border:1px solid var(--border);border-radius:4px;padding:3px 9px;font-size:11px;cursor:pointer;white-space:nowrap;transition:all .15s}
.corr-btn:hover{background:#f1f5f9;color:var(--text);border-color:#94a3b8}
.corr-btn.saved{color:var(--success);border-color:var(--success);background:#f0fdf4}
.corr-bar{position:fixed;bottom:24px;right:28px;background:#1e293b;color:#fff;border-radius:10px;padding:10px 16px;display:flex;align-items:center;gap:12px;box-shadow:0 4px 24px rgba(0,0,0,.3);z-index:1000;font-size:13px;transition:opacity .25s,transform .25s}
.corr-bar.hidden{opacity:0;pointer-events:none;transform:translateY(8px)}
.corr-dl{background:var(--accent);color:#fff;border:none;border-radius:6px;padding:6px 14px;font-size:12px;font-weight:600;cursor:pointer}
.corr-dl:hover{background:var(--accent-dark)}
.corr-clr{background:none;color:#94a3b8;border:1px solid #334155;border-radius:6px;padding:5px 10px;font-size:12px;cursor:pointer}
.corr-clr:hover{color:#fff;border-color:#64748b}
</style>
</head>
<body>
<div class="header">
  <h1 id="pg-title">QSP Model Review</h1>
  <div class="subtitle" id="pg-doi"></div>
</div>
<div class="summary-bar" id="sum-bar"></div>
<div id="lb"><div id="lb-back"></div><div id="lb-box"><img id="lb-img" src=""><div id="lb-bar"><a id="lb-dl" class="lb-btn" download>Save image</a><button class="lb-btn" onclick="closeLb()">Close</button><span id="lb-label"></span></div></div></div>
<div id="corr-bar" class="corr-bar hidden"><span id="corr-count">0 corrections</span><button class="corr-dl" onclick="_corrDownload()">Download corrections.yaml</button><button class="corr-clr" onclick="_corrClear()">Clear</button></div>
<div class="container" id="main"></div>
<script>
const D=__REVIEW_DATA__;
// Corrections store
const _corr={items:[],bar:null,count:null};
function _corrInit(){
  _corr.bar=document.getElementById('corr-bar');
  _corr.count=document.getElementById('corr-count');
}
function _corrAdd(item){
  _corr.items.push(item);
  _corr.count.textContent=_corr.items.length+' correction'+ (_corr.items.length===1?'':'s');
  _corr.bar.classList.remove('hidden');
}
function _corrDownload(){
  if(!_corr.items.length)return;
  var nl=String.fromCharCode(10);
  var lines=['corrections:'];
  _corr.items.forEach(function(c){
    lines.push('  - param: '+c.param);
    lines.push('    old_value: '+c.old_value);
    lines.push('    corrected_value: '+c.corrected_value);
    lines.push('    error_type: '+c.error_type);
    lines.push('    source_location: '+(c.source_location||''));
    lines.push('    notes: '+(c.notes||''));
  });
  var blob=new Blob([lines.join(nl)],{type:'text/yaml'});
  var a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='corrections.yaml';a.click();
}
function _corrClear(){_corr.items=[];_corr.bar.classList.add('hidden')}
function el(t,c,h){const e=document.createElement(t);if(c)e.className=c;if(h!==undefined)e.innerHTML=h;return e}
function img64(b,label){
  const src='data:image/png;base64,'+b;
  const wrap=el('div','img-wrap');
  const i=document.createElement('img');i.src=src;
  i.addEventListener('click',()=>openLb(src,label||''));
  wrap.appendChild(i);
  const a=el('a','img-dl-btn','⬇ Save');a.href=src;a.download=(label||'image').replace(/[^a-z0-9]/gi,'_')+'.png';
  wrap.appendChild(a);
  return wrap;
}
function openLb(src,label){
  document.getElementById('lb-img').src=src;
  document.getElementById('lb-dl').href=src;
  document.getElementById('lb-dl').download=(label||'image').replace(/[^a-z0-9]/gi,'_')+'.png';
  document.getElementById('lb-label').textContent=label||'';
  document.getElementById('lb').style.display='flex';
}
function closeLb(){document.getElementById('lb').style.display='none'}
document.getElementById('lb-back').addEventListener('click',closeLb);
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeLb()});
function badge(lv){const lv2=(lv||'low').toLowerCase();const lbl={high:'High',med:'Medium',medium:'Medium',low:'Low'};const cls={high:'badge-high',med:'badge-medium',medium:'badge-medium',low:'badge-low'};const b=el('span','badge '+(cls[lv2]||'badge-low'),lbl[lv2]||lv);b.title={high:'All confidence signals passed',medium:'One borderline signal',med:'One borderline signal',low:'One or more signals failed'}[lv2]||'';return b}
function collapsible(hdr,body){hdr.addEventListener('click',()=>{const c=body.classList.toggle('hidden');hdr.classList.toggle('collapsed',c)})}
function secTitle(txt){return el('div','section-title',txt)}
function srcLabel(src){
  if(!src)return '';
  var parts=[];
  if(src.file)parts.push(src.file);
  if(src.page!=null)parts.push('p.'+src.page);
  if(src.row!=null)parts.push('row '+src.row);
  if(src.table!=null)parts.push('table '+src.table);
  if(src.equation!=null)parts.push('eq.'+src.equation);
  if(src.section)parts.push(src.section);
  return parts.join(' · ');
}
function provCell(item, type){
  var src=item.source||{};
  var label=srcLabel(src);
  if(!label)return el('td',null,'');
  var cell=el('td');
  var wrap=el('span','prov-cell',label);
  var tip=el('div','prov-tip');
  var loc=el('div','pt-loc',label);
  tip.appendChild(loc);
  var vt=src.verbatim_text||(type==='ode'?item.rhs:'');
  if(vt){var q=el('div','pt-quote');q.textContent='“'+vt+'”';tip.appendChild(q)}
  if(item.note){var n=el('div','pt-note');n.textContent='Note: '+item.note;tip.appendChild(n)}
  if(item.variability_note){var vn=el('div','pt-note');vn.textContent='Variability: '+item.variability_note;tip.appendChild(vn)}
  if(item.bound_method){
    var bm=el('div','pt-bound');
    var bmText='Bound method: '+item.bound_method;
    if(item.derived_from&&item.derived_from.length)bmText+=' (derived from: '+item.derived_from.join(', ')+')';
    if(item.bound_source)bmText+=' — '+item.bound_source;
    bm.textContent=bmText;tip.appendChild(bm)
  }
  wrap.appendChild(tip);cell.appendChild(wrap);return cell;
}

// Summary bar
(function(){
const meta=(D.meta&&D.meta.info)||{};
document.getElementById('pg-title').textContent=(meta.paper_title||'QSP Model Review');
document.getElementById('pg-doi').textContent=meta.doi?('DOI: '+meta.doi):'';
const bar=document.getElementById('sum-bar');
const items=[];
if(D.phase1){
  const s=D.phase1.summary||{};
  items.push(['Parameters',String(s.n_params||(D.phase1.parameters||[]).length)]);
  if(s.n_observables!=null)items.push(['Observables',String(s.n_observables)]);
  if(s.n_dosing!=null)items.push(['Dosing',String(s.n_dosing)]);
  items.push(['Gaps',String(s.n_gaps||(D.phase1.gaps||[]).length)]);
}
const allFigs=(D.phase1&&D.phase1.figures||[]).concat(D.phase2&&D.phase2.figures||[]);
if(allFigs.length){const done=allFigs.filter(f=>f.digitization_status==='done'||f.digitization_status==='manual').length;items.push(['Figures',allFigs.length+(done?(' ('+done+' digitized)'):'')])}
items.push(['Phases',String(meta.phases_complete||0)+'/5']);
items.forEach(([lbl,val])=>{const d=el('div','summary-item');d.appendChild(el('span','summary-label',lbl));d.appendChild(el('span','summary-value',val));bar.appendChild(d)});
_corrInit();
})();

// Phase 1
if(D.phase1){(function(){
const p1=D.phase1;
const sec=el('div','phase-section');
const hdr=el('div','phase-header');hdr.innerHTML='<h2>Phase 1 — Model Extraction<span class="phase-badge">Complete</span></h2><span class="chevron">▾</span>';
const body=el('div','phase-body');

if(p1.odes&&p1.odes.length){
  const sub=el('div','subsection');sub.appendChild(secTitle('Differential Equations ('+p1.odes.length+')'));
  const t=el('table');t.innerHTML='<thead><tr><th style="width:120px">State</th><th>dState/dt =</th><th style="width:150px">Source</th></tr></thead>';
  const tb=el('tbody');
  p1.odes.forEach(o=>{
    const tr=el('tr');
    const tdState=el('td',null,'<code>'+o.state+'</code>');
    const tdRhs=el('td');tdRhs.appendChild(el('span','ode-rhs',o.rhs));
    const src=o.source||{};
    const tdSrc=el('td',null,srcLabel(src));
    [tdState,tdRhs,tdSrc].forEach(td=>tr.appendChild(td));
    tb.appendChild(tr)
  });
  t.appendChild(tb);sub.appendChild(t);body.appendChild(sub)
}
if(p1.parameters&&p1.parameters.length){
  const sub=el('div','subsection');
  const confOrd={low:0,med:1,medium:1,high:2};
  const sorted=[...p1.parameters].sort((a,b)=>(confOrd[a.confidence]||0)-(confOrd[b.confidence]||0));
  sub.appendChild(secTitle('Parameters ('+sorted.length+')'));
  const t=el('table');t.innerHTML='<thead><tr><th>Name</th><th>Value</th><th>Units</th><th>Confidence</th><th>Source</th><th>Bounds</th><th style="width:70px;text-align:center"></th></tr></thead>';
  const tb=el('tbody');
  sorted.forEach(p=>{
    const tr=el('tr');
    const src=p.source?(p.source.file||'')+(p.source.page?' p.'+p.source.page:''):'';
    let bndHtml;
    if(p.lower_bound!=null||p.upper_bound!=null)bndHtml='['+(p.lower_bound!=null?p.lower_bound:'—')+', '+(p.upper_bound!=null?p.upper_bound:'—')+']';
    else if(p.no_bound_appropriate)bndHtml='<span style="color:#94a3b8;font-size:11px" title="Constant or derived — not varied in VPop/SA">n/a</span>';
    else bndHtml='<span style="color:#ef4444;font-weight:600" title="Bounds not yet set">missing</span>';
    const btnTd=el('td');
    const btn=document.createElement('button');
    btn.className='corr-btn';btn.textContent='Correct';
    let formRow=null;
    btn.addEventListener('click',()=>{
      if(formRow){formRow.remove();formRow=null;btn.textContent='Correct';return}
      formRow=document.createElement('tr');
      const ftd=el('td','corr-row-td');ftd.colSpan=7;
      const form=el('div','corr-form');
      const valIn=document.createElement('input');valIn.className='corr-val';valIn.placeholder='Corrected value';valIn.type='text';
      const typeIn=document.createElement('select');typeIn.className='corr-type';
      ['unit_error','value_transcription','wrong_param','sign_error','provenance_mismatch','derived_formula','missing_term','ic_error','other'].forEach(v=>{const o=document.createElement('option');o.value=v;o.textContent=v;typeIn.appendChild(o)});
      const srcIn=document.createElement('input');srcIn.className='corr-src';srcIn.placeholder='Source location (e.g. Table S2, row kelANF)';
      const notesIn=document.createElement('input');notesIn.className='corr-notes';notesIn.placeholder='Notes (optional)';
      const saveBtn=document.createElement('button');saveBtn.className='corr-save';saveBtn.textContent='Save';
      const cancelBtn=document.createElement('button');cancelBtn.className='corr-cancel';cancelBtn.textContent='Cancel';
      cancelBtn.addEventListener('click',()=>{formRow.remove();formRow=null;btn.textContent='Correct'});
      saveBtn.addEventListener('click',()=>{
        if(!valIn.value.trim()){valIn.style.borderColor='var(--danger)';return}
        _corrAdd({param:p.name,old_value:p.value,corrected_value:valIn.value.trim(),error_type:typeIn.value,source_location:srcIn.value.trim(),notes:notesIn.value.trim()});
        btn.className='corr-btn saved';btn.textContent='Saved ✓';
        formRow.remove();formRow=null;
      });
      [valIn,typeIn,srcIn,notesIn,saveBtn,cancelBtn].forEach(el=>form.appendChild(el));
      ftd.appendChild(form);formRow.appendChild(ftd);tr.after(formRow);
      btn.textContent='Cancel';
    });
    btnTd.appendChild(btn);
    const tds=[el('td',null,'<code>'+p.name+'</code>'),el('td',null,String(p.value)),el('td',null,'<code>'+(p.units||'')+'</code>'),el('td'),provCell(p,'param'),el('td',null,bndHtml),btnTd];
    tds[3].appendChild(badge(p.confidence||'low'));
    tds.forEach(td=>tr.appendChild(td));tb.appendChild(tr)
  });
  t.appendChild(tb);sub.appendChild(t);body.appendChild(sub)
}
if(p1.gaps&&p1.gaps.length){
  const sub=el('div','subsection');sub.appendChild(secTitle('Gaps & Ambiguities ('+p1.gaps.length+')'));
  p1.gaps.forEach(g=>{const d=el('div','gap-item');d.appendChild(el('div','gap-field',g.field));d.appendChild(el('div','gap-reason',g.reason));if(g.suggested_action)d.appendChild(el('div','gap-action','→ '+g.suggested_action));sub.appendChild(d)});
  body.appendChild(sub)
}
if(p1.observables&&p1.observables.length){
  const sub=el('div','subsection');sub.appendChild(secTitle('Observables ('+p1.observables.length+')'));
  const t=el('table');t.innerHTML='<thead><tr><th>Name</th><th>Expression</th><th>Units</th><th>Source</th></tr></thead>';
  const tb=el('tbody');
  p1.observables.forEach(o=>{
    const tr=el('tr');
    const tds=[el('td',null,'<code>'+o.name+'</code>'),el('td',null,'<span class="ode-rhs">'+(o.expr||o.expression||'')+'</span>'),el('td',null,'<code>'+(o.units||'')+'</code>'),provCell(o,'observable')];
    tds.forEach(td=>tr.appendChild(td));tb.appendChild(tr)
  });
  t.appendChild(tb);sub.appendChild(t);body.appendChild(sub)
}

collapsible(hdr,body);sec.appendChild(hdr);sec.appendChild(body);
document.getElementById('main').appendChild(sec)
})()}

// Figure Manifest — rendered from phase1.figures (classifier output)
if(D.phase1&&D.phase1.figures&&D.phase1.figures.length){(function(){
const figs=D.phase1.figures;
const sec=el('div','phase-section');
const hdr=el('div','phase-header collapsed');hdr.innerHTML='<h2>Figure Manifest<span class="phase-badge">'+figs.length+' figures</span></h2><span class="chevron">▾</span>';
const body=el('div','phase-body hidden');
const sub=el('div','subsection');sub.appendChild(secTitle('Classified figures ('+figs.length+')'));
const t=el('table');t.innerHTML='<thead><tr><th>Label</th><th>Type</th><th>Source</th><th>Relevant for</th><th>Description</th></tr></thead>';
const tb=el('tbody');
figs.forEach(function(fig){
  const tr=el('tr');
  const tags=el('td');
  const tagDefs=[
    ['PK',fig.is_pk_relevant,'#dbeafe','#1e40af'],
    ['PD',fig.is_pd_relevant,'#dcfce7','#166534'],
    ['VPop',fig.is_vpop_relevant,'#f3e8ff','#6b21a8'],
    ['Calibration',fig.is_calibration_data,'#fef9c3','#854d0e'],
    ['Dosing',fig.is_dosing_relevant,'#ffedd5','#9a3412'],
    ['Repro now',fig.reproducible_now,'#f0fdf4','#14532d'],
  ];
  tagDefs.forEach(function(td){
    if(!td[1])return;
    const s=el('span');s.style.cssText='display:inline-block;padding:2px 7px;border-radius:10px;font-size:10px;font-weight:600;margin:2px 2px 2px 0;background:'+td[2]+';color:'+td[3];
    s.textContent=td[0];tags.appendChild(s)
  });
  const tds=[
    el('td',null,'<strong>'+fig.label+'</strong>'+(fig.page!=null?' <span style="color:#94a3b8;font-size:11px">p.'+fig.page+'</span>':'')),
    el('td',null,'<code style="font-size:11px">'+(fig.figure_type||fig.classification||'')+'</code>'),
    el('td',null,'<span style="font-size:11px;color:#64748b">'+(fig.source_doc||'')+'</span>'),
    tags,
    (function(){
      const desc=fig.description||fig.caption||'';
      const td=el('td');
      if(desc.length>120){
        const wrap=el('span','prov-cell');
        wrap.appendChild(el('span',null,'<span style="font-size:12px;color:#475569">'+desc.slice(0,120)+'…</span>'));
        const tip=el('div','prov-tip');tip.style.minWidth='360px';
        const full=el('div');full.style.cssText='font-size:12px;color:#e2e8f0;line-height:1.55';full.textContent=desc;
        tip.appendChild(full);wrap.appendChild(tip);td.appendChild(wrap);
      } else {
        td.innerHTML='<span style="font-size:12px;color:#475569">'+desc+'</span>';
      }
      return td;
    })()
  ];
  tds.forEach(function(td){tr.appendChild(td)});tb.appendChild(tr)
});
t.appendChild(tb);sub.appendChild(t);body.appendChild(sub);
collapsible(hdr,body);sec.appendChild(hdr);sec.appendChild(body);
document.getElementById('main').appendChild(sec)
})()}

// Phase 2 — Figures & Verification
if(D.phase2){(function(){
const p2=D.phase2;
const sec=el('div','phase-section');
const hdr=el('div','phase-header');hdr.innerHTML='<h2>Phase 2 — Model Build & Verification</h2><span class="chevron">▾</span>';
const body=el('div','phase-body');
const figs=p2.figures||[];
if(!figs.length&&!p2.model_code&&!Object.keys(p2).some(k=>k.startsWith('gate_'))&&!p2.digitized_summary){body.appendChild(el('div','placeholder-panel','No figures classified yet.'))}
else{
  if(figs.length){
    const grid=el('div','figure-grid');
    figs.forEach(fig=>{
      if(fig.classification==='needs-vpop'){
        const ph=el('div','placeholder-panel');
        ph.innerHTML='<strong>'+fig.label+'</strong><br>Will be populated in Phase 4 (VPop)';
        grid.appendChild(ph);return
      }
      const panel=el('div','figure-panel');
      const phdr=el('div','figure-panel-header');
      phdr.appendChild(el('span','figure-panel-label',fig.label));
      panel.appendChild(phdr);
      const pbody=el('div','figure-panel-body');
      if(fig.paper_crop_b64||fig.digitized_plot_b64){
        const cmp=el('div','figure-comparison');
        if(fig.paper_crop_b64){const d=el('div');d.appendChild(img64(fig.paper_crop_b64,fig.label+' — paper'));d.appendChild(el('div','figure-comparison-label','Paper figure'));cmp.appendChild(d)}
        if(fig.digitized_plot_b64){const d=el('div');d.appendChild(img64(fig.digitized_plot_b64,fig.label+' — digitized'));d.appendChild(el('div','figure-comparison-label','Digitized reconstruction'));cmp.appendChild(d)}
        pbody.appendChild(cmp)
      }
      if(fig.manual_fallback_triggered){
        const csv=fig.csv_path||((fig.is_pk_relevant?'PK':'PD')+'/'+fig.label.replace(/[^a-zA-Z0-9]/g,'_')+'.csv');
        const ban=el('div','fallback-banner');
        ban.innerHTML='Please digitize manually with <a href="https://automeris.io/WebPlotDigitizer/" target="_blank">WebPlotDigitizer</a> and drop the CSV at: <code>'+csv+'</code>. Then run <code>/qsp-recreate --update-digitization</code>.';
        pbody.appendChild(ban)
      }
      panel.appendChild(pbody);grid.appendChild(panel)
    });
    body.appendChild(grid)
  }
  // Model code (.cpp)
  if(p2.model_code){
    const sub=el('div','subsection');sub.appendChild(secTitle('Model Code (.cpp)'));
    const pre=document.createElement('pre');
    pre.style.cssText='display:none;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:14px;font-size:11px;font-family:"JetBrains Mono","Fira Code",monospace;overflow-x:auto;max-height:480px;overflow-y:auto;white-space:pre;line-height:1.5;margin-top:8px';
    pre.textContent=p2.model_code.cpp_content||'';
    const codeHdr=el('div',null,'<strong style="cursor:pointer;font-size:13px">&#9654; Show/hide .cpp source</strong>');
    codeHdr.addEventListener('click',function(){pre.style.display=pre.style.display==='none'?'block':'none'});
    sub.appendChild(codeHdr);sub.appendChild(pre);body.appendChild(sub)
  }
  // Gate results
  const gateKeys=Object.keys(p2).filter(k=>k.startsWith('gate_'));
  if(gateKeys.length){
    const sub=el('div','subsection');sub.appendChild(secTitle('Gate Results ('+gateKeys.length+')'));
    gateKeys.forEach(key=>{
      const gate=p2[key];
      const isPass=gate.status==='PASS';
      const div=document.createElement('div');
      div.style.cssText='border:1px solid '+(isPass?'#10b981':'#ef4444')+';border-radius:8px;padding:14px;margin-bottom:12px;background:'+(isPass?'#f0fdf4':'#fef2f2');
      const titleEl=el('div',null,'<strong style="font-size:14px">'+(isPass?'&#10003;':'&#10007;')+' '+gate.gate+' &mdash; '+gate.status+'</strong> <span style="font-size:12px;color:#64748b">'+gate.summary+'</span>');
      div.appendChild(titleEl);
      (gate.tests||[]).forEach(t=>{
        const td=el('div',null,'<span style="font-size:12px"><strong>'+t.name+':</strong> '+t.status+'</span>');
        td.style.marginTop='8px';
        if(t.figure_base64){const w=img64(t.figure_base64.replace('data:image/png;base64,',''),t.name);w.style.marginTop='6px';td.appendChild(w)}
        div.appendChild(td)
      });
      sub.appendChild(div)
    });
    body.appendChild(sub)
  }
  // Digitized data summary
  if(p2.digitized_summary&&p2.digitized_summary.length){
    const sub=el('div','subsection');sub.appendChild(secTitle('Digitized Data Summary ('+p2.digitized_summary.length+' files)'));
    const t=el('table');t.innerHTML='<thead><tr><th>File</th><th>Curves</th><th>Points</th><th>Curve labels</th></tr></thead>';
    const tb=el('tbody');
    p2.digitized_summary.forEach(row=>{
      const tr=el('tr');
      const tds=[el('td',null,'<code>'+row.file+'</code>'),el('td',null,String(row.n_curves)),el('td',null,String(row.n_points)),el('td',null,(row.curves||[]).map(c=>'<code>'+c+'</code>').join(' '))];
      tds.forEach(td=>tr.appendChild(td));tb.appendChild(tr)
    });
    t.appendChild(tb);sub.appendChild(t);body.appendChild(sub)
  }
}
collapsible(hdr,body);sec.appendChild(hdr);sec.appendChild(body);
document.getElementById('main').appendChild(sec)
})()}

// Phase Gates
if(D.phase1&&D.phase1.phase_gates&&D.phase1.phase_gates.length){(function(){
const gates=D.phase1.phase_gates;
const sec=el('div','phase-section');
const hdr=el('div','phase-header collapsed');hdr.innerHTML='<h2>Phase Gates</h2><span class="chevron">▾</span>';
const body=el('div','phase-body hidden');
const sub=el('div','subsection');sub.appendChild(secTitle('Pre-registered acceptance criteria ('+gates.length+')'));
const t=el('table');t.innerHTML='<thead><tr><th>Gate</th><th>Metric</th><th>Threshold</th><th>Figures</th><th>Note</th></tr></thead>';
const tb=el('tbody');
gates.forEach(g=>{
  const tr=el('tr');
  const tds=[
    el('td',null,'<strong>'+g.gate_id+'</strong><br><span style="font-size:11px;color:#64748b">'+g.description+'</span>'),
    el('td',null,'<code>'+g.metric+'</code>'),
    el('td',null,'<strong>'+g.threshold+'</strong>'),
    el('td',null,(g.figures||[]).map(f=>'<code>'+f+'</code>').join(', ')||'—'),
    el('td',null,'<span style="font-size:11px;color:#64748b">'+(g.note||'')+'</span>')
  ];
  tds.forEach(td=>tr.appendChild(td));tb.appendChild(tr)
});
t.appendChild(tb);sub.appendChild(t);body.appendChild(sub);
collapsible(hdr,body);sec.appendChild(hdr);sec.appendChild(body);
document.getElementById('main').appendChild(sec)
})()}

// Placeholder phases
[['4','VPop Construction','Virtual population distributions will appear here after Phase 4.'],
 ['5','Clinical-Data-Conditioned VPop','Conditioned VP sampling results will appear here after Phase 5.']
].forEach(([num,title,desc])=>{
  if(D['phase'+num])return;
  const sec=el('div','phase-section');
  const hdr=el('div','phase-header collapsed');hdr.innerHTML='<h2>Phase '+num+' — '+title+'</h2><span class="chevron">▾</span>';
  const body=el('div','phase-body hidden');body.appendChild(el('div','placeholder-panel',desc));
  collapsible(hdr,body);sec.appendChild(hdr);sec.appendChild(body);
  document.getElementById('main').appendChild(sec)
});
</script>
</body>
</html>"""


def load_review_data(output_dir: str) -> dict:
    """Load sidecar JSON, returning empty dict if it doesn't exist."""
    sidecar = Path(output_dir) / _SIDECAR
    if not sidecar.exists():
        return {}
    return json.loads(sidecar.read_text())


def update_section(output_dir: str, phase: str, key: str, data: Any) -> None:
    """Upsert data at review_data[phase][key] and save sidecar."""
    review_data = load_review_data(output_dir)
    if phase not in review_data:
        review_data[phase] = {}
    review_data[phase][key] = data
    sidecar = Path(output_dir) / _SIDECAR
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps(review_data, indent=2))


def _encode_png(png_path: str) -> str:
    """Read PNG file and return base64 data URI."""
    with open(png_path, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    return f"data:image/png;base64,{data}"


def update_phase2_model_code(output_dir: str, cpp_path: str) -> None:
    """Add .cpp model code to review data."""
    cpp_content = Path(cpp_path).read_text()
    update_section(output_dir, "phase2", "model_code", {
        "cpp_content": cpp_content,
        "cpp_path": cpp_path,
    })


def update_phase2_gate_result(output_dir: str, gate_result: dict,
                               overlay_dir: str) -> None:
    """Add a gate result (PK or PD) to review data.

    Encodes any overlay PNGs referenced in gate_result["tests"][*]["figure_path"]
    as base64 data URIs and stores the enriched result under
    review_data["phase2"]["gate_<gate_id>"].

    Args:
        output_dir: Output directory containing _review_data.json.
        gate_result: Dict from check_gate.R (gate, status, tests, summary).
        overlay_dir: Directory containing overlay PNGs (used as fallback prefix
                     if figure_path is relative; may be empty string).
    """
    # Work on a shallow copy so we don't mutate the caller's dict
    result = dict(gate_result)
    result["tests"] = [dict(t) for t in gate_result.get("tests", [])]

    for test in result["tests"]:
        fig_path = test.get("figure_path")
        if not fig_path:
            continue
        p = Path(fig_path)
        if not p.is_absolute() and overlay_dir:
            p = Path(overlay_dir) / p
        if p.exists():
            test["figure_base64"] = _encode_png(str(p))

    gate_id = result.get("gate", "unknown")
    update_section(output_dir, "phase2", f"gate_{gate_id}", result)


def update_phase2_digitized_summary(output_dir: str, digitized_dir: str) -> None:
    """Add summary table of digitized CSV files to review data."""
    dig_path = Path(digitized_dir)
    summary = []
    for csv_file in sorted(dig_path.glob("*.csv")):
        with open(csv_file, newline="") as f:
            reader = csv_mod.DictReader(f)
            rows = list(reader)
        curves = sorted({r.get("curve_label", "") for r in rows})
        summary.append({
            "file": csv_file.name,
            "n_curves": len(curves),
            "n_points": len(rows),
            "curves": curves,
        })

    update_section(output_dir, "phase2", "digitized_summary", summary)


def render(output_dir: str, output_path: str | None = None, open_viewer: bool = True) -> str:
    """Regenerate review.html from the sidecar JSON. Returns path to written file.

    Args:
        output_dir: Directory containing _review_data.json.
        output_path: Where to write review.html (default: output_dir/review.html).
        open_viewer: If True, attempt to open in Posit Workbench viewer pane.
    """
    review_data = load_review_data(output_dir)
    json_blob = json.dumps(review_data, indent=2)
    html = _HTML_TEMPLATE.replace("__REVIEW_DATA__", json_blob)
    if output_path is None:
        output_path = str(Path(output_dir) / "review.html")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(html, encoding="utf-8")

    if open_viewer:
        _open_in_viewer(output_path)

    return output_path


def _open_in_viewer(html_path: str) -> None:
    """Attempt to open the HTML file in the Posit Workbench viewer pane.

    Uses the BROWSER environment variable set by Positron/Workbench,
    or falls back to rstudioapi::viewer(). Skips silently if unavailable.
    """
    import os
    import subprocess
    abs_path = str(Path(html_path).resolve())

    # Positron sets BROWSER to a helper script that opens in the IDE
    browser = os.environ.get("BROWSER")
    if browser:
        try:
            subprocess.run([browser, f"file://{abs_path}"],
                          capture_output=True, timeout=5)
            return
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass

    # Fallback: try rstudioapi::viewer (classic RStudio Workbench)
    try:
        subprocess.run(
            ["Rscript", "-e", f'rstudioapi::viewer("{abs_path}")'],
            capture_output=True, timeout=5,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
        pass
