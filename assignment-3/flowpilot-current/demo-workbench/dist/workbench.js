'use strict';
const $=s=>document.querySelector(s);
const $$=s=>[...document.querySelectorAll(s)];
const safe=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
  panel:'M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM9 4v16',
  search:'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0Zm-2 5L21 21',
  messages:'M13 14H8l-5 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v3M10 14v2a2 2 0 0 0 2 2h4l5 3V10a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v4',
  flow:'M3 3h7v6H3zM14 15h7v6h-7zM6 9v6q0 3 3 3h5M14 6h6m-3-3 3 3-3 3',
  chart:'M3 3v17h18M8 15v-4m5 4V5m5 10V8',
  box:'M3 7l9-5 9 5v10l-9 5-9-5Zm0 0 9 5 9-5m-9 5v10M7.5 4.5l9 5',
  file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h5',
  history:'M3 5v5h5M3 10a9 9 0 1 1 1 7m8-10v6l4 2',
  settings:'M10 2h4l1 3 2 .9 3-.5 2 3.5-2 2.2v2l2 2-2 3.5-3-.5-2 1-1 3H10l-1-3-2-1-3 .5-2-3.5 2-2v-2L2 9l2-3.5 3 .5 2-1zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0Z',
  folder:'M3 7V5h6l2 2h10v12H3Z',
  plus:'M5 12h14M12 5v14',x:'M6 6l12 12M6 18 18 6',right:'m9 5 7 7-7 7',down:'m6 9 6 6 6-6',arrow:'M4 12h16m-7-7 7 7-7 7',up:'M12 20V4m-7 7 7-7 7 7',
  help:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM9 9a3 3 0 0 1 6 0c0 3-3 2.5-3 5m0 3v.1',
  clip:'m20 11-9.5 9.5a5.5 5.5 0 0 1-7.8-7.8L13 2.5a4 4 0 0 1 5.7 5.7L8.8 18a2.4 2.4 0 0 1-3.4-3.4l9-9',
  sliders:'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm6 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  flask:'M8 3h8M10 3v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
  list:'M4 5h16v16H4zM8 3v4m8-4v4m-8 6 3 3 5-5',text:'M4 6h16M4 12h16M4 18h10',
  play:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM10 8l6 4-6 4Z',
  edit:'M4 20h4l10-10-4-4L4 16v4ZM14 6l4 4M3 21h18',
  trash:'M4 7h16M9 7V4h6v3m-8 0 1 13h8l1-13M10 11v6m4-6v6'
};
function icon(name){return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`}
$$('[data-icon]').forEach(node=>node.innerHTML=icon(node.dataset.icon));
const names={home:'新建研发流程',discuss:'需求讨论',execute:'编排执行',quality:'质量评测',delivery:'成果交付',docs:'规格文档',history:'运行记录'};
const examples={
  lab:['实验室设备借用系统','我想做一个实验室设备借用系统。','能登记借用人、设备编号、借出和归还时间。','可以查看设备是否空闲，超期时提醒，按月导出使用记录。'],
  todo:['待办清单','开发一个个人待办清单。','支持新增、编辑、删除和完成任务。','可以按状态筛选任务，重新打开后保留记录。'],
  words:['文本统计工具','开发一个文本统计工具。','输入文本后统计字数、单词数和行数。','空白文本要正确处理，支持导出统计结果。']
};
const statuses={done:['已完成','good'],finished:['讨论完成','good'],pending:['待执行',''],starting:['准备中','busy'],running:['运行中','busy'],paused:['已暂停','warn'],review:['待审查','warn'],failed:['未通过','bad'],draft:['草稿',''],waiting_human:['待确认','warn']};
const sample={key:'sample',run:'交付样例-网页',title:'网页版待办清单',status:'done',kind:'交付样例'};
const mobile=matchMedia('(max-width:800px)');
const read=(key,fallback)=>{try{return JSON.parse(localStorage.getItem('fp-desk-'+key))??fallback}catch{return fallback}};
function save(key,value){try{localStorage.setItem('fp-desk-'+key,JSON.stringify(value))}catch{toast('浏览器没有足够空间，当前会话仍可使用。')}}
let projects=read('projects',[]),settings={mode:'offline',rounds:4,candidates:3,threshold:.6,...read('settings',{})};
let titles=read('titles',{})||{},hidden=read('hidden',[])||[];
let recent=[],specs=[],models={},current=null,page='home',ticket=0,exampleTitle='';
const displayTitle=p=>titles[p.key]||p.title||p.run||'未命名项目';
const screens={};
const promptField=$('#prompt');
async function get(path){
  const response=await fetch(path,{cache:'no-store'});
  const d=await response.json();
  if(!response.ok)throw Error(d.error||'无法读取本地记录');
  return d;
}
async function post(path,body){
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},
    cache:'no-store',body:JSON.stringify(body??{})});
  const d=await response.json();
  if(!response.ok)throw Error(d.error||d.message||'请求失败');
  return d;
}
function toast(text){
  const el=$('#toast');el.textContent=text;el.hidden=false;
  clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.hidden=true,4300);
}
function showDialog(title,body){
  $('#dialogTitle').textContent=title;$('#dialogBody').innerHTML=body;
  if(!$('#dialog').open)$('#dialog').showModal();
}
function side(open){
  if(mobile.matches){
    document.body.classList.toggle('mobile-open',open);
    $('#mask').hidden=!open;
  }else document.body.classList.toggle('collapsed',!open);
}
mobile.onchange=()=>{document.body.classList.remove('collapsed','mobile-open');$('#mask').hidden=true};
$('#mask').onclick=()=>side(false);
function catalog(){
  const seen=new Set(),all=[];
  for(const p of [...projects,...recent,sample]){
    if(hidden.includes(p.key)||seen.has(p.key)||p.run&&seen.has('run:'+p.run)||p.a1&&seen.has('a1:'+p.a1))continue;
    seen.add(p.key);
    if(p.run)seen.add('run:'+p.run);
    if(p.a1)seen.add('a1:'+p.a1);
    all.push(p);
  }
  return all;
}
function projectByKey(key){
  const items=catalog();
  // A project started from a discussion keeps its original key when it acquires a run.
  return items.find(p=>p.key===key)||items.find(p=>p.run&&'a2:'+p.run===key)||
    items.find(p=>p.run?.startsWith('workbench/')&&'a2:'+p.run.slice(10)===key);
}
function executionProject(){
  const active=recent.find(p=>p.run&&['paused','running','starting','review'].includes(p.status));
  if(!active)return sample;
  return projectByKey(active.key)||active;
}
function pin(p,front=true){
  const index=projects.findIndex(v=>v.key===p.key);
  if(index>=0)projects.splice(index,1);
  projects.splice(front||index<0?0:index,0,{...p});
  projects=projects.slice(0,60);save('projects',projects);renderRecent();
}
function badge(status){
  const [label,tone]=statuses[status]||['已保存',''];
  return `<span class="badge ${tone}">${label}</span>`;
}
function renderRecent(){
  const seenTitles=new Set();
  const items=catalog().filter(p=>{
    if(p.kind==='运行目录'||seenTitles.has(p.title))return false;
    if((p.title.startsWith('执行记录 · ')||p.title==='未命名项目')&&p.key!==current?.key&&!['running','review','paused'].includes(p.status))return false;
    seenTitles.add(p.title);return true;
  }).slice(0,4);
  $('#recent').innerHTML=items.map(p=>`<div class="recent-item${current?.key===p.key?' active':''}">
    <button class="recent-open" title="${safe(displayTitle(p))}" data-project="${safe(p.key)}">${icon('folder')}<span class="name">${safe(displayTitle(p))}</span>${['review','running','paused'].includes(p.status)?badge(p.status):''}</button>
    <span class="recent-tools"><button class="iconbtn" title="编辑名称" aria-label="编辑名称 ${safe(displayTitle(p))}" data-rename="${safe(p.key)}">${icon('edit')}</button><button class="iconbtn" title="从最近项目删除" aria-label="删除 ${safe(displayTitle(p))}" data-remove="${safe(p.key)}">${icon('trash')}</button></span>
  </div>`).join('')||'<p>暂无项目</p>';
}
async function refresh(){
  const [a1,a2,source,data,runs]=await Promise.all([get('/assignment-1/api/runs'),get('api/runs'),get('api/assignment-1/specs'),get('api/demo/bootstrap'),get('api/visual/runs')]);
  specs=source.items;models=data.model;
  const byRun=new Map(specs.map(s=>[s.run_id,s]));
  const histories=a1.items.map(h=>({key:'a1:'+h.id,a1:h.id,source:byRun.get(h.run_id)?.id,title:h.title||'未命名项目',time:h.finished||h.started,status:h.status,kind:'需求讨论'}));
  const tasks=a2.runs.map(r=>({key:'a2:'+r.id,run:r.id,title:r.title||'执行记录 · '+r.id,time:r.started_at,status:r.status,kind:'编排执行'}));
  const folders=runs.runs.filter(n=>n!==sample.run&&!tasks.some(t=>'workbench/'+t.run===n)).map(n=>({key:'dir:'+n,title:n,run:n,kind:'运行目录'}));
  recent=[...tasks,...histories].sort((a,b)=>(Date.parse(b.time)||0)-(Date.parse(a.time)||0));
  recent.push(...folders);
  for(const p of projects){
    const fresh=tasks.find(t=>t.run===p.run);
    if(fresh&&!(fresh.status==='running'&&p.status==='review'))p.status=fresh.status;
  }
  $('#connection').className='ready';$('#connection span').textContent='本地服务已连接';
  renderRecent();
}
function projectRows(search='',docs=false){
  const q=search.trim().toLowerCase();
  const items=catalog().filter(p=>(!docs||p.a1||p.file||p.source)&&[displayTitle(p),p.kind,p.run,p.time].join(' ').toLowerCase().includes(q));
  return items.map(p=>`<button class="row" data-project="${safe(p.key)}" data-target="${docs?'docs':''}">
    ${icon(docs?'file':p.run?'flow':'messages')}<span class="main"><b>${safe(displayTitle(p))}</b>
    <small>${safe(p.kind||'项目')} · ${safe(p.time?String(p.time).replace('T',' ').slice(0,16):p.run||'本地保存')}</small></span>${badge(p.status)}${icon('right')}</button>`).join('')||'<p class="muted" style="padding:24px">没有找到匹配的项目</p>';
}
function searchProjects(){
  showDialog('搜索项目',`<input class="searchbox" id="filter" placeholder="搜索项目名称、时间或运行编号" aria-label="搜索项目"><div class="rows" id="matches">${projectRows()}</div>`);
  $('#filter').oninput=e=>$('#matches').innerHTML=projectRows(e.target.value);
  $('#filter').onkeydown=e=>{if(e.key==='Enter')$('#matches button')?.click()};
  $('#filter').focus();
}
function manageRecent(){
  const items=catalog().filter(p=>p.kind!=='运行目录').slice(0,40);
  const rows=items.map(p=>`<div class="manage-row">
    <span class="manage-name" title="${safe(displayTitle(p))}">${icon(p.run?'flow':'messages')}<span><b>${safe(displayTitle(p))}</b><small>${safe(p.kind||'项目')} · ${safe(p.time?String(p.time).replace('T',' ').slice(0,16):p.key)}</small></span></span>
    <button class="outline" data-rename="${safe(p.key)}">编辑名称</button>
    <button class="outline danger" data-remove="${safe(p.key)}">删除</button>
  </div>`).join('')||'<p class="muted" style="padding:16px">暂无可管理的最近项目</p>';
  showDialog('编辑或删除最近项目',`<p>编辑名称只改界面显示；删除只是从最近列表移走，不会删除电脑上的运行文件与网页产物。</p>
    <div class="manage-list">${rows}</div>
    <div class="dialogActions">${hidden.length?`<button class="outline" id="restoreHidden">恢复已删除项目（${hidden.length}）</button>`:''}<button class="primary" data-act="close">完成</button></div>`);
  $('#restoreHidden')?.addEventListener('click',()=>{
    hidden=[];save('hidden',hidden);renderRecent();toast('已恢复全部已删除项目');manageRecent();
  });
}
function renameProject(key){
  const p=catalog().find(item=>item.key===key);
  if(!p)return;
  showDialog('编辑最近项目名称',`<form id="renameForm">
    <label class="formrow">项目名称<input required maxlength="80" name="title" value="${safe(displayTitle(p))}"></label>
    <p class="muted">仅修改界面显示名称，不影响运行记录与产物。</p>
    <div class="dialogActions"><button type="button" class="outline" data-act="manage-recent">返回列表</button><button class="primary">保存名称</button></div></form>`);
  const form=$('#renameForm');
  form.elements.title.focus();form.elements.title.select();
  form.onsubmit=e=>{
    e.preventDefault();
    const value=form.elements.title.value.trim();
    if(!value)return;
    titles[key]=value;save('titles',titles);
    if(current?.key===key){
      $('#projectName').textContent=value;
      const ct=$('#contextTitle');if(ct&&current.source)ct.textContent=value;
    }
    renderRecent();$('#dialog').close();toast('名称已更新');
  };
}
function removeProject(key){
  const p=catalog().find(item=>item.key===key);
  if(!p)return;
  showDialog('从最近项目删除',`<p>确定将「<b>${safe(displayTitle(p))}</b>」从最近项目列表移除吗？</p>
    <p class="muted">仅隐藏列表条目，不会删除本地运行目录、测试报告或网页产物；可在「编辑最近项目」中随时恢复。</p>
    <div class="dialogActions"><button class="outline" data-act="manage-recent">取消</button><button class="primary danger" id="confirmRemove">确认删除</button></div>`);
  $('#confirmRemove').onclick=()=>{
    if(!hidden.includes(key))hidden.push(key);
    save('hidden',hidden);
    if(current?.key===key){current=null;go('home')}
    renderRecent();$('#dialog').close();toast('已从最近项目移除，可在管理入口恢复');
  };
}
function showPanel(html){
  $('#frames').hidden=true;$('#context').hidden=true;
  $('#panel').hidden=false;
  $('#panel').innerHTML=`<div class="panel-inner">${html}</div>`;
  $('#panel').scrollTop=0;
}
function listPage(docs){
  showPanel(`<div class="panel-head"><div><h2>${docs?'规格文档':'运行记录'}</h2><p>${docs?'打开项目查看需求规格、设计规格和评审记录。':'选择一条记录，继续讨论或查看执行结果。'}</p></div>
    <div class="spacer"></div><input id="lookup" class="searchbox" placeholder="搜索项目或运行编号" aria-label="筛选项目"></div>
    <div class="rows" id="records">${projectRows('',docs)}</div>`);
  $('#lookup').oninput=e=>$('#records').innerHTML=projectRows(e.target.value,docs);
}
function blank(title,desc,action,label){
  showPanel(`<div class="card empty">${icon('folder')}<h3>${safe(title)}</h3><p>${safe(desc)}</p>
    <button class="primary" data-act="${action}">${label}</button><button class="outline" data-act="demo">查看演示项目</button></div>`);
}

function quality(r){
  const ev=r.evaluation||{},a=r.acceptance||{};
  if(ev.north_star){
    const panel=$('#panel');
    $('#frames').hidden=$('#context').hidden=true;
    panel.hidden=false;
    const board=document.createElement('iframe');
    board.title='三层评测体系 · 可视化看板';
    board.id='qualityFrame';
    board.projectReport=r;
    board.openReport=report=>go('quality',current,{report});
    board.openDelivery=()=>go('delivery');
    board.src='quality-board.html';
    board.onload=()=>board.contentDocument?.addEventListener('keydown',shortcut);
    panel.replaceChildren(board);
    return;
  }
  const head=`<div class="panel-head"><div><h2>质量评测</h2><p>${safe(r.title)}</p></div><div class="spacer"></div>
    <button class="outline" data-page="execute">返回执行流程</button><button class="primary" data-page="delivery">查看交付成果 ${icon('arrow')}</button></div>`;
  if(!ev.north_star&&!a.coverage&&r.test?.checks?.length&&!r.web_pipeline){
    const checks=screens.execution.api.checks(),issue=screens.execution.api.issue();
    const passed=checks.filter(c=>c.label==='通过').length;
    const details=checks.map(c=>`<details class="test-proof"><summary class="row">${icon('list')}
      <span class="main"><b>${safe(c.title)}</b>${c.summary?'<small>'+safe(c.summary)+'</small>':''}</span><span class="badge ${c.label==='通过'?'good':c.label==='未通过'?'bad':''}">${safe(c.label)}</span>${icon('down')}
      </summary><pre>${safe(c.output)}</pre></details>`).join('');
    showPanel(head+`<section class="card"><h3>自动化检查　${passed} / ${checks.length} 项通过</h3>
      ${issue?'<p class="quality-warning">'+safe(issue)+'</p>':'<p class="muted">展开各项检查，查看本次运行的命令、输出与验收证据。</p>'}
      ${details}</section>`);
    return;
  }
  const reports=[['acceptance','验收断言矩阵',a.coverage],['verification','节点验证回执',r.verification?.stages?.length],
    ['remediate','评测后处置',r.remediation?.verdict],['online-eval','线上评测',r.online?.verdict]];
  const links=reports.filter(row=>row[2]).map(([key,label])=>`<button class="row" data-report="${key}">${icon('file')}${label}${icon('right')}</button>`).join('');
  if(!links){
    const failed=r.status==='failed';
    blank(failed?'执行未通过，尚未生成质量报告':'尚未运行评测',
      failed?'请在产物与验收中查看失败原因。':'完成测试、集成与封存后，这里会显示本次运行的评测报告。',
      failed?'artifacts':'execute',failed?'查看产物与验收':'查看编排执行');
    return;
  }
  showPanel(head+'<p class="muted">尚未生成三层评测报告，以下为已有的运行记录。</p><div class="rows">'+links+'</div>');
}
function frameStyle(frame){
  const doc=frame.contentDocument;
  const link=doc.createElement('link');
  link.rel='stylesheet';link.href='/assignment-2/workbench-frame.css';
  doc.head.append(link);
  if(frame===screens.execution?.node){
    const flow=link.cloneNode();
    flow.href='/assignment-2/desk-flow.css';
    doc.head.append(flow);
  }
  doc.addEventListener('keydown',shortcut);
}
function display(which){
  $('#panel').hidden=true;
  $('#frames').hidden=false;
  for(const [key,screen] of Object.entries(screens))screen.node.hidden=key!==which;
  $('#context').hidden=which!=='discussion'||!current.source;
  if(which==='discussion'){
    const imported=current.approved||current.run;
    $('#contextTitle').textContent=imported?'已关联编排执行':current.source?'设计规格已生成，可确认后进入开发':'需求讨论与设计';
    $('#handoff').innerHTML=(imported?'查看编排执行':'确认规格，进入开发')+icon('arrow');
    $('#handoff').hidden=!current.source;
  }
}
function discussionState(p,s){
  if(!s.history_id&&!s.running)return;
  const active=s.running;
  const id=s.history_id;
  const run=s.summary?.run_id||s.run_id;
  const status=active?'running':s.status||s.summary?.status||'finished';
  if(id&&p.a1!==id||active&&!id){
    p.a1=id||'';
    delete p.source;delete p.run;delete p.approved;
    dropScreen('execution');
  }
  const sig=[id,run,status].join(':');
  if(screens.discussion?.signature===sig)return;
  screens.discussion.signature=sig;
  if(!p.run)p.status=status;
  p.title=s.summary?.title||s.title||p.title;
  if(!p.run)p.kind='需求讨论';
  if(id){pin(p,false);heading()}
  if(!active&&run){
    const sync=items=>{
      if(current!==p||p.a1!==id)return;
      const source=items.find(item=>item.run_id===run);
      if(source){p.source=source.id;pin(p,false)}
      if(page==='discuss'||page==='docs')display('discussion');
    };
    if(specs.some(item=>item.run_id===run))sync(specs);
    else get('api/assignment-1/specs').then(d=>{specs=d.items;sync(specs)}).catch(e=>toast(e.message));
  }
  if(page==='discuss'||page==='docs')display('discussion');
}
function executionState(p,state){
  const screen=screens.execution,r=state.run;
  if(!screen||!r)return;
  const doc=screen.node.contentDocument;
  const live=state.liveId;
  const status=r.gate?.ready?'review':r.status;
  const key=live||r.run_folder;
  if(live&&p.run&&live!==p.run){
    p.key='project-'+crypto.randomUUID();
    p.title=r.title||p.title;
    heading();
  }
  const title=!p.a1&&!p.file&&p.key!==sample.key&&r.title?r.title:p.title;
  if(key&&(key!==p.run||status!==p.status||title!==p.title)){
    p.run=key;p.kind='编排执行';p.status=status;
    if(live&&live!==screen.lastLive)p.time=r.state?.started_at||p.time||new Date().toISOString();
    if(p.title!==title){p.title=title;heading()}
    screen.lastLive=live;pin(p,false);
  }
  const record=live&&recent.find(entry=>entry.run===live);
  if(record)record.status=status;
  if(page==='quality'){
    if(doc.body.dataset.reportPage)return;
    if(screen.signature!==[status,r.events.length].join(':')){
      screen.signature=[status,r.events.length].join(':');quality(r);
    }
    return;
  }
  if(!['execute','delivery','docs'].includes(page))return;
  if(state.view==='delivery'&&page!=='delivery'){page='delivery';heading()}
  if(state.view!=='delivery'&&page==='delivery'){page='execute';heading()}
  doc.body.classList.toggle('desk-delivery',state.view==='delivery');
}
function dropScreen(key){
  const old=screens[key];
  if(!old)return;
  old.node.remove();
  delete screens[key];
}
function mount(key,p,options={}){
  if(screens[key])return screens[key].ready;
  const node=document.createElement('iframe'),first=key==='discussion';
  const src=new URL(first?'/assignment-1/':'/assignment-2/',location.href);
  const run=first?p.a1:p.run;
  if(run)src.searchParams.set('run',run);
  node.title=first?'需求讨论与规格':'执行与交付';
  node.hidden=true;
  const screen={node};
  screens[key]=screen;
  screen.ready=new Promise((resolve,reject)=>{
    const timeout=setTimeout(()=>fail('连接工作台超时，请重新打开项目。'),25000);
    function fail(message){
      clearTimeout(timeout);
      if(screens[key]===screen)dropScreen(key);
      reject(Error(message));
    }
    node.flowDesk={...options,mode:settings.mode,ready:false,fail,
      quality(){if(current===p&&screen===screens[key])go('quality')},
      openPausedCopy(id){
        if(!first&&current===p&&screen===screens[key])
          go('execute',{key:'a2:'+id,run:id,title:p.title,kind:'编排执行',status:'paused'});
      },
      connect(api){
        if(screens[key]!==screen)return;
        clearTimeout(timeout);
        screen.api=api;
        this.ready=true;
        resolve(api);
      },
      update(data){
        if(current!==p||screen!==screens[key])return;
        if(first)discussionState(p,data);else executionState(p,data);
      }
    };
    node.addEventListener('load',()=>{if(node.contentDocument&&node.contentWindow.location.pathname===src.pathname)frameStyle(node)});
    node.src=src;
    $('#frames').append(node);
  });
  return screen.ready;
}
function heading(){
  $('#screenTitle').textContent=names[page];
  document.title=names[page]+' · FlowPilot';
  $('#projectName').textContent=current?.title||'';
  $('#projectName').hidden=$('#crumb').hidden=!current||current.title===names[page]||page==='home'||page==='history';
  $$('[data-page]').forEach(el=>el.classList.toggle('active',el.dataset.page===page));
  const url=new URL(location.href);
  url.hash=page==='home'?'':new URLSearchParams({page,project:current?.key||''}).toString();
  history.replaceState(null,'',url);
}
function select(p){
  if(current===p)return;
  dropScreen('discussion');dropScreen('execution');
  current=p;
  if(p&&p.status!=='draft')pin(p);
  renderRecent();
}
async function go(next,p=current,opts={}){
  if(mobile.matches)side(false);
  screens.execution?.api?.closeReport();
  const seq=++ticket;
  if(next==='discuss'&&(!p||(!p.a1&&(p.run||p.file))))p={...newProject('需求讨论'),kind:'需求讨论'};
  if(next==='home')p=null;
  if(['execute','quality','delivery'].includes(next)&&(!p||p.status==='draft'&&!p.a1&&!screens.discussion?.signature))p={...executionProject()};
  select(p);
  page=next;heading();
  $('#home').hidden=next!=='home';$('#context').hidden=$('#frames').hidden=$('#panel').hidden=true;
  if(next==='home')return;
  if(next==='history'||next==='docs'&&!p){
    listPage(next==='docs');
    refresh().then(()=>{if(seq===ticket&&!$('#lookup')?.value)listPage(next==='docs')}).catch(e=>toast(e.message));return;
  }
  const discussion=next==='discuss'||next==='docs'&&p?.a1;
  if(!discussion&&!p.run&&!p.source&&!p.file){
    blank('还没有设计规格','请先完成需求讨论并确认设计规格，随后即可开始开发。','discuss','查看需求讨论');return;
  }
  showPanel('<p class="muted">正在读取项目…</p>');
  try{
    if(discussion){
      const api=await mount('discussion',p,opts);
      if(seq!==ticket)return;
      display('discussion');api.openDocs(next==='docs');
    }else{
      if(!screens.execution&&!p.run&&!opts.input){
        if(!p.approved&&p.source){
          blank('确认设计规格','请先核对本次讨论生成的设计规格。','handoff','核对规格');return;
        }
        if(p.file){
          const spec=read('input-'+p.key,null);
          if(!spec)throw Error('浏览器中没有这份规格，请重新导入。');
          opts.input={spec,name:p.key};
        }else{
          const data=await get('api/assignment-1/specs/'+encodeURIComponent(p.source));
          opts.input={...data,name:'assignment-1:'+p.source};
        }
      }
      if(seq!==ticket)return;
      const api=await mount('execution',p,opts);
      if(seq!==ticket)return;
      if(next==='quality'&&!opts.report){quality(api.snapshot());return}
      display('execution');
      if(opts.report)api.report(opts.report);
      else api.view(opts.view||(next==='delivery'?'delivery':next==='docs'||!p.run?'spec':'tasks'));
    }
  }catch(e){if(seq===ticket)blank('项目暂时无法打开',e.message,'history','查看运行记录')}
}

function shortcut(e){
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
    e.preventDefault();searchProjects();
  }else if(e.key==='Escape'&&page==='quality'&&screens.execution?.node.contentDocument.body.dataset.reportPage)go('quality');
  else if(e.key==='Escape'&&mobile.matches)side(false);
}
document.addEventListener('keydown',shortcut);
async function settingsDialog(){
  let info=null;
  try{info=await get('/api/model/settings')}catch(e){}
  const providers=info?.providers||{},options=info?.options||{};
  const cur=info?.provider||models.provider||'codex';
  const initialModel=info?.model||models.planning_model||'';
  const badge=st=>st?.available?'<span class="badge green">可用</span>':`<span class="badge amber">${safe(st?.status||'未配置')}</span>`;
  const optionList=p=>(options[p]||[]).map(o=>`<option value="${safe(o.id)}">${safe(o.label)}</option>`).join('');
  showDialog('运行设置',`<form id="options">
    <label class="formrow">运行模式<select name="mode"><option value="offline">离线模式</option><option value="live">在线模型</option></select></label>
    <label class="formrow">最多讨论轮次<input required type="number" name="rounds" min="1" max="30" value="${settings.rounds}"></label>
    <label class="formrow">每轮候选方案数<input required type="number" name="candidates" min="1" max="10" value="${settings.candidates}"></label>
    <label class="formrow">一致性阈值<input required type="number" name="threshold" min=".3" step=".05" max=".95" value="${settings.threshold}"></label>
    <hr>
    <div class="model-picker"><h3>模型选择 <span id="modelBadge">${badge(providers[cur])}</span></h3>
      <label class="formrow">模型提供方<select name="provider">
        <option value="codex" ${cur==='codex'?'selected':''}>本机 Codex（ChatGPT 登录）</option>
        <option value="ark" ${cur==='ark'?'selected':''}>Ark / OpenAI 兼容 API</option>
      </select></label>
      <label class="formrow">执行与规划模型<input required name="model" list="modelIds" value="${safe(initialModel)}" placeholder="例如 gpt-6.1-sol 或 deepseek-flash">
        <datalist id="modelIds">${optionList(cur)}</datalist></label>
      <label class="formrow">单次模型超时（秒）<input required type="number" name="timeout_s" min="30" max="1800" step="30" value="${Number(info?.timeout_s)||300}"></label>
      <p class="muted">复杂项目可使用 900 秒；额度或限流错误需要恢复服务，延长超时不能解决。调整此项会重载后台，请先等待当前任务结束。</p>
      <p class="muted" id="modelNote">${safe(providers[cur]?.note||'')}</p>
      <p class="muted" id="modelTest"></p>
      <button type="button" class="outline" id="testModel">测试连接</button>
      <p>密钥只从本机环境变量或 .env 读取，不经过页面；切换模型会重启后台工作台，保存后请刷新页面。当前规划模型：${safe(models.planning_configured?models.planning_model||'已配置':'未配置')} · 执行模型：${safe(models.execution_configured?models.execution_model||'已配置':'未配置')}</p>
    </div>
    <div class="dialogActions"><button class="primary">保存设置</button></div></form>`);
  const form=$('#options'),provider=form.elements.provider,modelInput=form.elements.model;
  form.elements.mode.value=settings.mode;
  const refreshModel=p=>{
    const st=providers[p]||{};
    $('#modelBadge').innerHTML=badge(st);
    $('#modelNote').textContent=st.note||'';
    $('#modelIds').innerHTML=optionList(p);
    const suggested=(options[p]||[])[0]?.id;
    if(suggested&&!(options[p]||[]).some(o=>o.id===modelInput.value.trim()))modelInput.value=suggested;
  };
  provider.onchange=()=>{refreshModel(provider.value);$('#modelTest').textContent=''};
  $('#testModel').onclick=async()=>{
    const out=$('#modelTest');out.textContent='正在测试连接…';
    try{
      const res=await post('/api/model/test',{provider:provider.value,model:modelInput.value.trim()});
      out.textContent=res.message;
    }catch(e){out.textContent='连接失败：'+e.message}
  };
  form.onsubmit=async e=>{
    e.preventDefault();
    const data=new FormData(form);
    settings.mode=data.get('mode');
    for(const k of ['rounds','candidates','threshold'])settings[k]=Number(data.get(k));
    $('#mode').value=settings.mode;
    save('settings',settings);
    const nextProvider=provider.value,nextModel=modelInput.value.trim(),nextTimeout=Number(data.get('timeout_s'));
    if(nextProvider!==info?.provider||nextModel!==info?.model||nextTimeout!==Number(info?.timeout_s)){
      try{
        await post('/api/model/settings',{provider:nextProvider,model:nextModel,timeout_s:nextTimeout});
        toast('模型设置已保存，后台工作台已重载，请刷新页面');
      }catch(err){toast(err.message);return}
    }
    $('#dialog').close();
  };
}
async function confirmProject(){
  const p=current;
  if(!p?.source)return;
  if(p.run||p.approved)return go('execute');
  try{
    const input=await get('api/assignment-1/specs/'+encodeURIComponent(p.source));
    if(current!==p)return;
    const {spec,source}=input;
    showDialog('确认设计规格',`<h3>${safe(spec.title)}</h3><p>${safe(spec.goal)}</p>
      <p>${spec.requirements.length} 条需求　${spec.tasks?.length||0} 个任务　${spec.acceptance?.length||0} 条验收</p>
      <ul>${spec.requirements.map(req=>`<li>${safe(req?.text??req)}</li>`).join('')}</ul>
      ${(source.warnings||[]).map(w=>`<p>${safe(w)}</p>`).join('')}
      ${settings.mode==='offline'?'<p class="notice">离线模式仅能实现内置模板支持的功能。自定义任务可能只生成代码骨架，无法通过验收。</p>':''}
      <p>确认后可在编排执行中检查规格，点击运行后才会开始开发。</p>
      <div class="dialogActions"><button class="outline" data-act="close">返回</button><button class="primary" id="develop">确认并导入</button></div>`);
    $('#develop').onclick=()=>{
      $('#dialog').close();
      p.approved=true;pin(p);
      go('execute',p,{input:{...input,name:'assignment-1:'+p.source}});
    };
  }catch(e){toast(e.message)}
}
const actions={
  'manage-recent':manageRecent,
  artifacts:()=>go('execute',current,{view:'artifacts'}),
  collapse:()=>side(mobile.matches?!document.body.classList.contains('mobile-open'):document.body.classList.contains('collapsed')),
  demo:()=>go('execute',{...sample}),
  settings:settingsDialog,search:searchProjects,close:()=>$('#dialog').close(),
  home:()=>go('home'),history:()=>go('history'),execute:()=>go('execute'),discuss:()=>go('discuss'),handoff:confirmProject,
  help:()=>showDialog('工作台帮助',`<p>输入想法或导入 TXT、Markdown 需求文件，提交后开始讨论。已有设计规格可以直接导入 JSON。</p>
    <p>确认规格后，在「编排执行」中启动开发。点击任务依赖图中的节点可查看分工和产物。选择「测试脚本」可逐条查看测试方向、方法和结果。</p>
    <p>质量评测默认显示当前项目的报告，演示场景单独标记。成果交付直接展示已封存的网页。</p>
    <div class="dialogActions"><a href="/assignment-1/">独立需求讨论</a><a href="/assignment-2/">独立编排执行</a></div>`)
};
document.addEventListener('click',e=>{
  const button=e.target.closest('button');
  if(!button)return;
  if(button.dataset.rename){e.stopPropagation();return renameProject(button.dataset.rename)}
  if(button.dataset.remove){e.stopPropagation();return removeProject(button.dataset.remove)}
  const {act,page:next,project,example,report,target}=button.dataset;
  if(act)return actions[act]?.();
  if(next){if(next==='home')fillPrompt('');return go(next)}
  if(report)return go('quality',current,{report});
  if(project){
    const p=catalog().find(item=>item.key===project);
    if(!p)return;
    $('#dialog').close();
    return go(target||(p.run||p.approved||p.file?'execute':'discuss'),current?.key===p.key?current:{...p});
  }
  if(example){
    const [title,...lines]=examples[example];
    fillPrompt(lines.join('\n'),title);

    const note=$('#promptNote');
    note.hidden=false;
    note.innerHTML=`提交后开始需求讨论，或 <button type="button" id="openTemplate">直接打开「${title}」离线示例规格 ${icon('arrow')}</button>`;
    $('#openTemplate').onclick=()=>{
      const requirements=lines.slice(1).map((line,i)=>'R'+(i+1)+' '+line);
      const spec={spec_id:'WEB-'+example.toUpperCase(),title,goal:lines[0],requirements,
        acceptance:lines.slice(1).map((line,i)=>'在网页中验证 R'+(i+1)+'，'+line)};
      if(page==='home')openInput(spec,example+'-web.json','离线示例');
    };
  }
});
function fillPrompt(value,title=''){
  promptField.value=value;exampleTitle=title;
  $('#promptNote').hidden=true;
  promptField.focus();
}
promptField.oninput=()=>{exampleTitle='';$('#promptNote').hidden=true};
promptField.onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('#composer').requestSubmit()}
};
$('#mode').value=settings.mode;
$('#mode').onchange=e=>{settings.mode=e.target.value;save('settings',settings)};
$('#attach').onclick=()=>$('#file').click();
function newProject(title){
  return {key:'project-'+crypto.randomUUID(),time:new Date().toISOString(),status:'draft',title};
}
function openInput(spec,file,kind='导入规格'){
  const p={...newProject(spec.title),file,status:'pending',kind};
  save('input-'+p.key,spec);
  return go('execute',p,{input:{spec,name:p.key}});
}
$('#file').onchange=async e=>{
  const file=e.target.files[0];
  e.target.value='';
  if(!file)return;
  try{
    if(file.size>2*1024*1024)throw Error('请选择小于 2 MB 的文本或设计规格文件。');
    if(/\.(docx?|pdf|xlsx?|pptx?|zip|png|jpe?g|gif)$/i.test(file.name))
      throw Error('不支持直接读取 ' + file.name.split('.').pop() + ' 二进制文件；请先另存为 .txt / .md / .json 后再导入。');
    const text=(await file.text()).trim();
    if(/[\u0000-\u0008\u000E-\u001F]/.test(text))
      throw Error('文件内容疑似二进制或压缩格式，请另存为纯文本后再导入，避免乱码。');
    if(/\.json$/i.test(file.name)){
      const data=JSON.parse(text),spec=data.spec||data;
      if(typeof spec.title!=='string'||!spec.title.trim()||!Array.isArray(spec.requirements)||!spec.requirements.length||
        !spec.requirements.every(r=>typeof r==='string'?r.trim():typeof r?.id==='string'&&r.id.trim()&&typeof r.text==='string'&&r.text.trim())||(spec.tasks!=null&&!Array.isArray(spec.tasks)))
        throw Error('请导入包含项目标题 title 和需求列表 requirements 的设计规格 JSON。');
      await openInput(spec,file.name);
    }else{
      if(!text||text.length>promptField.maxLength)throw Error('需求内容应为 1 到 18000 个字符。');
      fillPrompt(text,file.name.replace(/\.[^.]+$/,''));
    }
  }catch(err){toast(err instanceof SyntaxError?'JSON 格式有误，请检查设计规格文件。':err.message)}
};
$('#composer').onsubmit=e=>{
  e.preventDefault();
  const ideas=promptField.value.trim();
  if(!ideas){
    $('#promptNote').textContent='请描述需求，或选择下方的示例。';
    $('#promptNote').hidden=false;promptField.focus();return;
  }
  const title=exampleTitle||ideas.split(/[\n。！？]/)[0].trim().slice(0,35)||'未命名项目';
  const p={...newProject(title),kind:'需求讨论'};
  go('discuss',p,{draft:{...settings,title,ideas:ideas+'\n\n交付形式固定为电脑浏览器中的单页网页，以 index.html 为唯一入口，所有功能在该页内完成。'}});
};
async function init(){
  const params=new URLSearchParams(location.hash.slice(1));
  try{await refresh()}catch(e){
    $('#connection span').textContent='连接异常';
    toast('部分记录加载失败，请通过统一网站打开工作台。');
  }
  if(ticket)return;
  const next=params.get('page'),key=params.get('project');
  const p=projectByKey(key);
  if(key&&!p&&next!=='discuss'){go('history');return}
  if(Object.hasOwn(names,next))go(next,p?{...p}:null);
}
init();
