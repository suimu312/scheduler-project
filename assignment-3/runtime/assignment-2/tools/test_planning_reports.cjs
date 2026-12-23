/* Fresh offline runs on an isolated local copy. No synthetic stage receipts. */
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const url = new URL('/assignment-2/?view=pipeline', process.env.FLOWPILOT_URL);
assert.equal(url.hostname, '127.0.0.1');

(async () => {
  const browser = await chromium.launch({channel:'msedge', headless:true});
  try {
    const page = await browser.newPage({viewport:{width:390, height:844}});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.setDefaultTimeout(12000);
    await page.goto(url.href);
    await page.waitForFunction(() => state.connected && state.run?.run_folder === '交付样例-网页');
    const original = await page.evaluate(() => state.run.intake);
    const detail = page.locator('#stageDetail');
    for (const stage of ['review','decompose']) {
      await page.click('[data-stage="'+stage+'"]');
      const rows = detail.locator('.vr-checks li');
      assert.equal(await rows.count(), stage==='review'?4:5);
      assert.ok(await rows.evaluateAll(items=>items.every(el=>el.scrollWidth<=el.clientWidth)));
    }
    await page.selectOption('#modeSelect','offline');
    if(await page.isChecked('#slowMode'))await page.click('label.switch-label .switch');
    async function failedRun(spec, stage, count) {
      await page.click('#editSpec');
      await page.fill('#specText',JSON.stringify(spec));
      await page.click('#applySpec');
      await page.waitForFunction(()=>state.run.status==='pending');
      await page.click('#startBtn');
      await page.waitForFunction(()=>state.run.status==='failed');
      const run = await page.evaluate(()=>state.run);
      assert.equal(run.pipeline.stages.length,count);
      assert.equal(run.stage_files[stage].verification.passed,false);
      assert.equal(run.usage.calls,0);
      assert.equal(Object.keys(run.plan).length,0);
      await page.click('[data-stage="'+stage+'"]');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      return run;
    }
    const duplicate = structuredClone(original);
    duplicate.requirements[1].id=duplicate.requirements[0].id;
    duplicate.requirements[0].acceptance=[];
    const first = await failedRun(duplicate,'intake',1);
    assert.match(await detail.innerText(),/编号重复/);
    assert.match(await detail.innerText(),/缺少可测/);
    assert.equal(await detail.locator('.vr-issue.red').count(),first.validation.blockers.length);
    assert.deepEqual(first.stage_files.review,{});
    assert.match(await page.getAttribute('[data-stage=review]','aria-label'),/尚未执行/);
    const missing = structuredClone(original);
    missing.execution_plan[1].spec_ref='';
    const second = await failedRun(missing,'decompose',3);
    assert.equal(second.stage_files.review.verification.checks.length,4);
    assert.equal(second.stage_files.decompose.verification.checks.length,5);
    assert.equal(await detail.locator('.vr-checks li.bad').count(),3);
    assert.equal(await detail.locator('.vr-alert').count(),2);
    assert.match(await detail.innerText(),/未覆盖需求 · REQ-2/);
    assert.match(await detail.innerText(),/孤立任务 · A2/);
    assert.deepEqual(second.stage_files.orchestrate,{});
    url.searchParams.set('run',second.run_folder);
    await page.goto(url.href);
    await page.waitForFunction(folder=>state.connected&&state.run?.run_folder===folder,second.run_folder);
    await page.click('[data-flow-stage=decompose]');
    assert.equal(await detail.locator('.vr-checks li.bad').count(),3);
    await page.click('[data-report=verification]');
    const receiptRows=page.locator('#reportDetail tbody tr');
    assert.equal(await receiptRows.count(),11);
    assert.match(await receiptRows.nth(2).innerText(),/未通过/);
    assert.match(await receiptRows.nth(3).innerText(),/尚未产出/);
    assert.deepEqual(errors,[]);
    console.log('PASS 390px, schema blockers, S3 failure, red alerts, stopped stages and archive reload');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
