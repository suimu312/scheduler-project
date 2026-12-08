"""把 flow-live 的真实产物打包成一个自包含、可双击打开的可交互流程图 HTML。

用法（仓库根目录）：
    python assignment-2/tools/build_visualization.py

产物：assignment-2/可视化看板.html
不依赖网络 / CDN，所有数据、样式、脚本都内联在 HTML 里。
界面以流程图为主体：八阶段主流程 + 任务 DAG；节点可点选、可编辑、可下决策，
并可播放流程、导出运行快照。
"""

import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "outputs" / "flow-live"


def load(name: str):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


pipeline = load("pipeline-report.json")
plan = load("orchestration-plan.json")
review = load("review-report.json")
integration = load("integration-report.json")
delivery = load("delivery-report.json")
test = load("test-report.json")
manifest = load("deliverables/MANIFEST.json")

events = [
    json.loads(line)
    for line in (OUT / "events.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]

task_results = {}
for path in sorted((OUT / "task-results").glob("*.json")):
    task_results[path.stem] = json.loads(path.read_text(encoding="utf-8"))

meta = {
    "spec_id": plan["spec_id"],
    "generated_at": pipeline["generated_at"],
    "passed": bool(pipeline["passed"] and test["passed"] and integration["passed"] and delivery["passed"]),
    "summary": pipeline["summary"],
    "stage_count": pipeline["stage_count"],
    "task_count": len(plan["tasks"]),
    "wave_count": len(plan["waves"]),
    "critical_path": plan["critical_path"],
    "event_count": len(events),
    "live_event_calls": sum(1 for e in events if e.get("model_called")),
    "live_task_calls": sum(1 for r in task_results.values() if r.get("model_called")),
    "total_duration": round(sum(s["duration_s"] for s in pipeline["stages"]), 2),
    "models": sorted({r["model"] for r in task_results.values() if r.get("model")}),
}

data = {
    "meta": meta,
    "stages": pipeline["stages"],
    "tasks": plan["tasks"],
    "waves": plan["waves"],
    "dag": plan["dag"],
    "critical": plan["critical_path"],
    "policies": plan["policies"],
    "results": task_results,
    "events": events,
    "review": review,
    "test": test,
    "integration": integration,
    "delivery": delivery,
    "manifest": manifest,
}

TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>作业2 · 可交互编排流程图</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#f3f5f9;color:#1f2937;font-size:14px;line-height:1.6}
.wrap{max-width:1280px;margin:0 auto;padding:22px}
header{background:#111827;color:#fff;border-radius:14px;padding:20px 26px}
header h1{margin:0 0 4px;font-size:21px;font-weight:600}
header .sub{color:#9ca3af;font-size:13px}
.meta-row{display:flex;gap:26px;margin-top:14px;flex-wrap:wrap}
.meta-item .k{color:#9ca3af;font-size:12px}.meta-item .v{font-size:14px;font-weight:600;margin-top:2px}
.pill{display:inline-block;font-size:12px;padding:2px 10px;border-radius:20px;background:#065f46;color:#d1fae5}
.bar{display:flex;gap:10px;align-items:center;margin:18px 0 12px;flex-wrap:wrap}
.btn{border:1px solid #d1d5db;background:#fff;border-radius:8px;padding:8px 14px;cursor:pointer;font-size:13px;font-family:inherit;color:#374151}
.btn:hover{border-color:#2563eb;color:#2563eb}
.btn.primary{background:#2563eb;color:#fff;border-color:#2563eb}
.btn.primary:hover{background:#1d4ed8;color:#fff}
.btn.warn{border-color:#f59e0b;color:#b45309}
.btn.danger{border-color:#ef4444;color:#b91c1c}
.sep{width:1px;height:22px;background:#e5e7eb;margin:0 4px}
.hint{color:#6b7280;font-size:12px;margin-left:auto}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:16px;align-items:start}
@media(max-width:1000px){.layout{grid-template-columns:1fr}}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:16px 18px;margin-bottom:14px}
.card h2{margin:0 0 2px;font-size:15px;font-weight:600}
.card .desc{color:#6b7280;font-size:12px;margin-bottom:10px}
svg{width:100%;height:auto;display:block}
.link{fill:none;stroke:#94a3b8;stroke-width:1.6;marker-end:url(#ah)}
.link.crit{stroke:#2563eb;stroke-width:2.2}
.cap{font-size:11px;fill:#64748b}
.nid{font-size:10px;fill:#64748b}
.nname{font-size:12px;fill:#111827;font-weight:600}
.nmeta{font-size:10px;fill:#64748b}
.fnode{cursor:pointer}.fnode:hover rect{stroke-width:3}
.fnode.sel rect{stroke-width:3.5;filter:url(#hl)}
.fnode.running rect{stroke:#f59e0b!important;stroke-width:3.5}
.wlabel{font-size:11px;fill:#64748b}
.tid{font-size:12px;font-weight:600;fill:#111827}
.trole{font-size:10px;fill:#64748b}
.panel{position:sticky;top:18px}
.empty{color:#9ca3af;font-size:13px;padding:24px 8px;text-align:center}
.field{margin-bottom:12px}
.field label{display:block;font-size:12px;color:#6b7280;margin-bottom:4px}
.field input,.field textarea,.field select{width:100%;border:1px solid #d1d5db;border-radius:8px;padding:7px 9px;font-size:13px;font-family:inherit;background:#fff;color:#1f2937}
.field textarea{resize:vertical;min-height:56px}
.acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:6px}
.acts .btn{flex:1;min-width:64px;padding:7px 6px;font-size:12px}
.kv{font-size:12px;color:#374151;margin:4px 0;word-break:break-all}
.kv b{font-weight:600;color:#6b7280;display:inline-block;min-width:52px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.chip{background:#f3f4f6;border-radius:6px;padding:2px 8px;font-size:11px;color:#374151}
.filters{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap;align-items:center}
.fbtn{border:1px solid #d1d5db;background:#fff;border-radius:8px;padding:5px 11px;cursor:pointer;font-size:12px;font-family:inherit;color:#374151}
.fbtn.active{background:#2563eb;color:#fff;border-color:#2563eb}
.search{border:1px solid #d1d5db;border-radius:8px;padding:6px 10px;font-size:12px;min-width:180px;font-family:inherit}
.tbl-wrap{background:#fff;border:1px solid #e5e7eb;border-radius:12px;overflow:auto;max-height:340px}
table{width:100%;border-collapse:collapse}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid #f0f1f3;font-size:12px;vertical-align:top}
th{background:#f9fafb;color:#6b7280;font-weight:600;position:sticky;top:0}
tr:last-child td{border-bottom:none}
td.ts{color:#9ca3af;white-space:nowrap}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:6px;background:#f3f4f6;color:#4b5563}
.tag.gate{background:#fff7ed;color:#c2410c}.tag.model{background:#f5f3ff;color:#7c3aed}.tag.edit{background:#ecfdf5;color:#047857}
.note{background:#eff6ff;border:1px solid #bfdbfe;color:#1e40af;border-radius:10px;padding:10px 14px;font-size:12px;margin-bottom:14px}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>作业2 · 可交互编排流程图</h1>
  <div class="sub">设计规格 → 评审 → 分解 → 编排 → 多智能体执行 → 测试 → 集成 → 输出</div>
  <div class="meta-row" id="metaRow"></div>
</header>

<div class="note">这是一张可交互流程图：点击任一节点查看并编辑它的状态与决策；决策会实时写入下方事件流。编辑与快照只作用于当前页面，不改动仓库产物。</div>

<div class="bar">
  <button class="btn primary" id="btnPlay">播放流程</button>
  <button class="btn" id="btnFlow">主流程图</button>
  <button class="btn" id="btnDag">任务 DAG</button>
  <span class="sep"></span>
  <button class="btn" id="btnExport">导出运行快照</button>
  <button class="btn" id="btnReset">重置</button>
  <span class="hint" id="viewHint">点击节点 → 右侧编辑</span>
</div>

<div class="layout">
  <div>
    <div class="card" id="flowCard">
      <h2 id="viewTitle">八阶段主流程</h2>
      <div class="desc" id="viewDesc">A 侧规划编排 4 阶段 · B 侧执行交付 4 阶段；节点颜色表示状态，点击选中。</div>
      <div id="canvas"></div>
    </div>
  </div>
  <div class="panel">
    <div class="card" id="detailCard"></div>
  </div>
</div>

<div class="card" style="margin-top:2px">
  <h2>事件流观测</h2>
  <div class="desc" id="evDesc"></div>
  <div class="filters" id="filters"></div>
  <div class="tbl-wrap" id="eventTable"></div>
</div>

</div>
<script>
const DATA = __DATA_JSON__;
const stages = JSON.parse(JSON.stringify(DATA.stages));
const events = JSON.parse(JSON.stringify(DATA.events));
let sel = null;
let view = 'flow';
let playing = false;
let playTimer = null;
const $ = (s,r=document)=>r.querySelector(s);
const esc = s => String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const trunc = (s,n)=>{s=String(s||'');return s.length>n?s.slice(0,n-1)+'…':s;};
const stateColor = s => s==='done'?'#059669':s==='running'?'#2563eb':s==='retrying'?'#ea580c':s==='rejected'?'#dc2626':'#9ca3af';
const now = () => new Date().toISOString();
function pushEvent(action,result,kind){
  const stage = sel && sel.type==='stage' ? stages[sel.i].key : (sel&&sel.type==='task'?sel.id:'interact');
  events.push({ts:now(),stage:stage||'interact',actor:'human',action:action,result:result||'',model_called:false,model:null,mode:'interactive',kind:kind||'edit'});
  renderEvents();
}

function renderMeta(){
  const m=DATA.meta;
  $('#metaRow').innerHTML=[['规格编号',m.spec_id],['生成时间',m.generated_at.replace('T',' ').slice(0,19)],
    ['总体结果','<span class="pill">'+(m.passed?'全部通过':'未通过')+'</span>'],
    ['模型',m.models.join(', ')||'无'],['真实生成',m.live_task_calls+' 次']].map(([k,v])=>
    '<div class="meta-item"><div class="k">'+k+'</div><div class="v">'+v+'</div></div>').join('');
}

function arrow(x1,y1,x2,y2,crit){
  return '<line class="link'+(crit?' crit':'')+'" x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'"/>';
}
function renderFlow(){
  const nw=132,nh=64,gap=24,x0=60,yTop=64,yBot=238;
  const pos=i=>({x:x0+(i%4)*(nw+gap),y:(i<4?yTop:yBot)});
  let p=['<svg viewBox="0 0 720 330" role="img" xmlns="http://www.w3.org/2000/svg">',
    '<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M2 1L8 5L2 9" fill="none" stroke="context-stroke" stroke-width="1.5" stroke-linecap="round"/></marker>',
    '<filter id="hl" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="0" stdDeviation="3" flood-color="#2563eb" flood-opacity="0.35"/></filter></defs>'];
  p.push('<text x="60" y="46" class="wlabel">成员 A · 规划编排侧</text>');
  p.push('<text x="60" y="220" class="wlabel">成员 B · 执行交付侧</text>');
  for(const i of [0,1,2]){const a=pos(i),b=pos(i+1);p.push(arrow(a.x+nw,a.y+nh/2,b.x,b.y+nh/2));}
  const a4=pos(3),a5=pos(4);
  p.push('<path class="link" d="M '+(a4.x+nw/2)+' '+(a4.y+nh)+' L '+(a4.x+nw/2)+' 186 L '+(a5.x+nw/2)+' 186 L '+(a5.x+nw/2)+' '+a5.y+'"/>');
  p.push('<text x="360" y="180" class="cap" text-anchor="middle">编排计划对接</text>');
  for(const i of [4,5,6]){const a=pos(i),b=pos(i+1);p.push(arrow(a.x+nw,a.y+nh/2,b.x,b.y+nh/2));}
  stages.forEach((s,i)=>{
    const q=pos(i),c=stateColor(s.status);
    const cls='fnode'+(sel&&sel.type==='stage'&&sel.i===i?' sel':'')+(s._running?' running':'');
    p.push('<g class="'+cls+'" data-type="stage" data-i="'+i+'">');
    p.push('<rect x="'+q.x+'" y="'+q.y+'" width="'+nw+'" height="'+nh+'" rx="10" fill="#fff" stroke="'+c+'" stroke-width="2"/>');
    p.push('<circle cx="'+(q.x+15)+'" cy="'+(q.y+17)+'" r="4.5" fill="'+c+'"/>');
    p.push('<text x="'+(q.x+26)+'" y="'+(q.y+21)+'" class="nid">S'+String(s.index).padStart(2,'0')+' · 成员'+s.side+'</text>');
    p.push('<text x="'+(q.x+11)+'" y="'+(q.y+42)+'" class="nname">'+esc(trunc(s.name,10))+'</text>');
    p.push('<text x="'+(q.x+11)+'" y="'+(q.y+56)+'" class="nmeta">'+esc(s.status)+' · '+esc(s.mode)+' · '+s.duration_s+'s</text>');
    p.push('</g>');
  });
  p.push('</svg>');
  $('#canvas').innerHTML=p.join('');
  bindNodes();
}
function renderDag(){
  const crit=new Set(DATA.critical);
  const x=[60,190,320,450,580],nw=94,nh=42;
  const yOf={A1:92,A2:92,A3:92,A4:62,A5:140,A6:92};
  let p=['<svg viewBox="0 0 720 210" role="img" xmlns="http://www.w3.org/2000/svg">',
    '<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M2 1L8 5L2 9" fill="none" stroke="context-stroke" stroke-width="1.5" stroke-linecap="round"/></marker>',
    '<filter id="hl" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="0" stdDeviation="3" flood-color="#2563eb" flood-opacity="0.35"/></filter></defs>'];
  ['波次 1','波次 2','波次 3','波次 4 · 并行','波次 5'].forEach((t,i)=>p.push('<text x="'+(x[i]+nw/2)+'" y="30" class="wlabel" text-anchor="middle">'+t+'</text>'));
  const pairs=[['A1','A2'],['A2','A3'],['A3','A4'],['A3','A5'],['A4','A6'],['A5','A6']];
  pairs.forEach(([f,t])=>{
    const fi=DATA.tasks.findIndex(z=>z.task_id===f),ti=DATA.tasks.findIndex(z=>z.task_id===t);
    const c=crit.has(f)&&crit.has(t);
    p.push(arrow(x[fi]+nw,yOf[f]+nh/2,x[ti],yOf[t]+nh/2,c));
  });
  DATA.tasks.forEach((t,i)=>{
    const r=DATA.results[t.task_id]||{};
    const c=crit.has(t.task_id)?'#2563eb':'#0891b2';
    const cls='fnode'+(sel&&sel.type==='task'&&sel.id===t.task_id?' sel':'');
    p.push('<g class="'+cls+'" data-type="task" data-id="'+t.task_id+'">');
    p.push('<rect x="'+x[i]+'" y="'+yOf[t.task_id]+'" width="'+nw+'" height="'+nh+'" rx="9" fill="#fff" stroke="'+c+'" stroke-width="2"/>');
    p.push('<text x="'+(x[i]+10)+'" y="'+(yOf[t.task_id]+18)+'" class="tid">'+t.task_id+' '+esc(t.role)+'</text>');
    p.push('<text x="'+(x[i]+10)+'" y="'+(yOf[t.task_id]+33)+'" class="trole">'+(r.model_called?'模型生成':'模板产出')+(crit.has(t.task_id)?' · 关键路径':' · 并行')+'</text>');
    p.push('</g>');
  });
  p.push('</svg>');
  $('#canvas').innerHTML=p.join('');
  bindNodes();
}
function bindNodes(){
  $('#canvas').querySelectorAll('.fnode').forEach(g=>{
    g.onclick=()=>{
      if(playing) return;
      if(g.dataset.type==='stage') sel={type:'stage',i:+g.dataset.i};
      else sel={type:'task',id:g.dataset.id};
      renderCanvas();renderDetail();
    };
  });
}
function renderCanvas(){ if(view==='flow') renderFlow(); else renderDag(); }
function switchView(v){
  view=v;
  $('#btnFlow').classList.toggle('primary',v==='flow');
  $('#btnDag').classList.toggle('primary',v==='dag');
  $('#viewTitle').textContent=v==='flow'?'八阶段主流程':'任务 DAG 与关键路径';
  $('#viewDesc').textContent=v==='flow'?'A 侧规划编排 4 阶段 · B 侧执行交付 4 阶段；节点颜色表示状态，点击选中。':'6 个任务按依赖分层为 5 个波次，A4 与 A5 并行；点击节点看任务详情。';
  renderCanvas();
}

function renderDetail(){
  const box=$('#detailCard');
  if(!sel){box.innerHTML='<h2>节点详情</h2><div class="empty">点击流程图中的任一节点<br>查看并编辑它的状态与决策</div>';return;}
  if(sel.type==='task'){
    const t=DATA.tasks.find(z=>z.task_id===sel.id),r=DATA.results[sel.id]||{};
    box.innerHTML='<h2>'+sel.id+' · '+esc(t.role)+'</h2><div class="desc">任务详情（只读）</div>'+
      '<div class="kv"><b>描述</b>'+esc(t.description)+'</div>'+
      '<div class="kv"><b>依赖</b>'+((t.depends_on||[]).join(', ')||'无')+'</div>'+
      '<div class="kv"><b>产出</b>'+(t.outputs||[]).map(esc).join(', ')+'</div>'+
      '<div class="kv"><b>验收</b>'+(t.acceptance||[]).map(esc).join('；')+'</div>'+
      '<div class="kv"><b>规格</b>'+esc(t.spec_ref)+'</div>'+
      '<div class="kv"><b>模型</b>'+esc(r.model||'—')+' · '+(r.model_called?'真实调用':'模板产出')+'</div>'+
      '<div class="kv"><b>状态</b><span class="tag">'+esc(r.status||'—')+'</span></div>';
    return;
  }
  const s=stages[sel.i];
  box.innerHTML='<h2>S'+String(s.index).padStart(2,'0')+' · '+esc(s.name)+'</h2><div class="desc">可编辑 · 成员 '+s.side+' 侧</div>'+
    '<div class="field"><label>阶段名称</label><input id="fName" value="'+esc(s.name)+'"></div>'+
    '<div class="field"><label>摘要</label><textarea id="fSum">'+esc(s.summary)+'</textarea></div>'+
    '<div class="field"><label>状态</label><select id="fStatus">'+['done','running','pending','retrying','rejected'].map(v=>
      '<option value="'+v+'"'+(s.status===v?' selected':'')+'>'+v+'</option>').join('')+'</select></div>'+
    '<div class="field"><label>人工决策</label><select id="fDecision">'+['approve','reject','retry','skip','pending'].map(v=>
      '<option value="'+v+'"'+(s.decision===v?' selected':'')+'>'+v+'</option>').join('')+'</select></div>'+
    '<div class="field"><label>尝试次数</label><input id="fAttempts" type="number" min="0" value="'+s.attempts+'"></div>'+
    '<div class="kv"><b>模式</b>'+esc(s.mode)+' · <b>耗时</b>'+s.duration_s+'s</div>'+
    '<div class="kv"><b>开始</b>'+esc(s.started_at)+'</div>'+
    '<div class="kv"><b>结束</b>'+esc(s.finished_at)+'</div>'+
    '<div class="chips">'+(s.artifacts||[]).map(a=>'<span class="chip">'+esc(a.split(/[\\/]/).pop())+'</span>').join('')+'</div>'+
    '<div class="acts"><button class="btn primary" id="fApply">应用更改</button></div>'+
    '<div class="acts"><button class="btn" data-dec="approve">批准</button><button class="btn warn" data-dec="retry">重试</button>'+
    '<button class="btn danger" data-dec="reject">驳回</button><button class="btn" data-dec="skip">跳过</button></div>';
  $('#fApply').onclick=()=>{
    s.name=$('#fName').value||s.name;
    s.summary=$('#fSum').value;
    s.status=$('#fStatus').value;
    s.decision=$('#fDecision').value;
    s.attempts=Math.max(0,parseInt($('#fAttempts').value||'0',10));
    pushEvent('编辑节点 '+s.key,s.name+' | 状态='+s.status+' | 决策='+s.decision,'edit');
    renderCanvas();renderDetail();
  };
  box.querySelectorAll('[data-dec]').forEach(b=>b.onclick=()=>{
    const d=b.dataset.dec;
    s.decision=d;
    s.status=d==='approve'?'done':d==='reject'?'rejected':d==='retry'?'retrying':d==='skip'?'done':s.status;
    if(d==='retry') s.attempts+=1;
    pushEvent('人工决策：'+d,s.key+' | 状态='+s.status+(d==='retry'?' | 尝试='+s.attempts:''),'gate');
    if(d==='reject'){stages.forEach((x,i)=>{if(i>sel.i)x.status='pending';});}
    renderCanvas();renderDetail();
  });
}

function renderEvents(){
  const f=state.filter,q=state.query.trim().toLowerCase();
  const rows=events.filter(e=>{
    let ok = f==='all' ? true : (f==='model'?!!e.model_called:(f==='gate'?e.kind==='gate'||e.stage==='gate':(f==='edit'?e.kind==='edit':e.stage===f)));
    if(ok&&q) ok=[e.ts,e.stage,e.actor,e.action,e.result,e.model].join(' ').toLowerCase().indexOf(q)>=0;
    return ok;
  });
  $('#evDesc').textContent='共 '+events.length+' 条事件，当前显示 '+rows.length+' 条；编辑与决策会实时追加。';
  const opts=[['all','全部'],['stage','阶段'],['gate','人工门'],['model','模型调用'],['edit','我的编辑']];
  $('#filters').innerHTML=opts.map(([k,l])=>'<button class="fbtn'+(f===k?' active':'')+'" data-f="'+k+'">'+l+'</button>').join('')+
    '<input class="search" id="evSearch" placeholder="搜索事件…" value="'+esc(state.query)+'">';
  const body=rows.map(e=>{
    let tag=e.kind==='edit'?'<span class="tag edit">编辑</span>':e.kind==='gate'||e.stage==='gate'?'<span class="tag gate">门</span>':e.model_called?'<span class="tag model">模型</span>':'<span class="tag">'+esc(e.stage)+'</span>';
    return '<tr><td class="ts">'+esc((e.ts||'').replace('T',' ').slice(0,19))+'</td><td>'+tag+'</td><td>'+esc(e.actor)+'</td><td>'+esc(e.action)+'</td><td>'+esc(e.result)+(e.model?' <span class="tag model">'+esc(e.model)+'</span>':'')+'</td></tr>';
  }).join('');
  $('#eventTable').innerHTML='<table><thead><tr><th>时间</th><th>类型</th><th>角色</th><th>动作</th><th>结果</th></tr></thead><tbody>'+
    (body||'<tr><td colspan="5" style="text-align:center;color:#9ca3af">无匹配事件</td></tr>')+'</tbody></table>';
  $('#filters').querySelectorAll('.fbtn').forEach(b=>b.onclick=()=>{state.filter=b.dataset.f;renderEvents();});
  const inp=$('#evSearch');
  inp.oninput=()=>{state.query=inp.value;clearTimeout(inp._t);inp._t=setTimeout(()=>{renderEvents();const n=$('#evSearch');n.focus();n.setSelectionRange(n.value.length,n.value.length);},200);};
}
const state={filter:'all',query:''};

function play(){
  if(playing){clearInterval(playTimer);playing=false;stages.forEach(s=>s._running=false);$('#btnPlay').textContent='播放流程';renderCanvas();return;}
  playing=true;$('#btnPlay').textContent='停止播放';
  let i=0;
  if(view!=='flow') switchView('flow');
  playTimer=setInterval(()=>{
    stages.forEach(s=>s._running=false);
    if(i>=stages.length){clearInterval(playTimer);playing=false;$('#btnPlay').textContent='播放流程';renderCanvas();return;}
    stages[i]._running=true;sel={type:'stage',i:i};
    renderCanvas();renderDetail();i++;
  },650);
}
function exportSnapshot(){
  const blob=new Blob([JSON.stringify({generated_at:now(),stages:stages.map(({_running,...s})=>s),events:events},null,2)],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='flow-snapshot.json';a.click();URL.revokeObjectURL(a.href);
}
function reset(){
  DATA.stages.forEach((s,i)=>Object.assign(stages[i],JSON.parse(JSON.stringify(s))));
  events.length=0;DATA.events.forEach(e=>events.push(JSON.parse(JSON.stringify(e))));
  sel=null;state.filter='all';state.query='';
  renderCanvas();renderDetail();renderEvents();
}

renderMeta();switchView('flow');renderDetail();renderEvents();
$('#btnFlow').onclick=()=>switchView('flow');
$('#btnDag').onclick=()=>switchView('dag');
$('#btnPlay').onclick=play;
$('#btnExport').onclick=exportSnapshot;
$('#btnReset').onclick=reset;
</script>
</body>
</html>
"""

html = TEMPLATE.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False))
target = BASE / "可视化看板.html"
target.write_text(html, encoding="utf-8")
print(f"已生成：{target}")
print(f"阶段 {meta['stage_count']} · 任务 {meta['task_count']} · 波次 {meta['wave_count']} · 事件 {meta['event_count']}")
