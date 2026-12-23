/* Project mode consumes the selected output only. The built-in engine is demonstration-only. */
(()=>{
  const frame=window.frameElement;
  const run=frame?.projectReport;
  const byId=id=>document.getElementById(id);
  const esc=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
  const score=v=>Number.isFinite(v)?v.toFixed(2):'未评估';
  const pct=v=>Number.isFinite(v)?Math.round(v*100)+'%':'N/A';
  const width=v=>Number.isFinite(v)?Math.max(0,Math.min(1,v))*100:0;
  const list=x=>Array.isArray(x)?x:[];
  const rows=Object.entries(LAYERS);
  function renderProject(){
    const {evaluation:ev,acceptance:a={},remediation:rem={},online={}}=run;
    const ns=ev.north_star,phase=ev.phase||{},severe=ev.severe_errors;
    const items=Array.isArray(severe)?severe:list(severe?.items);
    const count=Math.max(Number(severe?.count)||0,items.length);
    const blocked=count>0||ns.gate_passed===false||severe?.gate_passed===false;
    const gate=blocked?false:ns.gate_passed??severe?.gate_passed;
    const grade=blocked?'blocked':ns.grade||ev.conclusion?.grade;
    const hold=blocked||[a,rem,online].some(x=>x.verdict==='hold');
    const cv=a.coverage;
    const evidence=cv?`验收 ${cv.passed??'—'}/${cv.acceptance_total??'—'} 项通过，${cv.failed??'—'} 项失败，${cv.unverifiable??'—'} 项缺少证据`:'本次未生成验收矩阵';
    const source=run.mode||run.state?.mode||phase.entry?.mode;
    const mode=source==='offline'?'离线运行':source==='live'?'在线运行':'运行记录';
    byId('source').textContent=[mode,ev.generated_at?.slice(0,16).replace('T',' '),run.run_folder].filter(Boolean).join(' · ');
    const holdReason=blocked?'评测闸门未通过（严重错误一票否决）':'验收断言缺少证据，非评测一票否决';
    byId('scnNote').innerHTML=`<strong class="${hold?'hold':''}">${hold?'暂缓上线':'当前项目'}</strong>`+
      (hold?`（${holdReason}）`:'')+` ${esc(evidence)} ${cv?'<button data-report="acceptance">查看验收证据 →</button>':''}`;
    byId('nsVal').textContent=score(ns.value);
    byId('nsGrade').className='grade '+gradeCls(grade);
    byId('nsGrade').textContent=grade?gradeTxt(grade):'暂无档位';
    byId('gate').className='gate'+(blocked?' off':'');
    byId('gateTxt').textContent=count?`一票否决，发现 ${count} 项严重错误`:blocked?'评测闸门未通过':gate===true?'评测闸门通过，无严重错误':'未记录闸门结论';
    byId('nsNote').textContent=Number.isFinite(ns.raw_value)&&Number.isFinite(severe?.penalty)?
      `三层加权得分 ${ns.raw_value.toFixed(3)} − 严重错误扣分 ${severe.penalty.toFixed(3)} = ${Number.isFinite(ns.value)?ns.value.toFixed(3):'N/A'}`:
      ev.conclusion?.note||'没有记录加权明细';
    byId('weightNote').textContent=phase.label||phase.current||'本次未记录评测阶段';
    let weights='',layers='',tree='';
    for(const [key,meta] of rows){
      const layer=ev.layers?.[key]||{};
      const metrics=list(layer.metrics);
      const available=m=>m.applicable!==false&&m.passed!==null&&Number.isFinite(m.value);
      const v=layer.applicable===false||layer.passed===null||metrics.length&&!metrics.some(available)?null:layer.score;
      const w=phase.weights?.[key]??layer.weight;
      weights+=`<div class="weight ${key}"><span>${meta.name.split(' ')[0]}</span><b>${pct(w)}</b>
        <div class="bar"><i style="width:${width(w)}%"></i></div></div>`;
      let lines='',details='';
      for(const metric of metrics){
        const ok=available(metric),num=ok?metric.value:null;
        const label=esc(metric.name||metric.id);
        const note=esc((!ok&&metric.na_reason)||metric.detail||'未提供说明');
        lines+=`<div class="metric${ok?'':' na'}" title="${note}"><span class="mname">${label}</span>
          <span class="mini"><i style="width:${width(num)}%"></i></span><span class="mval">${score(num)}</span></div>`;
        details+=`<details><summary>${label}　${score(num)} · 指标权重 ${pct(metric.weight)}</summary><p>${note}</p><small>证据来源：${esc(metric.source||'未记录来源')}</small></details>`;
      }
      layers+=`<div class="panel layer ${key}"><div class="layer-name">${meta.name}</div><div class="layer-q">${meta.q}</div>
        <div class="layer-score">${score(v)}</div><span class="layer-weight">阶段权重 ${pct(w)}</span>
        <div class="bar"><i style="width:${width(v)}%"></i></div><div class="metrics">${lines||'本层无指标记录'}</div>
        <p class="score-scope">已评估 ${metrics.filter(available).length}/${metrics.length} 项；按适用指标权重计算。</p></div>`;
      tree+=`<li><div class="lvl2">${meta.name}<span>${score(v)}</span></div>${details}</li>`;
    }
    byId('weights').innerHTML=weights;
    byId('layers').innerHTML=layers;
    byId('tree').innerHTML=`<ul>${tree}</ul>`;
    byId('severe').innerHTML=items.map(x=>`<div class="sev"><span class="tag">${esc(x.code||x.tag||'严重错误')}</span>
      <span class="desc">${esc(x.message||x.detail||x.desc||x.name||x)}</span></div>`).join('')||
      `<div class="sev-empty">${count?`报告记录了 ${count} 项严重错误，未提供明细`:gate===true?'✓ 无严重错误':'未记录严重错误明细'}</div>`;
    byId('veto').className='veto '+(blocked?'on':'off');
    byId('veto').textContent=blocked?'评测闸门未通过，禁止上线。':'评测闸门与逐项验收分开记录。';
    const transition=ev.transition||{};
    const conditions=list(transition.conditions).map(c=>`<li>${esc(c.label)} · ${c.met===true?'已达标':c.met===false?'未达标':'未验证'}</li>`).join('');
    const more=[['evaluate','三层评测明细'],['remediate','评测后处置'],['online-eval','线上评测'],['verification','验证回执'],['usage','模型用量']];
    const summary=online.evaluator_summary||{};
    const results=list(online.evaluator_results);
    const kinds={rule:'规则评估',llm_judge:'模型裁判',small_model:'小模型评估'};
    const groups=Object.entries(kinds).map(([kind,label])=>{
      const members=results.filter(r=>r.kind===kind),scored=members.filter(r=>Number.isFinite(r.score));
      const mean=scored.length?scored.reduce((sum,r)=>sum+r.score,0)/scored.length:null;
      return `<tr><td>${label}</td><td>${esc(summary.by_kind?.[kind]??'未记录')}</td><td>${members.length?members.filter(r=>r.passed!==null&&r.passed!==undefined).length:'未保存明细'}</td><td>${score(mean)}</td></tr>`;
    }).join('');
    const formula=rows.map(([key,meta])=>{
      const metrics=list(ev.layers?.[key]?.metrics).filter(m=>m.applicable!==false&&Number.isFinite(m.value)&&m.weight>0);
      const sum=metrics.reduce((s,m)=>s+m.weight,0);
      return `<p><b>${meta.name}</b>：${metrics.length?metrics.map(m=>`${score(m.value)} × ${pct(m.weight)}`).join(' + ')+`，除以有效权重 ${pct(sum)} = ${score(ev.layers[key].score)}`:'缺少适用指标，未评估'}</p>`;
    }).join('');
    byId('projectExtra').innerHTML=`<div class="kicker">作业二原版评测 · 分数与证据</div>
      <p class="score-explanation">S9 按 evaluation.py 的三层指标、阶段权重及严重错误扣分计算。1.00 表示本次适用指标全部达到上限；缺失指标不按通过计分，也不能代表用户体验已全面验证。</p>
      <details class="score-formula"><summary>查看原版评分公式与每项证据</summary>${formula}<p>逐项检查依据见下方「北极星指标树」，未采集的满意度仍为未评估。</p></details>
      <section class="online-evaluation"><h3>S11 · Agent 评估器结果</h3>
        <p>原版评估包平均分 <b>${score(summary.avg_score)}</b> · 总计 ${esc(summary.total??'未记录')} 次 · 适用 ${esc(summary.applicable??'未记录')} 次 · 不适用 ${esc(summary.na??'未记录')} 次 · 问题 ${esc(summary.bad??'未记录')} 次</p>
        <p>平均分只来自有数值的评估结果。不适用项不计作通过，评估器次数不等于真实模型调用次数。</p>
        <div class="evaluation-scroll"><table><thead><tr><th>评估方式</th><th>执行次数</th><th>适用次数</th><th>原始平均分</th></tr></thead><tbody>${groups}</tbody></table></div>
        ${results.length?`<details><summary>展开每次评估的原始分数与依据</summary>${results.map(r=>`<article class="evaluator-result"><b>${esc(online.evaluator_types?.[r.type]||r.type)} · ${score(r.score)}</b><p>${esc(r.reason)}</p><small>方式：${esc(kinds[r.kind]||r.kind)} · 执行模式：${esc(r.mode)} · 轨迹：${esc(r.case_id)}</small></article>`).join('')}</details>`:'<p>该历史报告未保存逐次评估结果，无法还原各方式的平均分。新运行将保存原始明细；不使用总平均分填充缺失项。</p>'}
      </section>
      <div class="outcomes">
        <article><h3>阶段切换条件</h3>${conditions?`<ul>${conditions}</ul>`:'未记录切换条件'}</article>
        <article><h3>评测后处置</h3><b>${esc(rem.final_action_label||'暂无处置结论')}</b><p>${esc(rem.final_triage?.reason)}</p></article>
        <article><h3>线上评测</h3><b>${online.verdict==='hold'?'禁止上线':online.verdict==='ready'?'就绪':'未做线上评测'}</b>
          <p>${esc(online.regression_gate?.skipped?'回归集为空，无需验证':online.regression_gate?.summary||online.summary)}</p></article>
      </div><div class="reportLinks">${more.map(([key,label])=>`<button data-report="${key}">${label}</button>`).join('')}
      <button id="openDelivery">查看成果 →</button></div>`;
    byId('openDelivery').onclick=()=>frame.openDelivery();
  }
  function choose(s){
    const project=s==='project';
    document.body.classList.toggle('project',project);
    byId('projectExtra').hidden=!project;
    byId('demoToggle').open=!project;
    for(const button of byId('scn').querySelectorAll('button')){
      button.classList.toggle('on',button.dataset.s===s);
      button.setAttribute('aria-pressed',String(button.dataset.s===s));
    }
    if(project)return renderProject();
    byId('source').textContent='演示场景 · 模拟数据，不影响项目报告';
    byId('weightNote').textContent=PHASES[SCENARIOS[s].phase].label;
    render(s);
  }
  document.addEventListener('click',e=>{
    const button=e.target.closest('button');
    if(button?.dataset.s)choose(button.dataset.s);
    if(button?.dataset.report)frame.openReport(button.dataset.report);
  });
  document.querySelector('[data-s=project]').hidden=!run;
  choose(run?'project':'normal');
})();

