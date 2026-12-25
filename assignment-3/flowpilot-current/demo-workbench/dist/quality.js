/* Read-only views of the assignment-2 reports. No task or review mutations. */
const quality = (() => {
  const list=value=>Array.isArray(value)?value:[];
  const output=c=>[c?.stdout,c?.stderr].filter(Boolean).join('\n');
  function testCount(check) {
    const count=output(check).match(/^Ran (\d+) tests?\b/m);
    return count?Number(count[1]):null;
  }

  // unittest -v may print a docstring on the line between a case ID and its result.
  // Use the log only when it accounts for the whole suite. Keep a partial report partial.
  function suiteInfo(test) {
    const suite=list(test.checks).find(c=>c.name==='business-acceptance')?.suite || {};
    const recorded=list(suite.case_results);
    const total=testCount(suite);
    const parsed=[];
    let pending;
    for(const line of output(suite).split(/\r?\n/)){
      if(/^[-=]{5,}$/.test(line))break;
      const start=line.match(/^(test_[^\s(]+)(?:\s+\([^)]+\))?(?=\s+\.\.\.|$)/);
      if(start)pending={case:start[1]};
      if(!pending)continue;
      const end=line.match(/\s+\.\.\.\s+(ok|FAIL|ERROR|skipped|expected failure|unexpected success)\b(.*)$/i);
      if(!end)continue;
      const hint=start?'':line.slice(0,end.index).trim();
      parsed.push({...pending,result:end[1].toLowerCase(),hint:hint||end[2].trim()});
      pending=null;
    }
    const recovered=parsed.length===total && parsed.length>recorded.length;
    return {suite,total,recovered,recorded:recorded.length,cases:recovered?parsed:recorded};
  }

  const caseLabels={
    test_index_exists_and_is_html:'首页结构',test_referenced_assets_exist:'静态资源引用',
    test_design_system_tokens_and_dark_theme:'主题与配色',test_premium_visual_language:'视觉样式',
    test_glassmorphism_visual_system:'玻璃效果',test_board_three_views_and_toolbar:'看板视图与工具栏',
    test_script_interactions_and_persistence:'交互与持久化',test_business_content_from_spec:'规格与页面内容'
  };
  const results={ok:'通过',fail:'失败',error:'错误',skipped:'跳过','expected failure':'预期失败','unexpected success':'意外通过'};
  const subLabels={
    'web-home-http':'首页访问','clean-env-unit-test':'单元复测','clean-env-web-access':'网页冷启动',
    'clean-env-run-entry':'入口冷启动','todo-cli-add-list':'添加与列表','wordcount-cli-json':'文本统计'
  };
  function checkLabel(c) {
    return subLabels[c.name]||String(c.name||c.cmd||'未命名检查').replace(/^web-feature:/,'')
      .replace(/^(web-asset|resource):/,'资源 · ').replace(/^dom-id:/,'页面元素 · ');
  }
  function rows(items){
    return `<ul class="qa-results">${items.map(([name,label,info])=>{
      const tone=label==='通过'?'ok':['错误','失败','未通过','意外通过'].includes(label)?'bad':'idle';
      return `<li class="${tone}"><span>${esc(name)}${info?`<small>${esc(info)}</small>`:''}</span>
        <b>${esc(label)}</b></li>`;
    }).join('')}</ul>`;
  }
  function suiteNote({total,cases,recorded,recovered}) {
    return recovered?`摘要列出 ${recorded} 条，已按详细日志补齐至 ${total} 条。`:
      total!=null && total!==cases.length?`日志记录 ${total} 条，报告提供 ${cases.length} 条明细。`:'';
  }
  function casesHtml(test) {
    const info=suiteInfo(test);
    const {suite,cases}=info;
    if(!cases.length)return '';
    const message=suiteNote(info);
    return `<h4>用例明细 · ${esc(list(suite.test_files).join('、')||'项目测试套件')}</h4>
      <p class="qa-source">用例名称和结果取自业务验收时复跑的测试套件。</p>
      ${message?`<p class="qa-source">${esc(message)}</p>`:''}
      ${rows(cases.map((c,index)=>[caseLabels[c.case]||taskBoard.testName(c.case,index),caseResult(c.result),
        /[\u3400-\u9fff]/.test(c.hint||'')?c.hint:'具体断言参见原始日志']))}
      ${output(suite)?`<details><summary>查看用例原始日志</summary><pre>${esc(output(suite))}</pre></details>`:''}`;
  }
  function checksHtml(checks) {
    if(!list(checks).length)return '';
    return rows(checks.map(c=>[checkLabel(c),artifactCheckState(c).label,
      [Number.isInteger(c.status)&&'HTTP '+c.status,c.error||c.reason||c.detail].filter(Boolean).join(' · ')]));
  }
  function checkSummary(check) {
    if(!check)return '';
    if(check.name==='business-acceptance' && list(check.checks).length)return check.checks.length+' 项子检查';
    if(check.name==='run-project' && check.status_code!=null)return 'HTTP '+check.status_code;
    const count=testCount(check);
    return count!=null?count+' 条用例':'';
  }
  function checkBreakdown(test,c) {
    const cases=c.name==='unit-test'?casesHtml(test):'';
    const checks=list(c.checks).length?`<h4>子检查 · ${c.checks.length} 项</h4>${checksHtml(c.checks)}`:'';
    return cases+checks;
  }

  // Display the reference criteria from evaluation.py::PHASES before a report exists.
  // Only phase.current and transition in the selected run determine progress.
  const phases=[
    {id:'offline-template',name:'离线模板链路',focus:'技术层',weights:[60,30,10],streak:2,
      rules:['技术层得分 ≥ 90%','严重错误数为 0']},
    {id:'model-connected',name:'接入真实模型',focus:'业务层',weights:[35,45,20],streak:2,
      rules:['业务层得分 ≥ 85%','任务完成率 100%','严重错误数为 0']},
    {id:'full-verification',name:'全流程复测',focus:'体验层',weights:[30,35,35],streak:3,
      rules:['交付可信度 ≥ 90%','严重错误数为 0','返工率 ≤ 10%']}
  ];
  const layers={technical:'技术层',business:'业务层',experience:'体验层'};
  const currentPhase=v=>v?.phase?.current||v?.transition?.current;
  function weight(v,key){
    return v?.phase?.weights?.[key]??list(v?.metric_tree?.children).find(item=>item.id===key)?.weight??v?.layers?.[key]?.weight;
  }
  function phaseDetail(v,p) {
    const active=currentPhase(v)===p.id;
    const t=active?v?.transition:null;
    const rules=list(t?.conditions).length?t.conditions.map(c=>[c.label,c.met===true?'已达标':c.met===false?'未达标':'未记录',
      c.actual!=null?'实际值 '+c.actual:'']):p.rules.map(s=>[s,'条件','']);
    const weights=Object.entries(layers).map(([key,name],i)=>{
      const value=active?weight(v,key):null;
      return name+' '+(Number.isFinite(value)?Math.round(value*100):p.weights[i])+'%';
    });
    return `<h4>${esc(p.name)} · ${active?'本次评测':'阶段规则'}</h4>
      <p>权重　${esc(weights.join('　'))}</p>
      ${rows(rules)}<p>${esc(t?.note||t?.trigger||`需连续 ${p.streak} 次达标。`)}</p>`;
  }

  const actions={accept:'放行',rerun:'重跑检查',regenerate:'重新生成',human_review:'人工复核',block:'阻断'};
  function remediationPath(v) {
    const timeline=list(v?.timeline);
    if(!v?.final_action && !timeline.length)return [];
    const path=['分诊'];
    for(const item of timeline){
      if(item.escalated_to)continue;
      const action=actions[item.action]||item.action_label||item.action||'处置';
      path.push(item.planned?'计划'+action:action);
      if(!item.planned && item.improved!=null)path.push('复评');
    }
    if(v.verdict!=='planned' && v.final_action)path.push(actions[v.final_action]||v.final_action_label||v.final_action);
    return path;
  }
  const onlineSteps={
    'collect-traces':'采集轨迹','sample-traces':'分层采样','run-evaluators':'运行评估器',
    'collect-bad-cases':'收集异常',attribute:'错误归因','build-regression':'沉淀回归','regression-gate':'回归门禁'
  };
  function onlineFacts(o,attribution) {
    const t=o?.trace_sample,e=o?.evaluator_summary,g=o?.regression_gate;
    const number=(n,unit)=>n==null?'—':n+' '+unit;
    return {
      'collect-traces':number(t?.total,'条'),'sample-traces':number(t?.sampled,'条'),
      'run-evaluators':number(e?.total,'次'),'collect-bad-cases':number(e?.bad,'条'),
      attribute:number(attribution?.bad_total??o?.attribution?.bad_total,'条'),
      'build-regression':number(o?.regression?.total_after,'条'),
      'regression-gate':g?.skipped?'无需回归':g?.passed===true?'通过':g?.passed===false?'未通过':'—'
    };
  }
  function caseResult(value) {
    const key=String(value).toLowerCase();
    return Object.hasOwn(results,key)?results[key]:value||'未记录';
  }
  return {caseResult,testCount,checkBreakdown,checksHtml,checkLabel,checkSummary,suiteInfo,suiteNote,phases,layers,currentPhase,weight,phaseDetail,
    actions,remediationPath,onlineSteps,onlineFacts};
})();
