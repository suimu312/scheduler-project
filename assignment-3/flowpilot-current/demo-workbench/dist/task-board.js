/* A task produces test code. The runner, acceptance probes and desktop tests
   produce separate evidence, so their counts never get added together. */
const taskBoard=(()=>{
  const scripts={
    test_create_read_and_modify_fields_preserves_other_information:['任务管理','创建与字段修改','逐项修改内容、截止时间、负责人、完成状态和重要程度，检查其他字段保持不变。'],
    test_read_results_are_independent:['数据隔离','读取副本','修改任务副本和字典中的负责人，确认仓库原数据不变。'],
    test_assignee_operations_preserve_task_information:['多人分工','调整负责人','增加、移除、更换负责人，检查去重、排列顺序和任务其他字段。'],
    test_missing_assignee_replacement_is_atomic:['异常处理','更换不存在的负责人','检查是否抛出校验异常，且没有部分写入。'],
    test_invalid_update_is_atomic:['数据校验','无效字段回滚','同时提交有效字段和未知字段，确认整次修改都未写入。'],
    test_completion_preserves_information_and_is_idempotent:['任务状态','重复标记完成','连续标记两次，检查任务没有重复，调整负责人后仍保持完成。'],
    test_missing_task_error_propagates_without_mutation:['异常处理','完成不存在的任务','检查是否报告任务不存在，并保留原有数据。'],
    test_progress_is_explicitly_blocked_for_all_completion_states:['进度统计','统计规则未确认','检查空列表、未完成和已完成场景下，程序是否阻止计算未经确认的进度。'],
    test_reminders_do_not_invent_boundary_or_timezone_rules:['截止提醒','时间与时区边界','覆盖未传时间、无时区、UTC 和东八区，检查规则未确认时停止提醒且不修改任务。'],
    test_unset_priority_rendering_calls_real_business:['重要程度','未设置优先级','核对无优先级时只显示任务内容，不改变原数据。'],
    test_storage_blocks_without_replacing_existing_bytes:['数据保护','保护已有文件','存储规则未确认时拒绝读写，检查原文件字节及任务数据不变。'],
    test_storage_blocks_missing_path_without_creating_it:['数据保护','路径不存在','检查被阻止的保存与加载不会创建空文件。'],
    test_restore_remains_blocked_in_fresh_process:['跨进程恢复','重启后检查存储限制','用新进程尝试恢复，确认规则未定时仍阻止加载，不创建文件。'],
    test_cli_help_uses_real_entry_without_input:['程序入口','命令行帮助','调用真实入口的 --help，检查返回码和参数解析器，无需键盘输入。'],
    test_index_exists_and_is_html:['页面结构','首页文档','检查 index.html 是否存在，核对文档声明、根节点与正文标签。'],
    test_referenced_assets_exist:['资源完整性','本地文件引用','逐一查找 HTML 引用的本地资源，核对文件是否存在。'],
    test_design_system_tokens_and_dark_theme:['主题样式','配色与深色主题','检查配色、字体、圆角、阴影变量及深色主题选择器。'],
    test_premium_visual_language:['图标规范','图标定义与引用','检查页面是否提供 SVG 图标库，并使用统一的图标引用。'],
    test_glassmorphism_visual_system:['视觉样式','卡片与渐变','核对透明度、模糊、渐变、阴影和圆角对应的样式声明。'],
    test_board_three_views_and_toolbar:['界面控件','看板与工具栏','检查页面是否包含状态视图、看板、优先级筛选及搜索控件。'],
    test_script_interactions_and_persistence:['交互与存储','事件处理与本地存储','检查脚本中的事件监听、完成、加星、编辑、删除及 localStorage 调用。'],
    test_business_content_from_spec:['需求一致性','标题与初始数据','对照设计规格核对应用名称及示例任务内容。']
  };
  // These describe the feature checks in web-runtime/assignment-2/src/acceptance.py.
  const features={
    '交互表单':'在首页 HTML 中查找表单元素。',
    '任务容器':'检查页面是否有任务列表或看板容器。',
    '脚本引用':'检查首页是否引用 app.js。',
    '设计系统':'核对 CSS 中的强调色和圆角变量。',
    '明暗主题':'检查 CSS 中是否定义深色主题选择器。',
    '看板三视图':'核对待办、已完成和看板视图的标记。',
    '持久化与快捷键':'检查脚本是否包含 localStorage 和事件监听代码。',
    '线性图标库':'核对 SVG 图标定义和页面中的图标引用。',
    '衬线与质感':'检查衬线字体、阴影变量和过渡效果。'
  };
  const list=v=>Array.isArray(v)?v:[];
  const testNames={
    test_single_page_contains_form_and_record_view:'单页包含表单与记录视图',
    test_today_uses_browser_local_calendar:'使用浏览器本地日期',
    test_business_stays_on_single_page:'业务操作保持在同一页面',
    test_entry_and_encoding:'网页入口与字符编码',test_event_binding:'交互事件绑定',
    test_forms_and_business_views:'业务表单与视图',test_local_persistence_contract:'本地保存与恢复约定',
    test_local_resources_exist:'本地资源完整性',test_required_resources:'必需资源引用',
    test_r7_four_statistics_are_exposed:'需求七：展示四项统计',
    test_r7_local_date_and_refresh_hooks:'需求七：本地日期与刷新更新',
    test_r7_overdue_presentation:'需求七：超期状态展示',
    test_r7_statistics_have_calculation_and_rendering:'需求七：统计计算与展示'
    ,test_local_page_resources:'页面本地资源',test_record_view_exposes_required_labels:'记录视图展示必需字段',
    test_record_filter_has_all_and_unreturned_modes:'记录筛选支持全部与未归还',test_record_empty_state_is_explicit:'无记录时显示空状态',
    test_record_rendering_updates_the_page:'记录变化更新页面',test_borrow_form_and_local_record_persistence_exist:'借用表单与记录本地保存',
    test_local_resources_are_linked:'本地资源链接',test_overdue_comparison_is_strict:'严格按日期判断超期',
    test_returned_records_have_explicit_state_handling:'归还记录状态处理',test_overdue_has_visible_text_and_distinct_style:'超期文字与醒目样式',
    test_date_rollover_has_automatic_refresh_trigger:'跨日自动刷新',test_records_are_restored_from_browser_storage:'从浏览器恢复借用记录'
  };
  function testName(value,index){
    const key=String(value||'').replaceAll(' ','_').replace(/^test_/,'');
    return testNames['test_'+key]||scripts['test_'+key]?.[1]||
      (/[\u3400-\u9fff]/.test(value||'')?value:'自动化检查 '+String(index+1).padStart(2,'0'));
  }
  let current='';
  function collect(r,source,task){
    const test=r.test||{},checks=list(test.checks);
    const info=quality.suiteInfo(test);
    const files=list(info.suite.test_files);
    const file=source?.path||task?.outputs?.[0]||files.join('、')||r.tasks.find(isTest)?.outputs?.[0]||'';
    const unit=checks.find(c=>c.name==='unit-test');
    const indexed=[...(source?.content?[{path:source.path,content:source.content}]:[]),...list(source?.extraSources)]
      .filter(s=>/\.py$/i.test(s.path)).flatMap(s=>pythonDetails.section(s.path,s.content).rows
      .filter(item=>item.kind==='def'&&item.symbol.startsWith('test_')).map(item=>({...item,file:s.path})));
    const recorded=info.cases.length>0;
    const cases=recorded?info.cases:indexed.map(row=>({case:row.symbol,row}));
    const script=cases.map((c,index)=>{
      const row=c.row||indexed.find(item=>item.symbol===c.case);
      const [group,name,what]=Object.hasOwn(scripts,c.case)?scripts[c.case]:
        ['自动化用例',testName(c.case||row?.symbol,index),
          /[\u3400-\u9fff]/.test(c.hint||row?.docstring||'')?c.hint||row.docstring:'展开查看该项测试的代码、断言和执行记录。'];
      const result=recorded?quality.caseResult(c.result):row.result;
      return {group,name,what,result,ref:row?.ref||['原始测试标识：'+c.case,c.hint].filter(Boolean).join('\n'),entry:row?.entry,line:row?.line,file:row?.file};
    });
    const probes=list(checks.find(c=>c.name==='business-acceptance')?.checks).map(c=>{
      const http=Number.isInteger(c.status);
      const group=http?'服务访问':c.name?.startsWith('web-feature:')?'页面特征':'业务检查';
      const name=quality.checkLabel(c);
      const what=c.error||c.reason||c.detail||(http?`HTTP ${c.status}${c.bytes!=null?' · '+c.bytes+' 字节':''}`:
        group==='页面特征'&&Object.hasOwn(features,name)?features[name]:
        group==='页面特征'?`核对网页中与「${name}」有关的标记或实现。`:'核对本次业务检查的实际输出。');
      return {group,name,what,result:artifactCheckState(c).label,ref:c.name};
    });
    const desktop=list(r.desktop_tests?.cases).map(c=>({group:c.group,name:c.name,what:c.expectation,
      result:c.passed===true?'通过':c.passed===false?'未通过':'未记录',ref:c.error||''}));
    const general=checks.map(c=>({group:'测试流程',name:artifactCheckLabel(c),
      what:c.evidence||c.cmd||'展开查看检查记录',ref:artifactCheckOutput(c),result:artifactCheckState(c).label}));
    const sourceNote='来自业务验收时的测试套件复跑记录。'+quality.suiteNote(info);
    const count=info.total??quality.testCount(unit);
    const ok=unit?.exit_code===0&&/^OK\s*$/m.test([unit.stdout,unit.stderr].join('\n'));
    const aggregate=count!=null?'单测报告共 '+count+' 条'+(ok?'，全部通过':'')+'。':'';
    const summary=recorded?sourceNote:source?.loading?'正在读取脚本…':
      aggregate+(script.length?'按源码列出检查内容，报告未记录逐条结果。':'未找到逐条测试记录。');
    const blockers=source?.content?.match(/^ACCEPTANCE_BLOCKERS\s*=\s*\{([\s\S]*?)^\}/m)?.[1]||'';
    const pending=Array.from(blockers.matchAll(/["'](R\d+)["']\s*:\s*["']([^"'\n]+)["']/g),([,id,what])=>{
      const linked=r.tasks.find(t=>t.spec_ref===id&&t.role==='dev');
      return {group:id,name:linked?taskCardTitle(linked):'业务验收',what,result:'待确认'};
    });
    return [
      {id:'script',label:'脚本用例',rows:script,file,desc:[file,summary].filter(Boolean).join(' · '),
        headers:recorded?null:['测试角度','测试项','检查内容','源文件位置'],
        totalLabel:recorded?'':script.length?'脚本识别 '+script.length+' 条':''},
      {id:'pending',label:'待确认规则',rows:pending,totalLabel:'待确认 '+pending.length+' 项',headers:['需求编号','功能','待确认内容','状态'],desc:'来自测试脚本中的验收阻塞说明，下列功能仍缺少成功验收的依据。'},
      {id:'probes',label:'业务检查',rows:probes,desc:'由验收程序检查页面资源与业务特征，和脚本用例分别记录。'},
      {id:'desktop',label:'浏览器实测',rows:desktop,desc:`${r.desktop_tests?.script||''} · ${r.desktop_tests?.browser||''} · 在独立桌面浏览器中操作封存网页，结果仅适用于此版本。`},
      {id:'general',label:'执行记录',rows:general,desc:'按本次测试报告列出执行命令与结果，可展开查看原始输出。'}
    ].filter(s=>s.id==='script'||s.rows.length);
  }

  const isTest=t=>['test-engineer','qa'].includes(t?.role);
  let focus=null;
  function badge(status){
    const tone=status==='通过'?'green':['未通过','失败','错误','意外通过'].includes(status)?'red':
      ['需核对','无法验证','待确认','待验收'].includes(status)?'amber':'neutral';
    return `<span class="badge ${tone}">${esc(status)}</span>`;
  }
  function inspector(r,t){
    const tests=isTest(t);
    if(!focus||focus.taskId!==t.task_id)return '';
    const sections=focus.sections;
    if(!sections?.length)return '';
    const first=sections[0],cases=first.rows;
    const label=tests?'测试脚本':first.label;
    return `<section class="case-overview">
      <div class="case-title">${label} <small>${cases.length?cases.length+(tests?' 条用例':' 项'):'暂无明细'}</small></div>
      ${cases.map((item,i)=>`<button data-case="${i}" data-list="${first.id}"><span>${esc(item.name)}</span>${badge(item.result)}</button>`).join('')}
      <div class="case-links">${sections.map(s=>`<button data-list="${s.id}">${s.label}${s.rows.length?' '+s.rows.length:''}</button>`).join('')}</div>
    </section>`;
  }
  // Only read the chosen task's output. A late response must not reopen a previous card.
  function loadSource(r,t){
    const path=taskDetails.sourceFile(t);
    const file=path&&artifactFile(r,path);
    if(!file){focus.source=null;return}
    const info=taskInfo(t);
    const key=[path,file.url,info.status,info.attempts,info.ended_at,info.verify?.checked_at].join('|');
    if(focus.source?.key===key)return;
    const source=focus.source={path,key,content:file.content};
    if(!file.url)return;
    source.loading=true;
    api(file.url).then(async data=>{
      source.content=data.content??data.text;
      if(isTest(t)){
        const others=[...new Set([...list(r.final_files),...list(r.workspace_files)])].filter(p=>/^test_[^/]+\.py$/.test(p)&&p!==path);
        source.extraSources=(await Promise.all(others.map(async p=>{
          const artifact=artifactFile(r,p);if(!artifact)return null;
          try{const d=artifact.url?await api(artifact.url):artifact;return {path:p,content:d.content??d.text??''}}catch{return null}
        }))).filter(Boolean);
      }
    })
      .catch(()=>{source.error=true})
      .finally(()=>{
        source.loading=false;
        if(focus?.source!==source||state.view!=='graph')return;
        render(state.run);
        renderInspector();
      });
  }
  function render(r,selection){
    const id=r.run_folder||r.id||r.title;
    const panels=[$('#taskBreakdown'),$('#testMatrix')];
    if(id!==current){
      current=id;
      focus=null;
      for(const panel of panels){
        panel.replaceChildren();
        panel._html=null;
      }
    }
    if(selection!==undefined){
      focus=selection?{taskId:selection.task_id,tests:selection==='test'||isTest(selection)}:null;
    }
    const task=focus&&r.tasks.find(t=>t.task_id===focus.taskId);
    if(state.edit||(focus?.taskId&&!task))focus=null;
    const [details,tests]=panels;
    details.hidden=!focus||focus.tests;
    tests.hidden=!focus?.tests;
    if(!focus)return;
    const qa=focus.tests,panel=qa?tests:details;
    const target=qa?task||r.tasks.find(isTest):task;
    loadSource(r,target);
    const sections=focus.sections=qa?collect(r,focus.source,target):taskDetails.sections(r,task,focus.source);
    const section=sections.find(s=>s.id===focus.tab)||sections[0];
    const rows=section.rows;
    const passed=rows.filter(c=>c.result==='通过').length;
    const title=qa?'测试清单':taskCardTitle(task)+'明细';
    const count=section.totalLabel||(focus.source?.loading?'正在读取产物…':qa?(rows.length?`已通过 <strong>${passed}</strong> / ${rows.length}`:'暂无明细'):
      `共 ${rows.length} 项`);
    const headers=section.headers||(qa?['测试角度','测试项','检查内容','结果']:['分类','条目','详细内容','状态']);
    const file=section.file||(qa||section.id==='files'?'':task.outputs?.[0]);
    const preview=file&&artifactFile(r,file);
    const editRows=['source','readme','script'].includes(section.id)&&preview&&fileEditMode(file);
    const rowClass=editRows?'matrix-row source-actions':'matrix-row';
    const html=`<div class="matrix-head"><h3>${icon(qa?'shield':roleIcon[task.role]||'file')}${esc(title)}</h3>
      <div class="matrix-tabs">${sections.map(s=>`<button aria-pressed="${s===section}" data-list="${s.id}">${s.label} <b>${s.rows.length}</b></button>`).join('')}</div>
      <span>${count}</span><button class="icon-button matrix-close" aria-label="收起明细" data-collapse>${icon('x')}</button></div>
      <div class="matrix-source">${esc(section.desc)}
      ${preview?`<button data-source="${esc(file)}">${icon('file')}${qa?'查看脚本':'查看 '+esc(file)}</button>${fileEditButton(file)}`:''}
      ${focus.source?.error?'<span>产物未能加载，重新点击任务可重试。</span>':''}</div>
      ${rows.length?`<div class="${rowClass} matrix-label">${headers.map(name=>`<span>${name}</span>`).join('')}${editRows?'<span>操作</span>':''}</div>`:''}
      ${rows.map((item,i)=>{
        const rowFile=item.file||file;
        const edit=editRows?fileEditButton(rowFile,item.line||item.entry||''):'';
        const name=item.preview?`<button class="matrix-preview" data-source="${esc(item.preview)}">${esc(item.name)}</button>`:esc(item.name);
        const line=`<div class="${rowClass}"><span>${esc(item.group)}</span><strong>${name}</strong>
          <span>${esc(item.what)}</span>${item.preview&&fileEditMode(item.preview)?fileEditButton(item.preview):badge(item.result)}
          ${edit}</div>`;
        return item.ref?`<details data-row="${i}"><summary>${line}</summary><div class="matrix-inline-detail"><strong>详细内容</strong><pre>${esc(item.ref)}</pre></div></details>`:
          `<div data-row="${i}">${line}</div>`;
      }).join('')}`;
    if(panel._html!==html){
      const openRows=[...panel.querySelectorAll('details[open][data-row]')].map(n=>n.dataset.row);
      panel.innerHTML=html;
      openRows.forEach(index=>{const row=panel.querySelector(`details[data-row="${index}"]`);if(row)row.open=true});
      panel._html=html;
    }
  }
  function jump(key='script',index){
    if(!focus)render(state.run,'test');
    if(!focus)return;
    focus.tab=key;
    render(state.run);
    const panel=$(focus.tests?'#testMatrix':'#taskBreakdown');
    const row=index==null?null:panel.querySelector(`[data-row="${Number(index)}"]`);
    if(row?.matches('details'))row.open=true;
    (row||panel).scrollIntoView({block:row?'center':'start'});
  }
  document.addEventListener('click',e=>{
    const b=e.target.closest('.task-matrix button,#inspector .case-overview button');
    if(!b)return;
    if(b.hasAttribute('data-collapse')){
      render(state.run,null);
      renderInspector();
      $('#taskGraph').scrollIntoView({block:'nearest'});
      return;
    }
    if(b.dataset.source)return openFile(b.dataset.source,{preview:true});
    if(b.dataset.list)jump(b.dataset.list,b.dataset.case);
  });
  function refreshSource(path){
    if(focus?.source?.path!==path)return;
    focus.source=null;
    if(state.view==='graph')render(state.run);
  }
  return {inspector,render,jump,refreshSource,testName};
})();
