// Exercise a saved design and a draft in browser memory. No workflow requests.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const base = new URL(process.env.FLOWPILOT_URL || 'http://127.0.0.1:8880/');
assert.equal(base.hostname, '127.0.0.1');

(async () => {
  const browser = await chromium.launch({channel:'msedge',headless:true});
  const page = await browser.newPage({viewport:{width:1600,height:950}});
  const errors = [];
  page.on('pageerror', error=>errors.push(error.message));
  page.setDefaultTimeout(8000);
  await page.route('**/*',route=>{
    const request=route.request();
    if(request.method()==='GET' && new URL(request.url()).origin===base.origin)return route.continue();
    errors.push(request.url());
    return route.abort();
  });
  try {
    await page.goto(new URL('/assignment-1/?run=a1-20261218-141723-4af1c9',base).href);
    await page.waitForSelector('.build-guide',{state:'attached'});
    await page.click('#tabs [data-tab=design]');
    const guide=page.locator('.build-guide');
    assert.equal(await guide.locator('.build-task').count(),7);
    await page.click('table [data-build-link=T3]');
    const t3=guide.locator('[data-build-id=T3]');
    assert.match(await t3.innerText(),/删除另一条“购买牛奶”/);
    assert.equal(await t3.locator('article').count(),2);
    assert.equal(await t3.locator('.build-cases li').count(),5);
    await t3.locator('[data-build-link=T4]').click();
    assert.equal(await guide.locator('.build-task[open]').count(),2);
    await guide.locator('[data-build-all]').click();
    assert.equal(await guide.locator('details:not([open])').count(),0);
    assert.match(await guide.innerText(),/里程碑/);
    await page.setViewportSize({width:390,height:844});
    assert.ok(await guide.evaluate(el=>el.scrollWidth<=el.clientWidth));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await guide.locator('[data-build-all]').click();
    assert.equal(await guide.locator('[open]').count(),0);
    await page.evaluate(()=>{
      const draft={tasks:[{task_id:'T1',name:'页面',description:'第一稿'}]};
      renderDesign(draft,{}, {},'draft');
      document.querySelector('.build-task').open=true;
      draft.tasks[0].implementation_steps=['建立表单','检查 <input> 标签'];
      renderDesign(draft,{}, {},'draft');
    });
    assert.match(await guide.innerText(),/检查 <input> 标签/);
    assert.equal(await guide.locator('input').count(),0);
    await page.evaluate(()=>renderDesign({tasks:[{task_id:'T1',name:'另一份设计'}]}, {}, {}, 'other'));
    assert.equal(await guide.locator('[open]').count(),0);
    assert.deepEqual(errors,[]);
    console.log('PASS saved design, task links, all sections, phone layout, draft updates and run isolation');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
