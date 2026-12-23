/* Run against a local workbench using only offline fixtures and fresh run IDs. */
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const url = new URL('/assignment-2/?view=pipeline', process.env.FLOWPILOT_URL);
assert.equal(url.hostname, '127.0.0.1');

(async () => {
  const browser = await chromium.launch({channel:'msedge', headless:true});
  const page = await browser.newPage({viewport:{width:1280, height:760}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(30000);
  const wait = status => page.waitForFunction(s => state.run?.status === s, status);
  const load = async () => {
    await page.goto(url.href);
    await page.waitForFunction(() => state.connected && state.run?.run_folder === '交付样例-网页');
  };
  async function pause() {
    await page.evaluate(() => window.scrollTo(0,document.body.scrollHeight));
    await page.waitForFunction(() => {
      const el = document.querySelector('#pauseBtn');
      return !el.disabled && el.getBoundingClientRect().bottom < 100 && el.getBoundingClientRect().top >= 0;
    });
    await page.click('#pauseBtn');
    await wait('paused');
  }
  async function open(name) {
    await page.click('#editArtifactsBtn');
    await page.click('[data-artifact="'+name+'"]');
    await page.waitForSelector('#editorDialog[open]');
    assert.equal(await page.isEditable('#fileEditor'),true);
    return page.inputValue('#fileEditor');
  }
  async function checkEdit(name, marker) {
    const text = await page.evaluate(name => api('/api/run/'+state.liveId+'/workspace-file?path='+name),name);
    assert.ok(text.content.includes(marker));
    assert.ok(await page.evaluate(name=>state.run.human_edited.includes(name),name));
  }
  try {
    await load();
    await page.evaluate(() => {
      const spec = state.data.specs.find(s=>s.name==='todo-cli-full.json').spec;
      registerImportedSpec(spec,{name:'pause-test'});
    });
    await wait('pending');
    assert.equal(await page.isVisible('#pauseBtn'),true);
    assert.equal(await page.isDisabled('#pauseBtn'),true);
    await page.click('#startBtn');
    await page.waitForFunction(() => state.run.state.tasks?.A1?.status === 'running');
    assert.equal(await page.locator('#pipeline [data-stage]').count(),11);
    assert.equal(await page.evaluate(()=>state.run.state.tasks.A1.status),'running');
    await pause();
    const id = await page.evaluate(()=>state.liveId);
    await page.reload();
    await wait('paused');
    assert.equal(await page.evaluate(()=>state.liveId),id);
    const initial = await open('analysis.md');
    await page.fill('#fileEditor',initial+'\n\nPAUSE_EDIT_CLI\n');
    await page.click('#saveFile');
    await page.waitForFunction(()=>document.querySelector('#editorMessage').textContent.includes('已保存'));
    await page.click('#editorDialog .dialog-head button');
    await page.click('#resumeBtn');
    await wait('done');
    await checkEdit('analysis.md','PAUSE_EDIT_CLI');
    // Legacy CLI runs have task states but no 11-stage verification report.
    assert.match(await page.innerText('#pipeline'),/0 \/ 11/);
    assert.equal(await page.evaluate(()=>state.run.state.tasks.A1.status),'done');
    assert.doesNotMatch(await page.innerText('#pipeline'),/作业 2 尚未运行/);
    console.log('PASS imported spec, sticky pause, reload, save and resume');

    await load();
    const design={
      spec_id:'A1-TODO',title:'日常待办网页设计规格',goal:'交付支持增删和勾选完成的待办网页。',
      requirements:['R1 添加待办','R2 勾选完成','R3 删除任务','R4 显示未完成数量','R5 刷新后恢复','R6 清爽的页面'],
      tasks:[{task_id:'T1',name:'实现网页',description:'展示任务列表',depends_on:[]}],
      acceptance:['网页提供添加、勾选、删除和数量展示。','刷新后数据保留。']
    };
    await page.evaluate(spec=>registerImportedSpec(spec,{name:'web-design-test'}),design);
    assert.equal(await page.innerText('#startBtn'),'运行全流程');
    await page.click('#startBtn');
    await wait('running');
    await pause();
    assert.equal(await page.isDisabled('#editArtifactsBtn'),true);
    await page.click('#resumeBtn');
    await page.waitForFunction(() => state.run.state.tasks?.A1?.status === 'running');
    await pause();
    const webId = await page.evaluate(()=>state.liveId);
    await page.reload();
    await wait('paused');
    assert.equal(await page.evaluate(()=>state.liveId),webId);
    assert.equal(await page.evaluate(()=>!!state.run.test.passed),false);
    const note = await open('analysis.md');
    await page.fill('#fileEditor',note+'\n\nPAUSE_EDIT_WEB\n');
    await page.click('#saveResume');
    await page.waitForFunction(()=>state.run.gate?.task_id==='test-1');
    const current=await page.evaluate(()=>state.run);
    assert.deepEqual(current.spec_data,design);
    assert.ok(current.workspace_files.includes('index.html'));
    assert.ok(!current.workspace_files.includes('todo.py'));
    assert.equal(new Set(current.plan.tasks.map(t=>t.spec_ref)).size,design.requirements.length);
    await checkEdit('analysis.md','PAUSE_EDIT_WEB');
    console.log('PASS web stage pause, task batch pause, resume to test review');

    await page.setViewportSize({width:390,height:844});
    await pause();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await open('test_web.py');
    await page.fill('#fileEditor','def invalid(');
    await page.click('#saveResume');
    await page.waitForFunction(()=>document.querySelector('#editorMessage').textContent.includes('语法错误'));
    assert.equal(await page.inputValue('#fileEditor'),'def invalid(');
    await page.click('#editorDialog .dialog-head button');
    const css = await open('styles.css');
    await page.fill('#fileEditor',css+'\n/* PAUSE_EDIT_CSS */\n');
    await page.click('#saveResume');
    await page.waitForFunction(()=>state.run.gate?.task_id==='test-2');
    await checkEdit('styles.css','PAUSE_EDIT_CSS');
    await page.click('#reviewCard [data-decision=approve]');
    await page.waitForFunction(()=>state.run.can_pause===false);
    const rejected = await page.request.post(new URL('api/run/'+webId+'/pause',url).href,{data:{}});
    assert.equal(rejected.status(),409);
    await wait('done');
    assert.ok(await page.evaluate(()=>state.run.pipeline.passed && state.run.pipeline.stages.length===11));
    assert.match(await page.innerText('#pipeline'),/11 \/ 11/);
    assert.equal(await page.evaluate(()=>state.liveId),webId);
    assert.deepEqual(errors,[]);
    console.log('PASS mobile, S6 retest after edits, review and all 11 stages');
  } catch(e) {
    console.error(await page.evaluate(()=>[state.run?.id,state.run?.status,state.run?.gate,state.run?.logs?.slice(-5),document.body.innerText.slice(0,450)]));
    throw e;
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
