/* Names come from the versioned contract, evidence from one output directory. */
const dashboard = (() => {
  const fullReport=!window.frameElement?.flowDesk && new URLSearchParams(location.search).get('view')==='reports';
  let contract={}, runs=[], selection='', report='', current='', step=0;
  let filter='all', cursor=0, timer=null, graphFolded=true;
  const list=v=>Array.isArray(v)?v:[];
  const has=v=>v && Object.keys(v).length>0;
  const text=v=>esc(v==null || v===''?'—':typeof v==='object'?JSON.stringify(v):v);
  const pct=v=>Number.isFinite(v)?`${+(v*100).toFixed(1)}%`:'N/A';
  const tag=(label,color='neutral')=>`<span class="badge ${color}">${text(label)}</span>`;
  const result=v=>v===true?tag('通过','green'):v===false?tag('未通过','red'):tag(v===null?'N/A':'尚未产出');
  const verdict=v=>v==='hold'?tag('禁止上线 · hold','amber'):v==='ready'?tag('就绪 · ready','green'):tag(v);
  const note=msg=>`<p class="vr-note">${text(msg)}</p>`;
  const lines=(items,empty='暂无记录')=>list(items).length?
    `<ol class="vr-items">${items.map(item=>`<li>${text(item)}</li>`).join('')}</ol>`:note(empty);
  const facts=rows=>`<div class="vr-facts">${rows.map(([label,value])=>
    `<span>${esc(label)} <b>${text(value)}</b></span>`).join('')}</div>`;
  const table=(headers,rows,empty='暂无记录')=>rows.length?
    `<div class="vr-scroll"><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(row=>`<tr>${row.map((cell,i)=>`<td data-label="${esc(headers[i]||'')}"><div>${cell}</div></td>`).join('')}</tr>`).join('')}</tbody></table></div>`:note(empty);
  const more=(title,html,open=false)=>`<details ${open?'open':''}><summary>${title}</summary>${html}</details>`;
  const json=v=>`<pre>${esc(JSON.stringify(v,null,2))}</pre>`;
  const act=(id,label)=>`<button class="button small" data-do="${id}">${esc(label)}</button>`;
  const stageBy=key=>contract.stages?.find(s=>s.key===key);
  const stageLabel=key=>{const s=stageBy(key);return s?`${s.id} ${s.short}`:key};
  const missing={evaluate:'尚未运行评测',remediate:'本次运行未产生处置结论','online-eval':'本次运行未做线上评测',
    verification:'本次运行未产出验证回执',acceptance:'本次运行未产出验收断言矩阵',usage:'本次运行未产出模型用量报告'};
  const labels={verification:'节点验证回执',acceptance:'验收断言矩阵',usage:'模型用量',events:'事件回放'};

  function origin(item) {
    if (item.mode==='human') return '人工';
    if (item.model_called===true) return item.model||'已调用模型';
    if (item.mode==='offline') return '离线/规则生成';
    if (item.model_called===false) return '未调用模型';
    return '来源未知';
  }

  function tokens(u={}) {
    const t=u.tokens||u;
    return [t.prompt??t.prompt_tokens,t.completion??t.completion_tokens,t.total??t.total_tokens];
  }
  function unreported(u) {return tokens(u)[2]===0 && u.token_reported_calls===0}

  function receipt(s,r) {
    const row=list(r.pipeline?.stages).find(v=>v.key===s.key);
    const vr=list(r.verification?.stages).find(v=>v.key===s.key);
    return {...vr,...row?.verification,...r.stage_files?.[s.key]?.verification};
  }
  // Command-line runs write task state and reports, but no web stage receipts.
  const usesRunReports=r=>!r.web_pipeline&&r.test.protocol?.product_kind!=='web'&&
    !list(r.pipeline?.stages).length&&!list(r.verification?.stages).length&&
    !Object.values(r.stage_files||{}).some(has)&&!has(r.validation)&&
    (r.events.length||has(r.test)||has(r.state));
  function reportStatus(key,r){
    const check=v=>v===true?'done':v===false?'failed':'';
    const done=v=>v?'done':'';
    switch(key){
      case 'intake':return done(has(r.intake)||r.events.some(e=>e.action==='规格读入'));
      case 'review':return r.review.conclusion==='no-go'?'failed':done(r.review.conclusion);
      case 'decompose':return done(r.task_list?.tasks?.length);
      case 'orchestrate':return done(r.plan.waves?.length);
      case 'execute':return r.state.status||'';
      case 'integrate':return check(r.integration.passed);
      case 'test':return check(r.test.passed);
      case 'output':return check(r.delivery?.passed)||done(r.has_archive);
      default:return '';
    }
  }
  function stageOrder(r){
    const stages=contract.stages.slice();
    if(usesRunReports(r)){
      const integration=r.events.findIndex(e=>e.stage==='integrate');
      const test=r.events.findIndex(e=>e.stage==='test');
      if(integration>=0&&(test===-1||integration<test)){
        const a=stages.findIndex(s=>s.key==='integrate'),b=stages.findIndex(s=>s.key==='test');
        if(a>=0&&b>=0)[stages[a],stages[b]]=[stages[b],stages[a]];
      }
    }
    return stages;
  }
  function statusOf(s,r) {
    if(usesRunReports(r))return reportStatus(s.key,r);
    const node=r.stage_files?.[s.key];
    return node?.status||list(r.pipeline?.stages).find(v=>v.key===s.key)?.status||list(r.verification?.stages).find(v=>v.key===s.key)?.stage_status||'';
  }
  const checkCounts={review:4,decompose:5};
  function planningEvidence(s,r) {
    if(usesRunReports(r))return null;
    const v=receipt(s,r);
    if(s.key==='intake'){
      if(r.validation?.passed===false)return ['校验未通过','bad'];
      if(r.validation?.passed===null)return ['校验 N/A','idle'];
      if(r.validation?.passed!==true)return ['未产出校验','idle'];
    }
    if(checkCounts[s.key]){
      const items=list(v.checks);
      if(items.some(c=>c.passed===false))return ['检查未通过','bad'];
      if(v.passed===true && (items.length<checkCounts[s.key]||items.some(c=>c.passed===undefined)))
        return [items.length?'检查不完整':'缺少逐项检查','idle'];
    }
    return null;
  }
  function stageInfo(s,r) {
    const status=statusOf(s,r);
    if(usesRunReports(r)){
      if(s.key==='review'&&r.review.conclusion==='go-with-risks')return ['有风险','risk'];
      if(s.key==='test'&&status==='failed'&&r.test.checks?.some(c=>c.reason==='unsupported-business-contract'))
        return ['业务待验收','bad'];
      if(s.key==='output'&&!status&&r.status==='failed')return ['未封存','idle'];
      if(['success','done'].includes(status))return [s.key==='intake'?'已读入':'已完成','ok'];
      if(status==='paused')return ['已暂停','active'];
    }
    const evidence=planningEvidence(s,r);
    if(evidence && (evidence[1]==='bad'||['done','success'].includes(status)||(s.key==='intake'&&r.validation?.passed===null)))return evidence;
    if(s.key==='intake'&&r.validation?.passed===true&&!status)return ['校验通过','ok'];
    const v=receipt(s,r);
    if (list(v.checks).some(c=>c.passed===false)) return ['检查未通过','bad'];
    if (v.passed===null&&v.status!=='unverified') return ['验证 N/A','idle'];
    if (!status) return [(isActive()||isPaused())&&r.web_pipeline?'待执行':'尚未执行','idle'];
    if (r.status==='paused'&&['running','awaiting_review'].includes(status)) return ['已暂停','active'];
    if (status==='awaiting_review') return ['待审查','active'];
    if (s.key==='test' && canReview(r)) return ['待审查','active'];
    if (status==='rejected') return ['已驳回','bad'];
    if (!['done','success'].includes(status)) return [statusLabels[status]||status,
      ['failed','rejected'].includes(status)?'bad':status==='running'?'active':'idle'];
    if (v.verification_status==='unverified'||v.status==='unverified') return ['无验证回执','idle'];
    if (v.passed===false) return ['验证未通过','warn'];
    if (v.passed===true) return ['验证通过','ok'];
    return ['无验证回执','idle'];
  }
  function stageWarning(s,r) {
    return !statusOf(s,r)?'':s.key==='evaluate'&&severe(r.evaluation).blocked?'一票否决':
      (s.key==='remediate'&&r.remediation?.verdict==='hold')||(s.key==='online-eval'&&r.online?.verdict==='hold')?'禁止上线':'';
  }
  function stageMarker(s,r) {
    const [status,kind]=stageInfo(s,r);
    const warning=stageWarning(s,r);
    const caption=esc([s.id,s.name,status,warning].filter(Boolean).join(' · '));
    return `<button type="button" class="vr-node ${kind}" data-stage="${esc(s.key)}" aria-expanded="${selection===s.key}" aria-controls="stageDetail" aria-label="${caption}">
      <span class="vr-dot">${esc(s.id)}</span><strong>${esc(s.short)}</strong>
      ${warning||['bad','warn','active'].includes(kind)||statusOf(s,r)==='skipped'||(kind==='idle'&&!!statusOf(s,r))? `<small class="${warning?'vr-warning':''}">${esc(warning||status)}</small>`:''}</button>`;
  }

  // The web tester defines this order before the first report is written.
  const webChecks=['unit-test','run-project','business-acceptance','clean-env-verify'];
  function testSteps(r) {
    const checks=list(r.test.checks);
    const protocol=list(r.test.protocol?.steps);
    const expected=protocol.length?protocol:r.web_pipeline&&!checks.length?webChecks:[];
    const names=[...new Set([...expected,...checks.map(c=>c.name)])];
    const stage=stageBy('test');
    const stageStatus=stage && statusOf(stage,r);
    const missingStatus=stageStatus==='skipped'?'已跳过':
      has(r.test)||['done','success','failed'].includes(stageStatus)?'未记录':'待执行';
    return names.map(name=>{
      const check=checks.find(c=>c.name===name);
      const label=artifactCheckLabel(check||{name});
      const status=check?artifactCheckState(check).label:missingStatus;
      const kind=status==='通过'?'ok':status==='未通过'?'bad':'idle';
      const hint={
        'unit-test':'运行 test_*.py 中的自动化用例，检查断言和错误输出。',
        'run-project':r.web_pipeline?'启动本地服务并请求首页，检查是否返回 HTTP 200。':'按项目入口命令运行，核对退出码和输出。',
        'business-acceptance':'按规格核对实际行为，查看验收证据和未通过的项目。',
        'clean-env-verify':'把项目复制到独立临时目录，重新运行测试，检查是否依赖原工作目录。'
      }[name];
      return {name,label,status,kind,hint,check};
    });
  }
  function checkDetails(item,r) {
    const c=item.check;
    const hint=item.hint?note(item.hint):'';
    if(!c)return hint;
    const breakdown=quality.checkBreakdown(r.test,c);
    const raw=`<pre>${text(artifactCheckOutput(c))}</pre>`;
    return hint+breakdown+(breakdown?more('查看命令与原始输出',raw):raw);
  }
  function taskLink(r,t) {
    if(!fullReport)return taskBoard.inspector(r,t);
    if(!['test-engineer','qa'].includes(t.role))return '';
    const items=testSteps(r);
    if(!items.length)return '';
    const count=quality.testCount(items.find(item=>item.name==='unit-test')?.check);
    return `<button type="button" data-jump-tests>${icon('shield')}查看 ${esc(r.web_pipeline&&stageBy('test')?stageLabel('test'):'测试流程')} · ${items.length} 项检查${count==null?'':' · '+count+' 条用例'}</button>`;
  }

  function flowStage(s,r) {
    const [status,kind]=stageInfo(s,r);
    const warning=stageWarning(s,r)||(s.key==='output'&&r.acceptance?.verdict==='hold'?'验收暂缓':
      s.key==='remediate'&&r.remediation?.final_action==='block'?'已阻断':'');
    const failed=({test:r.test,integrate:r.integration,output:r.delivery})[s.key]?.passed===false;
    const label=failed?'未通过':warning||(kind==='ok'&&['evaluate','remediate','online-eval'].includes(s.key)?'已完成':status);
    return `<button type="button" data-flow-stage="${esc(s.key)}" class="flow-stage ${failed?'bad':warning?'warn':kind}"
        title="查看${esc(s.name)}详情" aria-controls="stageDetail">
      <span>${esc(s.id)}</span><strong>${esc(s.short)}</strong><small>${esc(label)}</small></button>`;
  }

  function phaseCards(v,button) {
    const current=quality.currentPhase(v);
    const t=v?.transition;
    const cards=quality.phases.map((p,i)=>{
      const active=p.id===current;
      const progress=active && t?.consecutive_achieved!=null?
        ` · 连续达标 ${text(t.consecutive_achieved)}/${text(t.consecutive_required??p.streak)}`:'';
      return button(`<span class="phase-index">阶段${'一二三'[i]}${active?' · 本次评测':''}</span>
        <strong>${p.name}</strong><small>侧重${p.focus}${progress}</small>`,
        ()=>quality.phaseDetail(v,p),active?'is-current':'',`data-phase="${p.id}"`);
    }).join('');
    const scores=Object.entries(quality.layers).map(([key,title])=>{
      const layer=v?.layers?.[key];
      return `<span>${title} <b>${layer?pct(layerScore(layer)):'—'}</b></span>`;
    }).join('');
    const info=severe(v).blocked?tag('一票否决','red'):t?.can_switch===true?tag('已满足切换条件','green'):
      current?'点击阶段查看权重与切换条件':'阶段规则预览，评测后标出当前阶段';
    return `<div class="flow-chain phase-chain">${cards}</div><div class="flow-scores">${scores}<span>${info}</span></div>`;
  }

  function planningRows(r,row) {
    const spec=has(r.intake)?r.intake:r.spec_data||{}, validation=r.validation||{}, reviewData=r.review;
    const data=r.task_list||{}, coverage=data.coverage||{}, tasks=list(data.tasks);
    const p=r.plan, waves=list(p.waves), path=list(p.critical_path);
    const runtime=r.tasks.map(taskInfo);
    const pending=key=>statusOf(stageBy(key),r)==='skipped'?'已跳过':
      ['done','success','failed','rejected'].includes(statusOf(stageBy(key),r))?'未记录':'待执行';
    const count=(items,key,unit='项')=>Array.isArray(items)?items.length+' '+unit:pending(key);
    const chain=(key,items,extra='')=>row(key,button=>`<div class="flow-chain">${items.map(([name,title,value,render,kind])=>
      button(`<strong>${text(title)}</strong><small>${text(value)}</small>`,render,kind,'',name)).join('')}${extra}</div>`);
    const taskLabel=t=>text(t.task_id)+' · '+text(taskCardTitle(t));
    const roles=new Map();
    for(const t of tasks){
      if(!roles.has(t.role))roles.set(t.role,[]);
      roles.get(t.role).push(t);
    }
    const dag=Object.entries(p.dag||{}), edges=dag.length?dag.reduce((n,[,ids])=>n+list(ids).length,0):p.edges?.length;
    const duration=p.schedule?.total_duration??p.metrics?.total_duration;
    const done=runtime.filter(t=>t.status==='done').length;
    const verified=runtime.filter(t=>t.verify?.passed===true).length;
    const failed=runtime.some(t=>t.verify?.passed===false);
    const outputs=t=>list(r.results[t.task_id]?.outputs);
    const toggle=r.tasks.length?`<button type="button" class="flow-node flow-toggle" data-toggle-graph
      aria-controls="taskGraph inspector" aria-expanded="${!graphFolded}">
      <strong>${graphFolded?'展开':'收起'}任务依赖图</strong><small>${waves.length?'按波次查看':'依赖预览'} · ${r.tasks.length} 个任务</small></button>`:'';
    const planning=[
      chain('intake',[
        ['spec','规格概览',spec.spec_id||pending('intake'),()=>has(spec)?
          `<strong>${text(spec.title)}</strong><p>${text(spec.goal)}</p>`:note('尚未读入规格。')],
        ['requirements','需求清单',count(spec.requirements,'intake','条'),()=>requirementList(spec)],
        ['acceptance','验收标准',count(spec.acceptance,'intake','条'),()=>lines(spec.acceptance,'尚未记录验收标准。')],
        ['validation','模板校验',validation.passed===true?'通过':validation.passed===false?'未通过':
          validation.passed===null?'N/A':pending('intake'),()=>intake(r),validation.passed===false?'bad':validation.passed?'ok':'']
      ]),
      chain('review',[
        ['scores','维度评分',Number.isFinite(reviewData.scores?.overall)?'综合 '+pct(reviewData.scores.overall):pending('review'),
          ()=>radar(reviewData.scores)],
        ['findings','问题清单',count(reviewData.findings,'review'),()=>reviewFindings(reviewData),
          list(reviewData.findings).some(f=>f.severity==='blocker')?'bad':reviewData.findings?.length?'warn':''],
        ['conclusion','评审结论',reviewLabel(reviewData,r)||reviewData.conclusion||pending('review'),()=>review(r),
          reviewBlocked(r)?'bad':({go:'ok','go-with-risks':'warn','no-go':'bad'})[reviewData.conclusion]]
      ]),
      chain('decompose',[
        ['tasks','任务拆分',count(data.tasks,'decompose'),()=>table(['任务','工作内容','预期产物'],
          tasks.map(t=>[taskLabel(t),text(t.description),text(list(t.outputs).join('、'))]),'尚未生成任务清单。')],
        ['roles','角色分工',tasks.length?roles.size+' 个角色':pending('decompose'),()=>table(['角色','负责的任务'],
          [...roles].map(([role,assigned])=>[text(roleLabels[role]||role),assigned.map(taskLabel).join('、')]),'尚未分配角色。')],
        ['coverage','需求覆盖',Number.isFinite(coverage.coverage_ratio)?pct(coverage.coverage_ratio):pending('decompose'),
          ()=>coverageWarnings(coverage)+coverageMatrix(coverage),coverage.coverage_ratio===1?'ok':coverage.coverage_ratio<1?'warn':'']
      ]),
      chain('orchestrate',[
        ['dag','前置依赖',edges==null?pending('orchestrate'):edges+' 条',()=>dag.length?
          table(['任务','前置任务'],dag.map(([id,deps])=>[text(id),text(list(deps).join('、')||'无')])):
          table(['前置任务','后续任务'],list(p.edges).map(e=>[text(e.from),text(e.to)]),'尚未生成正式依赖关系。')],
        ['waves','执行波次',waves.length?waves.length+' 个波次':pending('orchestrate'),()=>
          table(['波次','同批任务','并行数'],waves.map((ids,i)=>[String(i+1),text(ids.join('、')),String(ids.length)]),'尚未编排执行波次。')],
        ['path','关键路径',count(p.critical_path,'orchestrate','个任务'),()=>path.length?
          `<div class="vr-critical">${text(path.join(' → '))}</div>`:note('尚未计算关键路径。')],
        ['schedule','工期排程',duration==null?pending('orchestrate'):'总工期 '+duration,()=>scheduleTable(p.schedule||{})]
      ],toggle)
    ].join('');
    const execution=chain('execute',[
        ['progress','执行进度',runtime.length?'已完成 '+done+' / '+runtime.length:pending('execute'),()=>execute(r),
          runtime.length&&done===runtime.length?'ok':runtime.some(t=>t.status==='failed')?'bad':''],
        ['outputs','任务产物',has(r.results)?runtime.reduce((n,t)=>n+outputs(t).length,0)+' 个文件':pending('execute'),
          ()=>table(['任务','计划产物','执行结果中的产物'],r.tasks.map(t=>[taskLabel(t),text(list(t.outputs).join('、')),
            outputFiles(r,outputs(t))]),'任务执行后显示产物。')],
        ['verify','产物验证',runtime.some(t=>has(t.verify))?verified+' / '+runtime.length+' 通过':pending('execute'),
          ()=>table(['任务','验证结果','检查明细'],runtime.map(t=>[taskLabel(t),result(t.verify?.passed),
            t.verify?.checks?.length?checks(t.verify):text(t.verify?.detail)]),'任务执行后显示验证结果。'),
          failed?'bad':runtime.length&&verified===runtime.length?'ok':'']
    ]);
    return {planning,execution};
  }

  function showTask(task) {
    if(!fullReport)taskBoard.render(state.run,task);
  }

  function renderGraphFlow(r) {
    if(!fullReport){
      $('.graph-label').textContent='任务依赖图';
      taskBoard.render(r);
      return;
    }
    const planning=$('#planningFlow'), execution=$('#executionFlow'), root=$('#graphFlow');
    const web=r?.web_pipeline && !state.edit && !!stageBy('test');
    const items=(web||r?.tasks.length) && !state.edit?testSteps(r):[];
    const compact=web&&(!r.tasks.length||graphFolded);
    $('#graphView').classList.toggle('flow-compact',!!compact);
    $('.graph-label').textContent=web?(r.plan.waves?.length?'任务依赖图':'任务依赖预览'):'分解步骤与依赖';
    planning.hidden=execution.hidden=!web;
    root.hidden=!items.length;
    if(!web){planning.replaceChildren();execution.replaceChildren()}
    if(root.hidden){root.replaceChildren();return}
    const panels=new Map();
    function row(key,build){
      const id=key==='test'?'flowCheckDetail':'flow-'+key;
      const label=web?flowStage(stageBy(key),r):'<strong>自动化测试</strong>';
      let number=0;
      const button=(body,render,kind='',attrs='',name=number++)=>{
        const index=key+'-'+encodeURIComponent(name);
        panels.set(index,render);
        return `<button type="button" class="flow-node ${kind}" data-flow-item="${index}" ${attrs}
          aria-controls="${id}" aria-expanded="false">${body}</button>`;
      };
      return `<div class="flow-row">${label}<div class="flow-content">${build(button)}
        <div id="${id}" class="flow-detail vr-body" hidden></div></div></div>`;
    }
    if(web){
      const rows=planningRows(r,row);
      mountFlow(planning,'执行全流程',rows.planning,panels);
      mountFlow(execution,'',rows.execution,panels);
    }
    const checks=row('test',button=>`<div class="flow-chain">${items.map((item,i)=>{
      const extra=quality.checkSummary(item.check);
      return button(`<strong>${text(item.label)}</strong><small>${text(item.status)}${extra?' · '+text(extra):''}</small>`,
        ()=>`<strong>${text(item.label)}${item.check?.exit_code!=null?' · 退出码 '+text(item.check.exit_code):''}</strong>${checkDetails(item,r)}`,
        item.kind,`data-flow-check="${i}"`,item.name);
    }).join('')}</div>`);
    const sections=[checks];
    if(web){
      const integration=r.integration, delivery=r.delivery, coverage=r.acceptance?.coverage;
      const count=arr=>Array.isArray(arr)?arr.length:'—';
      sections.push(row('integrate',button=>button(`<strong>产物合并</strong>
        <span>已复制 ${count(integration.copied)}　缺失 ${count(integration.missing)}　冲突 ${count(integration.conflicts)}</span>
        <span>接口检查 ${count(integration.interface_checks)} 项</span>`,
        ()=>has(integration)?integrate(r):note('执行后可查看文件清单和接口检查结果。'),'flow-line')));
      sections.push(row('output',button=>{
        const recorded=list(delivery?.checks);
        const cold=recorded.length?recorded.map(c=>{
          const status=artifactCheckState(c).label;
          return button(`<strong>${text(quality.checkLabel(c))}</strong><small>${status}</small>`,
            ()=>`<pre>${text(artifactCheckOutput(c))}</pre>`,status==='通过'?'ok':status==='未通过'?'bad':'idle','',c.name);
        }).join(''):button('<strong>冷启动复验</strong><small>单元复测与入口检查</small>',
          ()=>note('封存后在独立目录验证交付文件，报告生成后展示实际复验项目。'));
        const matrix=button(`<strong>验收矩阵</strong><small>${coverage?
          text(coverage.passed)+' / '+text(coverage.acceptance_total)+' 通过'+(r.acceptance.verdict==='hold'?' · 暂缓':''):'等待报告'}</small>`,
          ()=>coverage?acceptance(r):note('尚未生成验收矩阵。'),r.acceptance?.verdict==='hold'?'warn':'','','matrix');
        return `<div class="flow-chain">${cold}${matrix}</div>`;
      }));
    }
    if(web){
      sections.push(row('evaluate',button=>phaseCards(r.evaluation,button)));
      sections.push(row('remediate',button=>{
        const path=quality.remediationPath(r.remediation);
        const route=path.length?path:['分诊','按需返工','复评','放行或阻断'];
        const status=path.length?(r.remediation.verdict==='planned'?'仅计划':'本次处置'):'处置规则';
        return button(`<strong>${status}</strong><span>${route.map(text).join('　→　')}</span>`,
          ()=>remediate(r),'flow-line');
      }));
      sections.push(row('online-eval',button=>{
        const o=r.online,flow=list(o?.flow);
        const labels=quality.onlineSteps,values=quality.onlineFacts(o,r.attribution);
        const keys=flow.length?flow:Object.keys(labels);
        return `<div class="flow-chain online-chain">${keys.map((key,i)=>button(
          `<strong>${text(labels[key]||key)}</strong><small>${flow.length?text(values[key]):'—'}</small>`,
          ()=>flow.length?online(r,i):note('当前为线上评测步骤预览，尚未记录数据。'),
          key==='regression-gate'&&o?.regression_gate?.passed===false?'bad':'',`data-online-step="${i}"`,key)).join('')}</div>`;
      }));
    }
    mountFlow(root,web?'':'测试与评测',sections.join(''),panels);
  }

  function mountFlow(root,title,rows,panels) {
    const heading=title?`<div class="flow-heading"><h3>${title}</h3><span>点击各项查看明细</span></div>`:'';
    const content=heading+rows;
    const sameRun=root.dataset.run===current;
    const opened=sameRun?$$('[data-flow-item][aria-expanded=true]',root).map(b=>b.dataset.flowItem):[];
    if(!sameRun || root._content!==content || !root.firstChild){
      root.innerHTML=content;
      root._content=content;
      root.dataset.run=current;
    }
    function select(button,open) {
      const container=button.closest('.flow-content');
      const detail=$('.flow-detail',container);
      $$('[data-flow-item]',container).forEach(b=>b.setAttribute('aria-expanded',b===button&&open));
      detail.hidden=!open;
      const html=open?panels.get(button.dataset.flowItem)():'';
      if(detail._content!==html){detail.innerHTML=html;detail._content=html}
    }
    for(const index of opened){
      const button=root.querySelector(`[data-flow-item="${index}"]`);
      if(button)select(button,true);
    }
    root.onclick=e=>{
      const button=e.target.closest('button');
      if(!button)return;
      const {flowStage,flowItem}=button.dataset;
      if(button.hasAttribute('data-toggle-graph')){
        graphFolded=!graphFolded;
        renderGraph();
        $('[data-toggle-graph]',root).focus({preventScroll:true});
      }else if(flowStage){
        showStage(flowStage);
        $('#stageDetail').scrollIntoView({block:'start'});
      }else if(flowItem!=null){
        select(button,button.getAttribute('aria-expanded')!=='true');
      }
    };
  }

  function reportButtons(r) {
    const v=r.verification,a=r.acceptance,u=has(r.usage)?r.usage:r.pipeline?.usage;
    const called=Object.values(r.results||{}).filter(t=>t.model_called===true).length;
    const summary=[
      ['verification','shield',has(v)?`${v.verified_count??'—'} 有回执 · ${v.na_count??'—'} N/A`:missing.verification,v?.all_passed===false],
      ['acceptance','layers',has(a)?`${a.coverage?.passed??'—'}/${a.coverage?.acceptance_total??'—'} 通过 · ${a.verdict==='hold'?'禁止上线':a.verdict||'待定'}`:missing.acceptance,a?.verdict==='hold'],
      ['usage','sparkles',has(u)?`${u.calls??'—'} 次调用 · ${modelFallback(r)?'已用模板':unreported(u)?'未返回 usage':(tokens(u)[2]??'—')+' token'}`:called?`${called} 个任务已调用模型 · 待汇总`:missing.usage],
      ['events','activity',r.events.length?`${r.events.length} 条记录 · 按阶段回放`:'本次运行没有事件记录']
    ];
    return summary.map(([key,ic,summary,warn])=>
      `<button class="vr-card" data-report="${key}" aria-expanded="${report===key}" aria-controls="reportDetail">
      ${icon(ic)}<span><strong>${labels[key]}</strong><small class="${warn?'amber':''}">${esc(summary)}</small></span>${icon('chevron')}</button>`).join('');
  }

  function renderStages() {
    const r=state.run,key=r.run_folder||r.id||r.title;
    if (key!==current) {
      current=key; selection=report=''; step=0; stopReplay(); filter='all'; cursor=0; graphFolded=true;
    }
    const root=$('#pipeline');
    $('#runReports').hidden=!fullReport;
    if (!contract.stages?.length) {
      root.innerHTML=note('无法读取可视化组-阶段命名契约.json，请检查本地服务与契约文件。');
      $('#reportButtons').innerHTML='';
      $('#stageDetail').hidden=true;
      return;
    }
    if(!fullReport){
      root.classList.add('pipeline');
      const fromReports=usesRunReports(r);
      root.innerHTML=stageOrder(r).map((s,i)=>{
        const [label,kind]=stageInfo(s,r);
        const raw=statusOf(s,r);
        const tone=kind==='risk'?'risk':['bad','warn'].includes(kind)?'failed':kind==='active'?'running':
          ['done','success'].includes(raw)||kind==='ok'?'done':'pending';
        const symbol={done:'check',running:'activity',failed:'alert',risk:'alert'}[tone];
        return `<button class="stage ${tone}" data-stage="${esc(s.key)}" aria-expanded="${selection===s.key}"
          aria-controls="stageDetail" title="${esc(s.name+' · '+label)}">
          <span class="stage-icon">${symbol?icon(symbol):esc(fromReports?i+1:s.id.slice(1))}</span>
          <span class="stage-name"><small>${esc(s.id)}</small>${esc(s.short)}</span>${fromReports?'<small>'+esc(label)+'</small>':''}</button>`;
      }).join('');
      renderDetails();
      return;
    }
    const progress=contract.stages.filter(s=>['done','success'].includes(statusOf(s,r))).length;
    const skipped=contract.stages.filter(s=>statusOf(s,r)==='skipped').length;
    const folder=r.run_folder;
    const archiveList=[...new Set([folder,...runs].filter(Boolean))];
    const status=r.pipeline?.passed===true&&progress+skipped===contract.total_stages?tag('流程完成','green'):r.pipeline?.passed===false?
      tag('流程未通过','red'):isPaused()?tag('已暂停','amber'):isActive()?tag('运行中','blue'):'';
    root.innerHTML=`<div class="vr-head"><div><h2>执行流水线</h2><b>${progress+skipped} / ${contract.total_stages}</b>${status}
      ${skipped?tag(`含跳过 ${skipped} 个阶段`,'amber'):''}
      ${r.demo?tag('演示场景','amber'):r.state?.mode==='offline'?tag('离线/规则生成'):''}</div>
      <div class="vr-source"><label for="runFolder">运行目录</label><select id="runFolder" ${isActive()||isPaused()||state.busy?'disabled':''}>
      ${folder?'':'<option value="">当前记录</option>'}${archiveList.map(id=>`<option value="${esc(id)}" ${id===folder?'selected':''}>${esc(id)}</option>`).join('')}</select>
      <button class="icon-button" data-do="refresh" aria-label="重新读取运行目录" title="重新读取运行目录">${icon('refresh')}</button></div></div>
      <div class="vr-track" role="group" aria-label="阶段进度">${contract.stages.map(s=>stageMarker(s,r)).join('')}</div>`;
    $('#reportButtons').innerHTML=reportButtons(r);
    $('#runFolder').onchange=e=>loadArchive(e.target.value).catch(reportError);
    renderDetails();
  }

  function issues(items) {
    const levels={blocker:['阻断','red'],warning:['警告','amber'],info:['提示','blue']};
    return list(items).map(item=>{
      const [label,tone]=levels[item.severity]||[item.severity||'问题','neutral'];
      return `<div class="vr-issue ${tone}">${tag(label,tone)}
        <span>${text(item.message??item)} <small>${text([item.code,item.ref].filter(Boolean).join(' · ')||'')}</small></span></div>`;
    }).join('');
  }

  function requirementList(spec) {
    const rows=list(spec.requirements);
    return rows.length?'<ol class="vr-items vr-requirements">'+rows.map(row=>'<li>'+requirementLine(row)+'</li>').join('')+'</ol>':note('尚未记录需求。');
  }
  function intake(r) {
    const spec=r.intake||{}, v=r.validation;
    const info=has(spec)?facts([['规格编号',spec.spec_id],['标题',spec.title],
      ['需求',spec.requirements?.length],['验收标准',spec.acceptance?.length]])+
      more('需求清单与逐条验收标准',requirementList(spec)):'';
    if(usesRunReports(r))return info||note('尚未记录输入规格。');
    if(!has(v))return note('本次运行未产出 S1 模板校验结果')+info;
    const blockers=list(v.blockers).map(x=>typeof x==='string'?{message:x}:x);
    const rest=list(v.findings).filter(x=>!blockers.some(b=>b.message===x.message&&b.ref===x.ref));
    return `<div class="vr-row"><b>模板校验</b> ${result(v.passed)}
      <small>模板版本 ${text(v.schema_version)}</small></div>`+
      issues(blockers.map(x=>({...x,severity:'blocker'})))+issues(rest)+info;
  }

  function checks(v,expected=0) {
    const items=list(v.checks);
    if(!items.length)return note('本次运行尚未产出逐项检查结果');
    const missing=items.length<expected?note(`本次仅产出 ${items.length} / ${expected} 项检查结果`):'';
    return missing+`<ul class="vr-checks">`+items.map(c=>{
      const [mark,tone]=c.passed===true?['✓','ok']:c.passed===false?['✗','bad']:
        [c.passed===null?'N/A':'尚未产出','idle'];
      return `<li class="${tone}"><b aria-label="${c.passed===true?'通过':c.passed===false?'未通过':mark}">${mark}</b>
        <strong>${text(c.name)}</strong><span>${text(c.detail)}</span></li>`;
    }).join('')+'</ul>';
  }
  function reviewBlocked(r) {
    const v=receipt(stageBy('review'),r);
    return v.passed===false||list(v.checks).some(c=>c.passed===false);
  }
  const reviewLabel=(v,r)=>v.conclusion==='go'&&reviewBlocked(r)?'检查未通过':
    ({'go':'可进入分解','no-go':'评审未通过','go-with-risks':'有风险'})[v.conclusion];
  function reviewFindings(v) {
    const groups={gaps:'缺口',risks:'风险',ambiguities:'歧义',non_acceptable:'不可接受项',suggestions:'建议'};
    return (issues(v.findings)||note(Array.isArray(v.findings)?'未发现评审问题':'问题清单尚未产出'))+
      Object.entries(groups).map(([key,title])=>list(v[key]).length?`<h4>${title}</h4>`+lines(v[key]):'').join('');
  }
  function review(r) {
    const v=r.review||{}, doc=r.documents?.review;
    const tones={'go':'green','no-go':'red','go-with-risks':'amber'};
    const label=reviewLabel(v,r);
    const header=`<div class="vr-row"><b>评审结论</b> ${tag(label?label+' · '+v.conclusion:v.conclusion||'尚未产出',reviewBlocked(r)?'red':tones[v.conclusion])}
      <small>${esc([v.reviewer,v.mode,v.model_called===true?v.model||'已调用模型':v.model_called===false?'未调用模型':'',v.checked_at].filter(Boolean).join(' · '))}</small></div>`;
    if(doc)return (has(v)?header:'')+reportMarkdown(doc);
    if(!has(v))return note('规格评审报告尚未产出');
    return header+(v.summary?reportMarkdown(v.summary):'')+radar(v.scores)+reviewFindings(v)+
      (v.requirement_ids?facts([['需求编号',list(v.requirement_ids).join('、')]]):'');
  }

  function coverageMatrix(coverage) {
    return table(['需求编号','覆盖任务'],Object.entries(coverage.requirements||{}).map(([ref,ids])=>[text(ref),
      list(ids).length?list(ids).map(id=>tag(id,'blue')).join(' '):tag('未覆盖','red')]),'覆盖矩阵尚未产出');
  }
  function coverageWarnings(coverage) {
    const entries=Object.entries(coverage.requirements||{});
    const uncovered=[...new Set([...list(coverage.uncovered),...entries.filter(([,ids])=>!list(ids).length).map(([ref])=>ref)])];
    const orphans=list(coverage.orphan_tasks);
    const warning=(label,ids)=>ids.length?`<p class="vr-alert">${label} · ${text(ids.join('、'))}</p>`:'';
    return warning('未覆盖需求',uncovered)+warning('孤立任务',orphans);
  }
  function decompose(r) {
    const data=r.task_list||{},coverage=data.coverage||{},tasks=list(data.tasks),doc=r.documents?.decompose;
    const head=taskEditAction(r)+(has(data)?facts([['规格',data.spec_id],['来源',data.source],['任务数',data.task_count??data.tasks?.length],
      ['覆盖率',Number.isFinite(coverage.coverage_ratio)?pct(coverage.coverage_ratio):'尚未产出']]):'')+coverageWarnings(coverage);
    if(!has(data)&&!doc)return head+note('本次运行尚未产出任务清单');
    const rows=tasks.map(t=>[text(t.task_id),text(roleLabels[t.role]||t.role),text(t.phase),
      text(list(t.outputs).join('、')),text(t.depends_on?.join('、')||'无'),text(t.estimate),
      more('任务详情',`<p>${text(t.description)}</p><b>需求编号</b> ${text(t.spec_ref)}
        <p><b>子步骤</b></p>${lines(t.subtasks,'未单独拆分')}<b>验收标准</b>${lines(t.acceptance,'尚未产出')}`)]);
    const body=`<h3>需求覆盖矩阵</h3>`+coverageMatrix(coverage)+'<h3>任务表</h3>'+
      table(['任务','角色','WBS 阶段','产出','依赖','工作量','说明'],rows,'任务表尚未产出');
    // Some upstream Markdown tables contain a serialized requirement object.
    // Render its text as a normal escaped cell, retaining the author's other columns.
    return head+(doc?reportMarkdown(doc,requirementCell):body);
  }
  function requirementCell(cell) {
    if(!cell.startsWith('{'))return cell;
    try {
      const req=JSON.parse(cell);
      if((req.id||req.requirement_id)&&typeof (req.text??req.description)==='string')return req.text??req.description;
    } catch { /* Plain text that starts with a brace. */ }
    return cell;
  }
  function radar(scores) {
    const names={completeness:'完整性',traceability:'可追溯性',testability:'可测试性',overall:'综合'};
    const pairs=Object.entries(scores||{});
    if (!pairs.length) return note('未提供评分');
    const points=scale=>pairs.map(([,v],i)=>{
      const angle=i*Math.PI*2/pairs.length;
      const length=65*(scale??Math.max(0,Math.min(1,v)));
      return `${85+Math.sin(angle)*length},${85-Math.cos(angle)*length}`;
    }).join(' ');
    const svg=pairs.length>=3 && pairs.every(([,v])=>Number.isFinite(v))?
      `<svg viewBox="0 0 170 170" width="158" role="img" aria-label="各维度评分雷达图">
       ${[1,.75,.5,.25].map(n=>`<polygon points="${points(n)}" stroke="#ced9ee" fill="none"/>`).join('')}
       <polygon points="${points()}" stroke="#475bea" fill="#5365ea33" stroke-width="2"/>
       ${points(1.19).split(' ').map((p,i)=>`<text x="${p.split(',')[0]}" y="${+p.split(',')[1]+4}" text-anchor="middle" font-size="12">${i+1}</text>`).join('')}</svg>`:'';
    return `<div class="vr-radar">${svg}<div>${pairs.map(([k,v],i)=>
      `<p>${i+1}　${text(names[k]||k)}　<b>${pct(v)}</b></p>`).join('')}</div></div>`;
  }
  function scheduleTable(schedule={}) {
    return table(['任务','阶段','工期','最早开始 ES','最早结束 EF','最晚开始 LS','最晚结束 LF','浮动时间'],
      Object.entries(schedule.tasks||{}).map(([key,t])=>{
        const id=t.task_id||key;
        return [list(schedule.critical_tasks).includes(id)?tag(id,'red'):text(id),
          ...[t.phase,t.duration,t.es,t.ef,t.ls,t.lf,t.slack].map(text)];
      }),'CPM 明细尚未产出');
  }
  function plan(r) {
    const p=r.plan||{},m=p.metrics||{},waves=list(p.waves),path=list(p.critical_path);
    const coords=new Map(),height=60+Math.max(1,...waves.map(w=>w.length))*58;
    const edges=has(p.dag)?Object.entries(p.dag).flatMap(([to,deps])=>list(deps).map(from=>({from,to}))):list(p.edges);
    waves.forEach((wave,i)=>wave.forEach((id,j)=>coords.set(id,[i*152+68,height/2+14+(j-(wave.length-1)/2)*58])));
    const graph=`<div class="vr-scroll"><svg width="${waves.length*152}" height="${height}" role="img" aria-label="任务依赖 DAG">
      ${waves.map((_,i)=>`<text x="${i*152+68}" y="24" text-anchor="middle">波次 ${i+1}</text>`).join('')}
      ${edges.map(({from,to})=>{
        if (!coords.has(from)||!coords.has(to)) return '';
        const [x,y]=coords.get(from),[u,v]=coords.get(to);
        const color=path.includes(from)&&path[path.indexOf(from)+1]===to?'#d65352':'#a6b6cf';
        return `<path d="M${x+44},${y} C${x+79},${y} ${u-82},${v} ${u-48},${v}" stroke="${color}" fill="none"/>
          <path d="M${u-44},${v} l-7,-4 v8z" fill="${color}"/>`;
      }).join('')}
      ${[...coords].map(([id,[x,y]])=>`<rect x="${x-44}" y="${y-17}" width="88" height="34" rx="7" fill="#fff"
        stroke="${path.includes(id)?'#d65352':'#9fadea'}"/><text x="${x}" y="${y+5}" text-anchor="middle">${text(id)}</text>`).join('')}</svg></div>`;
    const schedule=p.schedule||{};
    const phases=Array.isArray(p.phases)?p.phases:Object.entries(p.phases||{}).map(([name,tasks])=>({name,tasks}));
    const dagRows=Object.entries(p.dag||{}).map(([id,deps])=>[text(id),text(list(deps).join('、')||'无')]);
    const groups=phases.map(phase=>`<div><b>${text(phase.name)}</b><span>${text(list(phase.tasks).join('、'))}</span></div>`).join('');
    const doc=r.documents?.orchestrate;
    return taskEditAction(r)+facts([['计划版本',p.plan_version],['任务数',m.task_count??p.tasks?.length],
      ['波次',m.wave_count??p.waves?.length],['最大并行',m.max_parallel],['并行收益',m.parallel_gain],
      ['WBS 阶段',m.phase_count??p.phases?.length],['总工期',schedule.total_duration??m.total_duration]])+
      `<h3>任务依赖与波次</h3><div class="vr-critical">关键路径　${text(path.join(' → ')||'尚未产出')}</div>`+
      (waves.length?graph:note('波次尚未产出'))+
      (dagRows.length?more('依赖关系',table(['任务','前置任务'],dagRows),!waves.length):'')+
      `<h3>WBS 阶段</h3>`+(groups?`<div class="vr-phases">${groups}</div>`:note('WBS 阶段尚未产出'))+
      `<h3>关键路径法排程 · CPM</h3>`+scheduleTable(schedule)+
      (doc?more('编排计划原文',reportMarkdown(doc)):'');
  }
  function outputFiles(r,paths) {
    return list(paths).map(path=>{
      const action=artifactFile(r,path)?
        `<button type="button" data-preview-output="${esc(path)}" aria-label="查看 ${esc(path)}" aria-haspopup="dialog">查看</button>${fileEditButton(path)}`:
        `<small>${r.historical?'未收录':'尚未生成'}</small>`;
      return `<div class="vr-output-file"><span>${text(path)}</span>${action}</div>`;
    }).join('')||'—';
  }
  function execute(r) {
    const tasks=Object.entries(r.state.tasks||{});
    const waves=list(r.plan.waves??r.state.waves);
    const shown=new Set(waves.flat());
    const rest=tasks.filter(([id])=>!shown.has(id)).map(([id])=>id);
    const rows=[...waves,...(rest.length?[rest]:[])].flatMap((wave,i)=>wave.map(id=>{
      const task=r.state.tasks?.[id]||{}, info=r.results[id]||{};
      const runtime={...task,...info,status:task.status||info.status||'pending'};
      const source=taskProgressLabel(runtime)||[sourceLabels[info.source]||'来源未知',
        runtime.model_called===true?runtime.model||'已调用模型':''].filter(Boolean).join(' · ');
      const planned=r.tasks.find(t=>t.task_id===id);
      return [i<waves.length?'第 '+(i+1)+' 批':'—',text(id)+' · '+text(planned?taskCardTitle(planned):roleLabels[task.role]||task.role),
        outputFiles(r,[...new Set([...list(task.outputs),...list(info.outputs)])]),
        tag(statusLabels[runtime.status]||runtime.status,runtime.status==='done'?'green':'neutral'),
        (task.resumed?tag('沿用','green')+' ':'')+text(source),taskProgressLabel(runtime)?'—':result(task.verify?.passed)];
    }));
    return note('同一批中的任务可并行执行。来源和验证结果在任务完成后显示。')+
      table(['顺序','任务','产出文件','状态','产物来源','验证'],rows,'尚未分配任务');
  }
  function test(r) {
    const t=r.test;
    const retry=canReview(r)&&r.gate.can_retry&&t.review.decisions_supported?.includes('retry');
    let action=act('artifacts','查看产物与验收');
    if (canReview(r)&&r.web_pipeline) action+='<button class="button small" data-edit-test>编辑测试脚本</button>';
    if (retry) action+=act('retry','重新测试');
    else if (webScenario()&&!isActive()&&!isPaused()&&!r.readOnly) action+=act('new','新建运行并复测');
    return `<div class="vr-row">${result(t.passed)} ${text(t.functional_status)} ${action}</div>`+
      (testSteps(r).map(item=>{
        const code=item.check?.exit_code;
        return more(`${tag(item.status,item.kind==='ok'?'green':item.kind==='bad'?'red':'neutral')} ${text(item.label)}${code!=null?' · 退出码 '+text(code):''}`,
          checkDetails(item,r));
      }).join('')||note('未记录检查项'));
  }
  function integrate(r) {
    const v=r.integration;
    return `${result(v.passed)}　${text(v.summary)}<div class="vr-grid">${[['copied','已复制'],['missing','缺失'],['conflicts','冲突']].map(([key,label])=>
      `<article><h4>${label} · ${v[key]?.length??'—'}</h4>${lines(v[key],v[key]?'无':'未记录')}</article>`).join('')}</div>
      ${list(v.interface_checks).length?more('接口检查 · '+v.interface_checks.length+' 项',quality.checksHtml(v.interface_checks)):''}`;
  }
  function output(r) {
    const d=r.delivery,e=r.evidence||{},art=list(e.artifacts),a=r.acceptance;
    const link=r.has_archive?`<a class="button small primary" download href="${APP_BASE}/api/delivery.zip?dir=${encodeURIComponent(r.output_dir)}">下载封存包 ZIP</a>`:tag('暂无封存包');
    return `<div class="vr-row">${result(d.passed)} ${text(d.summary)} ${link} ${r.preview_url?act('delivery','预览网页'):''}</div>
      ${facts([['文件',d.file_count],['证据 SHA-256',art.filter(t=>t.sha256).length],['封存包 SHA-256',d.zip_sha256]])}
      ${list(d.checks).map(c=>more(text(quality.checkLabel(c))+' · '+text(artifactCheckState(c).label),
        `<pre>${text(artifactCheckOutput(c))}</pre>`)).join('')}
      ${more('证据包',table(['产物','字节','SHA-256'],art.map(t=>[text(t.path),text(t.bytes),text(t.sha256)]),'未找到证据清单'))}
      <h3>验收断言矩阵</h3>${has(a)?`${verdict(a.verdict)} ${text(a.summary)} ${act('acceptance','查看覆盖与证据')}`:note(missing.acceptance)}`;
  }
  function severe(v) {
    const errors=v?.severe_errors;
    const items=Array.isArray(errors)?errors:list(errors?.items);
    return {items, blocked:items.length>0 || errors?.count>0 || errors?.gate_passed===false || v?.north_star?.gate_passed===false};
  }
  function layerScore(layer) {
    const applicable=layer.applicable!==false && layer.passed!==null &&
      (!layer.metrics?.length||layer.metrics.some(m=>m.applicable!==false&&m.passed!==null));
    return applicable?layer.score:null;
  }
  function evaluate(r) {
    const v=r.evaluation,n=v.north_star||{},p=v.phase||{},t=v.transition;
    const {items,blocked}=severe(v);
    return `<div class="vr-row"><strong>北极星 · ${text(n.name)}　${pct(n.value)}</strong>
      ${blocked?tag('一票否决 · blocked','red'):tag(n.grade||v.conclusion?.grade,n.gate_passed===true?'green':'neutral')}
      严重错误闸门 ${result(blocked?false:n.gate_passed)} ${text(p.label||p.current)}</div>
      ${blocked?lines(items,'闸门未通过，请核查严重错误报告。'):note(v.conclusion?.note||'未记录评测说明')}
      <div class="phase-reference">${quality.phases.map(phase=>
        more(phase.name+(quality.currentPhase(v)===phase.id?' · 本次评测':''),quality.phaseDetail(v,phase))).join('')}</div>
      <div class="vr-grid">${Object.entries(v.layers||{}).map(([key,layer])=>{
        const score=layerScore(layer);
        return `<article><h4>${text(layer.name||key)} ${key===p.focus?tag('当前聚焦','blue'):''}</h4>
          <div class="vr-row"><strong class="vr-score">${pct(score)}</strong>权重 ${pct(quality.weight(v,key))}</div>
          ${Number.isFinite(score)?`<progress value="${score}" max="1"></progress>`:''}
          ${list(layer.metrics).map(m=>more(`${text(m.name||m.id)}　<b>${m.applicable===false||m.passed===null?'N/A':pct(m.value)}</b>`,
            `<p>${text(m.na_reason||m.detail)}</p><small>${text(m.source||'来源未知')} · 权重 ${pct(m.weight)}</small>`)).join('')}</article>`;
      }).join('')||note('未提供分层得分')}</div>
      ${t?more(`阶段切换 · 连续达标 ${text(t.consecutive_achieved)} / ${text(t.consecutive_required)}`,note(t.note||t.trigger)+
        table(['条件','实际值','达标'],list(t.conditions).map(c=>[text(c.label),text(c.actual),result(c.met)]))):''}`;
  }

  function remediate(r) {
    const v=r.remediation,actions=quality.actions;
    const rules=`<div class="qa-route"><b>返工规则</b><div>分诊 → 重跑检查 → 重新生成 → 人工复核 → 阻断</div>
      <small>分诊决定从哪一步开始。每轮复评达标即可放行，持续无改善或用完重试次数时升级。</small></div>`;
    if(!has(v))return rules+note(missing.remediate);
    return `<div class="vr-row">${verdict(v.verdict)} ${text(v.final_action_label||v.final_action)} · 诊断结论独立于流程退出状态</div>
      ${rules}
      <ol class="vr-timeline"><li><b>初次分诊</b>　${text(v.initial?.reason||v.initial?.action_label||v.initial)}</li>
      ${list(v.timeline).map((item,i)=>item.escalated_to?
        `<li><b>升级至${text(actions[item.escalated_to]||item.escalated_to)}</b><p>${text(item.detail)}</p></li>`:
        `<li><b>第 ${text(item.cycle??i+1)} 轮 · ${text(item.action_label||actions[item.action]||item.action)}</b>
        ${item.planned?tag('仅计划 · 未执行','amber'):item.improved===true?tag('有改善','green'):item.improved===false?tag('无改善','amber'):tag('N/A')}
        ${!item.planned && item.after_grade?facts([['复评档位',item.after_grade],['交付可信度',pct(item.after_north)],['严重错误',item.after_severe]]):''}
        <p>${text(item.detail||item.reason)}</p>${more('处置前后与复评依据',json(item))}</li>`).join('')||'<li>没有处置轮次</li>'}
      <li><b>最终结论</b>　${text(v.final_triage?.reason||v.final_action_label)}
      ${has(v.final_evaluation)?facts([['档位',v.final_evaluation.grade],['北极星',pct(v.final_evaluation.north_star)],['严重错误',v.final_evaluation.severe_errors]]):''}</li></ol>`;
  }

  function online(r,inlineStep) {
    const o=r.online,t=o.trace_sample||{},e=o.evaluator_summary||{},a=has(r.attribution)?r.attribution:o.attribution||{};
    const g=o.regression_gate||{},b=o.regression||{};
    const gate=g.skipped===true?tag('回归集为空，无需验证'):result(g.passed);
    const steps={
      'collect-traces':['收集轨迹',facts([['总量',t.total],['高价值轨迹',t.high_value_total]])],
      'sample-traces':['采样',facts([['采样数',t.sampled],['采样率',pct(t.rate)],['随机种子',t.seed]])+note(t.summary)+
        table(['轨迹','决策','原因'],list(r.trace?.selected).map(row=>[text(row.trace_id),text(row.decision),text(row.reason)]),'无采样明细')],
      'run-evaluators':['运行评估器',facts([['总计',e.total],['适用',e.applicable],['N/A',e.na],['平均分',e.applicable===0?'N/A':pct(e.avg_score)],...Object.entries(e.by_kind||{})])],
      'collect-bad-cases':['收集异常',facts([['异常数',e.bad]])+lines(a.attributed,'未记录异常案例')],
      attribute:['归因',note(a.summary)+facts(Object.entries(a.distribution||{}))+lines(a.attributed,'暂无归因明细')],
      'build-regression':['沉淀回归',note(b.summary)+facts([['新增',b.added],['累计',b.total_after]])+lines(r.regression_cases,'未记录回归用例')],
      'regression-gate':['回归门禁',g.skipped===true?gate:gate+note(g.summary)]
    };
    const flow=list(o.flow);
    if(inlineStep!=null){
      const id=flow[inlineStep];
      return `<h4>${inlineStep+1} · ${text(quality.onlineSteps[id]||id)}</h4>${steps[id]?.[1]||note('未提供步骤明细')}`;
    }
    const key=flow[step]||flow[0];
    return `<div class="vr-row">${verdict(o.verdict)} ${gate}</div>
      ${facts([['采样',`${t.sampled??'—'} / ${t.total??'—'}`],['评估次数',e.total],['异常',e.bad],['归因',a.bad_total],['回归集',b.total_after]])}
      <div class="vr-steps">${flow.map((k,i)=>`<button data-step="${i}" title="${text(k)}" class="${key===k?'chosen':''}">${i+1} · ${text(steps[k]?.[0]||k)}</button>`).join('')}</div>
      ${key?`<article><h4>${text(key)}</h4>${steps[key]?.[1]||note('未提供步骤明细')}</article>`:note('未提供线上评测步骤')}
      ${note(a.summary||'未提供归因报告')}${note(b.summary||'未提供回归统计')}`;
  }

  function verification(r) {
    const v=r.verification||{};
    const rows=list(v.stages);
    const incomplete=contract.stages.filter(s=>['done','success'].includes(statusOf(s,r))&&planningEvidence(s,r));
    const summary=incomplete.length?note(incomplete.map(s=>s.id+' '+planningEvidence(s,r)[0]).join('，')+'。原始回执不能证明这些检查已通过。'):'';
    const status=has(v)?summary+`报告原始汇总 ${result(v.all_passed)} ${facts([['有回执',v.verified_count],['无回执',v.unverified_count],['通过',v.passed_count],
      ['未通过',v.failed_count],['N/A',v.na_count]])}`:note(missing.verification+'，下表展示各阶段已有回执。');
    return status+table(['阶段','验证状态','检查器','结果','哈希范围','依据'],contract.stages.map((s,i)=>{
      const a=rows.find(x=>x.key===s.key||(!x.key&&x.index===i+1))||receipt(s,r);
      const name=text(s.id+' '+s.name);
      const evidence=planningEvidence(s,r);
      const display=evidence && (a.passed===true||evidence[1]==='bad')?tag(evidence[0],evidence[1]==='bad'?'red':'neutral'):result(a.passed);
      return [name,text(a.verification_status||a.status||'尚未产出'),text(a.checker),display,
        text(a.hash_scope==='final'?'最终态 · final':a.hash_scope),text(a.detail||a.reason)];
    }));
  }
  function acceptance(r) {
    const a=r.acceptance,c=a.coverage||{};
    return `${verdict(a.verdict)} ${text(a.summary)} ${facts([['断言覆盖',pct(c.acceptance_ratio)],['通过',c.passed],
      ['未通过',c.failed],['无法验证',c.unverifiable],['需求覆盖',pct(c.requirement_ratio)]])}`+
      table(['编号','验收断言','需求','类别','结论','证据'],list(a.assertions).map(t=>[
        text(t.id),text(t.text),text(t.req_ref),text(t.kind),
        t.status==='passed'?result(true):t.status==='failed'?result(false):t.status==='unverifiable'?tag('无法验证','amber'):tag(t.status),
        has(t.evidence)?more(text(t.evidence.source||'未绑定'),json(t.evidence)):text(null)]))+
      more('需求与任务映射',table(['需求','任务','关联断言','验证'],list(a.requirements).map(t=>[
        text(t.req_ref),text(t.tasks?.join('、')),text(t.assertions?.join('、')),result(t.verified)])));
  }
  function usage(r) {
    const u=has(r.usage)?r.usage:r.pipeline?.usage;
    const perTask=Object.values(r.results||{}).filter(t=>t.model_called===true);
    const taskSummary=perTask.length?table(['已调用模型的任务','模型','执行耗时（秒）','本次执行'],
      perTask.map(t=>[text(t.task_id),text(t.model),text(t.duration_s),r.state?.tasks?.[t.task_id]?.resumed?'沿用':'执行'])):'';
    if(!has(u))return note('显示已完成任务的调用记录。调用次数与 token 用量将在流程结束后汇总。')+taskSummary;
    const [input,output,total]=tokens(u);
    const fallback=modelFallback(r);
    return `${fallback?note(fallback):''}${unreported(u)?tag('模型服务未返回 usage，不能据此判断免费','amber'):''}
      ${facts([['调用',u.calls],['在线',u.live_calls],['离线',u.offline_calls],['上报用量',u.token_reported_calls],
        ['输入 token',input],['输出 token',output],['总 token',total]])}
      ${table(['模型','调用次数','输入','输出','合计'],Object.entries(u.by_model||{}).map(([name,v])=>[name,v.calls,...tokens(v)].map(text)),'没有分模型用量记录')}
      ${u.note?note(u.note):''}${taskSummary}`;
  }
  function stopReplay() {
    clearInterval(timer);
    timer=null;
  }
  function eventRows() {
    return state.run.events.filter(e=>filter==='all'||e.stage===filter);
  }
  function events(r) {
    if (!r.events.length) return note('本次运行没有事件记录');
    const keys=[...new Set(r.events.map(e=>e.stage).filter(Boolean))];
    const rows=eventRows(), shown=cursor?rows.slice(0,cursor):rows;
    return `<div class="vr-row"><label>阶段 <select data-filter aria-label="筛选事件阶段">
      <option value="all">全部阶段</option>${keys.map(k=>`<option value="${esc(k)}" ${filter===k?'selected':''}>${text(stageLabel(k))}</option>`).join('')}</select></label>
      ${act('play',timer?'暂停回放':'回放')}${act('next','下一条')}${act('reset','显示全部')} ${shown.length} / ${rows.length}</div>`+
      `<div class="vr-log">${shown.slice().reverse().map(e=>`<article>
        <div class="vr-row"><small>#${text(e.seq)}　${text(e.ts)}</small>${tag(stageLabel(e.stage),'blue')}<b>${text(e.actor)}</b>
        ${tag(origin(e))} <small>${text(e.mode)} · ${text(e.model)}</small></div>
        <p><b>${text(e.action)}</b>　${text(e.result)}</p><small>运行 ID　${text(e.run_id)}</small></article>`).join('')||note('该阶段没有事件记录')}</div>`;
  }
  function updateEvents() {
    if (report==='events') renderDetails();
    if (state.view==='events') renderEvents();
    if (report!=='events'&&state.view!=='events') stopReplay();
  }
  function advance() {
    const n=eventRows().length;
    cursor=cursor>=n?1:cursor+1;
    if (cursor>=n) stopReplay();
    updateEvents();
  }
  function renderEvents() {
    $('#eventsView').innerHTML=`<div class="vr-body">${events(state.run)}</div>`;
  }

  const panels={
    intake:['intake',intake],review:['review',review],decompose:['task_list',decompose],orchestrate:['plan',plan],
    execute:['state',execute],test:['test',test],integrate:['integration',integrate],output:['delivery',output],
    evaluate:['evaluation',evaluate],remediate:['remediation',remediate],'online-eval':['online',online],
    verification:['verification',verification],acceptance:['acceptance',acceptance],usage:['usage',usage],events:['events',events]
  };
  function renderDetails() {
    const r=state.run;
    const root=$('#stageDetail'), reports=$('#reportDetail');
    root.hidden=!selection;
    reports.hidden=!report;
    const update=(panel,key,title,html)=>{
      const content=key?`<div class="vr-head"><h2>${title}</h2>
        <button class="icon-button" aria-label="收起详情" data-do="close">${icon('x')}</button></div>
        <div class="vr-body">${key==='online-eval'?r.status==='done'?'<div class="online-status completed" role="status"><strong>本次流程已完成</strong><p>线上评测已结束，当前保留结果供查阅。</p><button class="button primary" data-do="delivery">查看交付成果 →</button></div>':r.stage_files?.['online-eval']?.status==='running'?'<div class="online-status" role="status"><strong>线上评测进行中</strong><p>正在执行轨迹采样与模型评审，可能持续数分钟。可以切换页面查看其他结果。</p></div>':'':''}${html}</div>`:'';
      if(panel._content===content)return;
      const open=[...panel.querySelectorAll('details')].map(el=>el.open);
      const scroll=panel.querySelector('.vr-body')?.scrollTop||0;
      panel.innerHTML=content;
      if(panel.dataset.key===key&&key){
        panel.querySelectorAll('details').forEach((el,i)=>{if(i<open.length)el.open=open[i]});
        panel.querySelector('.vr-body').scrollTop=scroll;
      }
      panel._content=content;
      panel.dataset.key=key;
    };
    if(report){
      const [key,render]=panels[report];
      const ready=has(r[key])||report==='events'||report==='verification'||(report==='usage'&&
        (has(r.pipeline?.usage)||Object.values(r.results||{}).some(t=>t.model_called===true)));
      update(reports,report,labels[report],ready?render(r):note(missing[report]));
    }else update(reports,'');
    const s=stageBy(selection);
    if(!s)return update(root,'');
    const node=r.stage_files?.[selection]||{},v=receipt(s,r);
    const [key,render]=panels[selection]||[];
    if(usesRunReports(r)){
      const [label,kind]=stageInfo(s,r);
      const heading=tag(label,{ok:'green',risk:'amber',bad:'red'}[kind]);
      let body=has(r[key])&&render?render(r):note('没有对应的阶段报告。');
      if(s.key==='output'&&!has(r.delivery)){
        body=note(r.has_archive?'已有封存包。':r.test.passed===false?'自动化检查未通过，本轮没有生成封存包。':'尚未生成封存包。')+
          lines(r.final_files,'暂无集成文件');
      }
      if(s.key==='test'&&runIssue(r))body=note(runIssue(r))+body;
      return update(root,selection,text(s.short)+'　'+heading,body);
    }
    const intakeMissing=s.key==='intake'&&r.validation?.passed===undefined;
    const meta=`<div class="vr-row vr-meta">${tag(s.side+' 侧')} ${tag(stageInfo(s,r)[0])}
      ${node.duration_s!=null?text(node.duration_s)+' 秒':''}
      ${node.attempts!=null?'第 '+text(node.attempts)+' 次':''}
      ${node.decision&&!['auto','approve'].includes(node.decision)?tag(reviewActions[node.decision]||node.decision):''}
      <code>${text(s.state_file)}</code></div>`;
    const reviewHistory=list(r.decisions).filter(item=>(item.stage||'test')===s.key);
    const history=reviewHistory.length?more('人工审查记录',table(['轮次','决定','意见','脚本'],reviewHistory.map(d=>
      [text(d.attempt),text(reviewActions[d.action]||d.action),text(d.feedback),text(d.script)]))):'';
    const evidence=planningEvidence(s,r);
    const receiptHtml=intakeMissing?'':`<div class="vr-receipt"><b>${evidence?'原始回执':'验证回执'}</b> ${result(v.passed)}
      <span>${text(v.detail||v.reason||(has(v)?v.checker||'尚未产出验证详情':'尚未产出'))}</span></div>`;
    const perItem=checkCounts[s.key]?checks(v,checkCounts[s.key]):'';
    const available=has(r[key])||['intake','review','decompose'].includes(s.key)||(s.key==='test'&&r.web_pipeline)||r.documents?.[s.key];
    const body=available&&render?render(r):note(missing[s.key]||'本次运行尚未产出'+s.name+'报告');
    update(root,selection,text(s.id)+'　'+text(s.name),meta+receiptHtml+perItem+body+history);
  }

  function choose(key,kind='stage') {
    if(kind==='report'){
      stopReplay();
      report=key===report?'':key;
    }else{
      selection=key===selection?'':key;
      step=0;
    }
    $$('#pipeline [data-stage]').forEach(btn=>btn.setAttribute('aria-expanded',btn.dataset.stage===selection));
    $$('#runReports [data-report]').forEach(btn=>btn.setAttribute('aria-expanded',btn.dataset.report===report));
    renderDetails();
  }
  async function catalog() {
    const data=await api('/api/visual/runs');
    contract=data.contract||{};
    runs=data.runs||[];
    return contract.default_product?.reference_run?.split('/').filter(Boolean).at(-1);
  }
  function reportError(error) {
    toast(error.message);
    if (state.run) renderStages();
  }
  async function loadArchive(id) {
    if (!id||isActive()||isPaused()||state.busy) return;
    if(!runs.includes(id)&&runs.includes('workbench/'+id))id='workbench/'+id;
    state.busy=true;
    let data;
    try {
      if (state.run) renderHeader();
      data=await api('/api/visual/report?run='+encodeURIComponent(id));
    } finally {
      state.busy=false;
      if (state.run) renderHeader();
    }
    const ref=contract.default_product?.reference_run?.split('/').filter(Boolean).at(-1);
    const matches=entry=>entry.business==='archive'&&entry.name===id;
    let index=state.data.specs.findIndex(matches);
    if (id===ref) {
      index=state.data.specs.findIndex(entry=>entry.reference);
      const entry={name:id,business:'web',reference:true,title:'网页交付样例',spec:data.spec_data};
      if (index===-1) index=state.data.specs.push(entry)-1;
      else state.data.specs[index]=entry;
    } else if (index<0) {
      index=state.data.specs.push({name:id,business:'archive',title:data.spec_data.title||id,spec:data.spec_data})-1;
    }
    data.readOnly=state.data.specs[index].business==='archive'||!has(data.spec_data);
    // A partial web archive may end at S1–S4 before the tester identifies its kind.
    if(!has(data.test)&&has(data.validation)&&data.intake)data.web_pipeline=true;
    // Before S6 there is no test report or final HTML to identify a paused web run.
    if(/^workbench\/web-[0-9a-f]{12}$/.test(id)&&data.status==='paused'&&data.plan?.tasks?.length){
      data.web_pipeline=true;
      data.readOnly=true;
    }
    state.scenario=index;
    state.liveId=null;

    if (state.edit) $('#editPlanBtn').click();
    state.positions={};
    state.run=normalize(data,true);
    state.selected=state.run.tasks[0]?.task_id;
    state.view='graph';
    render();
  }

  async function action(name) {
    if (name==='refresh') {
      await catalog();
      if (state.liveId) await poll();
      else if (state.run.run_folder) await loadArchive(state.run.run_folder);
      else renderStages();
    } else if (name==='close') {
      if(selection==='test')showTask(null);
      choose('');
    }
    else if (name==='acceptance') {
      choose(name,'report');
      if(report)$('#reportDetail').scrollIntoView({block:'start'});
    }
    else if (['delivery','graph','artifacts'].includes(name)) {
      setView(name);

    } else if (name==='retry') await submitReview('retry');
    else if (name==='new') await startRun();
    else if (name==='play') {
      if (timer) {stopReplay(); updateEvents()}
      else {timer=setInterval(advance,1000);advance()}
    } else if (name==='next') {stopReplay();advance()}
    else if (name==='reset') {stopReplay();cursor=0;updateEvents()}
  }

  document.addEventListener('click',e=>{
    const preview=e.target.closest('[data-preview-output]');
    if(preview){
      openFile(preview.dataset.previewOutput,{preview:true});
      return;
    }
    if(e.target.closest('[data-jump-tests]')){
      if(!fullReport)return taskBoard.jump();
      $('#graphFlow').scrollIntoView({block:'start'});
      $('#graphFlow [data-flow-check]')?.focus({preventScroll:true});
      return;
    }
    const btn=e.target.closest('#pipeline button,#runReports button,#stageDetail button,#reportDetail button,#eventsView button');
    if (!btn) return;
    const d=btn.dataset;
    if(d.stage){
      choose(d.stage);
      if(!fullReport){
        showTask(selection==='test'?'test':null);
        renderInspector();
      }
    }
    if(d.report)choose(d.report,'report');
    if(d.do==='close'&&btn.closest('#reportDetail'))return choose('','report');
    if (d.step!=null) {step=Number(d.step);renderDetails()}
    if (d.do) action(d.do).catch(reportError);
  });
  document.addEventListener('change',e=>{
    if (!e.target.matches('[data-filter]')) return;
    stopReplay();filter=e.target.value;cursor=0;updateEvents();
  });
  const reference=()=>contract.default_product?.reference_run?.split('/').filter(Boolean).at(-1);
  const showStage=key=>{if(stageBy(key)&&selection!==key) choose(key)};
  function clearDetails(){
    if(selection)choose('');
    if(report)choose('','report');
  }
  function showReport(key){
    if(Object.hasOwn(labels,key) && report!==key)choose(key,'report');
  }
  return {catalog,loadArchive,renderStages,renderEvents,renderGraphFlow,showTask,taskLink,reportError,stageLabel,showStage,reference,showReport,clearDetails};
})();
