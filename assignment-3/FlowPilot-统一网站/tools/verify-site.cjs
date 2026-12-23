/* Browser smoke checks for the combined local site. Start server.py first. */
const path = require('path');
const assert = require('assert/strict');

let playwright;
try { playwright = require('playwright'); }
catch {
  playwright = require(path.join(process.env.USERPROFILE,
    '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
}

const base = new URL(process.env.FLOWPILOT_URL || 'http://127.0.0.1:8880').origin;
const output = path.resolve(__dirname, '..');
const urlFor = (route) => new URL(route, base).href;

(async () => {
  const browser = await playwright.chromium.launch({channel: 'msedge', headless: true});
  try {
    const context = await browser.newContext({viewport: {width: 1600, height: 1050}, deviceScaleFactor: 1});
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const errors = [], apiFailures = [], navigationAborts = [], downloadAborts = [];
    let switching = false;
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('response', (response) => {
      if (new URL(response.url()).pathname.includes('/api/') && response.status() >= 400) {
        apiFailures.push({url: response.url(), status: response.status()});
      }
    });
    page.on('requestfailed', (request) => {
      if (!new URL(request.url()).pathname.includes('/api/')) return;
      const failure = {url: request.url(), error: request.failure()?.errorText || 'request failed'};
      if (new URL(request.url()).pathname === '/assignment-1/api/download' && /ERR_ABORTED/.test(failure.error)) {
        // Chromium hands this successful attachment navigation to the download manager.
        downloadAborts.push(failure);
      } else if (switching && /ERR_ABORTED/.test(failure.error)) navigationAborts.push(failure);
      else apiFailures.push(failure);
    });

    async function getJson(route) {
      const response = await context.request.get(urlFor(route));
      assert.ok(response.ok(), `${route}: HTTP ${response.status()}`);
      return response.json();
    }
    async function checkNavigation() {
      for (const route of ['/assignment-1/', '/assignment-2/']) {
        assert.ok(await page.locator(`a.site-link[href="${route}"]`).count() >= 2,
          `${route} needs links in both the sidebar and topbar`);
        assert.ok(await page.locator(`a.site-link[href="${route}"]:visible`).count() >= 1,
          `${route} needs a visible link`);
      }
    }
    async function switchTo(app) {
      const route = `/${app}/`;
      switching = true;
      try {
        await Promise.all([
          page.waitForURL(urlFor(route)),
          page.locator(`a.site-link[href="${route}"]:visible`).first().click(),
        ]);
        await page.waitForLoadState('domcontentloaded');
        assert.equal(new URL(page.url()).origin, base, 'assignment switch must retain the same origin');
      } finally { switching = false; }
    }
    async function checkMobile(app) {
      await page.setViewportSize({width: 390, height: 844});
      await checkNavigation();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1),
        false, `${app} mobile page must not horizontally overflow`);
    }

    await page.goto(urlFor('/'));
    assert.equal(new URL(page.url()).pathname, '/assignment-1/');
    await checkNavigation();
    await page.locator('#ideas').waitFor();
    await switchTo('assignment-2');
    await page.locator('#connectionDot.connected').waitFor();
    await checkNavigation();
    assert.equal(await page.locator('#pipeline [data-stage]').count(),11);
    await page.locator('[data-stage=decompose]').click();
    await page.locator('#pipeline + #stageDetail').waitFor();
    assert.match(await page.locator('#stageDetail h2').innerText(),/任务分解/);
    await page.locator('#stageDetail [data-do=close]').click();
    await page.locator('#graphView').waitFor();
    assert.deepEqual(errors, [], 'workbench browser errors');
    assert.deepEqual(apiFailures, [], 'workbench API errors');
    console.log('PASS v3 navigation, 11 stages and inline details');
    if (process.argv.includes('--workbench-only')) return;
    await context.clearCookies();
    await page.evaluate(() => localStorage.clear());
    await page.goto(urlFor('/assignment-1/'));
    await checkNavigation();
    await page.waitForFunction(() => document.getElementById('ideas').value.length > 0);
    await page.locator('#btn-sample').click();
    await page.locator('#cfg-mode').selectOption('offline');
    await page.locator('#cfg-candidates').fill('3');
    await page.locator('#cfg-rounds').fill('4');
    assert.equal(await page.locator('#cfg-threshold').inputValue(), '0.6');
    const a1ResponsePromise = page.waitForResponse((response) =>
      new URL(response.url()).pathname === '/assignment-1/api/run' && response.request().method() === 'POST',
    {timeout: 60000});
    await page.locator('#btn-run').click();
    const a1Response = await a1ResponsePromise;
    assert.ok(a1Response.ok(), `assignment 1 run: HTTP ${a1Response.status()}`);
    const a1Result = await a1Response.json();
    assert.equal(a1Result.summary.mode, 'offline');
    await page.locator('#dashboard').waitFor({state: 'visible'});
    assert.ok(await page.locator('#panel-consistency .solution-card').count() >= 6,
      'assignment 1 should expose at least six candidate proposals');
    assert.ok(Number((await page.locator('#event-count').innerText()).split(' ')[0]) > 10,
      'assignment 1 should expose real step events');
    await page.locator('#replay-range').fill('1');
    assert.match(await page.locator('#event-focus').innerText(), /生成候选方案/);
    assert.equal(await page.locator('#event-focus .solution-card').count(), 1);
    await page.locator('#replay-next').click();
    assert.match(await page.locator('#replay-position').innerText(), /^3\s*\//);
    await page.locator('#replay-prev').click();
    assert.match(await page.locator('#replay-position').innerText(), /^2\s*\//);
    const replayBefore = await page.locator('#replay-position').innerText();
    await page.locator('#replay-play').click();
    await page.waitForFunction((before) => document.getElementById('replay-position').textContent !== before,
      replayBefore, {timeout: 5000});
    await page.locator('#replay-play').click();
    await page.screenshot({path: path.join(output, 'preview-assignment1.png'), fullPage: true});
    await page.locator('[data-tab="events"]').click();
    assert.ok(await page.locator('#panel-events .event-row').count() > 10);
    await page.locator('[data-tab="files"]').click();
    await page.locator('[data-file="discussion-history.json"]').click();
    await page.waitForFunction(() => document.getElementById('artifact-content').textContent.includes('solutions'));
    await page.locator('#artifact-dialog button').click();
    const history = await getJson('/assignment-1/api/file/discussion-history.json');
    assert.ok(history.rounds.length >= 2);
    const downloadResponse = await context.request.get(urlFor('/assignment-1/api/download'));
    assert.ok(downloadResponse.ok());
    assert.match(downloadResponse.headers()['content-disposition'], /attachment.*a1-run\.zip/);
    const zip = await downloadResponse.body();
    assert.equal(zip.subarray(0, 2).toString(), 'PK');
    const downloadPromise = page.waitForEvent('download');
    await page.locator('#btn-download').click();
    const download = await downloadPromise;
    assert.equal(download.suggestedFilename(), 'a1-run.zip');
    assert.equal(await download.failure(), null);
    console.log('PASS assignment 1 offline run, six proposals, events, replay, file preview and ZIP download');

    await switchTo('assignment-2');
    await page.getByText('本地后端已连接', {exact: true}).waitFor();
    await checkNavigation();
    assert.equal(await page.locator('.task-node').count(), 6);
    assert.equal(await page.locator('.scenario').filter({hasText:'网页待办清单'}).count(), 1);
    assert.ok(await page.locator('.scenario').count() >= 3);
    await page.locator('[data-task="A4"]').click();
    await page.locator('#inspector .file-button').first().click();
    await page.waitForFunction(() => document.getElementById('editorDialog').open);
    assert.match(await page.locator('#fileEditor').inputValue(), /unittest/);
    assert.equal(await page.locator('#fileEditor').getAttribute('readonly'), '');
    await page.locator('#editorDialog .dialog-head button').click();
    console.log('PASS assignment 2 same-origin navigation, historical task graph and actual artifact preview');

    await page.locator('#modeSelect').selectOption('offline');
    if (await page.locator('#slowMode').isChecked()) await page.locator('.switch-label').click();
    assert.equal(await page.locator('#slowMode').isChecked(), false);
    const a2ResponsePromise = page.waitForResponse((response) =>
      new URL(response.url()).pathname === '/assignment-2/api/run' && response.request().method() === 'POST');
    await page.locator('#startBtn').click();
    const a2Response = await a2ResponsePromise;
    assert.ok(a2Response.ok(), `assignment 2 run: HTTP ${a2Response.status()}`);
    const a2Start = await a2Response.json();
    await page.waitForFunction((id) => localStorage.getItem('flowpilot-run') === id, a2Start.id);
    const runId = await page.evaluate(() => localStorage.getItem('flowpilot-run'));
    const started = await getJson(`/assignment-2/api/run/${encodeURIComponent(runId)}`);
    assert.ok(['running', 'starting'].includes(started.status),
      `assignment 2 must still be active before navigating, got ${started.status}`);
    await switchTo('assignment-1');
    await page.locator('#dashboard').waitFor({state: 'visible'});
    assert.ok(await page.locator('#panel-consistency .solution-card').count() >= 6,
      'assignment 1 completed results persist when returning');
    await switchTo('assignment-2');
    await page.getByText('本地后端已连接', {exact: true}).waitFor();
    await page.waitForFunction((id) => document.getElementById('runId').textContent.includes(id), runId);
    assert.equal(await page.evaluate(() => localStorage.getItem('flowpilot-run')), runId,
      'assignment 2 restores the same run after navigating away');
    const deadline = Date.now() + 60000;
    let completed;
    do {
      completed = await getJson(`/assignment-2/api/run/${encodeURIComponent(runId)}`);
      if (completed.status === 'failed') throw Error(`assignment 2 failed: ${JSON.stringify(completed.logs)}`);
      if (completed.status === 'done') break;
      await new Promise((resolve) => setTimeout(resolve, 400));
    } while (Date.now() < deadline);
    assert.equal(completed.mode, 'offline');
    assert.equal(completed.status, 'done');
    assert.equal(completed.exit_code, 0);
    assert.equal(completed.test.passed, true, 'real assignment 2 business validation must pass');
    assert.ok(completed.events.length > 5);
    await page.waitForFunction(() => document.getElementById('runBadge').textContent === '已完成');
    await page.locator('.tab[data-view="artifacts"]').click();
    assert.ok(await page.locator('.check-card:not(.failed)').count() >= 4);
    const workspacePath = completed.workspace_files[0];
    assert.ok(workspacePath);
    const workspace = await getJson(`/assignment-2/api/run/${encodeURIComponent(runId)}/workspace-file?path=${encodeURIComponent(workspacePath)}`);
    assert.ok((workspace.content || workspace.text || '').length > 0);
    await page.locator('.tab[data-view="events"]').click();
    assert.ok(await page.locator('#eventsView .event-row').count() > 5);
    await page.locator('.tab[data-view="graph"]').click();
    await page.screenshot({path: path.join(output, 'preview-assignment2.png'), fullPage: true});
    console.log(`PASS real assignment 2 run ${runId}: navigation preserves execution, actual checks pass`);

    await checkMobile('assignment 2');
    await page.screenshot({path: path.join(output, 'preview-mobile-assignment2.png'), fullPage: true});
    await switchTo('assignment-1');
    await page.locator('#dashboard').waitFor({state: 'visible'});
    await checkMobile('assignment 1');
    await page.screenshot({path: path.join(output, 'preview-mobile-assignment1.png'), fullPage: true});
    assert.deepEqual(errors, [], 'browser JavaScript errors');
    assert.deepEqual(apiFailures, [], 'failed API requests');
    console.log('PASS mobile navigation and width on both pages; no JavaScript errors or API failures');
    console.log(JSON.stringify({base, assignment1Run: a1Result.summary.run_id,
      assignment2Run: runId, businessChecks: completed.test.checks?.length || 0,
      apiFailures, navigationAborts, downloadAborts,
      screenshots: ['preview-assignment1.png', 'preview-assignment2.png']}, null, 2));
  } finally { await browser.close(); }
})().catch((error) => { console.error(error); process.exitCode = 1; });
