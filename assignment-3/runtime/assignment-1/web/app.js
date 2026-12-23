const discussionDesk=window.frameElement?.flowDesk;
const APP_BASE = location.pathname.startsWith('/assignment-1/') ? '/assignment-1' : '';
const appUrl = path => APP_BASE + path;
if (APP_BASE) document.documentElement.classList.add('unified-site');
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const fx = (value,digits=2) => Number(value ?? 0).toFixed(digits);
const arr = value => Array.isArray(value) ? value : [];
const obj = value => value && typeof value === 'object' ? value : {};
let pollTimer=null, pollBusy=false, selectedHistoryId=null, historyItems=[], eventLog=[];
let viewSnapshot=null, liveSnapshot=null, running=false, draftView=true, selectionVersion=0;
let liveGeneration=0, awaitingRunStart=false, previousRunId=null, resumeTargetId='';
const draftFields=['ideas','cfg-title','cfg-mode','cfg-threshold','cfg-rounds','cfg-candidates','cfg-review-score'];
async function api(url,options={}) {
  const response=await fetch(appUrl(url),{cache:'no-store',...options});
  let data={};try{data=await response.json();}catch{}
  if(!response.ok)throw Object.assign(new Error(data.error || '请求失败（'+response.status+'）'),{kind:data.kind||'unknown',traceback:data.traceback||'',resume_id:data.resume_id||''});
  return data;
}
function setStatus(text,kind=''){$('status-pill').textContent=text;$('status-pill').className='status-pill '+kind;}
function showError(message,kind,traceback,resumeId='') {
  $('error-message').textContent=message;$('error').classList.remove('hidden');
  resumeTargetId=resumeId||'';
  $('btn-resume').classList.toggle('hidden',!resumeTargetId);
  $('btn-retry-live').classList.toggle('hidden',kind!=='llm');
  $('btn-retry-offline').classList.toggle('hidden',kind!=='llm');
  $('traceback-box').classList.toggle('hidden',!traceback);$('traceback-text').textContent=traceback||'';
}
function clearError(){$('error').classList.add('hidden');$('traceback-box').classList.add('hidden');resumeTargetId='';}
function activateTab(name) {
  const button=document.querySelector('#tabs [data-tab="'+name+'"]');if(button?.disabled)return;
  document.querySelectorAll('#tabs button').forEach(b=>b.classList.toggle('active',b.dataset.tab===name));
  ['consistency','requirements','design','review','events','files'].forEach(k=>$('panel-'+k).classList.toggle('hidden',k!==name));
}
async function loadSample() {
  const sample=await api('/api/sample'),c=obj(sample.config);
  $('ideas').value=sample.ideas||'';$('cfg-title').value=c.title||'';
  $('cfg-threshold').value=c.consistency_threshold||.6;$('cfg-rounds').value=c.max_rounds||4;
  $('cfg-candidates').value=c.candidate_count||3;$('cfg-review-score').value=c.review_pass_score||7;
  $('threshold-value').textContent=fx($('cfg-threshold').value);
}
function collectPayload(forceOffline=false){return {title:$('cfg-title').value.trim(),ideas:$('ideas').value,mode:forceOffline?'offline':$('cfg-mode').value,threshold:Number($('cfg-threshold').value),max_rounds:Number($('cfg-rounds').value),candidate_count:Number($('cfg-candidates').value),review_score:Number($('cfg-review-score').value)};}
function saveForm(){try{sessionStorage.setItem('flowpilot-a1-form',JSON.stringify(Object.fromEntries(draftFields.map(id=>[id,$(id).value]))));}catch{}}
function restoreForm(){try{const values=JSON.parse(sessionStorage.getItem('flowpilot-a1-form')||'null');if(values)draftFields.forEach(id=>{if(typeof values[id]==='string')$(id).value=values[id];});$('threshold-value').textContent=fx($('cfg-threshold').value);}catch{}}
function inputFromSnapshot(snapshot) {
  const raw=snapshot.raw_input || snapshot.input;
  if(raw && typeof raw==='object'){$('ideas').value=arr(raw.raw_requirements).join('\n');$('cfg-title').value=raw.title||snapshot.summary?.title||'';}
  else{
    const trace=obj(snapshot.artifacts?.json?.['requirement-spec.trace.json']);
    const lines=arr(trace.traceability).map(r=>r.line);
    $('ideas').value=lines.join('\n');$('cfg-title').value=snapshot.summary?.title||snapshot.title||'';
  }
  const c=obj(snapshot.summary?.config);
  for(const [key,id] of Object.entries({consistency_threshold:'cfg-threshold',max_rounds:'cfg-rounds',candidate_count:'cfg-candidates',review_pass_score:'cfg-review-score'}))if(c[key]!=null)$(id).value=c[key];
  const sourceMode=snapshot.summary?.mode||snapshot.mode;
  const inputMode=['live','offline'].includes(sourceMode)?sourceMode:snapshot.summary?.pre_confirmation?.mode;
  if(['live','offline'].includes(inputMode))$('cfg-mode').value=inputMode;
  $('threshold-value').textContent=fx($('cfg-threshold').value);
}
function summaryFrom(snapshot) {
  const json=obj(snapshot.artifacts?.json),saved=obj(snapshot.summary || json['run-summary.json']);
  const rounds=window.flowView.roundsFor(snapshot),last=rounds.at(-1),score=obj(last?.consistency);
  const req=obj(json['requirement-spec.json']),design=obj(json['design-spec.trace.json']||json['design-spec.json']),review=obj(json['review-report.json']);
  return {...saved,title:saved.title||snapshot.title||snapshot.raw_input?.title||$('cfg-title').value,mode:saved.mode||snapshot.mode||$('cfg-mode').value,
    convergence:{...obj(saved.convergence),rounds_used:rounds.length,final_score:score.mean ?? saved.convergence?.final_score,threshold:score.threshold??saved.convergence?.threshold??Number($('cfg-threshold').value),status:json['discussion-history.json']?.status||saved.convergence?.status,open_disputes:arr(last?.open_disputes).length},
    requirement:json['requirement-spec.json']?{...obj(saved.requirement),count:arr(req.requirements).length,acceptance_count:arr(req.requirements).reduce((n,r)=>n+arr(r.acceptance).length,0),open_items:arr(req.open_items).length,uncovered:arr(json['requirement-spec.trace.json']?.uncovered).length}:{},
    design:json['design-spec.json']?{...obj(saved.design),tasks:arr(design.tasks).length}:{},
    review:json['review-report.json']?{...obj(saved.review),verdict:review.verdict||saved.review?.verdict,score:review.final_score??saved.review?.score,rounds:arr(review.rounds).length}:{},
    llm:{...obj(saved.llm),calls:snapshot.model_calls??saved.llm?.calls??arr(snapshot.events).filter(e=>e.action==='调用模型').length}};
}
function render(snapshot) {
  viewSnapshot={...snapshot,summary:summaryFrom(snapshot)};eventLog=arr(snapshot.events);
  const summary=viewSnapshot.summary,json=obj(snapshot.artifacts?.json),rounds=window.flowView.roundsFor(viewSnapshot);
  $('run-title').textContent=summary.title||'需求讨论与设计';
  $('event-count').textContent=eventLog.length+' 条事件';
  $('dashboard').classList.toggle('hidden',!eventLog.length&&!Object.keys(json).length);
  $('empty-state').classList.toggle('hidden',!!eventLog.length||!!Object.keys(json).length);
  renderKpis(summary);renderEventList();renderFiles(arr(snapshot.artifacts?.files));
  const checks={consistency:rounds.length>0,requirements:!!json['requirement-spec.json'],design:!!json['design-spec.json'],review:!!json['review-report.json'],events:eventLog.length>0,files:arr(snapshot.artifacts?.files).length>0};
  for(const [tab,ready] of Object.entries(checks)){
    const b=document.querySelector('#tabs [data-tab="'+tab+'"]');b.disabled=!ready;b.title=ready?'':'生成后可查看';
    if(!ready)$('panel-'+tab).innerHTML='<p class="subtle">尚未生成。</p>';
  }
  if(checks.consistency)renderConsistency(json['discussion-history.json']||{rounds},summary.convergence);
  if(checks.requirements)renderRequirements(json['requirement-spec.json'],json['requirement-spec.trace.json'],summary.requirement);
  if(checks.design)renderDesign(json['design-spec.trace.json']||json['design-spec.json'],summary.design,
    obj(json['requirement-spec.json']),summary.run_id||snapshot.run_id||snapshot.history_id);
  if(checks.review)renderReview(json['review-report.json'],summary.review);
  window.flowView.update(viewSnapshot);
  const historical=!snapshot.running && (!!selectedHistoryId || !!summary.run_id);
  $('viewing-history').classList.toggle('hidden',!historical);
  $('viewing-history').textContent=historical?'历史记录 · '+String(summary.started||snapshot.started||'').replace('T',' ').slice(0,16):'';
  if(snapshot.running)setStatus('运行中','running');
  else if(snapshot.status==='failed'||snapshot.error)setStatus('运行失败','bad');
  else if(summary.mode==='manual')setStatus(summary.status==='draft'?'人工确认草稿':'人工确认版 · 待复核',summary.status==='draft'?'':'warn');
  else if(summary.run_id)setStatus(summary.status==='waiting_human'?'等待确认':'已完成 · '+(summary.mode==='live'?'真实模型':'离线规则'),'ok');
  else setStatus('等待输入');
  $('btn-download').disabled=!arr(snapshot.artifacts?.files).length;
  window.confirmationView?.update(viewSnapshot);
  if(discussionDesk?.ready)discussionDesk.update(viewSnapshot);
}
function blankView() {
  eventLog=[];viewSnapshot={summary:{},artifacts:{json:{},files:[]},events:[],status:'pending',running:false};
  render(viewSnapshot);$('run-title').textContent=$('cfg-title').value.trim()||'新建需求讨论';setStatus('等待输入');
}
function renderHistory() {
  $('history-count').textContent=historyItems.length;
  $('history-list').innerHTML=historyItems.length?historyItems.map(item=>'<button class="history-item '+(item.id===selectedHistoryId?'selected':'')+'" data-run="'+esc(item.id)+'"><span class="history-icon">▤</span><span><strong title="'+esc(item.title)+'">'+esc(item.title||'未命名项目')+'</strong><small>'+esc(String(item.started||'').replace('T',' ').slice(5,16))+' · '+(item.mode==='live'?'在线':item.mode==='manual'?(item.status==='draft'?'确认草稿':'人工确认'):'离线')+'</small></span></button>').join(''):'<p class="history-empty">生成的文档会保存在这里</p>';
  $('history-select').innerHTML='<option value="">新建需求讨论</option>'+historyItems.map(item=>'<option value="'+esc(item.id)+'">'+esc(item.title)+' · '+esc(String(item.started||'').replace('T',' ').slice(5,16))+'</option>').join('');
  $('history-select').value=selectedHistoryId||'';
}
async function loadHistory() {const data=await api('/api/runs');historyItems=arr(data.items);renderHistory();}
function updateControls() {
  $('btn-run').disabled=running;
  $('btn-retry-live').disabled=$('btn-retry-offline').disabled=$('btn-resume').disabled=running;
  $('return-current').classList.toggle('hidden',!liveSnapshot || (!selectedHistoryId&&!draftView));
  $('return-current').textContent=running?'查看当前运行':'查看最近运行';
  $('loading').classList.toggle('hidden',!running||!!selectedHistoryId||draftView);
}
async function selectHistory(id) {
  const ticket=++selectionVersion;clearError();
  const data=await api('/api/runs/'+encodeURIComponent(id));if(ticket!==selectionVersion)return;
  selectedHistoryId=id;draftView=false;inputFromSnapshot(data);render({...data,running:data.status==='running'});renderHistory();updateControls();
  if(data.status==='failed'&&data.can_resume){
    const rounds=obj(data.summary).convergence?.rounds_used||data.rounds_used||0;
    showError((data.error||'上次运行中断')+(rounds?`（已保留 ${rounds} 轮讨论进度，点「从失败处继续」将跳过讨论阶段）`:'（可从失败处继续）'),'llm','',data.can_resume);
  }else if(data.status==='failed'&&data.mode==='live'&&/codex_error|Codex HTTP/i.test(data.error||'')){
    const failedLogin=/HTTP 401/.test(data.error);
    showError(failedLogin?'上次运行时，工作台未能使用本机 Codex 的登录状态。需求已保留，可点击「在线重试」。':data.error,'llm','');
  }
  history.replaceState(null,'',location.pathname+'?run='+encodeURIComponent(id));
}
function showCurrent() {
  ++selectionVersion;selectedHistoryId=null;draftView=false;
  if(liveSnapshot){inputFromSnapshot(liveSnapshot);render(liveSnapshot);}
  renderHistory();updateControls();history.replaceState(null,'',location.pathname);
}
function newProject() {
  ++selectionVersion;selectedHistoryId=null;draftView=true;clearError();
  $('ideas').value='';$('cfg-title').value='';saveForm();blankView();renderHistory();updateControls();
  history.replaceState(null,'',location.pathname);$('ideas').focus();
}
function userReadingDetails(){
  const workspace=document.querySelector('.details-workspace');
  if(!workspace)return false;
  const active=document.activeElement;
  return !!workspace.querySelector('details[open]') || !!(active&&workspace.contains(active));
}
async function pollStatus() {  if(pollBusy)return;
  pollBusy=true;
  const generation=liveGeneration;
  try{
    const state=await api('/api/status');
    if(generation!==liveGeneration)return;
    if(awaitingRunStart){
      if(!state.running&&state.history_id===previousRunId&&state.history_id)return;
      awaitingRunStart=false;
    }
    liveSnapshot=state;running=!!state.running;updateControls();
    if(!userReadingDetails() && ((!selectedHistoryId&&!draftView)||selectedHistoryId===state.history_id))render(state);
    $('loading-title').textContent='正在生成';
    $('loading-detail').textContent=state.message||'等待执行进展…';
  }catch(err){if(!viewSnapshot)showError(err.message,err.kind,err.traceback);}
  finally{pollBusy=false;}
}
async function runWorkflow(forceOffline=false) {
  if(running)return;
  if(!$('ideas').value.trim()){showError('请先输入至少一条零散需求','runner','');$('ideas').focus();return;}
  const payload=collectPayload(forceOffline);saveForm();clearError();++selectionVersion;
  ++liveGeneration;awaitingRunStart=true;previousRunId=liveSnapshot?.history_id||null;
  selectedHistoryId=null;draftView=false;running=true;liveSnapshot=null;
  render({running:true,status:'running',title:payload.title,mode:payload.mode,raw_input:{title:payload.title,raw_requirements:payload.ideas.split(/\r?\n/).filter(Boolean)},events:[],artifacts:{json:{},files:[]}});
  renderHistory();updateControls();history.replaceState(null,'',location.pathname);
  $('loading-title').textContent='正在准备需求';$('loading-detail').textContent='等待后台开始执行…';
  try{
    const response=await api('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    // The status snapshot has the same incremental artifacts and current run identifier.
    await pollStatus();
    if(!selectedHistoryId&&!draftView && !liveSnapshot?.summary && !liveSnapshot?.artifacts?.json?.['run-summary.json'])render({...response,events:liveSnapshot?.events||[],history_id:liveSnapshot?.history_id,running:false});
  }catch(err){
    awaitingRunStart=false;
    if(!selectedHistoryId&&!draftView)showError(err.message,err.kind,err.traceback,err.resume_id||'');
  }finally{
    await pollStatus();
    if(!selectedHistoryId&&!draftView&&liveSnapshot?.can_resume&&!resumeTargetId)showError(liveSnapshot.error||'上次运行中断','llm','',liveSnapshot.can_resume);
    await loadHistory();updateControls();
  }
}
async function resumeWorkflow() {
  const id=resumeTargetId||viewSnapshot?.history_id||selectedHistoryId||liveSnapshot?.history_id;
  if(running||!id)return;
  clearError();++selectionVersion;++liveGeneration;awaitingRunStart=false;
  selectedHistoryId=null;draftView=false;running=true;
  render({running:true,status:'running',history_id:id,events:[],artifacts:{json:{},files:[]}});
  updateControls();
  $('loading-title').textContent='正在从失败处继续';$('loading-detail').textContent='沿用已完成的讨论进度，跳过重复阶段…';
  try{
    await api('/api/resume',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({run_id:id})});
    await pollStatus();
  }catch(err){showError(err.message,err.kind||'llm',err.traceback,err.resume_id||id);}
  finally{await pollStatus();await loadHistory();updateControls();}
}
async function openArtifact(name) {
  const snapshot=viewSnapshot;
  if(!arr(snapshot?.artifacts?.files).includes(name)){showError('该产物尚未生成，请等待当前阶段完成。','runner','');return;}
  const dialog=$('artifact-dialog');$('artifact-name').textContent=name;$('artifact-content').textContent='正在读取…';dialog.showModal();
  try{
    const id=snapshot.history_id||selectedHistoryId;
    const response=await fetch(appUrl('/api/file/'+encodeURIComponent(name)+(id?'?run='+encodeURIComponent(id):'')),{cache:'no-store'});
    if(!response.ok)throw new Error('产物读取失败，请刷新记录后重试');
    $('artifact-content').textContent=await response.text();
  }catch(err){$('artifact-content').textContent=err.message;}
}
function verdictInfo(verdict){return verdict==='passed'?['通过','ok']:verdict==='passed_with_warnings'?['有条件通过','warn']:verdict==='needs_human'?['需人工介入','bad']:verdict==='needs_revalidation'?['待复核','warn']:[verdict||'待评审',''];}
function renderKpis(summary) {
  const c=obj(summary.convergence),r=obj(summary.review),req=obj(summary.requirement),score=typeof c.final_score==='number';
  const items=[['讨论轮次',c.rounds_used?c.rounds_used+' 轮':'尚未开始',c.status==='converged'?'已收敛':score?'继续讨论':'按实际进度更新'],
    ['一致性分数',score?fx(c.final_score,3):'待比对','阈值 '+fx(c.threshold)],
    ['需求 / 验收',req.count?req.count+' / '+req.acceptance_count:'待生成',req.count?'未决项 '+(req.open_items||0)+' · 漏标 '+(req.uncovered||0):'生成后可查看'],
    ['评审结论',verdictInfo(r.verdict)[0],r.verdict==='needs_revalidation'?'人工修订 · 本次未调用模型':r.verdict?'得分 '+fx(r.score)+' · 模型调用 '+(summary.llm?.calls||0)+' 次':'模型调用 '+(summary.llm?.calls||0)+' 次']];
  $('kpis').innerHTML=items.map((item,i)=>'<div class="kpi"><div class="kpi-label">'+esc(item[0])+'</div><div class="kpi-value">'+esc(item[1])+'</div><div class="kpi-note">'+(i===2&&req.open_items?'<button type="button" class="text-button" data-confirm>'+esc(item[2])+'</button>':esc(item[2]))+'</div></div>').join('');
}

function renderConsistency(history, convergence) {
  const rounds = arr(obj(history).rounds);
  const threshold = Number(convergence.threshold === undefined ? 0.6 : convergence.threshold);
  const width = 720, height = 240, left = 46, right = 18, top = 18, bottom = 34;
  const innerWidth = width - left - right, innerHeight = height - top - bottom;
  const X = (index) => rounds.length <= 1 ? left + innerWidth / 2 : left + index * innerWidth / (rounds.length - 1);
  const Y = (value) => top + (1 - Math.max(0, Math.min(1, Number(value || 0)))) * innerHeight;
  let svg = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="每轮一致性变化曲线">`;
  [0, 0.25, 0.5, 0.75, 1].forEach((value) => {
    const y = Y(value);
    svg += `<line class="grid-line" x1="${left}" y1="${y}" x2="${width - right}" y2="${y}"/>`;
    svg += `<text class="axis-label" x="${left - 8}" y="${y + 4}" text-anchor="end">${value.toFixed(2)}</text>`;
  });
  svg += `<line class="threshold-line" x1="${left}" y1="${Y(threshold)}" x2="${width - right}" y2="${Y(threshold)}"/>`;
  svg += `<text class="threshold-label" x="${width - right - 2}" y="${Y(threshold) - 5}" text-anchor="end">阈值 ${fx(threshold)}</text>`;
  if (rounds.length > 1) {
    svg += `<polyline class="trend" points="${rounds.map((r, i) => X(i) + ',' + Y(obj(r.consistency).mean)).join(' ')}"/>`;
  }
  rounds.forEach((r, index) => {
    const mean = obj(r.consistency).mean;
    const x = X(index), y = Y(mean);
    svg += `<circle class="point-ok" cx="${x}" cy="${y}" r="5"/>`;
    svg += `<text class="point-label" x="${x}" y="${y - 10}" text-anchor="middle">${fx(mean, 3)}</text>`;
    svg += `<text class="axis-label" x="${x}" y="${height - 10}" text-anchor="middle">第 ${r.round} 轮</text>`;
  });
  svg += '</svg>';
  let html = `<div class="chart-card"><h4>每轮一致性（${esc(convergenceStatus(convergence.status))}）</h4>${svg}</div>`;
  const state = obj(history);
  html += rounds.map((r) => `
    <details class="round-card" data-discussion-key="round-${esc(r.round)}">
      <summary><span class="round-head"><h4>第 ${esc(r.round)} 轮</h4>
        <span class="badge ${r.decision === 'converged' ? 'ok' : 'warn'}">${r.decision === 'converged' ? '已收敛' : '继续讨论'}</span></span></summary>
      <div class="subtle">均值 ${fx(obj(r.consistency).mean, 3)} · 最低对 ${fx(obj(r.consistency).min, 3)} · 未决分歧 ${arr(r.open_disputes).length} 条</div>
      ${r.draft ? `<details><summary>主持人合并稿与裁决</summary>${draftHtml(r.draft)}</details>` : ''}
      <div class="solution-grid">${arr(r.solutions).map(solutionHtml).join('')}</div>
      <details><summary>两两比对 · 查看五维评分与差异</summary>${arr(obj(r.consistency).pairs).map(p => `<div class="proposal"><strong>${esc(p.a)} ↔ ${esc(p.b)} · ${fx(p.score,3)}</strong><div class="chips">${Object.entries(obj(p.facets)).map(([k,v])=>`<span class="chip">${esc(facetNames[k]||k)} ${fx(v,3)}</span>`).join('')}</div>${Object.entries(obj(p.detail)).filter(([k,v])=>arr(v.only_in_a).length||arr(v.only_in_b).length).map(([k,v])=>`<p class="subtle">${esc(facetNames[k]||k)}<br>${esc(p.a)} 独有：${arr(v.only_in_a).map(esc).join('；')||'无'}<br>${esc(p.b)} 独有：${arr(v.only_in_b).map(esc).join('；')||'无'}</p>`).join('')}</div>`).join('')}</details>
      <div class="subtle">本轮未决：${esc(arr(r.open_disputes).join('、')||'无')} · 本轮关闭：${esc(arr(r.closed_this_round).join('、')||'无')}</div>
    </details>`).join('');
  const ledger = arr(obj(state).ledger);
  html += `<details class="round-card" data-discussion-key="ledger"><summary><span class="round-head"><h4>分歧账本</h4><span class="badge info">${ledger.length} 条</span></span></summary>
    ${ledger.length ? '<ul class="goal-list">' + ledger.map((item) => `<li>${esc(item.id+' · '+item.topic+' · '+(item.status==='closed'?'第 '+item.closed_round+' 轮关闭':'待决')+' · 支持 '+arr(item.holders).join('/')+' · 缺 '+(arr(item.missing_in).join('/')||'无'))}</li>`).join('') + '</ul>' : '<div class="subtle">无未决分歧。</div>'}</details>`;
  const panel = $('panel-consistency');
  // Polling must not replace interactive DOM when its content has not changed.
  if (panel._discussionHtml === html) return;
  const expanded = new Map();
  panel.querySelectorAll('[data-discussion-key]').forEach(card => {
    expanded.set(card.dataset.discussionKey, [card.open, ...Array.from(card.querySelectorAll('details'), d => d.open)]);
  });
  panel.innerHTML = html;
  panel._discussionHtml = html;
  panel.querySelectorAll('[data-discussion-key]').forEach(card => {
    const state = expanded.get(card.dataset.discussionKey);
    if (!state) return;
    card.open = state[0];
    card.querySelectorAll('details').forEach((detail, i) => { detail.open = state[i + 1] || false; });
  });
}
function convergenceStatus(status) {
  return status === 'converged' ? '已收敛' : (status === 'unconverged' ? '未收敛' : '—');
}
function renderRequirements(spec, trace, counters) {
  const requirement = obj(spec);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(requirement.title || '需求规格')}</h4>
    <span class="badge info">${arr(requirement.requirements).length} 条需求 · ${counters.acceptance_count || 0} 条验收</span></div>
    <div class="subtle">状态 ${esc(requirement.status || '—')} · 未决项 ${counters.open_items || 0} 条</div></div>`;
  const pending=arr(requirement.open_items);
  html += `<div class="round-card"><div class="round-head"><h4>待确认细节</h4><button class="btn small" data-confirm>逐项确认</button></div>${pending.length?listHtml(pending):'<p class="subtle">当前没有未决事项。</p>'}</div>`;
  html += `<div class="round-card"><div class="round-head"><h4>需求条目</h4></div>
    <table><thead><tr><th>编号</th><th>标题</th><th>EARS 需求</th><th>优先级</th><th>验收</th></tr></thead><tbody>
    ${arr(requirement.requirements).map((item) => `<tr><td>${esc(item.id)}</td><td>${esc(item.title)}</td>
      <td>${esc(item.ears)}</td><td>${esc(item.priority)}</td>
      <td>${arr(item.acceptance).map((a) => esc(a)).join('<br>')}</td></tr>`).join('')}
    </tbody></table></div>`;
  // 左栏溯源小表：landed_on 为 null 标红，但不拦流程。
  const rows = arr(obj(trace).traceability);
  html += `<div class="round-card"><div class="round-head"><h4>原始需求溯源</h4>
    <span class="badge ${rows.filter((r) => !obj(r).landed_on).length ? 'bad' : 'ok'}">未落地 ${rows.filter((r) => !obj(r).landed_on).length} 条</span></div>
    <table><thead><tr><th>原始需求</th><th>落到</th><th>得分</th><th>依据</th></tr></thead><tbody>
    ${rows.map((row) => `<tr><td>${esc(row.line)}</td>
      <td class="${row.landed_on ? '' : 'trace-lost'}">${esc(row.landed_on || '未落地')}</td>
      <td>${esc(row.score)}</td><td>${esc(row.by || '—')}</td></tr>`).join('') || '<tr><td colspan="4" class="subtle">没有溯源数据</td></tr>'}
    </tbody></table></div>`;
  $('panel-requirements').innerHTML = html;
}
function constructionCases(items) {
  return `<ol class="build-cases">${items.map(raw=>{
    const match=String(raw).match(/^\s*given\s+([\s\S]+?)(?:[,，]\s*|\s+)when\s+([\s\S]+?)(?:[,，]\s*|\s+)then\s+([\s\S]+)$/i);
    if(!match)return `<li>${esc(raw)}</li>`;
    return `<li><dl>${['前提','操作','预期'].map((label,i)=>
      `<dt>${label}</dt><dd>${esc(match[i+1])}</dd>`).join('')}</dl></li>`;
  }).join('')}</ol>`;
}

function constructionHtml(design,requirement,path) {
  const tasks=arr(design.tasks);
  const byId=new Map(tasks.map(t=>[t.task_id,t]));
  const requirements=new Map(arr(requirement.requirements).map(r=>[r.id,r]));
  const taskLinks=ids=>ids.map(id=>byId.has(id)
    ? `<button type="button" data-build-link="${esc(id)}">${esc(id)} · ${esc(byId.get(id).name)}</button>`
    : esc(id)).join('、')||'无';
  const section=(title,content)=>content?`<section><h5>${esc(title)}</h5>${content}</section>`:'';
  const types={code:'开发',test:'测试',docs:'文档'};
  const priorities={must:'必须实现',should:'建议实现',could:'可选'};
  const rows=tasks.map(t=>{
    const refs=arr(t.requirement_refs), cases=arr(t.acceptance);
    const steps=arr(t.implementation_steps);
    const next=tasks.filter(other=>arr(other.depends_on).includes(t.task_id)).map(other=>other.task_id);
    const meta=[types[t.kind]||t.kind,t.module&&'模块 '+t.module,t.effort&&'工作量 '+t.effort,
      path.includes(t.task_id)&&'关键路径'].filter(Boolean);
    const requirementsHtml=refs.map(id=>{
      const r=requirements.get(id);
      const fallback=arr(design.requirements).find(line=>String(line).startsWith(id+' '));
      if(!r)return `<article>${esc(fallback||id)}</article>`;
      const extra=arr(r.acceptance).filter(a=>!cases.includes(a));
      return `<article><strong>${esc([id,r.title,priorities[r.priority]||r.priority].filter(Boolean).join(' · '))}</strong>
        ${r.source?`<p class="build-source">原始需求　${esc(r.source)}</p>`:''}
        <p>${esc(r.ears)}</p>${extra.length?`<b>需求验收</b>${constructionCases(extra)}`:''}</article>`;
    }).join('');
    return `<details class="build-task" data-build-id="${esc(t.task_id)}">
      <summary><strong>${esc(t.task_id)} · ${esc(t.name)}</strong>
        <span>${esc([refs.length&&refs.length+' 条需求',cases.length&&cases.length+' 个验收场景'].filter(Boolean).join(' · '))}</span>
        <span class="build-action"></span></summary>
      <div class="build-body">
        ${meta.length?`<div class="build-meta">${esc(meta.join('　·　'))}</div>`:''}
        ${section('实施内容',t.description&&`<p>${esc(t.description)}</p>`)}
        ${section('实施步骤',steps.length?`<ol>${steps.map(step=>`<li>${esc(step)}</li>`).join('')}</ol>`:'')}
        <dl class="build-deps"><dt>前置任务</dt><dd>${taskLinks(arr(t.depends_on))}</dd>
          <dt>后续任务</dt><dd>${taskLinks(next)}</dd></dl>
        ${section('验证方法',t.verification&&`<p class="build-verify">${esc(t.verification)}</p>`)}
        ${section('任务验收',cases.length?constructionCases(cases):'')}
        ${section('关联需求',requirementsHtml)}
      </div></details>`;
  }).join('');
  const scope=[['项目约束',requirement.constraints],['本期不做',requirement.non_goals],
    ['待确认事项',requirement.open_items],['里程碑',design.milestones],['整体验收',design.acceptance]]
    .map(([label,items])=>section(label,arr(items).length?listHtml(items):'')).join('');
  return `<div class="round-card build-guide"><div class="round-head"><h4>施工说明</h4>
    ${rows||scope?'<button type="button" class="btn small" data-build-all>全部展开</button>':''}</div>
    ${rows}${scope?`<details data-build-id="project"><summary><strong>项目范围与整体验收</strong>
      <span class="build-action"></span></summary><div class="build-body">${scope}</div></details>`:''}</div>`;
}

function renderDesign(spec, counters, requirement={}, runId='') {
  const design = obj(spec);
  const tasks = arr(design.tasks);
  const path = arr(counters.critical_path);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(design.title || '设计规格')}</h4>
    <span class="badge ok">${tasks.length} 个任务</span></div>
    <div class="subtle">${esc(design.goal || '')} · ${counters.waves || 0} 个并行波次 · 关键路径 ${esc(path.join(' → ') || '—')}（${counters.critical_path_points || 0} 点）</div></div>`;
  html += `<div class="round-card"><div class="round-head"><h4>任务清单与依赖</h4>
    <span class="badge info">覆盖 ${counters.coverage || 0}/${counters.coverage_total || 0}</span></div>
    <table><thead><tr><th>任务</th><th>名称</th><th>模块</th><th>依赖</th><th>承接需求</th><th>验证</th></tr></thead><tbody>
    ${tasks.map((t) => `<tr><td>${esc(t.task_id)}</td><td><button type="button" class="build-link" data-build-link="${esc(t.task_id)}">${esc(t.name)}</button></td><td>${esc(t.module)}</td>
      <td>${esc(arr(t.depends_on).join('、') || '—')}</td><td>${esc(arr(t.requirement_refs).join('、') || '—')}</td>
      <td>${esc(t.verification)}</td></tr>`).join('')}
    </tbody></table></div>`;
  html += constructionHtml(design,requirement,path);
  const panel=$('panel-design');
  const key=String(runId||design.spec_id||'');
  if(panel.dataset.run===key && panel._designHtml===html && panel.querySelector('.build-guide'))return;
  const opened=new Set(panel.dataset.run===key
    ? [...panel.querySelectorAll('[data-build-id][open]')].map(d=>d.dataset.buildId):[]);
  panel.dataset.run=key;
  panel._designHtml=html;
  panel.innerHTML=html;
  const entries=[...panel.querySelectorAll('[data-build-id]')];
  const all=panel.querySelector('[data-build-all]');
  if(!all)return;
  const update=()=>{all.textContent=entries.every(d=>d.open)?'全部收起':'全部展开';};
  for(const entry of entries){
    entry.open=opened.has(entry.dataset.buildId);
    entry.ontoggle=update;
  }
  update();
  all.onclick=()=>{
    const expand=entries.some(d=>!d.open);
    entries.forEach(d=>d.open=expand);
    update();
  };
  panel.querySelectorAll('[data-build-link]').forEach(link=>link.onclick=()=>{
    const entry=entries.find(d=>d.dataset.buildId===link.dataset.buildLink);
    entry.open=true;
    entry.querySelector('summary').focus({preventScroll:true});
    entry.scrollIntoView({block:'start'});
  });
}
function renderReview(report, counters) {
  const data = obj(report);
  if(data.verdict==='needs_revalidation'){
    const previous=obj(data.pre_confirmation),human=obj(data.human_confirmation);
    $('panel-review').innerHTML='<div class="round-card"><div class="round-head"><h4>人工确认版 · 待复核</h4><span class="badge warn">尚未重新评审</span></div><p class="subtle">本次保存了人工决定并更新规格，未调用模型或执行代码测试。</p>'+(typeof previous.final_score==='number'?'<p class="subtle">修改前版本的评审分数：'+fx(previous.final_score)+'，仅作历史依据。</p>':'')+'<p class="subtle">剩余必确认事项：'+(human.counts?.pending||0)+' 项</p><button class="btn small" data-confirm>查看确认记录</button></div>';
    return;
  }
  const verdict = verdictInfo(counters.verdict || data.verdict);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(data.verdict_label || verdict[0])}</h4>
    <span class="badge ${verdict[1]}">${esc(verdict[0])}</span></div>
    <div class="subtle">最终得分 ${fx(counters.score === undefined ? data.final_score : counters.score)} · 分数线 ${fx(data.pass_score)} · 共 ${counters.rounds || arr(data.rounds).length} 轮</div></div>`;
  html += arr(data.rounds).map((r) => {
    const issues = arr(r.blockers).length + arr(r.majors).length + arr(r.minors).length;
    return `<div class="review-card"><div class="review-head"><h4>第 ${esc(r.round)} 轮评审</h4>
      <span class="badge ${r.passed ? 'ok' : 'bad'}">${r.passed ? '通过' : '驳回'}</span></div>
      <div class="subtle">得分 ${fx(r.score)} · 问题 ${issues} 项</div>
      ${issues ? `<table><thead><tr><th>严重度</th><th>问题</th></tr></thead><tbody>
        ${arr(r.blockers).map((f) => `<tr><td>blocker</td><td>${esc(obj(f).message || f)}</td></tr>`).join('')}
        ${arr(r.majors).map((f) => `<tr><td>major</td><td>${esc(obj(f).message || f)}</td></tr>`).join('')}
        ${arr(r.minors).map((f) => `<tr><td>minor</td><td>${esc(obj(f).message || f)}</td></tr>`).join('')}
        </tbody></table>` : ''}</div>`;
  }).join('');
  const open = arr(data.open_for_human);
  if (open.length) {
    html += `<div class="round-card"><div class="round-head"><h4>需人工确认</h4></div>
      <ul class="goal-list">${open.map((item) => `<li>${esc(obj(item).message || item)}</li>`).join('')}</ul></div>`;
  }
  $('panel-review').innerHTML = html || '<div class="subtle">没有评审数据。</div>';
}
function renderFiles(files) {
  $('panel-files').innerHTML = `<div class="round-card">
    <div class="round-head"><h4>本次运行生成的产物</h4><span class="badge ok">${files.length} 个文件</span></div>
    ${files.map((name) => `<div class="file-card"><span>${esc(name)}</span>
      <button class="btn ghost small" data-file="${esc(name)}">查看内容</button></div>`).join('')}
    </div>`;
}

const facetNames={goal:'目标',features:'功能范围',constraints:'约束',acceptance:'验收',non_goals:'非目标'};
function listHtml(items){return '<ul>'+arr(items).map(v=>'<li>'+esc(typeof v==='object'?v.title||v.detail||JSON.stringify(v):v)+'</li>').join('')+'</ul>';}
function solutionHtml(s){return '<article class="solution-card"><span class="badge info">'+esc(s.solution_id)+' · '+esc(s.persona)+'</span><h4>'+esc(s.goal)+'</h4>'+arr(s.features).map(f=>'<div class="proposal"><strong>'+esc(f.title)+'</strong><p>'+esc(f.detail)+'</p></div>').join('')+'<details><summary>约束、验收与未决问题</summary><strong>约束</strong>'+listHtml(s.constraints)+'<strong>非目标</strong>'+listHtml(s.non_goals)+'<strong>验收</strong>'+listHtml(s.acceptance)+'<strong>未决问题</strong>'+listHtml(s.open_questions)+'</details></article>';}
function draftHtml(d){return '<div class="event-bubble"><h4>'+esc(d.goal||'主持人合并方案')+'</h4>'+listHtml(d.features)+arr(d.decisions).map(v=>'<p>'+esc(typeof v==='object'?Object.entries(v).map(([k,x])=>k+': '+(typeof x==='object'?JSON.stringify(x):x)).join(' · '):v)+'</p>').join('')+'<details><summary>完整合并稿</summary><pre>'+esc(JSON.stringify(d,null,2))+'</pre></details></div>';}
function renderEventList(){$('panel-events').innerHTML=eventLog.length?eventLog.map((ev,i)=>'<div class="event-row"><button class="btn small" data-event="'+i+'">'+(i+1)+'</button><div>'+esc(ev.actor)+'<p>'+esc(ev.ts?.slice(11,19))+'</p></div><div><strong>'+esc(ev.action)+'</strong><p>'+esc(ev.result)+'</p></div></div>').join(''):'<p class="subtle">暂无事件。</p>';}
document.addEventListener('DOMContentLoaded',async()=>{
  $('cfg-threshold').oninput=e=>$('threshold-value').textContent=fx(e.target.value);
  $('btn-run').onclick=()=>runWorkflow();
  $('btn-sample').onclick=()=>loadSample().then(saveForm).catch(e=>showError(e.message,e.kind,e.traceback));
  $('btn-new').onclick=newProject;
  $('return-current').onclick=showCurrent;
  $('btn-resume').onclick=resumeWorkflow;
  $('btn-retry-live').onclick=()=>{$('cfg-mode').value='live';runWorkflow();};
  $('btn-retry-offline').onclick=()=>{$('cfg-mode').value='offline';runWorkflow(true);};
  $('btn-download').onclick=()=>{const id=viewSnapshot?.history_id||selectedHistoryId;location.href=appUrl('/api/download'+(id?'?run='+encodeURIComponent(id):''));};
  $('tabs').onclick=e=>{const b=e.target.closest('[data-tab]');if(b)activateTab(b.dataset.tab);};
  $('history-list').onclick=e=>{const b=e.target.closest('[data-run]');if(b)selectHistory(b.dataset.run).catch(e=>showError(e.message,e.kind,e.traceback));};
  $('history-select').onchange=e=>e.target.value?selectHistory(e.target.value).catch(e=>showError(e.message,e.kind,e.traceback)):newProject();
  const dialog=document.createElement('dialog');dialog.id='artifact-dialog';dialog.className='artifact-preview';
  dialog.innerHTML='<header><strong id="artifact-name"></strong><button class="btn small" id="close-artifact">关闭</button></header><pre id="artifact-content"></pre>';document.body.append(dialog);
  $('close-artifact').onclick=()=>dialog.close();
  document.addEventListener('click',e=>{
    const file=e.target.closest('[data-file]');if(file)openArtifact(file.dataset.file);
    const jump=e.target.closest('[data-jump]');if(jump){activateTab(jump.dataset.jump);document.querySelector('.details-workspace').scrollIntoView({behavior:'smooth',block:'start'});}
    const ev=e.target.closest('[data-event]');if(ev){window.flowView.inspectEvent(eventLog[Number(ev.dataset.event)]);document.querySelector('.process-panel').scrollIntoView({behavior:'smooth',block:'start'});}
  });
  try{
    await loadSample();restoreForm();blankView();await loadHistory();await pollStatus();
    const wanted=new URLSearchParams(location.search).get('run'),match=historyItems.find(i=>i.id===wanted||i.run_id===wanted);
    if(match)await selectHistory(match.id);
    else if(running)showCurrent();
    updateControls();
    if(discussionDesk){
      const {draft}=discussionDesk;
      if(draft&&running)throw Error('当前有需求讨论正在运行，请在运行结束后重试。');
      if(wanted&&!match)throw Error('没有找到所选需求讨论记录。');
      if(draft){
        newProject();
        $('ideas').value=draft.ideas;
        $('cfg-title').value=draft.title;
        $('cfg-mode').value=draft.mode;
        $('cfg-rounds').value=draft.rounds;
        $('cfg-candidates').value=draft.candidates;
        $('cfg-threshold').value=draft.threshold;
        $('cfg-threshold').dispatchEvent(new Event('input',{bubbles:true}));
      }
      discussionDesk.connect({openDocs(on){
        document.body.classList.toggle('desk-docs',on);
        if(on)activateTab(!$('tabs').querySelector('[data-tab="design"]').disabled?'design':'requirements');
        window.scrollTo(0,0);
      }});
      if(draft)runWorkflow();
      else discussionDesk.update(viewSnapshot);
    }
  }catch(e){showError(e.message,e.kind,e.traceback);discussionDesk?.fail(e.message);}
  pollTimer=setInterval(pollStatus,800);
});
document.addEventListener('input',e=>{if(draftFields.includes(e.target.id))saveForm();});
window.addEventListener('pagehide',saveForm);
window.onConfirmationSaved=async snapshot=>{
  ++selectionVersion;selectedHistoryId=snapshot.history_id;draftView=false;clearError();
  liveSnapshot=snapshot;running=false;
  inputFromSnapshot(snapshot);render(snapshot);await loadHistory();updateControls();
  history.replaceState(null,'',location.pathname+'?run='+encodeURIComponent(snapshot.history_id));
};
