/* S6 test decisions, S7 integration and S8 delivery use separate artifact files. */
function registerWebDemo(snapshot) {
  if (!snapshot) return;
  state.data.specs.push({name:'web-premium', business:'web', title:'网页待办清单', spec:snapshot.spec_data});
  state.data.runs.push({...snapshot, business:'web'});
}

// Historical evidence keeps its original product type. New runs always target a desktop page.
function missingWebDelivery(r) {
  const files=r.final_files||[];
  const spec=r.spec_data||{};
  return !r.web_pipeline&&files.some(path=>/\.py$/i.test(path))&&
    !files.some(path=>/\.html?$/i.test(path))&&
    (spec.web_app||spec.execution_plan?.some(t=>t.outputs?.includes('index.html'))||/网页|网站|静态站点|\bweb\b|HTML/i.test([spec.title,spec.goal].join(' ')));
}

function runIssue(r) {
  const issue=[];
  if(r.test?.checks?.some(c=>c.reason==='unsupported-business-contract'))
    issue.push('没有匹配该规格的业务验收器，业务验收未通过。');
  if(missingWebDelivery(r))
    issue.push('本轮按 Python 命令行程序执行，未生成网页。');
  return issue.join('');
}

function webScenario() {
  return !(isActive()||isPaused())||!!state.run.web_pipeline;
}

function pendingReview(r) {
  return r.test?.review?.status === 'pending-human-review';
}

function canReview(r) {
  return pendingReview(r) && !r.historical && r.id === state.liveId &&
    r.status === 'running' && r.gate?.ready &&
    (!r.web_pipeline || /^test-\d+$/.test(r.gate.task_id));
}

const reviewActions = {approve:'通过', reject:'驳回', retry:'重试', skip:'跳过'};
function reviewStatus(r) {
  if (r.status==='paused') return '已暂停 · 继续后审查';
  if (canReview(r)) return '待人工审查';
  if (r.historical) return '历史记录 · 只读';
  const last = r.decisions?.filter(d=>!d.stage||d.stage==='test').at(-1);
  if (last) return last.action === 'retry' && isActive() ? '正在重新测试' :
    ({approve:'已通过', reject:'已驳回', retry:'已重试',skip:'已跳过'}[last.action] || '已提交');
  return isActive() ? '等待审查接口就绪' : '运行已结束 · 只读';
}

function reviewCard(r) {
  const review = r.test.review;
  if (!review?.checklist) return '';
  const active = canReview(r), supported = [...(review.decisions_supported || [])];
  if(active&&r.web_pipeline) supported.push('skip');
  const retryLimit = r.web_pipeline && active && !r.gate.can_retry;
  const protocol = r.test.protocol || {};
  const suiteNote=quality.suiteNote(quality.suiteInfo(r.test));
  const rows = review.checklist.map(c => {
    const pass = c.passed === true;
    return `<li><div><strong>${esc(artifactCheckLabel(c))}</strong></div>
      <span class="badge ${pass?'green':c.passed===false?'red':'neutral'}">${pass?'通过':c.passed===false?'未通过':'待核对'}</span>
      <span>退出码 ${esc(c.exit_code ?? '—')}</span>
      <div class="review-proof">${esc(c.evidence || '未提供额外证据')}${c.name==='business-acceptance'&&suiteNote?
        `<p class="qa-source">${esc(suiteNote)}</p>`:''}</div></li>`;
  }).join('');
  const decisions = (r.decisions || []).filter(d=>!d.stage||d.stage==='test').map(d =>
    `<p>第 ${esc(d.attempt)} 轮 · ${esc(reviewActions[d.action]||d.action)} ${esc(d.feedback)}</p>`).join('');
  const failed=r.test?.passed===false;
  const simple=failed&&active&&typeof renderRecoveryCard==='function';
  const raw=`<p>测试协议 ${esc(protocol.schema_version || '—')} · ${esc(protocol.product_kind || '—')} · ${review.checklist.filter(c=>c.passed===true).length} / ${review.checklist.length} 项通过</p>
    <ul class="review-list">${rows}</ul>
    ${decisions}
    ${r.historical?'<p>本次归档仅供核对。点击「开始运行」可在新一轮测试后提交审查意见。</p>':''}
    ${active?`<label class="review-input">驳回或重试意见（选填）<textarea id="reviewFeedback" maxlength="500" rows="2" placeholder="填写需要修正或重新核对的内容"></textarea></label>`:''}
    ${pendingReview(r)?`<div class="review-buttons">${Object.entries(reviewActions).filter(([action])=>supported.includes(action)).map(([action,label])=>
       `<button type="button" class="button ${action==='approve'?'primary':''}" data-decision="${action}" ${!active || (action==='retry'&&retryLimit)?'disabled':''}>${icon({approve:'check',reject:'x',retry:'refresh',skip:'chevron'}[action])}${label}</button>`).join('')}
       ${active&&r.web_pipeline?'<button class="button" data-edit-test>编辑测试脚本</button>':''}
       ${retryLimit?'<small>已原样重试，可修改脚本后再测。</small>':''}</div>`:''}`;
  return `<section class="audit-card review-card" id="reviewCard" aria-labelledby="reviewHeading">
    <div class="audit-head"><h3 id="reviewHeading">人工审查</h3>
      <span class="badge ${active?'amber':r.test_stage?.decision==='reject'?'red':'neutral'}">${reviewStatus(r)}</span></div>
    ${simple?renderRecoveryCard(r):''}
    ${simple?`<details class="rec-details"><summary>展开逐项检查与原始按钮（给开发核对）</summary>${raw}</details>`:raw}
    ${!r.historical && r.preview_url ? '<button class="button primary" id="openDelivery">查看网页成果</button>' : ''}
    <div role="status" id="reviewMessage"></div>
  </section>`;
}

let submittingGate = false;
function modelFallback(r) {
  if (r.mode!=='live'||!r.web_pipeline) return '';
  const tasks=Object.values(r.task_results||r.results||{});
  const fallback=tasks.filter(t=>t.source==='template');
    const stopped=tasks.filter(t=>t.status==='failed'&&t.source!=='template');
    if (!fallback.length) return stopped.length?`在线生成有 ${stopped.length} 个任务失败，未用模板替换。请查看失败原因并重试。`:'';
  const failures=fallback.filter(t=>/模型调用失败/.test(t.source_detail||''));
    const invalid=fallback.filter(t=>/未通过校验|接口一致性/.test(t.source_detail||''));
    const limited=failures.some(t=>/HTTP 429|额度用尽|quota/i.test(t.source_detail||''));
  const reason=failures.some(t=>/无法启动本机 Codex|找不到 Codex CLI/.test(t.source_detail))?
    '本机 Codex 启动失败。请重启统一网站后再试。':
      [failures.length?`${failures.length} 个任务的模型请求失败${limited?'（额度或限流）':''}。`:'',
       invalid.length?`${invalid.length} 个任务的生成内容未通过校验。`:''].join('')||'请在任务详情中检查生成和校验记录。';
  const calls=r.usage?.live_calls;
  return `在线模式下有 ${fallback.length} 个任务使用了模板。${Number.isFinite(calls)?'记录到的在线调用次数为 '+calls+'。':''}${reason}`;
}

function sourceSummary(e) {
  const dist = e.source_distribution || {};
  const called = e.model_called_tasks;
  if (called === 0 && !dist.llm && (dist.template || dist.rule) && !dist.human) return '离线/规则生成';
  return called == null ? '模型调用情况未知' : `模型调用任务 ${called} 个`;
}

function evidenceCard(r) {
  const e = r.evidence;
  if (!e?.source_distribution) return '';
  const categories = {template:'模板生成', rule:'规则生成', llm:'模型生成', human:'人工修改',unknown:'来源未知'};
  const dist = {...e.source_distribution};
  const unknown = Math.max(Number(dist.unknown)||0, (e.task_sources||[]).filter(t=>!t.source || t.source==='unknown').length);
  if (unknown) dist.unknown = unknown;
  const counts = Object.keys(categories).map(k=>Number(dist[k])||0);
  const total = counts.reduce((n,v)=>n+v,0);
  const percent = n => total ? 100*n/total : 0;
  const conclusion = e.conclusion || {};
  return `<section class="audit-card source-report">
    <div class="audit-head"><h3>任务来源</h3><span class="badge blue">${esc(sourceSummary({...e,source_distribution:dist}))}</span></div>
    <p>共 ${total} 个任务 · 调用模型的任务 ${esc(e.model_called_tasks ?? '未知')} 个${unknown?` · ${unknown} 个来源未知`:''}</p>
    <div class="source-bar" aria-hidden="true">${counts.map(n=>`<i style="width:${percent(n)}%"></i>`).join('')}</div>
    <div class="source-legend">${Object.values(categories).map((name,i)=>`<span>${name} <b>${counts[i]}</b></span>`).join('')}</div>
    <details><summary>逐项来源与验收结论</summary>
      <div class="decision-rows">${(e.task_sources||[]).map(t=>`<div><strong>${esc(t.task_id)}</strong><span>${esc(categories[t.source] || '来源未知')}${t.model && t.source==='llm'?' · '+esc(t.model):''}</span></div>`).join('')}</div>
      <p>${Object.entries({run_passed:'运行',integration_passed:'集成',test_passed:'测试',delivery_passed:'交付'}).map(([k,n])=>n+(conclusion[k]===true?'通过':conclusion[k]===false?'失败':'待确认')).join(' · ')} · ${esc(conclusion.functional_status)}</p>
    </details>
    <details><summary>产物校验记录 · SHA-256</summary>${(e.artifacts||[]).map(a=>`<p>${esc(a.path)}<br><code>${esc(a.sha256 || (a.missing?'文件缺失':'无校验值'))}</code></p>`).join('')}</details>
  </section>`;
}

function integrationCard(r) {
  const i = r.integration;
  if (!i.interface_checks && !i.interface_failures) return '';
  const failures = i.interface_failures || [];
  const passed = i.passed===true && !failures.length;
  const na = i.passed==null && !failures.length;
  const rows = i.interface_checks || [];
  return `<section class="audit-card"><div class="audit-head"><h3>接口一致性</h3>
    <span class="badge ${na?'neutral':passed?'green':'red'}">${na?'N/A':passed?'集成通过':'集成未通过'}</span></div>
    <p>${esc(i.summary)}</p>
    ${failures.length?`<p class="audit-error">${esc(failures.map(f=>f.name || f).join('、'))}</p>`:''}
    <details><summary>资源及 DOM 检查 · ${rows.filter(row=>row.passed).length} / ${rows.length}</summary>
      <div class="decision-rows">${rows.map(c=>`<div><code>${esc(c.name)}</code>${c.passed==null?'N/A':c.passed?'通过':'未通过'}</div>`).join('')}</div>
    </details></section>`;
}

function addAuditPanels(r) {
  const root = $('#artifactsView');
  root.querySelector('.section-heading').insertAdjacentHTML('afterend', `
    ${reviewCard(r)}
    <div class="audit-grid">${evidenceCard(r)}${integrationCard(r)}</div>`);
  $('#openDelivery')?.addEventListener('click',()=>setView('delivery'));
  $$('[data-decision]',root).forEach(b=>b.onclick=()=>submitReview(b.dataset.decision));
  if(typeof bindRecovery==='function')bindRecovery($('#reviewCard'),submitReview);
  if (r.test.review) root.querySelector('.acceptance-flow-note').textContent = '业务验收由自动测试完成，人工决定单独记录在审查清单中。';
}

// Export from the accepted files, without running generated JavaScript in the workbench.
async function downloadPage(r,button){
  button.disabled=true;
  try{
    const [html,css,js]=await Promise.all(['index.html','styles.css','app.js'].map(async name=>{
      const file=artifactFile(r,name);
      const source=file?.url?await api(file.url):file;
      const content=source?.content??source?.text;
      if(typeof content!=='string'||!content.trim())throw Error('无法读取 '+name);
      return content;
    }));
    // The page stays inert. Inline only the two local assets in the delivery contract.
    const doc=new DOMParser().parseFromString(html,'text/html');
    const sheet=doc.querySelector('link[href="styles.css"],link[href="./styles.css"]');
    const script=doc.querySelector('script[src="app.js"],script[src="./app.js"]');
    if(!sheet||!script)throw Error('网页引用与交付目录不符，请下载 ZIP 查看原文件。');
    const style=doc.createElement('style');
    style.textContent=css.replace(/<\/style/gi,'<\\/style');
    sheet.replaceWith(style);
    const inline=doc.createElement('script');
    if(script.type)inline.type=script.type;
    inline.textContent=js.replace(/<\/script/gi,'<\\/script');
    if(script.defer||doc.head.contains(script)){
      script.remove();
      doc.body.append(inline);
    }else script.replaceWith(inline);
    download('index.html','<!doctype html>\n'+doc.documentElement.outerHTML,'text/html;charset=utf-8');
  }catch(error){toast(error.message)}
  finally{button.disabled=false}
}

function renderWebDelivery(r, embedded=false) {
  const downloadButton='<button class="button small primary" id="downloadPage">下载单页 HTML</button>';
  const bindPage=()=>$('#downloadPage')?.addEventListener('click',event=>downloadPage(r,event.currentTarget));
  const ready = deliveryStatus(r)==='done', partial=deliveryStatus(r)==='partial', viewable=ready||partial, d = r.delivery || {};
  const fallback=modelFallback(r);
  const reason = r.test_stage?.decision==='reject' ? '本轮已驳回，未封存网页。' :
    canReview(r) ? '请先在「产物与验收」中核对清单并提交审查决定。' :
    deliveryStatus(r)==='failed' ? '本轮未通过验收，暂无可交付网页。' : '等待测试、集成及封存完成。';
  const preview=`<iframe class="${embedded?'product-frame':'web-preview'}" title="网页成果预览" src="${esc(r.preview_url)}" sandbox="allow-scripts allow-same-origin allow-downloads allow-forms"></iframe>`;
  if(embedded){
    const view=$('#deliveryView');
    view.innerHTML=viewable?`<section class="desk-product"><header>
      <span class="badge ${partial?'amber':'green'}">${partial?'带提醒交付':'封存复验通过'}</span>${downloadButton}
      <a href="${esc(r.preview_url)}" target="_blank" rel="noopener noreferrer">${icon('maximize')}新窗口打开</a>
      ${r.has_archive?`<a download href="${APP_BASE}/api/delivery.zip?dir=${encodeURIComponent(r.output_dir)}">${icon('download')}下载 ZIP</a>`:''}
      </header>${partial?`<p class="info-box">${esc(r.delivery_warning)}</p>`:''}${preview}</section>`:
      `<div class="section-heading"><h2>暂无网页成果</h2></div><p class="info-box">${reason}</p>
       <button class="button" id="seeTests">查看产物与验收</button>`;
    bindPage();
    $('#seeTests')?.addEventListener('click',()=>setView('artifacts'));
    return;
  }
  const content = `<div class="section-heading"><div><h2>网页成果</h2>
    <p>${esc(r.title)}</p></div><span class="badge ${ready?'green':partial?'amber':'neutral'}">${ready?'复验通过':partial?'带提醒交付':'未交付'}</span></div>
    ${partial?`<div class="info-box">${esc(r.delivery_warning)}</div>`:''}
    ${fallback?`<div class="info-box">${esc(fallback)}</div>`:''}
    <div class="delivery-actions">
    ${viewable?`${downloadButton}<a target="_blank" rel="noopener noreferrer" href="${esc(r.preview_url)}">新窗口打开网页</a>
      ${r.has_archive?`<a download href="${APP_BASE}/api/delivery.zip?dir=${encodeURIComponent(r.output_dir)}">下载封存包 ZIP</a>`:''}`:''}
    <button id="seeTests">查看产物与验收</button>
    ${r.test.protocol?'<button id="reportDownload">下载测试报告</button>':''}</div>
    ${viewable?preview:`<div class="info-box">${reason}</div>`}
    ${d.summary?`<section class="audit-card"><h3>交付复验</h3><p>${esc(d.summary)}</p><p>ZIP SHA-256　<code>${esc(d.zip_sha256)}</code></p></section>`:''}
    ${evidenceCard(r)}`;
  $('#deliveryView').innerHTML=content;
  bindPage();
  $('#seeTests').onclick=()=>setView('artifacts');
  $('#reportDownload')?.addEventListener('click',()=>download('test-report.json',JSON.stringify(r.test,null,2),'application/json'));
}
