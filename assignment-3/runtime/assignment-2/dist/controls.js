/* Controls for a real stage runner. Archives are only used to prepare new runs. */
function waitingGate(r) {
  return r?.web_pipeline && !r.historical && r.id===state.liveId && r.status==='running' && r.gate?.ready;
}

function renderPauseControls(r) {
  const active=!!isActive(), paused=!!isPaused();
  const pause=$('#pauseBtn'), edit=$('#editArtifactsBtn'), resume=$('#resumeBtn');
  const files=paused?fileNames():[];
  const hint=$('#pauseHint');
  $('.page-heading').classList.toggle('in-progress',active||paused);
  $('#startBtn').hidden=paused;
  const oldWebServer=webScenario()&&!state.backend?.backend?.web_pause&&!r.readOnly;
  pause.hidden=paused||!!r.readOnly;
  pause.disabled=!active||state.pausing||oldWebServer||r.can_pause===false;
  pause.innerHTML=icon('pause')+(state.pausing?'等待暂停':r.can_pause===false&&active?'已确认测试':'暂停并修改');
  pause.title=oldWebServer?'重启统一网站后可用':r.can_pause===false?'已确认测试，产物已锁定':active?'当前任务或阶段结束后暂停，保留已完成的工作':'开始运行后可暂停修改';
  edit.hidden=resume.hidden=!paused;
  $('#reviseTasks').hidden=!canReviseTasks(r);
  $('#reviseTasks').disabled=state.busy;
  edit.disabled=!files.length;
  resume.disabled=state.busy;
  const change=r.plan_edits?.at(-1);
  const text=paused&&canReviseTasks(r)?(change?
    `已暂停 · 任务分解第 ${change.version} 次修改已保存。${change.rerun.length?'继续后重跑 '+change.rerun.join('、')+'。':''}${change.reuse.length?'保留 '+change.reuse.join('、')+' 的已有成果。':''}`:
    '已暂停，可对照需求修改任务分解。保存后仍会暂停，点击「继续运行」才会执行。'):
    paused?(files.length?'已暂停。点击「修改产物」选择文件，保存后可继续运行。':
    '已暂停，暂时没有生成文件。继续运行后，可在任务生成产物时再次暂停。'):
    oldWebServer?(active?'本轮使用旧版网页服务，仍可在阶段审查时操作。结束本轮后重启统一网站即可启用手动暂停。':'当前网页服务需要重启才能使用手动暂停。'):
    state.pausing?'已请求暂停，正在等待当前任务或阶段结束。':
    r.status==='pending'?'开始运行后可点击「暂停并修改」，待当前任务结束后编辑已生成的文件。':
    active&&r.can_pause===false?'测试已确认，后续阶段将使用已审查的产物。':'';
  hint.hidden=!text;
  if(hint.textContent!==text)hint.textContent=text;
}

function toggleWebHeader() {
  renderPauseControls(state.run);
  const web=webScenario(), locked=!!(state.busy||isActive()||isPaused());
  $('#reviewSplit').hidden=!web||locked||!!state.run.readOnly||!state.backend?.backend?.web_plan;
  const mode=$('#modeSelect');
  $('#modeCaption').textContent=['done','failed'].includes(state.run.status)?'下次执行模式':'执行模式';
  if(web && mode.value==='auto') mode.value='offline';
  mode.querySelector('[value=auto]').hidden=web;
  mode.disabled=locked;
  $('#slowMode').disabled=locked;
  for(const id of ['stepRun','editSpec']) {
    const btn=$('#'+id);
    btn.hidden=!web;
    btn.disabled=locked;
  }
  if(web) {
    $('#startBtn').innerHTML=icon(isActive()?'activity':'play')+(waitingGate(state.run)?'待审查':isActive()?'运行中':'运行全流程');
    if(!locked&&!state.run.web_pipeline&&state.run.final_files?.length)
      $('#startBtn').innerHTML=icon('play')+'新建网页运行';
    $('#stepRun').disabled=locked||!!state.run.readOnly;
  }
  $('#webHint').hidden=!web||!!isPaused();
  $('#webHint').textContent=!web||isPaused()?'':isActive()?
    `${state.run.review_mode==='step'?'单步执行':'全流程'} · ${state.run.mode==='live'?'在线运行':'离线运行'} · ${waitingGate(state.run)?'等待人工决定':'正在同步阶段状态'}`:
    mode.value==='live'?'交付形式固定为电脑端单页网页（index.html）。在线运行会发送规格和运行数据给已配置的模型服务，可能产生费用。':
    '交付形式固定为电脑端单页网页（index.html）。全流程在测试后等待审查，单步执行可逐阶段确认。';
  const issue=runIssue(state.run);
  if(issue&&!locked){
    $('#webHint').hidden=false;
    $('#webHint').textContent=issue;
    $('#webHint').classList.add('model-warning');
    return;
  }
  const fallback=modelFallback(state.run);
  $('#webHint').classList.toggle('model-warning',!!fallback);
  if(fallback) {
    $('#webHint').hidden=false;
    $('#webHint').textContent=fallback+(isActive()?'':' '+$('#webHint').textContent);
  }
}

function renderWebGate(r) {
  const root=$('#stageGate');
  const waiting=waitingGate(r);
  root.hidden=!waiting;
  if(!waiting) {root.replaceChildren();return}
  const g=r.gate, s=r.stage_files?.[g.stage]||{};
  if(g.failed&&typeof renderRecoveryCard==='function'){
    root.innerHTML=(g.conflict_choices&&Object.keys(g.conflict_choices).length
      ?renderConflictPicker(r,g):renderRecoveryCard(r,{gate:g}));
    bindRecovery(root,submitReview);
    const badge=$('#runBadge');
    badge.textContent='等你决定';
    badge.className='badge amber';
    return;
  }
  const files=(s.artifacts||[]).map(v=>v.split(/[\\/]/).filter(Boolean).at(-1)).join('、');
  const isTest=g.stage==='test'&&canReview(r);
  if(isTest&&r.test?.passed===false&&typeof renderRecoveryCard==='function'){
    root.innerHTML=renderRecoveryCard(r,{gate:g});
    bindRecovery(root,submitReview);
    const badge=$('#runBadge');
    badge.textContent='等你决定';
    badge.className='badge amber';
    return;
  }
  root.innerHTML=`<div class="gate-top"><strong>${esc(dashboard.stageLabel(g.stage))} · 待审查</strong>
    <span class="badge amber">第 ${esc(g.attempt)} 次</span>
    <button class="gate-link" id="inspectStage">查看阶段详情 ${icon('chevron')}</button></div>
    <p>${esc(s.summary||'查看本阶段的产物和验证回执。')}</p>
    ${files?`<small>产物　${esc(files)}</small>`:''}
    ${g.error?`<p class="gate-error">${esc(g.error)}</p>`:''}
    ${isTest?`<div class="gate-actions"><button class="button primary" id="toReview">核对清单并审查</button>
      <button class="button" data-edit-test>编辑测试脚本</button></div>`:
    `<div class="gate-actions">
      <input id="gateFeedback" placeholder="审查意见（选填）" maxlength="500" aria-label="阶段审查意见">
      <button class="button primary" data-stage-action="approve" ${g.failed?"disabled":""}>${icon('check')}通过${g.stage==='online-eval'?'并结束':'并继续'}</button>
      <button class="button" data-stage-action="retry" ${g.can_retry?'':'disabled'}>${icon('refresh')}重试</button>
      <button class="button" data-stage-action="skip" title="保留已生成的产物，将本阶段标为跳过">跳过</button>
      <button class="button reject" data-stage-action="reject">驳回并停止</button>
    </div><div id="gateMessage" role="status"></div>`}`;
  $('#inspectStage').onclick=()=>{
    dashboard.showStage(g.stage);
  };
  if(isTest) $('#toReview').onclick=()=>{
    setView('artifacts');
    $('#reviewCard').scrollIntoView({block:'start'});
  };
  $$('[data-stage-action]',root).forEach(btn=>btn.onclick=()=>submitReview(btn.dataset.stageAction));
  const badge=$('#runBadge');
  badge.textContent='待人工审查';
  badge.className='badge amber';
}

async function submitReview(action,edit=null,extra=null) {
  const r=state.run;
  if((!waitingGate(r)&&!canReview(r))||submittingGate) return false;
  const test=canReview(r);
  const message=edit?$('#testEditMessage'):$(test?'#reviewMessage':'#gateMessage')||$('#recoveryMessage');
  const feedback=$(test?'#reviewFeedback':'#gateFeedback')?.value.trim()||'';
  const buttons=$$('[data-decision]:enabled,[data-stage-action]:enabled,[data-edit-test]:enabled,[data-recovery]:enabled,#scriptDialog[open] #saveTest:enabled');
  ++pollVersion;
  submittingGate=true;
  buttons.forEach(b=>b.disabled=true);
  if(message) message.textContent='正在提交…';
  try {
    await api(`/api/run/${encodeURIComponent(r.id)}/gate`,{
      action,gate_id:r.gate.task_id,feedback,...(edit?{edit}:{}),...(extra||{})
    });
    if(edit) $('#scriptDialog').close();
    if(message) message.textContent='已提交，正在更新运行结果。';
    toast({approve:'已通过',continue:'已选择继续跑完，将产出结果',reject:'已驳回，本次运行停止',
      retry:edit?'已提交修改，正在重新测试':'正在重新执行本阶段',skip:'已记录跳过'}[action]);
    r.gate=null;
    const follow=test&&state.reviewFromGraph&&['approve','skip'].includes(action)&&state.view==='artifacts';
    if(follow){
      state.view='graph';
      state.reviewFromGraph=false;
    }
    await poll();
    return true;
  } catch(e) {
    if(message) message.textContent=e.message;
    else toast(e.message);
    return false;
  } finally {
    buttons.forEach(b=>b.disabled=false);
    submittingGate=false;
  }
}

async function editTest(path) {
  const r=state.run;
  if(!canReview(r)) return toast('请在本轮测试审查时编辑脚本');
  try {
    const d=await api(`/api/run/${encodeURIComponent(r.id)}/test-scripts`);
    if(state.run!==r || r.gate?.task_id!==d.gate_id) throw Error('审查轮次已变化，请重新打开');
    if(!d.scripts.length) throw Error('当前工作目录没有可编辑的 test_*.py 脚本');
    const picker=$('#testPicker'),area=$('#testText'),msg=$('#testEditMessage');
    picker.replaceChildren(...d.scripts.map((file,i)=>new Option(file.name,i)));
    const select=()=>{
      area.value=d.scripts[+picker.value].content;
      msg.textContent='';
    };
    const index=d.scripts.findIndex(file=>file.name===path);
    if(index>=0)picker.selectedIndex=index;
    picker.onchange=select;
    select();
    $('#saveTest').onclick=()=>{
      if(state.run!==r||r.gate?.task_id!==d.gate_id) {
        msg.textContent='审查轮次已更新，请关闭后重新打开。';return;
      }
      submitReview('retry',{...d.scripts[+picker.value],content:area.value});
    };
    $('#resetTest').onclick=select;
    $('#scriptDialog').showModal();
  } catch(e) {toast(e.message)}
}

function useWebDraft(index) {
  if(isActive()||isPaused()||state.busy) return;
  const item=state.data.specs[index];
  localStorage.removeItem('flowpilot-run');
  rememberSpecSelection(null);
  Object.assign(state,{scenario:index,liveId:null,selected:null,positions:{},
    view:'spec',run:normalize({id:'web-draft',status:'pending',title:item.spec.title,
      web_pipeline:true,spec_data:item.spec,mode:$('#modeSelect').value})});
  render();
}

function saveWebDraft(spec) {
  let index=state.data.specs.findIndex(s=>s.webDraft);
  const entry={name:'web-draft',title:spec.title,business:'web',webDraft:true,spec};
  if(index<0) index=state.data.specs.push(entry)-1;
  else state.data.specs[index]=entry;
  useWebDraft(index);
}

async function editWebSpec() {
  if(isActive()||isPaused()||state.busy) return;
  const picker=$('#specPicker'),area=$('#specText'),msg=$('#specMessage');
  const options=[{title:'当前规格',spec:state.run.spec_data||state.data.specs[state.scenario].spec}];
  const ref=dashboard.reference();
  if(ref) options.push({title:'网页交付样例',spec:state.data.specs.find(s=>s.reference)?.spec});
  const premium=state.data.specs.find(s=>s.name==='web-premium');
  if(premium) options.push(premium);
  picker.replaceChildren(...options.map((item,i)=>new Option(item.title,i)));
  const select=async()=>{
    const item=options[+picker.value];
    try {
      if(!item.spec) item.spec=(await api('/api/visual/report?run='+encodeURIComponent(ref))).spec_data;
      if(options[+picker.value]===item) {
        area.value=JSON.stringify(item.spec,null,2);
        area.scrollTop=0;
        msg.textContent='';
      }
    } catch(e) {msg.textContent=e.message}
  };
  picker.onchange=select;
  $('#resetSpec').onclick=select;
  area.oninput=()=>{msg.textContent=''};
  $('#applySpec').onclick=async()=>{
    try {
      const spec=JSON.parse(area.value);
      $('#applySpec').disabled=true;
      await api('/api/web/validate',{spec_json:spec});
      $('#specDialog').close();
      saveWebDraft(spec);
      toast('已应用设计规格。下一次运行会从第一阶段开始。');
    } catch(e) {msg.textContent='规格未应用　'+e.message}
    finally {$('#applySpec').disabled=false}
  };
  await select();
  $('#specDialog').showModal();
}

function initWebControls() {
  initTaskEditor();
  $('#editArtifactsBtn').onclick=()=>{
    setView('artifacts');
    $('#artifactsView').scrollIntoView({block:'start'});
  };
  $('#stepRun').onclick=()=>startRun(true);
  $('#modeSelect').addEventListener('change',toggleWebHeader);
  document.addEventListener('click',e=>{
    if(e.target.closest('[data-edit-test]')) editTest();
    if(e.target.closest('[data-edit-spec]')) editWebSpec();
  });
}
