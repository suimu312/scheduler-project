/* The integrated page and the independent assignment use the same task graph. */
function renderExecutionRail(){
    let rail=$('#executionRail');
    if(!rail){
      rail=document.createElement('aside');
      rail.id='executionRail';
      rail.setAttribute('aria-label','审查与成果');
      $('.workspace').append(rail);
    }
    const visible=state.view==='graph';
    document.body.classList.toggle('execution-desk',visible);
    rail.hidden=!visible;
    if(!visible){rail.replaceChildren();return}
    const r=state.run;
    // Preserve unsubmitted feedback while snapshots refresh during execution.
    const previous=rail.dataset.run===r.id?rail.querySelector('#reviewFeedback')?.value:'';
    rail.dataset.run=r.id;
    rail.innerHTML=reviewCard(r)||`<section class="desk-rail-card"><h3>运行状态</h3>
      <span class="badge ${r.status==='failed'?'red':r.status==='done'?'green':'neutral'}">${esc(statusLabels[r.status]||r.status)}</span>
      <p>${esc(r.historical?'历史记录仅供查阅，人工决定保留在审查记录中。':r.status==='pending'?'规格已就绪，开始运行后将在这里展示审查内容。':'阶段状态由后端同步，需要人工确认时将在这里显示操作。')}</p>
      <button class="button" data-rail-artifacts>查看产物与验收</button></section>`;
    if(previous&&rail.querySelector('#reviewFeedback'))rail.querySelector('#reviewFeedback').value=previous;
    rail.querySelectorAll('[data-decision]').forEach(b=>b.onclick=()=>submitReview(b.dataset.decision));
    rail.querySelector('[data-rail-artifacts]')?.addEventListener('click',()=>setView('artifacts'));
    rail.querySelector('#openDelivery')?.addEventListener('click',()=>setView('delivery'));
    const preview=document.createElement('section');
    preview.className='desk-rail-card';
    preview.innerHTML='<button class="button primary" data-rail-delivery>查看交付成果 →</button>';
    preview.querySelector('[data-rail-delivery]').onclick=()=>setView('delivery');
    rail.append(preview);
    const stage=r.stage_files?.['online-eval'];
    const onlineRunning=stage?.status==='running'||r.events?.at(-1)?.stage==='online-eval'&&r.status==='running';
    if(r.status==='done'||onlineRunning){
      const notice=document.createElement('section');notice.className='desk-rail-card';
      notice.setAttribute('role','status');
      notice.innerHTML=r.status==='done'?'<h3>本次运行已完成</h3><p>全部流程已结束。可以查看质量评测或打开交付成果。</p>':
        '<h3>线上评测进行中</h3><p>正在对运行轨迹执行规则与模型评审，可能持续数分钟。切换查看其他页面不会中断运行。</p>';
      rail.prepend(notice);
    }
}

function connectExecutionDesk(bridge){
    renderExecutionRail();
    const returnToBoard=document.createElement('button');
    returnToBoard.id='backToQuality';
    returnToBoard.className='button';
    returnToBoard.textContent='← 返回质量评测';
    returnToBoard.onclick=bridge.quality;
    $('main').prepend(returnToBoard);
    document.addEventListener('click',e=>{
      if(document.body.dataset.reportPage&&e.target.closest('[data-do="close"]')){
        e.stopPropagation();
        bridge.quality();
      }
    },true);
    bridge.connect({
      view(name){
        if(name==='tasks')name=canReview(state.run)?'artifacts':'graph';
        setView(name);
        window.scrollTo(0,0);
      },
      report(key){
        const stage=['evaluate','remediate','online-eval'].includes(key);
        document.body.classList.remove('desk-delivery');
        document.body.dataset.reportPage=stage?'stage':'report';
        setView('graph');
        if(stage)dashboard.showStage(key);else dashboard.showReport(key);
        window.scrollTo(0,0);
      },
      closeReport(){
        if(!document.body.dataset.reportPage)return;
        delete document.body.dataset.reportPage;
        dashboard.clearDetails();
      },
      snapshot:()=>state.run,
      issue:()=>runIssue(state.run),
      checks:()=> (state.run.test.checks||[]).map(c=>({
        title:artifactCheckLabel(c),label:artifactCheckState(c).label,output:artifactCheckOutput(c),
        summary:c.name==='business-acceptance'?c.evidence:
          c.name==='run-project'&&/--help/.test(c.cmd||'')?
            '仅检查 '+(c.cmd.match(/[^\\/\s]+\.py["']?\s+--help/)?.[0]||'--help')+' 的退出码':quality.checkSummary(c)
      }))
    });
  }
