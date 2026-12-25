/* 失败时的「人话诊断 + 用户选择」界面：把代码细节默认收起来，先给可执行的决定。 */
const recoveryCheckLabels={
  'unit-test':'自动测试脚本',
  'run-project':'网页是否能打开',
  'business-acceptance':'功能与规格是否一致',
  'clean-env-verify':'换目录复验'
};

function recoverySafe(s){return safe(String(s??''))}

function recoveryHint(name){
  return {
    'unit-test':'测试脚本与当前网页对不上，可以继续跑完先拿网页，也可以重试一次让智能体重新生成。',
    'run-project':'首页或页面资源没能正常加载，建议先重试；若仍失败可继续跑完查看已生成的文件。',
    'business-acceptance':'网页内容与规格要求的检查项不一致，可先查看网页预览，再决定重试或继续。',
    'clean-env-verify':'换到干净目录后复验结果不同，通常是本地临时数据影响，可重试一次。'
  }[name]||'本项自动检查未通过，可重试或直接继续跑完查看已有结果。';
}

function recoveryIssues(r){
  const issues=[];
  const checks=r?.test?.checks||[];
  for(const c of checks){
    if(c.passed===false||c.exit_code!==0&&c.exit_code!==undefined){
      const text=String(c.evidence||c.stderr||c.stdout||'').replace(/\s+/g,' ').trim();
      issues.push({name:c.name,label:recoveryCheckLabels[c.name]||c.name,
        detail:text.length>150?text.slice(0,150)+'…':text,hint:recoveryHint(c.name)});
    }
  }
  for(const name of (r?.integration?.conflicts||[])){
    issues.push({name:'conflict:'+name,label:'页面版本冲突',
      detail:'多个智能体生成了不同的 '+name+'，需要选一个版本继续。',
      hint:'在下方选择要保留的版本，选完即可继续跑完后续阶段。'});
  }
  for(const name of (r?.integration?.interface_failures||[])){
    issues.push({name:'interface:'+name,label:'页面接口不一致',
      detail:'页面引用的资源或元素 '+name+' 在最终网页里找不到。',
      hint:'可选择继续跑完查看页面，或重试让智能体重新对齐。'});
  }
  if(!issues.length&&r?.test?.passed===false)
    issues.push({name:'overall',label:'自动验收未通过',detail:'查看下方技术明细了解具体原因。',hint:'可重试或继续跑完。'});
  return issues.slice(0,4);
}

function recoveryTechnicalDetails(r){
  const blocks=[];
  const checks=r?.test?.checks||[];
  for(const c of checks){
    if(c.passed===false||c.exit_code!==0&&c.exit_code!==undefined){
      const parts=[c.cmd,c.evidence,c.stdout,c.stderr].filter(v=>v&&String(v).trim());
      blocks.push('<div class="rec-detail-block"><strong>'+recoverySafe(c.name)+'</strong><pre>'+
        recoverySafe(parts.join('\n\n').slice(0,4000))+'</pre></div>');
    }
  }
  const files=(r?.workspace_files||[]).filter(f=>/\.(html|css|js|py|md)$/i.test(f));
  if(files.length)blocks.push('<div class="rec-detail-block"><strong>本次生成的文件（'+files.length+' 个）</strong><p>'+
    recoverySafe(files.join('、'))+'</p></div>');
  return blocks.join('')||'<p>暂无更多技术明细。</p>';
}

function renderRecoveryCard(r,opts={}){
  const issues=recoveryIssues(r);
  const gate=opts.gate||r?.gate;
  const active=!!(gate?.ready&&(typeof waitingGate==='function'?waitingGate(r):true));
  const canContinue=active&&['test','integrate','execute','output','evaluate','remediate','online-eval'].includes(gate.stage);
  const canRetry=active&&gate.can_retry!==false;
  const warning=r?.delivery_warning||'';
  const preview=r?.preview_url||'';
  const title=warning?'已按你的选择继续跑完':
    gate?.failed?'这一步自动检查没通过':'自动检查发现需要确认的问题';
  const lead=warning?
    '网页已经产出，可以查看；自动验收仍有未通过项，下面列出原因与可选操作。':
    '不用看懂代码。先看下面的结论，再选一个操作即可：';
  const items=issues.map((it,i)=>`<li class="rec-item">
    <span class="rec-num">${i+1}</span>
    <div><strong>${recoverySafe(it.label)}</strong>
      ${it.detail?'<p>'+recoverySafe(it.detail)+'</p>':''}
      <small>${recoverySafe(it.hint)}</small></div></li>`).join('');
  const actions=canContinue?`<div class="rec-actions">
    <button type="button" class="button primary rec-primary" data-recovery="continue">${icon('play')}继续跑完，先拿到网页结果</button>
    <button type="button" class="button" data-recovery="retry" ${canRetry?'':'disabled'}>${icon('refresh')}重试这一步</button>
    <button type="button" class="button" data-recovery="stop">停止本次运行</button>
  </div><div id="recoveryMessage" role="status"></div>`:
    `<div class="rec-actions"><button type="button" class="button" data-recovery="rerun">重新运行全流程</button>
      ${preview?'<a class="button primary" href="'+recoverySafe(preview)+'" target="_blank" rel="noopener noreferrer">查看已生成的网页</a>':''}
    </div>`;
  return `<section class="recovery-card" aria-label="测试结果与选择">
    <div class="rec-head"><span class="rec-mark">${icon('alert')}</span>
      <div><h3>${recoverySafe(title)}</h3><p>${recoverySafe(lead)}</p></div>
      ${warning?'<span class="badge amber">带提醒交付</span>':''}</div>
    ${warning?'<p class="rec-warn">'+recoverySafe(warning)+'</p>':''}
    ${items?'<ol class="rec-list">'+items+'</ol>':''}
    ${actions}
    <details class="rec-details"><summary>展开技术细节（给开发核对，默认隐藏）</summary>
      <div class="rec-detail-body">${recoveryTechnicalDetails(r)}</div></details>
  </section>`;
}

function renderConflictPicker(r,gate){
  const choices=gate?.conflict_choices||{};
  const entries=Object.entries(choices);
  const files=(r?.workspace_files||[]);
  if(!entries.length)return '';
  const cards=entries.map(([file,candidates])=>{
    const options=candidates.map(item=>`<label class="rec-version">
      <input type="radio" name="rec-${recoverySafe(file)}" value="${recoverySafe(item.task_id)}" data-conflict-file="${recoverySafe(file)}" checked>
      <span><strong>版本 ${recoverySafe(item.task_id)}</strong>
        ${item.title?'<em>'+recoverySafe(item.title)+'</em>':''}
        <small>${recoverySafe(item.size||0)} 字节 · ${recoverySafe((item.sha256||'').slice(0,12))}</small></span>
    </label>`).join('');
    return `<div class="rec-conflict-file"><h4>${recoverySafe(file)}</h4>
      <p>有 ${candidates.length} 个版本内容不同，选一个保留后继续：</p>
      <div class="rec-versions">${options}</div></div>`;
  }).join('');
  return `<section class="recovery-card conflict-card" aria-label="选择页面版本">
    <div class="rec-head"><span class="rec-mark">${icon('alert')}</span>
      <div><h3>发现 ${entries.length} 个页面版本冲突</h3>
        <p>不同智能体生成了不同的页面内容。不用看代码，直接选你想保留的版本：</p></div></div>
    ${cards}
    <div class="rec-actions">
      <button type="button" class="button primary rec-primary" data-recovery="choose">使用所选版本并继续跑完</button>
      <button type="button" class="button" data-recovery="retry">重新生成</button>
      <button type="button" class="button" data-recovery="stop">停止</button>
    </div><div id="recoveryMessage" role="status"></div>
    <details class="rec-details"><summary>展开冲突明细（给开发核对）</summary>
      <div class="rec-detail-body">${entries.map(([file,cands])=>cands.map(c=>
        '<div class="rec-detail-block"><strong>'+recoverySafe(file)+' · '+recoverySafe(c.task_id)+'</strong><pre>'+
        recoverySafe(String(c.preview||'').slice(0,2000))+'</pre></div>').join('')).join('')}</div></details>
  </section>`;
}

function bindRecovery(root,submit,choose){
  const box=root instanceof Element?root:document;
  const buttons=$$('[data-recovery]',box);
  buttons.forEach(btn=>btn.onclick=async()=>{
    const action=btn.dataset.recovery;
    if(action==='rerun'){
      const start=$('#startBtn');if(start&&!start.disabled)start.click();
      else toast('请先在顶部点击「运行全流程」');
      return;
    }
    if(typeof submit!=='function')return;
    if(action==='choose'){
      const selected={};
      $$('[data-conflict-file]:checked',box).forEach(el=>{
        selected[el.dataset.conflictFile]=el.value;
      });
      if(!Object.keys(selected).length)return toast('请先选择要保留的版本');
      if(typeof choose==='function')await choose(selected);
      else await submit('continue',{choices:selected});
      return;
    }
    await submit(action==='continue'?'continue':action==='stop'?'reject':'retry');
  });
}
