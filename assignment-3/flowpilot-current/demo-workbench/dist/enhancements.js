/* Compact additions to the existing workbench; all evidence belongs to state.run. */
window.executionEnhancements=(()=>{
  const dialog=document.createElement('dialog');dialog.className='execution-evidence-dialog';document.body.append(dialog);
  let openedRun='';
  const list=v=>Array.isArray(v)?v:[];
  const pretty=v=>typeof v==='string'?v:JSON.stringify(v,null,2);
  function open(title,html){openedRun=state.run?.id;dialog.innerHTML='<header><h2>'+esc(title)+'</h2><button class="button small" data-evidence-close>关闭</button></header><p class="evidence-source">当前运行：'+esc(state.run?.run_folder||state.run?.id||'尚未执行')+'</p>'+html;dialog.querySelector('[data-evidence-close]').onclick=()=>dialog.close();dialog.showModal();}
  function table(headers,rows){return '<div class="evidence-table"><table><thead><tr>'+headers.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v??'未记录')+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';}
  function showStyles(){
    const run=state.run,entry=matchingSpecEntry(run.spec_data),bundle=run.frontend||(!run.historical&&run.status==='pending'?entry?.frontend:null);
    if(!bundle?.spec)return open('前端样式契约','<p>本次运行没有记录样式契约。旧记录保留原始产物；从作业一导入新规格时会携带对应契约。</p>');
    const c=bundle.spec;
    open('前端样式契约',table(['项目','本次记录'],[['名称',c.name||c.id],['版本',c.version],['契约指纹',c.fingerprint],['样式资产 SHA-256',c.asset_sha256],['交接资产一致性',bundle.verified===true?'通过':bundle.verified===false?'不一致':'等待后端核对'],['执行产物',bundle.applied_path||'尚未生成'],['执行产物与契约',bundle.applied_matches===true?'一致':bundle.applied_matches===false?'已改变，请核对人工修改或替换':'尚无可核对的 styles.css']])+'<p>交接资产和当前产物分别核对。人工修改样式后会显示差异，不沿用原来的通过状态。</p><details><summary>原始契约</summary><pre>'+esc(pretty(c))+'</pre></details>');
  }
  function showEvidence(){
    const run=state.run,task=run.tasks.find(t=>t.task_id===state.selected),info=task?taskInfo(task):null;
    const stages=list(run.verification?.stages);
    const receipts=stages.map(s=>[s.index+' · '+s.name,s.verification_status,s.passed===true?'通过':s.passed===false?'失败':'未记录',Object.keys(s.inputs||{}).join('、'),Object.keys(s.outputs||{}).join('、'),s.detail||s.reason]);
    let html=task?'<h3>'+esc(task.task_id+' · '+taskCardTitle(task))+'</h3>'+table(['字段','值'],[['任务状态',statusLabels[info.status]||info.status],['实际模型',taskModelLabel(info)],['产物',list(task.outputs).join('、')],['验证检查',pretty(info.verify?.checks||info.verification||'本任务未提供独立验证检查')]]):'<p>点击任务卡后，再从这里查看该任务的证据。</p>';
    html+='<h3>本次流水线验证回执</h3>'+(receipts.length?table(['阶段','回执状态','结果','输入','输出','依据'],receipts):'<p>本次运行尚未生成 verification-report.json。</p>');
    html+='<details><summary>原始验证报告</summary><pre>'+esc(pretty(run.verification||{}))+'</pre></details>';
    open('节点验证证据',html);
  }
  function showAcceptance(){
    const r=state.run,m=r.acceptance||{},requirements=list(m.requirements),assertions=list(m.assertions);
    if(!Object.keys(m).length){open('逐需求验收','<p>本次运行尚未生成 acceptance-matrix.json。完成测试与封存后再查看。</p>');addTestAction(r);return;}
    const rows=requirements.map(req=>{
      const related=assertions.filter(a=>a.req_ref===req.req_ref||list(req.assertions).includes(a.id));
      const verified=related.length&&related.every(a=>a.status==='passed');
      return [req.req_ref||req.id,req.text||req.requirement||req.title||'',list(req.tasks).join('、'),related.map(a=>a.id).join('、')||'未绑定',verified?'通过':related.some(a=>a.status==='failed')?'未通过':'缺少证据'];
    });
    const detail=assertions.map(a=>[a.id,a.req_ref||'未关联需求',a.text,a.status==='passed'?'通过':a.status==='failed'?'未通过':'缺少证据',a.evidence?.source||'未提供',a.evidence?.check||a.evidence?.case||'',a.evidence?.evidence||a.evidence?.stdout||a.reason||'未提供']);
    open('逐需求验收','<p class="evidence-note">验收结论：'+esc(m.verdict||'未生成')+'。需求缺少证据与质量评测的一票否决分别核对。</p>'+(rows.length?table(['需求编号','需求','任务','断言','状态'],rows):'<p>本报告未记录逐需求映射。</p>')+'<h3>实际断言与证据</h3>'+table(['断言','需求','验收要求','状态','来源','检查 / 用例','证据'],detail)+'<p>如需补测，请在测试审查阶段修改测试脚本，再使用原来的“重试这一步”。历史记录需要先新建运行，避免覆盖原证据。</p><button class="button" id="evidence-go-tests">打开测试与审查</button>');
    $('#evidence-go-tests').onclick=()=>{dialog.close();setView('artifacts');};
    addTestAction(r);
  }
  function addTestAction(r){
    const gate=r.gate;
    if(r.id===state.liveId&&!r.historical&&r.status==='running'&&gate?.ready&&gate.stage==='test'){
      const button=document.createElement('button');button.className='button primary';button.textContent='补齐缺失测试';button.style.marginLeft='10px';dialog.append(button);
      button.onclick=()=>prepareTests(r.id,gate.task_id);
    }
  }
  async function prepareTests(id,gateId){
    try{
      const data=await api('/api/run/'+encodeURIComponent(id)+'/acceptance-tests',{gate_id:gateId});
      if(state.run?.id!==id)return;
      open('核对补测脚本','<p>'+esc(data.note)+'</p><p class="evidence-source">来源：'+esc(data.source)+'</p><textarea id="acceptance-test-draft" aria-label="补测脚本" spellcheck="false"></textarea><p id="acceptance-test-status" role="status"></p><button class="button primary" id="apply-acceptance-tests">保存脚本并重新测试</button>');
      $('#acceptance-test-draft').value=data.edit.content;
      $('#apply-acceptance-tests').onclick=async()=>{
        $('#apply-acceptance-tests').disabled=true;
        try{await api('/api/run/'+encodeURIComponent(id)+'/gate',{gate_id:data.gate_id,action:'retry',edit:{...data.edit,content:$('#acceptance-test-draft').value}});dialog.close();setView('artifacts');await poll();toast('已保存测试脚本，正在重新执行测试。');}
        catch(e){$('#acceptance-test-status').textContent=e.message;$('#apply-acceptance-tests').disabled=false;}
      };
    }catch(e){toast(e.message);}
  }
  function install(){
    const bar=document.createElement('div');bar.className='execution-enhancement-bar';bar.id='execution-enhancements';bar.innerHTML='<button class="button small" data-enhance="styles">样式契约</button><button class="button small" data-enhance="evidence">节点验证证据</button><button class="button small" data-enhance="acceptance">逐需求验收</button><button class="button small" id="evidence-resume" hidden>从暂停处继续</button><span>读取当前运行的实际产物</span>';
    $('.run-bar').after(bar);const actions={styles:showStyles,evidence:showEvidence,acceptance:showAcceptance};bar.querySelectorAll('[data-enhance]').forEach(b=>b.onclick=()=>actions[b.dataset.enhance]());$('#evidence-resume').onclick=()=>resumeRun();
  }
  function update(){if(!$('#execution-enhancements'))install();$('#evidence-resume').hidden=!isPaused()||state.run?.historical;$('#evidence-resume').disabled=!!state.busy;if(dialog.open&&openedRun!==state.run?.id)dialog.close();}
  return {update};
})();
