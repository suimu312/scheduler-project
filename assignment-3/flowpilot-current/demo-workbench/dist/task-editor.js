/* The waiting Assignment 2 worker owns both validation and the live task graph. */
function canReviseTasks(r) {
  return !!(r?.web_pipeline && r.can_edit_plan && r.id===state.liveId && !r.historical &&
    !r.readOnly && (r.status==='paused'||waitingGate(r)));
}

function taskEditAction(r,id="") {
  return canReviseTasks(r)?'<button class="button small" data-revise-tasks="'+esc(id)+'">修改任务分解</button>':'';
}

function initTaskEditor() {
  const dialog=$('#taskEditor'), fields=$('#teFields'), feedback=$('#teFeedback');
  const save=$('#teSave'), preview=$('#tePreview'), add=$('#teAdd');
  const confirmBox=$('#teConfirm'), undo=$('#teUndo'), restore=$('#teRestore'), deleted=[];
  let draft, selected, url, original, busy=false, dirty=false, checked=false;
  let parked=null, saving=false, requestId=0;
  const chosen=()=>draft.tasks.find(t=>t.task_id===selected);
  const label=id=>esc(roleLabels[id]||id);
  const lines=v=>v.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);

  function buttons() {
    save.disabled=busy||!checked||!dirty;
    preview.disabled=busy;
    add.disabled=busy;
    restore.disabled=busy;
    restore.hidden=!parked||dirty||deleted.length>0;
    undo.disabled=busy;
    undo.hidden=!deleted.length;
    if(deleted.length)undo.textContent='撤销删除 '+deleted.at(-1).task.task_id;
    fields.inert=busy;
    $('#teList').inert=busy;
    $$('[data-dismiss-tasks]',dialog).forEach(b=>b.disabled=saving);
  }
  function invalidate() {
    dirty=JSON.stringify(draft.tasks)!==original;
    checked=false;
    feedback.className='';
    feedback.textContent=dirty?'修改尚未保存。请先校验需求覆盖和依赖，查看对执行顺序的影响。':'当前任务清单与已保存的计划一致。';
    buttons();
  }
  function listTasks() {
    $('#teCount').textContent='任务清单 · '+draft.tasks.length;
    $('#teList').innerHTML=draft.tasks.map(t=>{
      const done=taskInfo(t).status==='done';
      return `<button data-te-id="${esc(t.task_id)}" aria-pressed="${t.task_id===selected}">
        <span><b>${esc(t.task_id)}</b> ${label(t.role)}<small>${done?'已完成':esc(t.spec_ref)}</small></span>
        <span title="${esc(t.description)}">${esc(t.description||'待填写任务描述')}</span></button>`;
    }).join('');
    const spec=state.run.spec_data||{};
    $('#teRequirements').innerHTML=`<strong>${esc(spec.title)}</strong>
      <details><summary>项目目标与验收标准</summary><p>${esc(spec.goal)}</p>
        <ol>${(spec.acceptance||[]).map(item=>`<li>${esc(item)}</li>`).join('')}</ol></details>`+
      Object.entries(draft.refs).map(([ref,text])=>{
      const owners=draft.tasks.filter(t=>t.spec_ref===ref).map(t=>t.task_id);
      return `<p><strong>${esc(ref)}</strong>　${esc(text)}<br><b>${esc(owners.join('、')||'尚未覆盖')}</b></p>`;
    }).join('');
  }
  function renderFields() {
    listTasks();
    const t=chosen();
    if(!t){fields.textContent='请添加任务。';return}
    const option=(value,title,active)=>`<option value="${esc(value)}" ${active?'selected':''}>${esc(title)}</option>`;
    const others=draft.tasks.filter(other=>other!==t);
    fields.innerHTML=`
      <div class="te-row"><strong>${esc(t.task_id)} · ${label(t.role)}</strong>
        <button type="button" class="te-remove" id="teRemove" aria-haspopup="dialog">删除任务</button></div>
      <div class="te-cols">
        <label>执行角色<select data-te="role">${draft.roles.map(id=>option(id,(roleLabels[id]||id)+' · '+id,t.role===id)).join('')}</select></label>
        <label>关联需求<select data-te="spec_ref">${Object.keys(draft.refs).map(id=>option(id,id,t.spec_ref===id)).join('')}</select></label>
      </div>
      <div class="te-ref">${esc(draft.refs[t.spec_ref]||'未关联需求')}</div>
      <label>任务描述<textarea data-te="description" rows="2" placeholder="说明希望智能体完成的工作">${esc(t.description)}</textarea></label>
      <fieldset><legend>前置依赖 <small>选中的任务全部完成后才会执行</small></legend>
        ${others.map(o=>`<label title="${esc(o.description)}"><input type="checkbox" data-te-dep="${esc(o.task_id)}" ${t.depends_on.includes(o.task_id)?'checked':''}>${esc(o.task_id)}</label>`).join('')||'无其他任务'}
      </fieldset>
      <label>产出文件 <small>多个文件用逗号分隔</small><input data-te="outputs" value="${esc(t.outputs.join(', '))}" placeholder="例如 styles.css"></label>
      <label>子步骤 <small>每行一项</small><textarea data-te="subtasks" rows="2" placeholder="可选，细化执行步骤">${esc(t.subtasks.join('\n'))}</textarea></label>
      <label>验收标准 <small>每行一项</small><textarea data-te="acceptance" rows="2">${esc(t.acceptance.join('\n'))}</textarea></label>`;
  }
  function select(id) {
    selected=id;
    renderFields();
    $('.te-main',dialog).scrollTop=0;
    $('#teList [aria-pressed=true]')?.scrollIntoView({block:'nearest',inline:'nearest'});
  }
  async function open(taskId,adding=false) {
    if(!canReviseTasks(state.run)||busy||dialog.open)return;
    ++pollVersion;
    busy=true;
    url='/api/run/'+encodeURIComponent(state.liveId)+'/plan';
    try {
      draft=await api(url,{op:'read'});
      original=JSON.stringify(draft.tasks);
      if(parked&&(parked.url!==url||parked.version!==draft.version||parked.original!==original))parked=null;
      deleted.length=0;
      dirty=checked=false;
      selected=draft.tasks.find(t=>t.task_id===taskId)?.task_id||
        draft.tasks.find(t=>taskInfo(t).status!=='done')?.task_id||draft.tasks[0]?.task_id;
      $('#taskVersion').textContent=draft.version?'修订 '+draft.version:'原始分解';
      $('#teSpec').open=false;
      feedback.className='';
      feedback.textContent=parked?'当前显示已保存的计划。点击「恢复上次草稿」可继续编辑。':
        '原始需求保持不变。保存后仍停在当前步骤，等待你继续。';
      renderFields();
      dialog.showModal();
      $('.te-main',dialog).scrollTop=0;
      $('#teList [aria-pressed=true]')?.scrollIntoView({block:'nearest',inline:'nearest'});
    } catch(e) {toast(e.message)}
    finally {busy=false;buttons()}
    if(adding&&dialog.open)add.click();
  }
  // Keep confirmations in the workbench. An automated browser may dismiss window.confirm.
  function ask(title, message, action, proceed) {
    $('#teConfirmTitle').textContent=title;
    $('#teConfirmText').textContent=message;
    const accept=$('#teConfirmAccept');
    accept.textContent=action;
    accept.onclick=()=>{confirmBox.close();proceed()};
    confirmBox.showModal();
  }
  $('#teConfirmCancel').onclick=()=>confirmBox.close();
  function dismiss() {
    if(saving)return;
    // A pending preview is read-only. Its reply must not touch a reopened editor.
    ++requestId;
    busy=false;
    if(dirty)parked={url,version:draft.version,original,tasks:draft.tasks,selected,deleted:[...deleted]};
    dialog.close();
    if(dirty)toast('未保存。重新打开「修改任务分解」可恢复草稿。');
  }
  restore.onclick=()=>{
    if(!parked||dirty||busy)return;
    const prior=parked;
    parked=null;
    draft.tasks=prior.tasks;
    deleted.splice(0,deleted.length,...prior.deleted);
    select(prior.selected);
    invalidate();
    feedback.textContent='已恢复上次草稿。保存前请重新校验。';
  };
  dialog.oncancel=e=>{e.preventDefault();dismiss()};
  $$('[data-dismiss-tasks]',dialog).forEach(b=>b.onclick=dismiss);
  document.addEventListener('click',e=>{
    const button=e.target.closest('[data-revise-tasks]');
    if(button)open(button.dataset.reviseTasks,button.hasAttribute('data-add-task'));
  });
  $('#teList').onclick=e=>{
    const target=e.target.closest('[data-te-id]');
    if(target)select(target.dataset.teId);
  };
  fields.oninput=e=>{
    const field=e.target.dataset.te,dep=e.target.dataset.teDep,t=chosen(),v=e.target.value;
    if(dep){
      t.depends_on=e.target.checked?[...t.depends_on,dep]:t.depends_on.filter(id=>id!==dep);
    }else if(field==='spec_ref'){
      if(t.acceptance.length===1&&t.acceptance[0]===draft.refs[t.spec_ref])t.acceptance=[draft.refs[v]];
      t.spec_ref=v;
      renderFields();
    }else if(field==='role'){
      t.role=v;
      renderFields();
    }else if(field==='outputs')t.outputs=v.split(/[,，]/).map(x=>x.trim()).filter(Boolean);
    else if(field==='subtasks'||field==='acceptance')t[field]=lines(v);
    else if(field==='description'){t.description=v;listTasks()}
    else return;
    invalidate();
  };
  fields.onclick=e=>{
    if(busy||!e.target.closest('#teRemove'))return;
    const task=chosen(), id=task.task_id, index=draft.tasks.indexOf(task);
    const children=draft.tasks.filter(t=>t.depends_on.includes(id))
      .map(t=>({child:t,position:t.depends_on.indexOf(id)}));
    const uncovered=!draft.tasks.some(t=>t!==task&&t.spec_ref===task.spec_ref);
    const warning=uncovered?`请把需求 ${task.spec_ref} 关联到其他任务，才能通过校验。`:'';
    const message=[
      children.length?`${children.map(x=>x.child.task_id).join('、')} 将解除对 ${id} 的依赖。`:'',
      warning,
      '先从草稿移除，保存任务分解后生效。'
    ].filter(Boolean).join('\n');
    ask(`删除任务 ${id}？`,message,'确认删除',()=>{
      deleted.push({task,index,children});
      draft.tasks.splice(index,1);
      for(const {child,position} of children)child.depends_on.splice(position,1);
      invalidate();
      select((draft.tasks[index]||draft.tasks.at(-1))?.task_id);
      feedback.textContent=`已从草稿移除 ${id}，剩余 ${draft.tasks.length} 个任务。${warning}`;
    });
  };
  undo.onclick=()=>{
    if(busy||!deleted.length)return;
    const {task,index,children}=deleted.pop();
    draft.tasks.splice(index,0,task);
    for(const {child,position} of children)child.depends_on.splice(position,0,task.task_id);
    invalidate();
    select(task.task_id);
    feedback.textContent=`已恢复 ${task.task_id} 和原有依赖。`+feedback.textContent;
  };
  add.onclick=()=>{
    const ids=new Set([...draft.tasks,...state.run.tasks,...deleted.map(x=>x.task)].map(t=>t.task_id.toUpperCase()));
    let n=1;
    while(ids.has('A'+n))n++;
    const ref=chosen()?.spec_ref||Object.keys(draft.refs)[0];
    draft.tasks.push({task_id:'A'+n,role:'coder',spec_ref:ref,description:'',outputs:[],
      depends_on:[],acceptance:[draft.refs[ref]],subtasks:[]});
    invalidate();
    select('A'+n);
    $('[data-te=description]',fields).focus();
  };
  async function request(op) {
    if(busy||op==='save'&&(!checked||!dirty))return;
    const current=++requestId;
    saving=op==='save';
    busy=true;
    buttons();
    feedback.className='';
    feedback.textContent=op==='save'?'正在保存任务清单…':'正在调用作业二编排器校验…';
    try {
      const x=await api(url,{op,version:draft.version,tasks:draft.tasks});
      if(current!==requestId)return;
      if(op==='save'){
        parked=null;
        dialog.close();
        state.positions={};
        state.selected=selected;
        state.lastSignature='';
        await poll();
        toast(isPaused()?'任务分解已保存，运行仍暂停':'任务分解已保存，等待审查');
        return;
      }
      checked=true;
      dirty=!!(x.changed.length||x.removed.length);
      const describe=(title,items)=>items.length?'　'+title+' '+esc(items.join('、')):'';
      feedback.className='te-pass';
      feedback.innerHTML=`<strong>校验通过 · 需求覆盖 ${Math.round(x.coverage.coverage_ratio*100)}%</strong>
        ${dirty?describe('调整',x.changed)+describe('删除',x.removed):'任务分解没有变化'}
        ${describe('保留',x.reuse)}${x.rerun.length?`<b>　重跑 ${esc(x.rerun.join('、'))}</b>`:''}
        <div class="te-plan" aria-label="执行顺序，竖排任务可以并行">${x.waves.map((wave,i)=>
          `<div><small>第 ${i+1} 批</small>${wave.map(id=>`<span class="${x.changed.includes(id)?'te-changed':''}">${esc(id)}</span>`).join('')}</div>`
        ).join('<i aria-hidden="true">→</i>')}</div>
        <div>关键路径　${esc(x.critical_path.join(' → '))}</div>`;
    } catch(e){
      if(current!==requestId)return;
      checked=false;
      feedback.className='te-error';
      feedback.textContent=e.message;
    } finally {
      if(current===requestId){busy=saving=false;buttons()}
    }
  }
  preview.onclick=()=>request('preview');
  save.onclick=()=>request('save');
  return open;
}
