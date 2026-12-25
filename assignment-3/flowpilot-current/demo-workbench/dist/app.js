const APP_BASE = location.pathname.startsWith('/assignment-2/') ? '/assignment-2' : '';
const executionDesk=window.frameElement?.flowDesk;
if (APP_BASE) document.documentElement.classList.add('unified-site');
/* FlowPilot: frontend only visualizes actual artifacts and Python runtime state. */
const $ = (s, root=document) => root.querySelector(s);
const $$ = (s, root=document) => [...root.querySelectorAll(s)];
const paths = {
 x:'M6 6l12 12M6 18L18 6',
 workflow:'M4 4h6v6H4z M14 14h6v6h-6z M14 4h6v6h-6z M7 10v7h7 M10 7h4',
 box:'M12 3l9 5-9 5-9-5 9-5z M3 8v9l9 5 9-5V8 M12 13v9',
 activity:'M3 12h4l3-8 4 16 3-8h4', layers:'m12 3 10 5-10 5L2 8l10-5z M2 12l10 5 10-5 M2 16l10 5 10-5',
 plus:'M12 5v14 M5 12h14', check:'m5 12 4 4L19 6', play:'m8 5 11 7-11 7V5z',pause:'M8 5v14 M16 5v14',
 history:'M3 11a9 9 0 1 1 2 7 M3 4v7h7 M12 7v5l3 2',monitor:'M3 4h18v13H3z M8 21h8 M12 17v4',
 file:'M14 2H5v20h14V7l-5-5z M14 2v6h5 M8 13h8 M8 17h6',code:'m8 7-5 5 5 5 M16 7l5 5-5 5 M14 4l-4 16',
 shield:'m12 2 9 4v6c0 5-9 10-9 10S3 17 3 12V6l9-4z m-5 10 3 3 6-6',sparkles:'m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3z',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l3 2',download:'M12 3v12 m-5-5 5 5 5-5 M4 16v5h16v-5',
 chevron:'m9 5 7 7-7 7',maximize:'M8 3H3v5 M16 3h5v5 M3 16v5h5 M16 21h5v-5',users:'M16 21v-3a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v3 M13 5a4 4 0 1 1 0 8 M18 14a4 4 0 0 1 4 4v3 M13 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
 branch:'M6 3v12a4 4 0 0 0 4 4h6 M16 3v10 M3 3h6 M13 3h6 M13 16l3 3-3 3',refresh:'M20 7v5h-5 M4 17v-5h5 M6 6a8 8 0 0 1 14 6 M18 18a8 8 0 0 1-14-6',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 m-2 5 6 6',alert:'M12 3 2 21h20L12 3z M12 9v5 M12 17v1'
};
const icon = (name) => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]||paths.file}"/></svg>`;
$$('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
const esc = v => String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state = {data:null,scenario:0,run:null,liveId:null,connected:false,selected:null,view:'graph',zoom:1,positions:{},busy:false,pausing:false,dragging:false,editor:null,lastSignature:'',eventsFilter:'all',edit:false};
const roleLabels={analyst:'需求分析',architect:'架构设计',coder:'编码实现',dev:'编码实现','test-engineer':'测试验证',qa:'测试验证',reviewer:'质量评审',delivery:'成果交付',integrator:'集成联调'};
const roleIcon={analyst:'search',architect:'layers',coder:'code',dev:'code','test-engineer':'shield',qa:'shield',reviewer:'file',delivery:'box',integrator:'workflow'};
function taskFunctionalStatus(info){if(info.status==='failed')return'failed';const sources=Object.values(info.file_sources||{});return info.functional_status==='skeleton'&&sources.length&&sources.every(s=>s==='llm')?'unverified':info.functional_status;}
const functionalLabels={failed:'待修复',unverified:'在线生成 · 待验收',skeleton:'存在未完成骨架',implemented:'已实现',unknown:'待验收'};
const sourceLabels={llm:'大模型生成',rule:'规则生成',template:'模板生成',human:'人工修改',none:'未生成'};
const statusLabels={awaiting_review:'待人工审查',rejected:'已驳回',done:'已完成',success:'已完成',running:'运行中',starting:'准备中',pending:'待执行',ready:'已就绪',paused:'已暂停',failed:'失败',blocked:'已阻塞',skipped:'已跳过',needs_human:'等待确认',retrying:'重试中',stopped:'已停止'};
function taskName(task){return task.description||task.name||task.title||task.phase||task.task_id;}
const moduleTitles={
  task_model:'任务模型',assignees:'多人分工',completion:'完成标记',progress:'小组进度',
  reminders:'截止提醒',priority_view:'优先级配色',storage:'数据存储',group_tasks:'命令行入口'
};
function taskCardTitle(t){
  const file=String(t.outputs?.[0]||'').split(/[\\/]/).pop().toLowerCase();
  if(t.role==='reviewer' && /^readme\b/.test(file))return '使用说明';
  if(t.role==='delivery' && file==='delivery.md')return '交付清单';
  if(['test-engineer','qa'].includes(t.role) && /\.(py|[cm]?[jt]s)$/.test(file))return '测试脚本';
  if(['dev','coder'].includes(t.role)){
    if(/\.html?$/.test(file))return '页面结构';
    if(/\.css$/.test(file))return '样式设计';
    if(/\.[cm]?[jt]s$/.test(file) && (file==='app.js'||state.run.web_pipeline))return '交互逻辑';
    if(/\.py$/.test(file)){
      const stem=file.slice(0,-3);
      const name=[t.title,t.name].find(s=>s&&s!=='编码实现'&&s.length<=7);
      if(name)return name;
      if(Object.hasOwn(moduleTitles,stem))return moduleTitles[stem];
      const topic=t.description?.replace(/^(?:实现|提供|负责|开发|编写)/,'').split(/[，。、；：\s]/)[0];
      return topic&&topic.length<=7?topic:stem.replaceAll('_',' ');
    }
    if(t.phase==='集成')return '集成联调';
  }
  const brief=v=>typeof v==='string' && v.trim() && v.length<=7;
  return [t.name,t.title,roleLabels[t.role],t.phase].find(brief)||'自定义任务';
}

function toast(msg){const el=$('#toast');el.textContent=msg;el.classList.add('visible');clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.classList.remove('visible'),4300)}
async function api(path,body){const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};const r=await fetch(APP_BASE+path,options);const d=await r.json();if(!r.ok||d.ok===false)throw Error(d.error||d.message||(d.errors||[]).join('；')||'请求未成功');return d}
function normalize(raw,historical=false){const tasks=raw.plan?.tasks?.length?raw.plan.tasks:raw.task_list?.tasks||[];let results=raw.results||raw.task_results||{};if(Array.isArray(results))results=Object.fromEntries(results.map(t=>[t.task_id,t]));return {...raw,historical,plan:raw.plan||{},results,files:raw.files||[],events:raw.events||[],state:raw.state||{},test:raw.test||{},review:raw.review||{},integration:raw.integration||{},status:historical?(raw.test?.passed===false?'failed':raw.status||'unknown'):raw.status||'running',title:raw.title||raw.spec_data?.title||state.data?.specs[state.scenario]?.title||'本地运行',tasks};}
function taskInfo(task){const runtime=state.run?.state.tasks?.[task.task_id]||{};const result=state.run?.results?.[task.task_id]||{};const evidence=state.run?.evidence?.task_sources?.find(t=>t.task_id===task.task_id);return {...task,...runtime,...result,...(evidence&&!result.source?{source:evidence.source}:{}),status:runtime.status||result.status||(state.run?.demo?'done':'pending')};}
function setScenario(i){if(isPaused()||state.busy){toast('请完成当前运行后再切换规格');return}const entry=state.data.specs[i];
 if(entry?.webDraft)return useWebDraft(i);
 if(entry?.reference||entry?.business==='archive'){
   if(isActive())return toast('请先完成当前运行');
   return dashboard.loadArchive(entry.name).catch(dashboard.reportError);
 }
 if(entry?.business==='custom'){if(isActive()){toast('请完成当前运行后再切换规格');return}selectImportedScenario(i);return}rememberSpecSelection(null);if(isActive()){toast('请等待当前运行完成或暂停后再切换规格');return}state.scenario=i;state.liveId=null;if(webScenario()){state.view='graph';if(state.edit)$('#editPlanBtn').click()}localStorage.removeItem('flowpilot-run');state.selected=null;state.positions={};state.run=normalize(state.data.runs.find(r=>r.business===state.data.specs[i]?.business)||state.data.runs[i]||state.data.runs[0],true);state.selected=state.run.tasks.find(t=>t.role==='coder'||t.role==='dev')?.task_id||state.run.tasks[0]?.task_id;render();}
function isActive(){return state.liveId&&['running','starting'].includes(state.run?.status)}
function isPaused(){return state.liveId&&state.run?.status==='paused'}
function canEdit(){return !!isPaused()}
function firstFailedTask(){return state.run?.tasks.find(t=>taskInfo(t).status==='failed')}
function taskExecutionReason(task,info=taskInfo(task)){if(info.status!=='skipped')return'';const failed=(task.depends_on||[]).filter(id=>{const dependency=state.run.tasks.find(t=>t.task_id===id);return dependency&&['failed','skipped','blocked'].includes(taskInfo(dependency).status)});return failed.length?`上游 ${failed.join('、')} 失败或未执行，本任务未执行。`:'依赖未完成，本任务未执行。'}
function taskProgressLabel(info) {
 if(['running','retrying'].includes(info.status))return '等待执行结果';
 if(['paused','pending','ready','starting','blocked'].includes(info.status))return info.attempts?'等待继续':'尚未执行';
 if(info.status==='skipped')return '已跳过，未执行';
 return '';
}
function taskSourceLabel(task,info=taskInfo(task)){
 if(info.status==='skipped'&&task.depends_on?.some(id=>{
   const dep=state.run.tasks.find(t=>t.task_id===id);
   return dep && taskInfo(dep).status==='failed';
 }))return '上游失败，未执行';
 return taskProgressLabel(info)||sourceLabels[info.source]||'来源未知';
}
function taskModelLabel(info) {
 if(info.status==='skipped'&&info.attempts===0&&info.model_called!==true)return '未执行，未调用模型';
 return taskProgressLabel(info)||(info.model_called===true?info.model||'已调用，型号未知':
   info.model_called===false?'未调用在线模型':'未记录模型调用');
}
function taskFailureDetails(info){return [...new Set([info.feedback,info.source_detail,info.summary].filter(Boolean).map(value=>typeof value==='string'?value:JSON.stringify(value)))].join('\n\n')}
function isModelBillingFailure(info){return taskFailureDetails(info).includes('AccountOverdueError')}
function firstBillingFailedTask(){return state.run?.tasks.find(t=>{const info=taskInfo(t);return info.status==='failed'&&isModelBillingFailure(info)})}
function modelBillingFailureDetails(){const r=state.run;return taskFailureDetails({feedback:r?.state?.error,source_detail:r?.state?.feedback,summary:r?.logs})}
function hasModelBillingFailure(){return state.run?.status==='failed'&&(!!firstBillingFailedTask()||modelBillingFailureDetails().includes('AccountOverdueError'))}
function modelBillingTitle(){return'模型账户欠费，无法生成代码'}
function modelBillingRecoveryHint(){return'请先恢复模型 API 账户可用额度，再重试；修改代码无法解决此错误。'}
function renderBillingNotice(){let notice=$('#modelBillingNotice');const billing=hasModelBillingFailure();if(!notice&&billing){notice=document.createElement('div');notice.id='modelBillingNotice';notice.className='info-box model-billing-notice';notice.setAttribute('role','status');$('.page-heading')?.insertAdjacentElement('afterend',notice)}if(notice){notice.hidden=!billing;notice.innerHTML=billing?`<strong>${modelBillingTitle()}</strong><br>${modelBillingRecoveryHint()}${firstBillingFailedTask()?'':'额度恢复后，点击“开始运行”重新开始本次规格。'}`:''}}
function renderScenarios(){const root=$('#scenarios');$('#specCount').textContent=state.data.specs.length;const selector=$('#scenarioSelect');selector.innerHTML=state.data.specs.map((s,i)=>`<option value="${i}" ${i===state.scenario?'selected':''}>${esc(s.title)}</option>`).join('');selector.disabled=!!(isActive()||isPaused()||state.busy);selector.onchange=e=>setScenario(+e.target.value);root.innerHTML=state.data.specs.map((s,i)=>`<button class="scenario ${i===state.scenario?'selected':''}" data-scenario="${i}"><span class="scenario-icon">${icon(s.business==='web'?'monitor':s.business==='wordcount'?'code':'file')}</span><span><strong title="${esc(s.title)}">${esc(s.business==='todo'?'待办清单':s.business==='wordcount'?'文本统计':s.title)}</strong><small>${esc(s.source?'作业一 · '+(s.source.mode==='live'?'在线':s.source.mode==='offline'?'离线':'已保存产物')+' · '+(s.spec.tasks?.length??0)+' 个设计任务':s.webDraft?'网页规格 · 已编辑':s.business==='web'?'网页交付 · 人工审查':s.business==='custom'?'导入规格':s.business==='archive'?'只读归档':'演示场景')}</small></span>${i===state.scenario?'<span class="check">✓</span>':''}</button>`).join('');$$('[data-scenario]').forEach(b=>b.onclick=()=>setScenario(+b.dataset.scenario));}
function setView(view){
  state.view=view;
  $$('.view').forEach(e=>e.hidden=e.id!==view+'View');
  $$('[data-view]').forEach(e=>e.classList.toggle('active',e.dataset.view===view));
  if(view==='graph'){renderGraph();renderInspector()}
  if(view==='decompose')renderDecompose();if(view==='roles')renderRoles();if(view==='spec'){
    renderSpec();
    if(webScenario()&&!isActive()&&!isPaused()&&!state.busy) $('#specView .section-heading')?.insertAdjacentHTML('beforeend','<button class="button small" data-edit-spec>编辑设计规格 JSON</button>');
  }
  if(view==='artifacts')renderArtifacts();
  if(view==='delivery'){
    renderDelivery();
  }
  if(view==='events')renderEvents();
  if(executionDesk?.ready)renderExecutionRail();
  if(executionDesk?.ready){
    executionDesk.update(state);
  }
}
function render(){if(!state.run)return;renderScenarios();renderHeader();renderStages();renderMetrics();setView(state.view);if(state.view!=='graph')renderInspector();renderActivity();window.executionEnhancements?.update();}
function renderHeader(){updateHandoffButton();const r=state.run;
 $('#editPlanBtn').hidden=true;
 $('[data-view="artifacts"]').textContent=canReview(r)?'待人工审查':'产物与验收';
 $('#runTitle').textContent=r.title;$('#runId').textContent=r.status==='pending'?'等待编排':r.historical?`历史验收 · ${r.state.run_id||r.plan.run_id||r.id}`:`本轮运行 · ${r.id}`;const badge=$('#runBadge');const status=r.status;$('#historyBtn').disabled=state.busy||status==='pending'||isActive()||isPaused();badge.textContent=r.demo?'演示场景':r.historical?(status==='paused'?'已暂停 · 只读':'历史记录'):statusLabels[status]||status;badge.className='badge '+(status==='done'?'green':status==='paused'?'amber':status==='failed'?'red':'blue');$('#startBtn').disabled=!!(r.readOnly||isActive()||state.busy||isPaused());$('#startBtn').innerHTML=icon(isActive()?'activity':'play')+(isActive()?'运行中':'开始运行');renderBillingNotice();$('#savedLabel').innerHTML=`<span class="tiny-dot"></span>${r.historical?'历史记录 · 只读':isPaused()?'已暂停 · 可以修改':isActive()?'实时同步中':r.status==='pending'?'设计规格已保存':'本轮结果已保存'}`;$('#footerMode').textContent=r.status==='pending'?'当前展示：导入的设计规格 · 尚未执行':r.evidence?.source_distribution?sourceSummary(r.evidence):r.historical?'当前展示：历史验收产物':`本轮模式：${r.mode==='offline'?'离线 · 规则与模板':r.mode==='live'?'在线 · 以实际来源为准':'自动 · 以实际来源为准'}`;
 if(['failed','done'].includes(r.status)&&r.mode==='live')$('#runId').textContent+=' · 在线运行记录';
 if(typeof toggleWebHeader==='function')toggleWebHeader();
}
function renderStages(){dashboard.renderStages();renderWebGate(state.run)}
function renderMetrics(){
 const r=state.run,n=r.tasks.length,done=r.tasks.filter(t=>taskInfo(t).status==='done').length;
 const files=r.files.length||r.final_files?.length||r.workspace_files?.length||0;
 const business=businessAcceptanceState();
 const boxes=[['workflow','执行任务',r.status==='pending'?'待分解<span>尚未生成执行计划</span>':`${done}<span>/ ${n} 项已完成</span>`],['layers','执行波次',`${r.plan.waves?.length??'—'}<span>最大并行 ${r.plan.metrics?.max_parallel??'—'}</span>`],['shield','业务验收',`${business.label}<span>点击查看验收详情</span>`],['box','交付文件',`${files}<span>个实际产物</span>`]];
 $('#metrics').innerHTML=boxes.map(([ic,title,val])=>{const tag=title==='业务验收'?'button':'div';return `<${tag} class="metric${tag==='button'?' metric-action':''}"${tag==='button'?' id="businessMetric" type="button" aria-label="查看业务功能验收详情"':''}><span class="metric-icon">${icon(ic)}</span><div><small>${title}</small><div class="metric-value">${val}</div></div></${tag}>`}).join('');
 $('#businessMetric')?.addEventListener('click',()=>{setView('artifacts');$('#businessAcceptance')?.scrollIntoView?.({block:'nearest',behavior:'smooth'})});
}
const NODE_WIDTH=176,NODE_HEIGHT=124;
function graphLayout(){
  const r=state.run;
  const waves=r.plan.waves?.length?r.plan.waves:localWaves(r.tasks);
  const available=$('#graphScroll').clientWidth;
  const column=Math.min(212,Math.max(136,Math.floor((available-12)/waves.length)));
  const nodeWidth=Math.min(NODE_WIDTH,column-28);
  const width=Math.max(available,waves.length*column+12);
  const left=Math.round((width-(waves.length-1)*column-nodeWidth)/2);
  const height=Math.max(340,...waves.map(w=>w.length*158+54));
  const loc={};
  waves.forEach((wave,wi)=>wave.forEach((id,i)=>{
    const y=(height+34-NODE_HEIGHT)/2+(i-(wave.length-1)/2)*158;
    loc[id]=state.positions[id]||{x:left+wi*column,y};
  }));
  $('#graphCanvas').style.setProperty('--node-width',nodeWidth+'px');
  return {width,height,loc,column,waves,left};
}
function renderGraph(){
  if(state.dragging)return;
  const r=state.run;
  dashboard.renderGraphFlow(r);
  if(!r?.tasks.length){$('#nodes').innerHTML='<div class="empty-state">'+(r?.status==='pending'?'设计规格已就绪，开始运行后查看任务编排。':r?.historical?'本次运行尚未产出任务分解':'等待生成任务计划…')+'</div>';$('#edges').innerHTML='';$('#waveHeaders').innerHTML='';return}
  const {width,height,loc,column,waves,left}=graphLayout();const c=$('#graphCanvas');c.style.width=width+'px';c.style.height=height+'px';c.style.zoom=state.zoom;
  $('#waveHeaders').innerHTML=waves.map((w,i)=>`<div class="wave-header" style="left:${left+4+i*column}px"><strong>波次 ${String(i+1).padStart(2,'0')}</strong><span>${w.length} 个任务</span></div>`).join('');
  $('#nodes').innerHTML=r.tasks.map(t=>{
    const title=taskCardTitle(t);
    const info=taskInfo(t),p=loc[t.task_id]||{x:24,y:120};const source=info.source,sourceLabel=taskSourceLabel(t,info);const critical=r.plan.critical_path?.includes(t.task_id);
    return `<div tabindex="0" role="button" aria-pressed="${state.selected===t.task_id}" aria-label="查看${esc(title)}任务${esc(t.task_id)}" class="task-node ${esc(info.status)} ${critical?'critical':''} ${state.selected===t.task_id?'selected':''}" data-task="${esc(t.task_id)}" style="left:${p.x}px;top:${p.y}px">
      <div class="node-top"><span class="node-id">${esc(t.task_id)}</span><span class="node-status"><i></i>${esc(statusLabels[info.status]||info.status)}</span></div>
      <div class="node-main"><span class="role-icon">${icon(roleIcon[t.role]||'file')}</span><strong title="${esc(taskName(t))}">${esc(title)}</strong></div>
      <div class="node-file" title="${esc((t.outputs||[]).join('、'))}">${esc(t.outputs?.[0]||'尚未声明产物')}</div>
      <div class="node-source" title="${esc(info.status==='skipped'?taskExecutionReason(t,info):source==='llm'?(info.model||'在线模型'):sourceLabel)}">${icon(source==='llm'?'sparkles':'file')}<span>${esc(info.status==='skipped'?sourceLabel:source==='llm'?'模型生成':sourceLabel)}</span></div></div>`;
  }).join('');
  drawEdges(loc);
  $$('.task-node').forEach(n=>{n.onpointerdown=e=>beginDrag(e,n);n.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();selectTask(n.dataset.task)}}});
}
function drawEdges(loc){const r=state.run;const edges=r.plan.dag&&!state.edit?Object.entries(r.plan.dag).flatMap(([to,deps])=>deps.map(from=>({from,to}))):r.plan.edges||r.tasks.flatMap(t=>(t.depends_on||[]).map(d=>({from:d,to:t.task_id})));const cp=r.plan.critical_path||[];const nodeWidth=parseFloat($('#graphCanvas').style.getPropertyValue('--node-width'))||NODE_WIDTH;$('#edges').innerHTML=`<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M1 1l7 4-7 4" fill="none" stroke="#a7b6d5" stroke-width="1.5"/></marker></defs>`+edges.map(e=>{const a=loc[e.from],b=loc[e.to];if(!a||!b)return'';const sx=a.x+nodeWidth,sy=a.y+NODE_HEIGHT/2,ex=b.x-5,ey=b.y+NODE_HEIGHT/2;const mid=sx+(ex-sx)/2;const isCp=cp.indexOf(e.to)===cp.indexOf(e.from)+1&&cp.includes(e.from);return`<path class="edge ${isCp?'critical':''}" d="M ${sx} ${sy} C ${mid} ${sy},${mid} ${ey},${ex} ${ey}" marker-end="url(#arrow)"/>`}).join('');}
window.addEventListener('resize',()=>{
  if(state.view!=='graph'||!state.run?.tasks.length||state.dragging)return;
  const {width,column,loc,left}=graphLayout();
  $('#graphCanvas').style.width=width+'px';
  $$('#waveHeaders .wave-header').forEach((node,i)=>node.style.left=(left+4+i*column)+'px');
  $$('#nodes .task-node').forEach(node=>{
    const point=loc[node.dataset.task];
    if(point)node.style.left=point.x+'px';
  });
  drawEdges(loc);
});
function selectTask(id){
 if($('#graphView').classList.contains('diagram-only'))toggleDiagram();
 state.selected=id;
 const task=state.run.tasks.find(t=>t.task_id===id);
 dashboard.showTask(task);
 $$('.task-node').forEach(n=>{
   n.classList.toggle('selected',n.dataset.task===id);
   n.setAttribute('aria-pressed',String(n.dataset.task===id));
 });
 renderInspector();
 $('#inspector').scrollTop=0;
}
function toggleDiagram(){
 const expanded=$('#graphView').classList.toggle('diagram-only');
 const button=$('#expandGraph');
 button.textContent=expanded?'显示详情':'展开图';
 button.setAttribute('aria-pressed',String(expanded));
 renderGraph();
}
$('#expandGraph').onclick=toggleDiagram;
function beginDrag(e,node){if(e.button!==0)return;const id=node.dataset.task,loc=graphLayout().loc;const orig=loc[id];if(!orig)return;const start={x:e.clientX,y:e.clientY};let moved=false;node.setPointerCapture(e.pointerId);const move=ev=>{if(Math.abs(ev.clientX-start.x)+Math.abs(ev.clientY-start.y)>4)moved=true;if(!moved)return;state.dragging=true;const p={x:Math.max(7,orig.x+(ev.clientX-start.x)/state.zoom),y:Math.max(48,orig.y+(ev.clientY-start.y)/state.zoom)};state.positions[id]=p;node.style.left=p.x+'px';node.style.top=p.y+'px';drawEdges({...loc,[id]:p})};const up=()=>{node.removeEventListener('pointermove',move);node.removeEventListener('pointerup',up);node.removeEventListener('pointercancel',up);state.dragging=false;selectTask(id);if(moved)$('#savedLabel').innerHTML='<span class="tiny-dot"></span>布局已调整 · 依赖未变'};node.addEventListener('pointermove',move);node.addEventListener('pointerup',up);node.addEventListener('pointercancel',up);}
function renderInspector(){
 const edit=$('#graphEditTask');
 edit.hidden=!canReviseTasks(state.run);
 edit.dataset.reviseTasks=state.selected||'';
 const t=state.run?.tasks.find(x=>x.task_id===state.selected);
 if(state.edit&&t){renderEditInspector(t);return}
 if(!t){$('#inspector').innerHTML='<div class="empty-state">选择一个任务<br>查看执行详情和实际产物</div>';return}
 const i=taskInfo(t),source=taskSourceLabel(t,i),duration=Number(i.duration_s||0),functionalStatus=taskFunctionalStatus(i);
 const attempts=Number(i.attempts||0),failure=taskFailureDetails(i),skippedReason=taskExecutionReason(t,i),billing=isModelBillingFailure(i);
 $('#inspector').innerHTML=`<div class="inspector-kicker"><span>任务详情</span><span class="badge ${i.status==='done'?'green':i.status==='failed'?'red':'blue'}">${esc(statusLabels[i.status]||i.status)}</span></div><div class="inspector-heading"><span class="role-icon">${icon(roleIcon[t.role]||'file')}</span><div><h3>${esc(taskCardTitle(t))}</h3><p>${esc(t.task_id)} · ${esc(roleLabels[t.role]||t.role)}</p></div></div>${taskEditAction(state.run,t.task_id)}<p class="inspector-description">${esc(taskName(t))}</p>${dashboard.taskLink(state.run,t)}<div class="detail-row"><span>产物来源</span><span class="source-pill">${esc(source)}</span></div><div class="detail-row"><span>使用模型</span><span>${esc(taskModelLabel(i))}</span></div><div class="detail-row"><span>执行次数</span><span>${attempts} 次${attempts>1?` · 已重试 ${attempts-1} 次`:''}</span></div>${functionalStatus&&functionalStatus!=='unknown'?`<div class="detail-row"><span>功能状态</span><span>${esc(functionalLabels[functionalStatus]||functionalStatus)}</span></div>`:''}<div class="detail-row"><span>执行耗时</span><span>${duration?duration.toFixed(2)+' s':'—'}</span></div><div class="detail-row"><span>前置依赖</span><span>${esc(t.depends_on?.join('、')||'无前置依赖')}</span></div>${i.status==='failed'?`<div class="task-failure"><strong>${billing?modelBillingTitle():'失败原因'}</strong><pre>${esc(failure||'任务校验失败，查看运行日志了解详情。')}</pre><p>${billing?modelBillingRecoveryHint():'该任务未通过校验，依赖它的下游任务不会继续执行。可返工失败任务；系统会根据错误修复相关任务，再执行下游，保留其他已完成任务。'}</p></div>`:skippedReason?`<div class="warn-note">${esc(skippedReason)}${firstBillingFailedTask()?modelBillingRecoveryHint():'请先返工上游失败任务。'}</div>`:failure?`<div class="warn-note">${esc(failure)}</div>`:''}<hr class="detail-divider"><div class="detail-section-title">任务产物 <span>${t.outputs?.length||0} 个文件</span></div>${(t.outputs||[]).map(f=>`<div class="file-actions"><button class="file-button" data-file="${esc(f)}">${icon('file')}<span title="${esc(f)}">${esc(f)}</span><span class="file-action">${canEdit()?'打开':'查看'}</span></button>${fileEditButton(f)}</div>`).join('')}${i.status==='done'?`<div class="acceptance-note">${icon('check')}<span>产物已生成 · ${state.run.historical?'可查看真实内容':'以最终业务验收为准'}</span></div>`:''}`;
 $$('[data-file]',$('#inspector')).forEach(b=>b.onclick=()=>openFile(b.dataset.file));
}
function localWaves(tasks){const ids=tasks.map(t=>t.task_id);const deps={};tasks.forEach(t=>{deps[t.task_id]=(t.depends_on||[]).filter(d=>ids.includes(d))});const indeg={};ids.forEach(id=>indeg[id]=deps[id].length);let ready=ids.filter(id=>indeg[id]===0);const waves=[];while(ready.length){waves.push(ready);const next=[];ready.forEach(id=>{ids.forEach(other=>{if(deps[other].includes(id)){indeg[other]-=1;if(indeg[other]===0)next.push(other)}})});ready=next}const placed=waves.flat();const rest=ids.filter(id=>!placed.includes(id));if(rest.length)waves.push(rest);return waves}
function syncEditedPlan(){const tasks=state.run.tasks;state.run.plan.tasks=tasks;state.run.plan.edges=tasks.flatMap(t=>(t.depends_on||[]).map(d=>({from:d,to:t.task_id})));state.run.plan.waves=localWaves(tasks)}
function renderEditInspector(t){
 const roles=['dev','qa','reviewer','analyst','architect','coder','test-engineer','delivery'].map(role=>`<option value="${role}" ${t.role===role?'selected':''}>${esc(roleLabels[role]||role)}</option>`).join('');
 const deps=state.run.tasks.filter(other=>other.task_id!==t.task_id).map(other=>`<label style="margin-right:10px"><input type="checkbox" data-dep="${esc(other.task_id)}" ${(t.depends_on||[]).includes(other.task_id)?'checked':''}> ${esc(other.task_id)}</label>`).join('');
 $('#inspector').innerHTML=`<div class="inspector-kicker"><span>编辑计划</span><span class="badge amber">未保存到运行</span></div>
  <div class="edit-form">
   <label>任务号<input value="${esc(t.task_id)}" readonly></label>
   <label>角色<select data-field="role">${roles}</select></label>
   <label>WBS 阶段<input data-field="phase" value="${esc(t.phase||'')}" placeholder="实现 / 测试 / 评审"></label>
   <label>描述<textarea data-field="description" rows="3">${esc(t.description||'')}</textarea></label>
   <label>产出文件（逗号分隔）<input data-field="outputs" value="${esc((t.outputs||[]).join(', '))}"></label>
   <label>子步骤（一行一条）<textarea data-field="subtasks" rows="3">${esc((t.subtasks||[]).join('\n'))}</textarea></label>
   <label>前置依赖</label><div class="edit-deps">${deps||'<span class="muted">没有其它任务</span>'}</div>
   <button class="button danger" id="deleteTaskBtn" type="button">删除任务</button>
  </div>`;
 $$('[data-field]',$('#inspector')).forEach(el=>{el.onchange=()=>{const field=el.dataset.field;if(field==='outputs')t.outputs=el.value.split(',').map(v=>v.trim()).filter(Boolean);else if(field==='subtasks')t.subtasks=el.value.split('\n').map(v=>v.trim()).filter(Boolean);else t[field]=el.value;syncEditedPlan();renderGraph();$('#savedLabel').innerHTML='<span class="tiny-dot"></span>计划已编辑 · 待校验'}});
 $$('[data-dep]',$('#inspector')).forEach(box=>{box.onchange=()=>{t.depends_on=t.depends_on||[];const id=box.dataset.dep;if(box.checked){if(!t.depends_on.includes(id))t.depends_on.push(id)}else{t.depends_on=t.depends_on.filter(d=>d!==id)}syncEditedPlan();renderGraph();$('#savedLabel').innerHTML='<span class="tiny-dot"></span>计划已编辑 · 待校验'}});
 $('#deleteTaskBtn').onclick=()=>{state.run.tasks=state.run.tasks.filter(x=>x.task_id!==t.task_id);state.run.tasks.forEach(x=>{x.depends_on=(x.depends_on||[]).filter(d=>d!==t.task_id)});state.run.plan.tasks=state.run.tasks;syncEditedPlan();state.selected=state.run.tasks[0]?.task_id||null;renderGraph();renderInspector();toast('已删除任务 '+t.task_id)};
}
function addEditTask(){const ids=(state.run.tasks||[]).map(t=>t.task_id);let n=1;while(ids.includes('T'+n))n++;const task={task_id:'T'+n,role:'dev',description:'新任务',outputs:['module_'+n+'.py'],depends_on:[],acceptance:[],spec_ref:(state.run.tasks[0]?.spec_ref||'REQ-1'),estimate:2,phase:'实现',subtasks:[]};state.run.tasks.push(task);state.run.plan.tasks=state.run.tasks;syncEditedPlan();state.selected=task.task_id;renderGraph();renderInspector();toast('已添加任务 '+task.task_id)}
async function validateEditedPlan(){syncEditedPlan();try{const d=await api('/api/plan/validate',{spec_json:state.run.spec_data,tasks:state.run.tasks});state.run.plan=d.plan;state.run.tasks=d.plan.tasks;state.selected=state.run.tasks[0]?.task_id||null;renderGraph();renderInspector();toast('计划校验通过（'+state.run.tasks.length+' 个任务）')}catch(e){toast('校验失败：'+e.message)}}
async function runEditedPlan(){syncEditedPlan();try{const spec=state.run.spec_data;const d=await api('/api/run',{spec_json:spec,tasks:state.run.tasks,mode:$('#modeSelect').value,gates:'',pace_seconds:$('#slowMode').checked?1.8:0});state.liveId=d.id;state.edit=false;state.positions={};state.selected=null;state.run=normalize({id:d.id,title:state.run.title,mode:$('#modeSelect').value,status:'starting',spec_data:spec});$('#runTitle').textContent=state.run.title;setView('graph');toast('已按编辑后的计划启动');await poll()}catch(e){toast('启动失败：'+e.message)}}
function requirementLine(row) {
  if(typeof row==='string')return esc(row);
  if(!row)return '尚未产出';
  const criteria=Array.isArray(row.acceptance)?row.acceptance.join('、'):'';
  return `<b>${esc(row.id||row.requirement_id||'缺少编号')}</b> ${esc(row.text||row.description||'缺少需求描述')}
    ${row.priority?'<small>'+esc(row.priority)+'</small>':''}
    <div class="muted">验收标准　${esc(criteria||'尚未提供')}</div>`;
}
function renderSpec(){const spec=state.run.spec_data||state.data.specs[state.scenario]?.spec||{};const entry=matchingSpecEntry(spec);const planned=state.run.tasks;$('#specView').innerHTML=`<div class="section-heading"><div><h2>设计规格</h2></div><span class="badge blue">${esc(spec.spec_id||state.run.plan.spec_id)}</span></div>${entry?.source?sourceBanner(entry.source):''}<div class="spec-summary"><strong>${esc(spec.title||state.run.title)}</strong>${esc(spec.goal||'从规格出发，按真实依赖组织协作。')}</div><div class="spec-section"><h3>需求条目 <span class="badge neutral">${spec.requirements?.length||0} 条</span></h3><ol class="spec-requirements">${(spec.requirements||[]).map(r=>`<li>${requirementLine(r)}</li>`).join('')}</ol></div>${spec.tasks?.length?`<div class="spec-section"><h3>源设计任务 <span class="badge blue">${spec.tasks.length} 项</span></h3><div class="table-scroll"><table class="data-table source-tasks"><thead><tr><th>编号</th><th>任务名称</th><th>前置依赖</th><th>设计说明</th></tr></thead><tbody>${spec.tasks.map(t=>`<tr><td>${esc(t.task_id)}</td><td>${esc(t.name)}</td><td>${esc((t.depends_on||[]).join('、')||'无')}</td><td>${esc(t.description)}</td></tr>`).join('')}</tbody></table></div></div>`:''}<div class="spec-section"><h3>作业二执行计划</h3>${planned.length?`<div class="table-scroll"><table class="data-table"><thead><tr><th>任务</th><th>执行角色</th><th>规格引用</th><th>前置依赖</th><th>产出文件</th></tr></thead><tbody>${planned.map(t=>`<tr><td>${esc(t.task_id)}</td><td>${esc(roleLabels[t.role]||t.role)}</td><td>${esc(t.spec_ref||'—')}</td><td>${esc(t.depends_on?.join(', ')||'无')}</td><td>${esc(t.outputs?.join(', ')||'—')}</td></tr>`).join('')}</tbody></table></div>`:'<div class="info-box">规格已就绪。启动编排后，系统会生成执行计划。</div>'}</div><div class="business-evidence"><strong>验收要求</strong><br>${(spec.acceptance||[]).map(esc).join('<br>')||'查看运行产物中的规格文件。'}</div>`;}
function renderDecompose(){
  const r=state.run;
  const spec=r.spec_data||state.data.specs[state.scenario]?.spec||{};
  const tasks=r.task_list?.tasks||r.tasks||[];
  const matrix=r.task_list?.coverage?.requirements;
  const refs=Object.keys(matrix||{});
  const reqs=(spec.requirements?.length?spec.requirements:refs.map(id=>({id}))).map((item,index)=>typeof item==='string'?{id:refs[index]||`REQ-${index+1}`,text:item}:(item||{}));
  const coverage=matrix||Object.create(null);
  if(!matrix)tasks.forEach(task=>{(coverage[task.spec_ref]=coverage[task.spec_ref]||[]).push(task.task_id)});
  const covered=reqs.filter((req,index)=>coverage[req.id||`REQ-${index+1}`]?.length).length;
  const source=r.task_list?.source||r.plan?.source||'来源未知';
  const reqRows=reqs.length?reqs.map((req,index)=>{
    const id=req.id||`REQ-${index+1}`;
    const owners=coverage[id]||[];
    return `<tr><td><span class="badge neutral">${esc(id)}</span></td><td>${esc(req.text||req.description||'')}</td><td>${owners.length?owners.map(owner=>`<span class="badge blue">${esc(owner)}</span>`).join(' '):'<span class="badge red">未覆盖</span>'}</td><td>${owners.length?'已覆盖':'缺失'}</td></tr>`;
  }).join(''):'<tr><td colspan="4">规格里没有 requirements 字段</td></tr>';
  const taskRows=tasks.map(task=>`<tr><td><strong>${esc(task.task_id)}</strong></td><td>${esc(taskName(task))}</td><td>${esc(task.phase||'—')}</td><td>${esc((task.subtasks||[]).join('；')||'—')}</td><td>${esc((task.outputs||[]).join('、')||'—')}</td><td>${esc((task.depends_on||[]).join('、')||'无')}</td></tr>`).join('');
  $('#decomposeView').innerHTML=`<div class="section-heading"><div><h2>任务分解</h2><p class="muted">先按需求确定步骤与依赖，再到「智能体分工」查看执行者和交接情况。</p></div>${taskEditAction(r)}<span class="badge blue">来源：${esc(source)}</span></div>
    <div class="metrics" style="margin:14px 0"><div class="metric"><span class="metric-icon">${icon('workflow')}</span><div><small>任务数</small><div class="metric-value">${tasks.length}</div></div></div><div class="metric"><span class="metric-icon">${icon('layers')}</span><div><small>需求覆盖</small><div class="metric-value">${reqs.length?Math.round(covered/reqs.length*100):0}<span>%</span></div></div></div><div class="metric"><span class="metric-icon">${icon('branch')}</span><div><small>依赖边</small><div class="metric-value">${(r.plan.edges||[]).length}</div></div></div><div class="metric"><span class="metric-icon">${icon('clock')}</span><div><small>波次</small><div class="metric-value">${(r.plan.waves||[]).length}</div></div></div></div>
    <div class="spec-section"><h3>需求 → 任务 覆盖矩阵</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>需求</th><th>内容</th><th>覆盖任务</th><th>状态</th></tr></thead><tbody>${reqRows}</tbody></table></div></div>
    <div class="spec-section"><h3>任务清单 <span class="badge neutral">${tasks.length} 项</span></h3><div class="table-scroll"><table class="data-table"><thead><tr><th>任务</th><th>工作内容</th><th>阶段</th><th>子步骤</th><th>产出</th><th>依赖</th></tr></thead><tbody>${taskRows||'<tr><td colspan="6">尚未生成执行计划</td></tr>'}</tbody></table></div></div>
    <div class="info-box">分解规则：任务号唯一、粒度不超过 2×需求数、同一文件只由一个任务产出、依赖存在且无环、spec_ref 可追溯、每条需求至少被覆盖一次。</div>`;
}
function renderRoles(){
  const r=state.run;
  const tasks=r.plan.tasks||r.tasks||[];
  const groups=Object.create(null);
  tasks.forEach(task=>{(groups[task.role]=groups[task.role]||[]).push(task)});
  const cards=Object.entries(groups).map(([role,list])=>{
    const infos=list.map(task=>taskInfo(task));
    const models=[...new Set(infos.filter(info=>info.model_called===true||info.source==='llm').map(info=>info.model).filter(Boolean))];
    const done=infos.filter(info=>info.status==='done').length;
    const rows=list.map(t=>{
      const id=t.task_id, info=taskInfo(t);
      const actual=(r.results[id]?.outputs||[]).filter(f=>[...(r.workspace_files||[]),...(r.final_files||[])].includes(f));
      const next=tasks.filter(x=>x.depends_on?.includes(id)).map(x=>x.task_id);
      return `<article><b>${esc(id)} · ${esc(statusLabels[info.status]||info.status)}</b>
        <p>${esc(taskName(t))}</p><p>上游 ${esc(t.depends_on?.join('、')||'无')} → ${esc(id)} → ${esc(next.join('、')||'集成')}</p>
        <p>计划产出　${esc(t.outputs?.join('、')||'无')}</p><p>实际产出　${esc(actual.join('、')||'暂无文件')}</p></article>`;
    }).join('');
    const source=models.join('、')||(infos.some(taskProgressLabel)?'等待任务结果':'未调用在线模型');
    return `<section class="info-box"><strong>${esc(roleLabels[role]||role)} · ${done}/${list.length} 已完成</strong><p>${esc(source)}</p>${rows}</section>`;
  }).join('');
  $('#rolesView').innerHTML=`<h2>智能体分工</h2><p>按执行角色查看分配结果。箭头表示计划中的依赖关系，实际产出按执行记录和文件清单核对。</p><div class="role-grid">${cards||'等待生成任务计划'}</div>`;
}
function deliveryStatus(r){
  if(r.delivery_warning&&r.preview_url)return 'partial';
  if(r.integration.interface_failures?.length || r.delivery?.passed===false || r.test_stage?.decision==='reject')return 'failed';
  if(r.status==='failed'||r.integration.passed===false||r.test.passed===false||r.test.checks?.some(c=>c.passed===false))return 'failed';
  if(r.web_pipeline||r.test.protocol?.product_kind==='web')return r.status==='done'&&r.preview_url&&r.delivery?.passed===true?'done':'pending';
  return r.status==='done'&&r.integration.passed===true&&r.test.passed===true&&r.final_files?.length&&r.output_dir?'done':'pending';
}
function renderDelivery(showOriginal=false){
  if(state.run.web_pipeline||state.run.test.protocol?.product_kind==='web')return renderWebDelivery(state.run,!!executionDesk);
  const r=state.run, status=deliveryStatus(r), files=r.final_files||[], checks=r.test.checks||[];
  const ready=status==='done', todo=files.includes('todo.py');
  const run=checks.find(c=>c.name==='run-project');
  const missingWeb=missingWebDelivery(r);
  const previewAvailable=missingWeb&&files.includes('group_tasks.py')&&
    /小组作业/.test(r.spec_data?.title)&&!isActive()&&!isPaused();
  if(previewAvailable&&!showOriginal){
    const id=r.run_folder?.split('/').pop()||r.id;
    const url='group-preview.html?run='+encodeURIComponent(id);
    $('#deliveryView').innerHTML=`<section class="desk-product group-prototype"><header>
      <span class="badge blue">补做的网页预览</span>
      <small>${esc(runIssue(r))} 此预览未参与原验收。</small>
      <button id="showOriginal" class="button small">原运行结果 · ${files.length} 个文件</button>
      <a href="${esc(url)}" target="_blank" rel="noopener">${icon('maximize')}单独打开</a>
    </header><iframe title="小组作业管理交互预览" src="${esc(url)}"></iframe></section>`;
    $('#showOriginal').onclick=()=>renderDelivery(true);
    return;
  }
  $('#deliveryView').innerHTML=`<div class="section-heading"><h2>成果交付</h2><span class="badge ${missingWeb?'amber':ready?'green':status==='failed'?'red':'neutral'}">${missingWeb?'未交付网页':ready?'验收通过':status==='failed'?'未通过验收':'等待验收'}</span></div>
  ${runIssue(r)?`<div class="info-box">${esc(runIssue(r))}</div>`:''}
  <h3>${esc(r.title)}</h3><p>${esc(r.spec_data?.goal||'')}</p>
  <div class="delivery-actions">${previewAvailable?'<button id="showPrototype">返回网页预览</button>':''}${ready?`<a href="${APP_BASE}/api/delivery.zip?dir=${encodeURIComponent(r.output_dir)}" download>下载完整项目 ZIP</a>`:''}
  ${Object.keys(r.test).length?'<button id="reportDownload">下载测试报告</button>':''}<button id="seeTests">查看产物与验收</button></div>
  <section class="info-box"><strong>最终项目 · ${files.length} 个文件</strong><pre>${esc(files.join('\n')||'尚未集成文件')}</pre></section>
  ${ready?`<h3>运行方法</h3><p>${todo?'解压后在已安装 Python 3 的 Windows 电脑上双击 Run-Todo.bat 查看列表。也可以在项目目录执行以下命令。':'解压后按项目内的使用说明运行。'}</p>${todo?'<pre>python todo.py add "写报告" high<br>python todo.py list</pre>':''}`:''}
  ${run?.stdout?`<h3>本次试运行输出</h3><pre>${esc(run.stdout)}</pre>`:''}`;
  $('#showPrototype')?.addEventListener('click',()=>renderDelivery());
  $('#seeTests').onclick=()=>setView('artifacts');
  if($('#reportDownload'))$('#reportDownload').onclick=()=>download('test-report.json',JSON.stringify(r.test,null,2),'application/json');
}
function fileNames(){const r=state.run;if(isPaused())return r.workspace_files||[];return r.files.length?r.files.map(f=>f.path):(r.final_files?.length?r.final_files:r.workspace_files||[])}
function businessAcceptanceState(){
 const r=state.run,check=(r.test.checks||r.test.review?.checklist)?.find(c=>c.name==='business-acceptance');
 if(check)return {...artifactCheckState(check),check,message:check.evidence||check.status||'展开查看实际业务验收结果。'};
 const hasReport=Object.keys(r.test).length>0;
 const unfinished=(r.tasks||[]).some(t=>['dev','coder','integrator'].includes(t.role)&&taskInfo(t).status!=='done');
 return {label:hasReport?'待验收':'未开始',className:'info-box',icon:'clock',check:null,message:hasReport?'当前测试报告未包含业务功能验收结果。':hasModelBillingFailure()?'模型账户欠费，尚未完成代码生成，未进入自动功能验收。':unfinished?'编码任务未完成，尚未进入自动功能验收。':'集成与测试尚未完成，尚未进入自动功能验收。'};
}
function artifactCheckState(check){if(check.passed===null||check.applicable===false||(!('passed' in check)&&check.exit_code==null&&check.status!=='待验收'))return {label:'N/A',className:'info-box',icon:'clock'};if(check.name==='business-acceptance'&&(check.status==='待验收'||check.reason==='unsupported-business-contract'))return {label:'待验收',className:'info-box',icon:'clock'};return (check.passed??(check.exit_code===0))?{label:'通过',className:'',icon:'check'}:{label:'未通过',className:'failed',icon:'alert'};}
function artifactCheckLabel(check){const labels={'unit-test':'自动化单元测试','run-project':'项目入口运行','business-acceptance':'业务功能验收','clean-env-verify':'独立目录复验','syntax-check':'语法检查','module-imports':'模块导入检查'};return check.name==='run-project'&&/(?:^|\s)--help(?:\s|$)/.test(check.cmd||'')?'入口参数检查':labels[check.name]||check.name;}
function artifactCheckOutput(check){const sections=[];const add=(label,value)=>{if(value!==undefined&&value!==null&&value!=='')sections.push(label+'：\n'+(typeof value==='object'?JSON.stringify(value,null,2):value));};add('验收状态',check.status);add('验收证据',check.evidence);add('原因',check.reason);if(check.skeleton_files?.length)add('未完成骨架文件',check.skeleton_files.join('\n'));add('执行命令',check.cmd);add('标准输出',check.stdout);add('错误输出',check.stderr);if(check.checks?.length)add('详细检查',check.checks);return sections.join('\n\n')||'检查已结束，退出码：'+check.exit_code;}
function renderArtifacts(){
 const r=state.run,checks=r.test.checks||[],business=businessAcceptanceState(),failedTasks=r.tasks?.filter(t=>taskInfo(t).status==='failed')||[],billing=hasModelBillingFailure();
 const renderCheck=(c,open=false)=>{
   const display=artifactCheckState(c),summary=quality.checkSummary(c);
   const breakdown=quality.checkBreakdown(r.test,c);
   const raw=`<pre class="check-output">${esc(artifactCheckOutput(c))}</pre>`;
   return `<details class="check-detail"${open?' open':''}><summary class="check-card ${display.className}">${icon(display.icon)}
     <span>${esc(artifactCheckLabel(c))}${summary?' · '+esc(summary):''}</span><small>${display.label} · 展开</small></summary>
     ${breakdown?`<div class="vr-body flow-detail">${breakdown}<details><summary>查看命令与原始输出</summary>${raw}</details></div>`:raw}</details>`;
 };
 const fileItems=fileNames().map(f=>`<div class="file-actions"><button class="artifact-card" data-artifact="${esc(f)}">${icon('file')}<span><strong title="${esc(f)}">${esc(f)}</strong><small>${fileEditMode(f)==='copy'?'原件可下载，修改另存副本':canEdit()?'已暂停，可修改工作区文件':'查看并下载实际文件'}</small></span><span>${canEdit()?'打开':'查看'}</span></button>${fileEditButton(f)}</div>`).join('')||'<div class="empty-state">任务完成后，产物将出现在这里。</div>';
 const showRecovery=typeof renderRecoveryCard==='function'&&(r.test.passed===false||r.delivery_warning||r.integration?.conflicts?.length)&&(canReview(r)||r.delivery_warning||r.status==='failed'||r.test_stage?.decision==='continue');
 const recoveryHtml=showRecovery?renderRecoveryCard(r):'';
 const fileList=showRecovery?`<details class="rec-files"><summary>查看全部生成文件（${fileNames().length} 个，开发用）</summary><div class="artifact-list">${fileItems}</div></details>`:`<div class="artifact-list">${fileItems}</div>`;
 const rawChecks=`${billing&&!failedTasks.some(t=>isModelBillingFailure(taskInfo(t)))?`<details class="check-detail" open><summary class="check-card failed">${icon('alert')}<span>${modelBillingTitle()}</span><small>查看原因</small></summary><p class="info-box">${modelBillingRecoveryHint()}额度恢复后，点击“开始运行”重新开始本次规格。</p><pre class="check-output">${esc(modelBillingFailureDetails())}</pre></details>`:''}${failedTasks.map(t=>`<details class="check-detail"><summary class="check-card failed">${icon('alert')}<span>${isModelBillingFailure(taskInfo(t))?modelBillingTitle():'编码阶段检查失败'} · ${esc(t.task_id)}</span><small>查看原因</small></summary>${isModelBillingFailure(taskInfo(t))?`<p class="info-box">${modelBillingRecoveryHint()}</p>`:''}<pre class="check-output">${esc(taskFailureDetails(taskInfo(t))||'任务校验失败，请查看运行日志。')}</pre></details>`).join('')}<section id="businessAcceptance" class="business-acceptance" aria-labelledby="businessAcceptanceTitle"><div class="detail-section-title" id="businessAcceptanceTitle">业务功能验收 <span>${business.label}</span></div>${business.check?renderCheck(business.check,true):`<div class="info-box">${esc(business.message)}</div>`}<p class="acceptance-flow-note">编码与集成完成后，系统会自动按原规格检查实际业务行为，结果在这里展示，无需另行提交验收。</p>${business.check||r.test.business_evidence?`<div class="business-evidence"><strong>业务验收证据</strong><br>${esc(business.check?.evidence||r.test.business_evidence||business.message)}</div>`:''}</section>${checks.filter(c=>c.name!=='business-acceptance').map(c=>renderCheck(c)).join('')||'<div class="info-box">运行完成后，这里将展示真实测试结果。</div>'}`;
 $('#artifactsView').innerHTML=`<div class="section-heading"><div><h2>产物与验收</h2></div><span class="badge ${r.test.passed?'green':r.test.passed===false?'red':'neutral'}">${r.test.passed?'自动检查通过':r.test.passed===false?'自动检查未通过':'等待验收'}</span></div>${recoveryHtml}<div class="artifact-layout">${fileList}<div>${showRecovery?`<details class="rec-files"><summary>展开逐项检查与原始输出（开发用）</summary>${rawChecks}</details>`:rawChecks}</div></div>`;
 if(showRecovery&&typeof bindRecovery==='function')bindRecovery($('#artifactsView'),submitReview);
 if(r.test.review||r.evidence||r.integration?.interface_checks||r.integration?.interface_failures)addAuditPanels(r);
 $$('[data-artifact]').forEach(b=>b.onclick=()=>openFile(b.dataset.artifact));
}
function renderEvents(){dashboard.renderEvents()}
function renderActivity(){const r=state.run;const event=r.events.at(-1);$('#activityText').textContent=r.status==='pending'?'设计规格已导入，核对后可开始编排。':hasModelBillingFailure()?`${modelBillingTitle()}。${modelBillingRecoveryHint()}${firstBillingFailedTask()?'':'额度恢复后点击“开始运行”重新开始。'}`:r.delivery_warning?'已按你的选择继续跑完并产出网页；自动验收仍有未通过项，可在「产物与验收」查看结论。':r.status==='failed'&&firstFailedTask()?`任务 ${firstFailedTask().task_id} 校验失败，下游未执行。可在「产物与验收」查看人话诊断，或重新运行。`:isPaused()?'流程已暂停。选择任务产物即可修改，保存后继续运行。':state.pausing?'已请求暂停，等待当前任务批次完成后安全停下。':event?`${(event.ts||'').match(/\d{2}:\d{2}:\d{2}/)?.[0]||''}  ${event.actor||'系统'} · ${event.action||'状态更新'} · ${typeof event.result==='string'?event.result.slice(0,90):''}`:isActive()?'Python 后端执行中，状态与产物正在同步。':'已加载真实验收记录。可以查看任务、产物和测试结果。';}
async function startRun(single=false){
  if(!state.connected){toast('请使用启动脚本连接本地服务');return}
  if(state.edit)return toast('请先退出计划编辑，或选择「按此计划运行」。');
  if(isActive()||isPaused()||state.busy||state.run?.readOnly) return;
  const spec=state.data.specs[state.scenario], mode=$('#modeSelect').value;
  const slow=$('#slowMode').checked;
  const review_mode=single===true?'step':'test';
  state.busy=true;
  renderHeader();
  try {
    const result=await api('/api/run/web-premium',{
      mode,review_mode,slow,pause_after_decompose:$('#pauseAfterSplit').checked,reference:!!spec.reference,frontend:spec.frontend||null,
      ...(spec.reference||spec.name==='web-premium'?{}:{spec_json:{...spec.spec,product_kind:'web'}})
    });
    state.liveId=result.id;
    localStorage.setItem('flowpilot-run',result.id);
    state.pausing=false;state.positions={};state.lastSignature='';state.reviewFromGraph=false;
    state.run=normalize({id:result.id,title:spec.spec.title||spec.title,mode,status:'starting',web_pipeline:true,review_mode,spec_data:spec.spec});
    state.selected=null;
    setView('graph');
    render();
    await poll();
  } catch(e) {toast(e.message)}
  finally {state.busy=false;renderHeader()}
}
let pollVersion=0;
async function poll(){
  if(!state.liveId||state.dragging||state.edit||$('#taskEditor').open)return;
  const polledId=state.liveId,version=++pollVersion;
  try {
    const next=normalize(await api(`/api/run/${polledId}`));
    if(state.liveId!==polledId||version!==pollVersion)return;
    if(next.status==='paused'&&state.run.status==='paused'&&state.run.id===next.id&&
       next.plan_edits?.length===state.run.plan_edits?.length&&
       next.events.length===state.run.events.length&&next.can_edit_plan===state.run.can_edit_plan&&
       JSON.stringify(next.human_edited)===JSON.stringify(state.run.human_edited))return;
    if(next.gate?.ready&&state.run.gate?.ready&&next.gate.task_id===state.run.gate.task_id&&
       next.gate.error===state.run.gate.error&&next.plan_edits?.length===state.run.plan_edits?.length)return;
    state.run=next;
    state.pausing=!!(isActive()&&next.pause_requested);
    if(!state.selected&&next.tasks.length)state.selected=next.tasks.find(t=>taskInfo(t).status==='running')?.task_id||next.tasks[0].task_id;
    if(canReview(next)){
      if(next.web_pipeline&&state.view==='graph')state.reviewFromGraph=true;
      state.view='artifacts';
    }
    render();
    if(next.gate&&!next.web_pipeline)toast('运行等待人工确认，请查看任务详情');
    $('#connectionLabel').textContent='本地后端已连接';
  } catch(e) {
    if(state.liveId===polledId) $('#connectionLabel').textContent='本地连接暂时中断';
    console.error(e);
  }
}
async function pauseRun(){
  if(!isActive()||state.pausing)return;
  const id=state.liveId;
  ++pollVersion;
  state.pausing=true;
  renderHeader();
  try{
    await api('/api/run/'+id+'/pause',{});
    if(state.liveId!==id)return;
    await poll();
  }catch(e){
    state.pausing=false;
    renderHeader();
    toast(e.message);
  }
}
async function resumeRun(artifact){
  if(!isPaused()||state.busy)return;
  if(state.edit)return toast('请先退出计划编辑，或选择「按此计划运行」启动新一轮。');
  state.busy=true;
  renderHeader();
  try{
    const r=await api('/api/run/'+state.liveId+'/resume',artifact?{artifact}:{});
    ++pollVersion;
    if(artifact)$('#editorDialog').close();
    state.run.status='running';
    state.pausing=false;
    toast(r.affected?.length?'继续运行，重新执行受影响任务：'+r.affected.join('、'):'已继续运行');
    await poll();
  }catch(e){
    if(artifact)$('#editorMessage').textContent=e.message;
    else toast(e.message);
  }finally{state.busy=false;renderHeader()}
}
// Use the current run's file list, not the task's list of expected outputs.
function artifactFile(r,path){
  const embedded=r.files?.find(f=>f.path===path);
  if(typeof embedded?.content==='string')return embedded;
  const query='path='+encodeURIComponent(path);
  if(r.historical){
    if(r.output_dir&&r.final_files?.includes(path))
      return {url:'/api/history/file?dir='+encodeURIComponent(r.output_dir)+'&'+query};
    return;
  }
  if(!state.liveId)return;
  const base='/api/run/'+encodeURIComponent(state.liveId)+'/';
  if(!isActive()&&!isPaused()&&r.final_files?.includes(path))return {url:base+'file?'+query,final:true};
  if(r.workspace_files?.includes(path))return {url:base+'workspace-file?'+query};
  if(r.final_files?.includes(path))return {url:base+'file?'+query,final:true};
}

function fileEditMode(path){
  const r=state.run;
  if(!r||!/\.(md|txt|html?|js|css|json|py|ts|jsx|tsx|csv)$/i.test(path))return '';
  if(canReview(r)&&r.web_pipeline&&/^test_[^/]+\.py$/.test(path))return 'review';
  if(canEdit()&&!r.historical&&r.workspace_files?.includes(path))return 'workspace';
  if(!r.historical&&isActive()&&r.can_pause===true&&r.workspace_files?.includes(path))return 'pause';
  if(r.run_folder&&r.final_files?.includes(path))return 'copy';
  return '';
}
function fileEditButton(path,entry=''){
  const mode=fileEditMode(path);
  if(!mode)return '';
  const hint=mode==='copy'?'修改本地副本，保留原件':mode==='review'?'修改测试脚本并复测':mode==='pause'?'先安全暂停，再修改当前工作区文件':'修改工作区文件';
  const target=entry?` data-edit-entry="${esc(entry)}"`:'';
  return `<button type="button" class="edit-output" data-modify-file="${esc(path)}"${target} title="${hint}" aria-label="修改 ${esc(entry||path)}">修改</button>`;
}
document.addEventListener('click',async e=>{
  const button=e.target.closest('[data-modify-file]');
  if(!button)return;
  const path=button.dataset.modifyFile,entry=button.dataset.editEntry;
  if(entry)e.preventDefault(); // Leave the surrounding disclosure as it was.
  if(!fileEditMode(path))return toast('文件状态已变更，请重新打开。');
  if(fileEditMode(path)==='pause'){
    const runId=state.liveId;
    toast('正在等待安全暂停，暂停后打开编辑器。');
    await pauseRun();
    for(let attempt=0;attempt<30&&state.liveId===runId&&isActive();attempt++){
      await new Promise(resolve=>setTimeout(resolve,1000));await poll();
    }
    if(state.liveId!==runId||fileEditMode(path)==='pause'||!fileEditMode(path))return toast('尚未进入可编辑状态，请待暂停完成后重新点击修改。');
  }
  if(fileEditMode(path)==='review'){
    $('#editorDialog').close();
    return editTest(path);
  }
  openFile(path,{modify:true,entry});
});
function focusFileEntry(editor,path,entry){
  const line=/^\d+$/.test(String(entry))?Number(entry):taskDetails.sourceLine(path,editor.value,entry);
  if(!line){
    $('#editorMeta').textContent+=' · 当前文件中未找到“'+entry+'”，请手动定位。';
    return;
  }
  const lines=editor.value.split('\n');
  const start=lines.slice(0,line-1).reduce((n,s)=>n+s.length+1,0);
  const height=parseFloat(getComputedStyle(editor).lineHeight);
  $('#editorTitle').textContent+=' · '+entry+' · 第 '+line+' 行';
  editor.setSelectionRange(start,start+lines[line-1].length);
  editor.scrollTop=Math.max(0,(line-1)*height-editor.clientHeight/3);
  editor.scrollLeft=0;
}
async function openFile(path,{preview=false,modify=false,entry=''}={}){
  const r=state.run,liveId=state.liveId;
  const mode=fileEditMode(path);
  const copy=modify&&mode==='copy';
  const url=copy?'/api/artifact-copy?'+new URLSearchParams({run:r.run_folder,path}):null;
  try{
    const file=artifactFile(r,path);
    if(!file)throw Error(r.historical?'本次记录未收录该文件':'文件尚未生成，请等待任务完成');
    const data=copy?await api(url):file.url?await api(file.url):file;
    if(liveId!==state.liveId||r.id!==state.run.id||r.run_folder!==state.run.run_folder)return;
    const content=data.content??data.text;
    if(typeof content!=='string')throw Error('无法读取文件内容');
    const workspace=!preview&&mode==='workspace';
    const editable=copy||workspace;
    state.editor={path,original:content,readOnly:!editable,liveId,copyUrl:url,revision:data.revision};
    $('#editorTitle').textContent=(editable?'修改 · ':'')+path;
    $('#editorMeta').textContent=copy?(data.saved?'继续修改已保存的副本':'基于原件创建副本')+' · 原件与验收记录保持不变':
      workspace?'已暂停 · 可编辑当前工作区文件':r.historical?'历史验收产物 · 原件':
      isActive()&&r.can_pause!==false?'暂停后可修改工作区文件':'产物预览 · 只读';
    const editor=$('#fileEditor');
    editor.wrap=entry?'off':'soft';
    editor.value=content;
    editor.readOnly=!editable;
    editor.setSelectionRange(0,0);
    $('#editFileAction').innerHTML=editable?'':fileEditButton(path);
    $('#saveFile').hidden=!editable;
    $('#saveFile').textContent=copy?'保存副本':'保存修改';
    $('#saveResume').hidden=!workspace;
    $('#downloadFile').textContent=copy?'下载副本':'下载文件';
    $('#editorMessage').textContent=copy?'副本保存在 '+data.target+'。不会自动执行、复测或替换交付包。':
      workspace?(r.web_pipeline?'保存后继续运行将使用修改后的文件进行测试。':'继续运行时会重新执行受影响的下游任务。'):
      mode==='copy'?'查看的是原件。点击“修改”可创建或继续编辑本地副本。':'内容来自实际生成的文件。';
    if(!$('#editorDialog').open)$('#editorDialog').showModal();
    editor.scrollTop=editor.scrollLeft=0;
    if(editable)editor.focus();
    if(editable&&entry)focusFileEntry(editor,path,entry);
  }catch(e){
    if($('#editorDialog').open)$('#editorMessage').textContent=e.message;
    else toast(e.message);
  }
}
async function saveArtifact(continueRun=false){
  const current=state.editor;
  if(!current||current.readOnly||state.busy||current.liveId!==state.liveId)return;
  const artifact={path:current.path,content:$('#fileEditor').value};
  if(!current.copyUrl&&!canEdit())return;
  if(continueRun&&!current.copyUrl)return resumeRun(artifact);
  state.busy=true;
  $('#saveFile').disabled=$('#saveResume').disabled=true;
  try{
    if(current.copyUrl){
      const saved=await api(current.copyUrl,{revision:current.revision,content:artifact.content});
      current.revision=saved.revision;
      if(state.editor!==current)return;
      $('#editorMeta').textContent='本地副本 · 原件与验收记录保持不变';
      $('#editorMessage').textContent='已保存到 '+saved.target+'。下次点击“修改”可继续编辑。';
    }else{
      await api('/api/run/'+state.liveId+'/workspace-file',artifact);
      if(state.editor!==current)return;
      taskBoard.refreshSource(current.path);
      $('#editorMessage').textContent='修改已保存。可关闭窗口编辑其他文件，或继续运行。';
    }
    current.original=artifact.content;
  }catch(e){if(state.editor===current)$('#editorMessage').textContent=e.message}
  finally{state.busy=false;$('#saveFile').disabled=$('#saveResume').disabled=false}
}
function download(name,content,type='text/plain'){const url=URL.createObjectURL(new Blob([content],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)}
async function bootstrap() {
  const lastRun=localStorage.getItem('flowpilot-run'), savedSpec=readSpecSelection();
  const query=new URLSearchParams(location.search),requestedRun=query.get('run');
  state.data={specs:[],runs:[]};
  try {
    const [reference,info,recent]=await Promise.all([dashboard.catalog(),api('/api/demo/bootstrap'),api('/api/runs')]);
    state.backend=info;
    restoreImportedSpecs();
    registerWebDemo(info.web_demo);
    const ids=recent.runs.map(r=>r.id);
    const active=recent.runs.find(r=>['running','starting','paused'].includes(r.status));
    let restoreId=ids.includes(requestedRun)?requestedRun:active?.id||(ids.includes(lastRun)?lastRun:null);
    const pendingIndex=state.data.specs.findIndex(s=>s.business==='custom'&&s.name===savedSpec);
    if (executionDesk?.input) {
      const {spec,source,name,frontend,frontend_warning}=executionDesk.input;
      if(!source)saveWebDraft(spec);
      else registerImportedSpec(spec,{source,name,frontend,frontend_warning});
    } else if (requestedRun && !ids.includes(requestedRun)) {
      await dashboard.loadArchive(requestedRun);
    } else if (['pipeline','reports'].includes(query.get('view')) && !active && !requestedRun && reference) {
      await dashboard.loadArchive(reference);
    } else if (!requestedRun && query.get('demo')==='web' && info.web_demo && !active) {
      setScenario(state.data.specs.findIndex(s=>s.name==='web-premium'));
    } else if (restoreId) {
      const previous=await api('/api/run/'+encodeURIComponent(restoreId));
      state.liveId=restoreId;
      state.run=normalize(previous);
      state.pausing=!!(isActive()&&previous.pause_requested);
      if (canReview(state.run)) state.view='artifacts';
      let index=findSpecIndex(previous.spec_data);
      if(previous.web_pipeline && (previous.spec?.endsWith('custom-spec.json')||
          (previous.spec?.endsWith('input-spec.json')&&previous.spec.includes(restoreId)))){
        index=state.data.specs.push({name:'web-draft',business:'web',webDraft:true,title:previous.spec_data.title,spec:previous.spec_data})-1;
      } else if (previous.web_pipeline && (previous.spec?.includes(reference) || (index<0&&reference))) {
        index=state.data.specs.push({name:reference,business:'web',reference:true,title:'网页交付样例',spec:previous.spec_data})-1;
      }
      if (index<0&&previous.spec_data?.title) {
        index=state.data.specs.push({name:'run:'+restoreId,title:previous.spec_data.title,spec:previous.spec_data,business:'custom'})-1;
      }
      state.scenario=Math.max(0,index);
      state.selected=state.run.tasks[0]?.task_id;
      localStorage.setItem('flowpilot-run',restoreId);
      if (['live','offline'].includes(previous.mode)) $('#modeSelect').value=previous.mode;
      render();
    } else if (pendingIndex>=0&&!lastRun) setScenario(pendingIndex);
    else if (reference) await dashboard.loadArchive(reference);
    else if (info.web_demo) setScenario(state.data.specs.findIndex(s=>s.name==='web-premium'));
    else setScenario(0);
    state.connected=true;
    if(query.has('stage')) dashboard.showStage(query.get('stage'));
    if(['#planningFlow','#graphFlow'].includes(location.hash) && state.view==='graph' && !$(location.hash).hidden)
      $(location.hash).scrollIntoView({block:'start'});
    $('#connectionDot').classList.add('connected');
    $('#connectionLabel').textContent='本地后端已连接';
    updateHandoffButton();
    if(executionDesk){
      if(!isActive()&&!isPaused())$('#modeSelect').value=executionDesk.mode;
      toggleWebHeader();
      connectExecutionDesk(executionDesk);
    }

  } catch (err) {
    executionDesk?.fail(err.message);
    $('#connectionLabel').textContent='无法载入运行记录';
    $('#connectionDot').classList.remove('connected');
    $('#activityText').textContent=err.message+'。请使用启动脚本打开页面。';
    if (state.data.specs.length && !state.run) {
      const i=state.data.specs.findIndex(s=>s.name==='web-premium');
      setScenario(Math.max(0,i));
    }
    toast(err.message);
  }
}

$$('[data-view]').forEach(b=>b.onclick=()=>setView(b.dataset.view));$('#allEvents').onclick=()=>setView('events');$('#helpBtn').onclick=()=>$('#helpDialog').showModal();$('#startBtn').onclick=()=>startRun();$('#editPlanBtn').onclick=()=>{if(isActive()){toast('运行中不能编辑计划，请先暂停或等待完成');return}state.edit=!state.edit;const on=state.edit;$('#editPlanBtn').textContent=on?'退出编辑':'编辑计划';['addTaskBtn','validatePlanBtn','runEditedBtn'].forEach(id=>{const el=$('#'+id);el.hidden=!on;el.classList.toggle('hidden',!on)});renderGraph();renderInspector();toast(on?'编辑模式：右侧改字段、增删任务，完成后点“校验”与“按此计划运行”':'已退出编辑模式')};$('#addTaskBtn').onclick=addEditTask;$('#validatePlanBtn').onclick=validateEditedPlan;$('#runEditedBtn').onclick=runEditedPlan;$('#pauseBtn').onclick=pauseRun;$('#resumeBtn').onclick=()=>resumeRun();$('#historyBtn').onclick=()=>{if(isActive()||isPaused()||state.busy){toast('请先完成当前运行，再切换历史记录');return}if(state.data.specs[state.scenario]?.business==='custom'){if(state.run.status==='done'||state.run.status==='failed'){setView('artifacts');toast('正在查看该规格本次运行的实际验收结果')}else{setView('spec');toast('该设计规格尚未运行，请先核对后开始编排')}return}setScenario(state.scenario);toast('已加载仓库中的历史验收记录')};$('#zoomOut').onclick=()=>{state.zoom=Math.max(.5,state.zoom-.1);$('#zoomLabel').textContent=Math.round(state.zoom*100)+'%';renderGraph()};$('#zoomIn').onclick=()=>{state.zoom=Math.min(1.5,state.zoom+.1);$('#zoomLabel').textContent=Math.round(state.zoom*100)+'%';renderGraph()};$('#fitBtn').onclick=()=>{state.positions={};state.zoom=1;$('#zoomLabel').textContent='100%';renderGraph()};$('#exportBtn').onclick=()=>download('flowpilot-run.json',JSON.stringify(state.run,null,2),'application/json');$('#saveFile').onclick=()=>saveArtifact(false);$('#saveResume').onclick=()=>saveArtifact(true);$('#downloadFile').onclick=()=>download(state.editor.path,$('#fileEditor').value);$('#importSpec').onclick=()=>$('#specFile').click();$('#specFile').onchange=async e=>{const f=e.target.files?.[0];if(!f)return;if(isActive()||isPaused()||state.busy){toast('请完成当前运行后再导入');return}try{const spec=JSON.parse(await f.text());registerImportedSpec(spec,{name:'file:'+f.name,title:spec.title,spec,business:'custom'});toast('规格已导入，可开始本地运行')}catch(e){toast('导入失败：'+e.message)}finally{e.target.value=''}};
window.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='s'&&$('#editorDialog').open){e.preventDefault();if(!state.editor?.readOnly)saveArtifact(false)}});setInterval(()=>{if(state.liveId&&!state.dragging&&!$('#editorDialog').open&&!$('#scriptDialog').open&&!submittingGate&&(isActive()||isPaused()))poll()},400);initWebControls();bootstrap();
