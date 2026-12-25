/* Desktop integration checks against the local gateway. Sample interactions stay in a fresh browser profile. */
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const base=new URL(process.env.FLOWPILOT_URL||'http://127.0.0.1:8880/');
assert.equal(base.hostname,'127.0.0.1');
(async()=>{
  const browser=await chromium.launch({channel:process.env.FLOWPILOT_BROWSER||'msedge',headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[];
    page.setDefaultTimeout(10000);
    page.on('pageerror',err=>errors.push(err.message));
    await page.route('**/*',route=>{
      const req=route.request();
      if(req.method()==='GET'&&new URL(req.url()).hostname==='127.0.0.1')return route.continue();
      errors.push(req.method()+' '+req.url());
      return route.abort();
    });
    await page.goto(base.origin);
    await page.locator('#connection.ready').waitFor();
    const nav=key=>page.locator(`#side [data-page="${key}"]`).first().click();
    const f=page.frameLocator('#frames iframe:not([hidden])');
    const q=page.frameLocator('#qualityFrame');
    await nav('discuss');
    await f.locator('#ideas').waitFor();
    await nav('home');
    await page.locator('#demo').click();
    await f.locator('#nodes .task-node').first().waitFor();
    assert.equal(await f.locator('#pipeline .stage').count(),11);
    await f.locator('#executionRail').waitFor();
    assert.equal(await f.locator('#executionRail [data-rail-delivery]').count(),1);
    assert.equal(await f.locator('#executionRail iframe').count(),0);
    assert.equal(await f.locator('#metrics .metric').count(),4);
    assert.deepEqual(await f.locator('#nodes .task-node strong').allInnerTexts(),[
      '需求分析','架构设计','页面结构','样式设计','交互逻辑','测试脚本','使用说明','交付清单'
    ]);
    const matrix=f.locator('#testMatrix');
    assert.equal(await matrix.isVisible(),false);
    const details=f.locator('#taskBreakdown');
    assert.equal(await details.isVisible(),false);
    assert.equal(await f.locator('#runReports [data-report]').count(),0);
    const stage=f.locator('#pipeline [data-stage=orchestrate]');
    await stage.click();
    await f.locator('#stageDetail').waitFor();
    await stage.click();
    await f.locator('#stageDetail').waitFor({state:'hidden'});
    assert.equal(await matrix.isVisible(),false);
    const testing=f.locator('#pipeline [data-stage=test]');
    await testing.click();
    assert.equal(await matrix.isVisible(),true);
    await testing.click();
    assert.equal(await matrix.isVisible(),false);
    await testing.click();
    await f.locator('#stageDetail [data-do=close]').click();
    assert.equal(await matrix.isVisible(),false);
    for(const [width,height] of [[1280,720],[1440,900],[1600,960]]){
      await page.setViewportSize({width,height});
      await f.locator('#graphScroll').evaluate(async n=>{
        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      });
      assert.equal(await f.locator('.wave-header').count(),5);
      assert.equal(await f.locator('#edges path.edge').count(),12);
      assert(await f.locator('#graphScroll').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
      assert.deepEqual(await f.locator('.task-node strong').evaluateAll(nodes=>
        nodes.filter(n=>n.scrollWidth>n.clientWidth).map(n=>n.innerText)),[]);
    }
    for(const [task,tab,rows] of [
      ['A1','scope',8],['A2','components',3],['A3','source',13],['A4','source',11],
      ['A5','source',11],['A7','guide',6],['A8','files',8]
    ]){
      await f.locator('#nodes [data-task='+task+']').click();
      await details.locator('.matrix-tabs [data-list='+tab+'][aria-pressed=true]').waitFor();
      assert.equal(await matrix.isVisible(),false);
      assert.equal(await details.locator('[data-row]').count(),rows);
      assert.equal(await f.locator('#inspector [data-case]').count(),rows);
      assert.equal(await f.locator('#inspector [data-modify-file]').count(),1);
      if(tab==='source'){
        const edits=details.locator('[data-edit-entry]');
        assert.equal(await edits.count(),rows);
        assert.equal(await details.locator('.matrix-source .edit-output').count(),1);
        await edits.last().click();
        await f.locator('#editorDialog[open]').waitFor();
        assert.equal(await details.locator('details[open]').count(),0);
        assert.ok(await f.locator('#fileEditor').isEditable());
        assert.ok(await f.locator('#fileEditor').evaluate(el=>el.selectionEnd>el.selectionStart));
        await f.locator('#editorDialog .icon-button').click();
        await f.locator('#inspector [data-case="0"]').click();
        assert.match(await details.locator('details[open] pre').innerText(),/^\d+ /);
        assert.equal(await details.locator('details[open] .matrix-inline-detail').isVisible(),true);
      }
      if(task==='A7'){
        await details.locator('button[data-list=readme]').click();
        assert.match(await details.innerText(),/README.py/);
      }
    }
    assert.equal(await details.locator('[data-row] [data-modify-file]').count(),8);
    await details.locator('[data-row] [data-modify-file="app.js"]').click();
    await f.locator('#editorDialog[open]').waitFor();
    assert.equal(await f.locator('#fileEditor').isEditable(),true);
    assert.equal(await f.locator('#saveFile').innerText(),'保存副本');
    await f.locator('#editorDialog .icon-button').click();
    await details.locator('[data-collapse]').click();
    assert.equal(await details.isVisible(),false);
    await f.locator('#tabs [data-view=events]').click();
    await f.locator('#eventsView [data-do=play]').waitFor();
    await f.locator('#tabs [data-view=graph]').click();
    await f.locator('#zoomIn').click();
    assert.notEqual(await f.locator('#zoomLabel').innerText(),'100%');
    await f.locator('#fitBtn').click();
    assert.equal(await f.locator('#zoomLabel').innerText(),'100%');
    await f.locator('#expandGraph').click();
    assert.equal(await f.locator('#inspector').isVisible(),false);
    await f.locator('#nodes [data-task=A6]').click();
    await f.locator('#inspector .case-overview').waitFor();
    assert.equal(await details.isVisible(),false);
    assert.equal(await matrix.isVisible(),true);
    await f.locator('#nodes [data-task=A3]').click();
    assert.equal(await matrix.isVisible(),false);
    await f.locator('#nodes [data-task=A6]').press('Enter');
    assert.equal(await matrix.isVisible(),true);
    assert.equal(await f.locator('#inspector [data-case]').count(),8);
    await f.locator('#inspector [data-case="0"]').click();
    assert.match(await f.locator('#testMatrix details[open]').innerText(),/test_board_three_views_and_toolbar/);
    await f.locator('#testMatrix [data-source]').click();
    await f.locator('#editorDialog[open]').waitFor();
    assert.match(await f.locator('#fileEditor').inputValue(),/class WebArtifactTest/);
    await f.locator('#editorDialog .icon-button').click();
    for(const [key,count] of Object.entries({probes:12,desktop:10,general:4,script:8})){
      await f.locator('#testMatrix .matrix-tabs [data-list='+key+']').click();
      assert.equal(await f.locator('#testMatrix [data-row]').count(),count);
      assert.equal(await f.locator('#testMatrix [data-row] .badge.green').count(),count);
    }
    await page.reload();
    await f.locator('#nodes .task-node').first().waitFor();
    assert.equal(await matrix.isVisible(),false);
    await nav('quality');
    await q.locator('#projectExtra:not([hidden])').waitFor();
    await page.reload();
    assert.equal(await q.locator('#nsVal').innerText(),'1.00');
    assert.match(await q.locator('#scnNote').innerText(),/暂缓上线/);
    assert.deepEqual(await q.locator('.weight b').allTextContents(),['60%','30%','10%']);
    for(const name of ['severe','normal','rework','offline','project']){
      if(name!=='project'&&(await q.locator('#demoToggle').getAttribute('open'))===null)
        await q.locator('#demoToggle>summary').click();
      await q.locator(`[data-s="${name}"]`).first().click();
      if(name==='severe')assert.match(await q.locator('#nsGrade').innerText(),/blocked/);
      if(name==='offline')assert.match(await q.locator('#layers').innerText(),/N\/A/);
      if(name!=='project')assert.match(await q.locator('#source').innerText(),/演示场景/);
    }
    for(const key of ['acceptance','evaluate','remediate','online-eval','verification','usage']){
      await q.locator(`[data-report="${key}"]`).click();
      const section=f.locator('#stageDetail:visible,#reportDetail:visible');
      await section.waitFor();
      assert.equal(await page.locator('#screenTitle').innerText(),'质量评测');
      if(key==='acceptance')assert.match(await section.innerText(),/无法验证/);
      if(key==='online-eval'){
        assert.equal(await section.locator('[data-step]').count(),7);
        await section.locator('[data-step]').last().click();
      }
      await f.locator('#backToQuality').click();
    }
    await q.locator('#openDelivery').click();
    const app=f.frameLocator('.product-frame');
    await app.locator('#new-task').click();
    await app.locator('#f-title').fill('桌面预览交互验证');
    await app.locator('button[type=submit]').click();
    const task=app.getByText('桌面预览交互验证',{exact:true}).first();
    await task.waitFor();
    await nav('execute');
    await f.locator('.task-node').first().waitFor();
    await nav('delivery');
    await task.waitFor();
    const [download]=await Promise.all([page.waitForEvent('download'),f.locator('a[download]').click()]);
    assert.equal(await download.failure(),null);
    assert.deepEqual(errors,[]);
    console.log('PASS desktop, graph, test matrix and script preview, reports, scenarios, delivery interaction and ZIP');
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});

