/* Read-only browser tests. Fixture changes below are confined to browser memory. */
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const fs=require('node:fs');
const {chromium}=require('playwright');
const base=new URL(process.env.FLOWPILOT_URL||'http://127.0.0.1:8880/assignment-2/');
assert.equal(base.hostname,'127.0.0.1');

(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const page=await browser.newPage({viewport:{width:1366,height:920}});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  page.setDefaultTimeout(10000);
  await page.route('**/*',route=>{
    const req=route.request();
    if(req.method()==='GET'&&new URL(req.url()).hostname==='127.0.0.1')return route.continue();
    errors.push(req.method()+' '+req.url());
    return route.abort();
  });
  const detail=page.locator('#stageDetail'), reports=page.locator('#reportDetail');
  let panel=detail;
  async function open(key) {
    const isReport=['usage','acceptance','verification','events'].includes(key);
    const button=page.locator(isReport?'[data-report="'+key+'"]':'[data-stage="'+key+'"]');
    panel=isReport?reports:detail;
    if(await button.getAttribute('aria-expanded')!=='true')await button.click();
    await panel.waitFor();
    const above=page.locator(isReport?'#runReports':'#pipeline');
    const a=await above.boundingBox(), b=await panel.boundingBox();
    assert.ok(b.y>=a.y+a.height-1&&b.y<a.y+a.height+24,'detail must open below '+key);
    return panel.innerText();
  }
  try {
    base.searchParams.set('view','reports');
    await page.goto(base.href);
    await page.waitForFunction(()=>state.run?.run_folder==='交付样例-网页');
    const {contract}=await (await page.request.get(new URL('api/visual/runs',base).href)).json();
    assert.equal(contract.total_stages,11);
    const real=await page.evaluate(()=>state.run);
    assert.equal(real.pipeline.stages.length,contract.total_stages);
    assert.equal(await page.locator('#pipeline button[data-stage]').count(),11);
    const graphView=page.locator('#graphView'), planning=page.locator('#planningFlow');
    const toggle=planning.locator('.flow-row').filter({has:page.locator('[data-flow-stage=orchestrate]')}).locator('[data-toggle-graph]');
    assert.equal(await toggle.getAttribute('aria-expanded'),'false');
    assert.ok(await page.locator('#taskGraph').isHidden());
    assert.ok(await page.locator('#inspector').isHidden());
    assert.equal(await graphView.locator('.flow-heading:visible').count(),1);
    const s4=graphView.locator('[data-flow-stage=orchestrate]'),s5=graphView.locator('[data-flow-stage=execute]');
    assert.ok((await s5.boundingBox()).y-(await s4.boundingBox()).y<100);
    await toggle.click();
    const diagram=await page.locator('#taskGraph').boundingBox();
    assert.ok(diagram.y>(await s4.boundingBox()).y&&diagram.y+diagram.height<=(await s5.boundingBox()).y);
    assert.equal(await page.locator('.task-node').count(),real.plan.tasks.length);
    assert.deepEqual(await page.locator('.node-main strong').allTextContents(),
      ['需求分析','架构设计','页面结构','样式设计','交互逻辑','测试脚本','使用说明','交付清单']);
    assert.ok(await page.locator('.node-main strong').evaluateAll(els=>els.every(el=>el.scrollWidth<=el.clientWidth)));
    await page.click('[data-task=A6]');
    assert.equal(await page.innerText('.inspector-description'),real.tasks.find(t=>t.task_id==='A6').description);
    assert.deepEqual(await page.locator('#graphView [data-flow-stage]').evaluateAll(nodes=>nodes.map(n=>n.dataset.flowStage)),
      contract.stages.map(s=>s.key));
    const item=name=>graphView.locator('[data-flow-item="'+name+'"]');
    const execution=page.locator('#flow-execute'), dialog=page.locator('#editorDialog');
    async function previewFile(container,path,expected){
      await container.getByRole('button',{name:'查看 '+path,exact:true}).click();
      await dialog.waitFor();
      assert.equal(await dialog.locator('#editorTitle').innerText(),path);
      assert.equal(await dialog.locator('#fileEditor').inputValue(),expected.replace(/\r\n?/g,'\n'));
      assert.ok(await dialog.locator('#fileEditor').evaluate(el=>el.readOnly));
      assert.ok(await dialog.locator('#saveFile').isHidden()&&await dialog.locator('#saveResume').isHidden());
      assert.ok(await dialog.locator('#downloadFile').isVisible());
      await page.keyboard.press('Escape');
      await dialog.waitFor({state:'hidden'});
    }
    await item('execute-progress').click();
    assert.equal(await execution.locator('[data-preview-output]').count(),real.final_files.length);
    const originals={};
    for(const path of real.final_files){
      const url=new URL('api/history/file',base);
      url.search=new URLSearchParams({dir:real.output_dir,path}).toString();
      originals[path]=(await (await page.request.get(url.href)).json()).content;
      await previewFile(execution,path,originals[path]);
    }
    await item('execute-outputs').click();
    await previewFile(execution,'test_web.py',originals['test_web.py']);
    await item('execute-outputs').click();
    await open('execute');
    await previewFile(detail,'analysis.md',originals['analysis.md']);
    await detail.locator('[data-do=close]').click();
    await page.evaluate(()=>{
      state.run.state.tasks.A1.outputs.push('缺失.md','a & b.md');
      state.run.files=[{path:'a & b.md',content:'<b>原文</b>'}];
      render();
    });
    await item('execute-progress').click();
    const firstRow=execution.locator('tbody tr').first();
    assert.equal(await firstRow.locator('[data-preview-output]').count(),2);
    assert.match(await firstRow.innerText(),/未收录/);
    await previewFile(firstRow,'a & b.md','<b>原文</b>');
    await item('execute-progress').click();
    await page.evaluate(original=>{state.run=original;render()},real);
    console.log('PASS S5 previews, all archived files, output list, stage details, multiple and missing files');
    await item('intake-requirements').click();
    assert.equal(await planning.locator('#flow-intake li').count(),real.intake.requirements.length);
    const req=real.intake.requirements[0];
    assert.ok((await planning.locator('#flow-intake').innerText()).includes(req.acceptance[0]));
    assert.doesNotMatch(await planning.locator('#flow-intake').innerText(),/"acceptance":/);
    await item('review-findings').click();
    assert.ok((await planning.locator('#flow-review').innerText()).includes(real.review.findings[0].message));
    await item('decompose-coverage').click();
    assert.equal(await planning.locator('#flow-decompose tbody tr').count(),Object.keys(real.task_list.coverage.requirements).length);
    await item('orchestrate-waves').click();
    assert.equal(await planning.locator('#flow-orchestrate tbody tr').count(),real.plan.waves.length);
    await item('orchestrate-path').click();
    assert.ok((await planning.locator('#flow-orchestrate').innerText()).includes(real.plan.critical_path.join(' → ')));
    await item('execute-verify').click();
    assert.equal(await graphView.locator('#flow-execute tbody tr').count(),real.tasks.length);
    await toggle.click();
    assert.ok(await page.locator('#taskGraph').isHidden());
    assert.ok(await page.locator('#inspector').isHidden());
    await page.evaluate(()=>render());
    assert.equal(await toggle.getAttribute('aria-expanded'),'false');
    assert.equal(await graphView.locator('.flow-detail:visible').count(),5);
    await page.setViewportSize({width:390,height:880});
    assert.ok(await graphView.evaluate(el=>el.scrollWidth<=el.clientWidth));
    await toggle.click();
    assert.ok(await page.locator('#taskGraph').isVisible());
    await toggle.click();
    assert.ok(await page.locator('#inspector').isHidden());
    await page.setViewportSize({width:1366,height:920});
    await toggle.click();
    assert.ok(await page.locator('#taskGraph').isVisible());
    assert.equal(await page.locator('[data-task=A6]').getAttribute('aria-pressed'),'true');
    assert.ok(await page.locator('.inspector-description').isVisible());
    for(const name of ['intake-requirements','review-findings','decompose-coverage','orchestrate-path','execute-verify'])await item(name).click();
    await planning.locator('[data-flow-stage=decompose]').click();
    assert.equal(await detail.getAttribute('data-key'),'decompose');
    await detail.locator('[data-do=close]').click();
    console.log('PASS continuous S1–S11, optional S4 graph, S1–S5 evidence, mobile layout and selection restore');
    await page.click('[data-jump-tests]');
    const flow=page.locator('#graphFlow');
    assert.deepEqual(await flow.locator('[data-flow-check] strong').allTextContents(),
      ['自动化单元测试','项目入口运行','业务功能验收','独立目录复验']);
    assert.deepEqual(await flow.locator('[data-flow-stage]').evaluateAll(nodes=>nodes.map(n=>n.dataset.flowStage)),
      contract.stages.slice(5).map(s=>s.key));
    assert.equal(await flow.locator('[data-flow-check].ok').count(),4);
    assert.match(await flow.locator('[data-flow-check="0"]').innerText(),/8 条用例/);
    await flow.locator('[data-flow-check="0"]').click();
    assert.equal(await flow.locator('#flowCheckDetail .qa-results li.ok').count(),8);
    assert.match(await flow.locator('#flowCheckDetail').innerText(),/test_business_content_from_spec/);
    assert.match(await flow.locator('#flowCheckDetail').innerText(),/test_glassmorphism_visual_system/);
    await flow.locator('[data-flow-check="2"]').click();
    assert.equal(await flow.locator('#flowCheckDetail .qa-results li').count(),real.test.checks[2].checks.length);
    await flow.locator('#flowCheckDetail summary').click();
    assert.ok((await flow.locator('#flowCheckDetail').innerText()).includes(real.test.checks[2].evidence));
    await flow.locator('[aria-controls=flow-integrate]').click();
    await flow.locator('#flow-integrate summary').click();
    assert.equal(await flow.locator('#flow-integrate .qa-results li').count(),real.integration.interface_checks.length);
    await flow.locator('[aria-controls=flow-integrate]').click();
    assert.equal(await flow.locator('[aria-controls=flow-output]').count(),real.delivery.checks.length+1);
    await flow.locator('[data-flow-item=output-matrix]').click();
    assert.match(await flow.locator('#flow-output').innerText(),/无法验证/);
    assert.deepEqual(await flow.locator('[data-phase] strong').allTextContents(),['离线模板链路','接入真实模型','全流程复测']);
    assert.equal(await flow.locator('.is-current').getAttribute('data-phase'),real.evaluation.phase.current);
    await flow.locator('[data-phase=offline-template]').click();
    assert.match(await flow.locator('#flow-evaluate').innerText(),/技术层 60%/);
    await flow.locator('[data-phase=full-verification]').click();
    assert.match(await flow.locator('#flow-evaluate').innerText(),/返工率/);
    assert.equal(await flow.locator('[data-online-step]').count(),7);
    await flow.locator('[data-online-step="6"]').click();
    assert.match(await flow.locator('#flow-online-eval').innerText(),/回归集为空/);
    await page.evaluate(()=>{
      state.run.remediation={final_action:'accept',verdict:'accepted',timeline:[
        {cycle:1,action:'rerun',improved:false,after_grade:'fail'},
        {cycle:1,escalated_to:'regenerate'},
        {cycle:2,action:'regenerate',improved:true,after_grade:'pass',after_north:.89}
      ]};
      state.run.evaluation.phase.current='model-connected';
      render();
    });
    assert.equal(await flow.locator('.is-current').getAttribute('data-phase'),'model-connected');
    await flow.locator('[aria-controls=flow-remediate]').click();
    assert.match(await flow.locator('#flow-remediate').innerText(),/升级至重新生成/);
    assert.match(await flow.locator('#flow-remediate').innerText(),/第 2 轮[\s\S]*89%/);
    await page.evaluate(()=>{
      state.run.remediation={verdict:'planned',final_action:'rerun',timeline:[
        {cycle:1,action:'rerun',planned:true,detail:'仅生成计划'}
      ]};
      state.run.evaluation.phase.current='full-verification';
      render();
    });
    assert.equal(await flow.locator('.is-current').getAttribute('data-phase'),'full-verification');
    assert.match(await flow.locator('#flow-remediate').innerText(),/仅计划 · 未执行/);
    assert.doesNotMatch(await flow.locator('[aria-controls=flow-remediate]').innerText(),/复评|放行/);
    await page.evaluate(original=>{state.run=original;render()},real);
    await page.click('[data-view=artifacts]');
    const artifacts=page.locator('#artifactsView');
    assert.equal(await artifacts.locator('#businessAcceptance .qa-results li').count(),12);
    const unit=artifacts.locator('.check-detail').filter({hasText:'自动化单元测试'});
    await unit.locator('.check-card').click();
    assert.equal(await unit.locator('.qa-results li').count(),8);
    await page.click('[data-view=graph]');
    await flow.locator('[data-flow-stage=test]').click();
    assert.equal(await detail.getAttribute('data-key'),'test');
    await detail.locator('[data-do=close]').click();
    await page.evaluate(()=>{
      state.run.test={};state.run.pipeline={};state.run.verification={};state.run.stage_files={};
      state.run.evaluation={};state.run.remediation={};state.run.delivery={};state.run.online={};
      state.run.integration={};state.run.acceptance={};
      render();
    });
    assert.deepEqual(await flow.locator('[data-flow-check] small').allTextContents(),Array(4).fill('待执行'));
    assert.equal(await flow.locator('#flowCheckDetail pre').count(),0);
    assert.equal(await flow.locator('.is-current').count(),0);
    assert.equal(await flow.locator('[data-phase]').count(),3);
    assert.match(await flow.locator('[aria-controls=flow-remediate]').innerText(),/处置规则/);
    await page.evaluate(()=>{
      state.run.plan={};state.run.results={};state.run.state={};render();
    });
    assert.deepEqual(await planning.locator('[aria-controls=flow-orchestrate] small').allTextContents(),Array(4).fill('待执行'));
    assert.match(await toggle.innerText(),/依赖预览/);
    assert.match(await item('execute-verify').innerText(),/待执行/);
    await page.evaluate(()=>{state.run.tasks=[];state.run.task_list={};render()});
    assert.equal(await page.locator('#graphView [data-flow-stage]:visible').count(),11);
    assert.equal(await toggle.count(),0);
    assert.ok(await page.locator('#taskGraph').isHidden());
    assert.match(await item('decompose-tasks').innerText(),/待执行/);
    await page.evaluate(()=>{
      state.run.test={passed:false,protocol:{steps:['unit-test','custom-check','run-project']},
        checks:[{name:'unit-test',exit_code:1,stderr:'<img src=x>'},{name:'custom-check',applicable:false}]};
      render();
    });
    assert.deepEqual(await flow.locator('[data-flow-check] small').allTextContents(),['未通过','N/A','未记录']);
    if(await flow.locator('[data-flow-check="0"]').getAttribute('aria-expanded')!=='true')
      await flow.locator('[data-flow-check="0"]').click();
    assert.match(await flow.locator('#flowCheckDetail').innerText(),/<img src=x>/);
    assert.equal(await flow.locator('img').count(),0);
    await page.setViewportSize({width:390,height:880});
    assert.ok(await flow.evaluate(el=>el.scrollWidth<=el.clientWidth));
    await page.setViewportSize({width:1366,height:920});
    await page.evaluate(original=>{state.run=original;render()},real);
    console.log('PASS short titles, S6 protocol and evidence, S7–S11 links, pending and partial reports');
    const task=page.locator('[data-task=A2]');
    await task.scrollIntoViewIfNeeded();
    const position=()=>page.evaluate(()=>[scrollY,document.querySelector('#graphScroll').scrollLeft,document.querySelector('#graphScroll').scrollTop]);
    const before=await position();
    await task.click();
    assert.match(await page.innerText('#inspector'),/A2/);
    assert.deepEqual(await position(),before);
    await page.click('#zoomIn');
    await page.click('#fitBtn');
    await page.evaluate(()=>scrollTo(0,0));
    assert.equal(real.validation.passed,true);
    assert.ok(!real.validation.findings.some(f=>f.code==='legacy_requirement_format'));
    assert.match(await open('intake'),/模板校验[\s\S]*通过/);
    assert.match(await open('review'),/完整性/);
    assert.equal(await detail.locator('.vr-checks .ok').count(),4);
    assert.equal(await detail.locator('.vr-markdown tbody tr').count(),4);
    assert.match(await open('decompose'),/覆盖矩阵/);
    assert.equal(await detail.locator('.vr-checks .ok').count(),5);
    assert.equal(await detail.locator('.vr-markdown table').count(),2);
    assert.doesNotMatch(await detail.innerText(),/"acceptance":/);
    const plan=await open('orchestrate');
    for(const field of ['WBS','关键路径','最早开始 ES','浮动时间'])assert.ok(plan.includes(field));
    assert.equal(await detail.locator('svg[aria-label="任务依赖 DAG"] rect').count(),real.plan.tasks.length);
    assert.equal(await page.evaluate(()=>scrollY),0);
    assert.equal(await page.locator('#stageDetail .vr-body').evaluate(el=>el.scrollHeight>el.clientHeight),true);
    await detail.locator('[data-do=close]').click();
    assert.ok(await detail.isHidden());
    console.log('PASS graph, inspector, selection, scrolling, S1 validation, S2/S3 Markdown and checks, S4 plan');
    for(const width of [1366,1600]) {
      await page.setViewportSize({width,height:900});
      for(const stage of contract.stages) {
        const detail=await open(stage.key);
        assert.ok(detail.includes(stage.name),stage.key);
        assert.ok(detail.includes(stage.state_file));
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`${width} ${stage.key}`);
      }
      for(const report of ['usage','acceptance','verification','events']) {
        await open(report);
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`${width} ${report}`);
      }
    }
    console.log('PASS 11 contract stages and 4 panels, desktop widths');
    await page.setViewportSize({width:1366,height:920});
    await panel.locator('[data-filter]').selectOption('online-eval');
    await panel.locator('[data-do=next]').click();
    assert.equal(await panel.locator('.vr-log article').count(),1);
    await panel.locator('[data-do=play]').click();
    assert.ok(await panel.locator('.vr-log article').count()>1);
    await panel.locator('[data-do=reset]').click();
    assert.equal(await panel.locator('.vr-log article').count(),real.events.filter(e=>e.stage==='online-eval').length);
    assert.match(await open('acceptance'),/禁止上线.*hold/);
    assert.match(await open('usage'),/未返回 usage/);
    assert.match(await open('verification'),/最终态/);
    assert.match(await open('online-eval'),/回归集为空，无需验证/);
    for (let i=0;i<7;i++) {
      await panel.locator(`[data-step="${i}"]`).click();
      assert.equal(await panel.locator('article h4').first().innerText(),real.online.flow[i]);
    }
    assert.match(await open('evaluate'),/N\/A/);
    await open('output');
    const download=page.waitForEvent('download');
    await panel.locator('a[download]').click();
    const body=fs.readFileSync(await (await download).path());
    assert.equal(crypto.createHash('sha256').update(body).digest('hex'),real.delivery.zip_sha256);
    await panel.locator('[data-do=delivery]').click();
    await page.frameLocator('.web-preview').locator('body').waitFor();
    console.log('PASS event filtering and replay, online evaluation steps, archive hash and preview');
    await page.evaluate(()=>{
      const run=state.run;
      run.validation={passed:false,schema_version:'1.0',blockers:[{code:'duplicate',ref:'REQ-1',message:'需求编号重复'}]};
      run.stage_files.intake.verification.passed=false;
      for(const [key,n] of [['review',4],['decompose',5]]) {
        const v=run.stage_files[key].verification;
        v.passed=false;
        v.checks=Array.from({length:n},(_,i)=>({name:'检查 '+(i+1),passed:i>0,detail:i===0?'未达到验收条件':'已核实'}));
      }
      run.documents={
        review:'# 评审说明\n- **需要修改**\n\n| 维度 | 评分 |\n| --- | --- |\n| 可追溯性 | 80% |\n<img src=x onerror="window.bad=true">',
        decompose:'## 需求覆盖矩阵\n| 编号 | 任务 |\n| --- | --- |\n| REQ-1 | A1 |\n\n## 任务表\n| 任务 | 角色 |\n| --- | --- |\n| A1 | 分析 |'
      };
      run.task_list.coverage.uncovered=['REQ-99'];
      run.task_list.coverage.orphan_tasks=['A99'];
      run.stage_files.orchestrate.verification={passed:null,detail:'排程不适用'};
      run.verification.stages[3].passed=null;
      renderStages();
    });
    assert.match(await open('intake'),/需求编号重复/);
    assert.equal(await detail.locator('.vr-issue.red').count(),1);
    assert.match(await open('review'),/评审说明/);
    assert.equal(await detail.locator('.vr-markdown h3').count(),1);
    assert.equal(await detail.locator('li strong').last().innerText(),'需要修改');
    assert.equal(await detail.locator('img,script').count(),0);
    assert.equal(await detail.locator('.vr-markdown tbody tr').count(),1);
    assert.equal(await detail.locator('.vr-checks li').count(),4);
    assert.equal(await detail.locator('.vr-checks .bad').count(),1);
    assert.match(await open('decompose'),/REQ-99/);
    assert.equal(await detail.locator('.vr-alert').count(),2);
    assert.equal(await detail.locator('.vr-markdown table').count(),2);
    assert.equal(await detail.locator('.vr-checks li').count(),5);
    assert.match(await open('orchestrate'),/排程不适用/);
    assert.match(await detail.locator('.vr-receipt').innerText(),/N\/A/);
    await open('verification');
    assert.equal(await reports.locator('tbody tr').count(),11);
    assert.match(await reports.locator('tbody tr').nth(3).innerText(),/N\/A/);
    await reports.locator('[data-do=close]').click();
    assert.ok(await reports.isHidden());
    assert.ok(await detail.isVisible());
    await page.evaluate(original=>{state.run=original;render()},real);
    console.log('PASS validation blockers, Markdown, escaped HTML, per-item checks, uncovered and orphan tasks, N/A receipts');
    await page.evaluate(()=>{
      state.run.evaluation.severe_errors=[{message:'<script>example</script>'}];
      state.run.evaluation.north_star.gate_passed=true;
      state.run.validation={};
      state.run.documents={};
      for(const key of ['review','decompose']){
        delete state.run.stage_files[key].verification.checks;
        delete state.run.pipeline.stages.find(s=>s.key===key).verification.checks;
      }
      state.run.online.verdict='hold';
      state.run.remediation.verdict='hold';
      state.run.usage.tokens={prompt:3,completion:4,total:7};
      state.run.usage.token_reported_calls=1;
      delete state.run.results.A1.source;
      renderStages();
    });
    assert.match(await open('evaluate'),/一票否决 · blocked/);
    assert.equal(await panel.locator('script').count(),0);
    assert.match(await open('intake'),/未产出 S1/);
    assert.doesNotMatch(await detail.innerText(),/通过/);
    assert.match(await open('review'),/完整性/);
    assert.match(await detail.innerText(),/尚未产出逐项检查结果/);
    assert.match(await open('decompose'),/需求覆盖矩阵/);
    await open('verification');
    assert.match(await reports.locator('tbody tr').first().innerText(),/未产出校验/);
    assert.match(await reports.locator('tbody tr').nth(1).innerText(),/缺少逐项检查/);
    assert.match(await open('execute'),/来源未知/);
    assert.match(await open('remediate'),/禁止上线/);
    assert.match(await open('online-eval'),/禁止上线/);
    assert.match(await open('usage'),/总 token 7/);
    assert.match(await page.innerText('#pipeline'),/流程完成/);
    await page.evaluate(()=>{
      for(const key of ['verification','pipeline','evaluation','remediation','online']) delete state.run[key];
      state.run.events=[];
      delete state.run.stage_files.execute;
      renderStages();
    });
    assert.equal(await page.locator('[data-stage=execute].idle').count(),1);
    for(const [key,message] of Object.entries({execute:'尚未执行',evaluate:'尚未运行评测',remediate:'本次运行未产生处置结论','online-eval':'本次运行未做线上评测',verification:'本次运行未产出验证回执',events:'本次运行没有事件记录'})) {
      assert.ok((await open(key)).includes(message),key);
    }
    await page.selectOption('#runFolder','web-premium');
    await page.waitForFunction(()=>state.run.run_folder==='web-premium');
    assert.ok(await page.locator('#taskGraph').isHidden());
    assert.equal(await flow.locator('[aria-expanded=true]').count(),0);
    assert.equal(await flow.locator('.is-current').count(),0);
    assert.match(await open('evaluate'),/尚未运行评测/);
    assert.equal((await page.request.get(new URL('api/visual/report?run=../src',base).href)).status(),404);
    assert.deepEqual(errors,[]);
    console.log('PASS veto precedence, N/A, hold, unknown source, missing reports, run switching and path checks');
  }finally {await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
