/* Browser QA for artifact handoff. All execution POSTs are intercepted locally. */
const assert = require('assert/strict');
const fs = require('fs');
const path = require('path');

let playwright;
try { playwright = require('playwright'); }
catch {
  playwright = require(path.join(process.env.USERPROFILE,
    '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
}

const base = new URL(process.env.FLOWPILOT_URL || 'http://127.0.0.1:8880').origin;
const output = path.resolve(__dirname, '..');
const workspace = path.resolve(output, '..');
const prefix = '/assignment-2/api/assignment-1/specs';
const urlFor = route => new URL(route, base).href;

(async () => {
  const browser = await playwright.chromium.launch({channel: 'msedge', headless: true});
  const errors = [], externalRequests = [], unexpectedPosts = [], submissions = [];
  let expectSubmission = false;

  async function newPage(label, viewport = {width: 1600, height: 1050}) {
    const context = await browser.newContext({viewport, deviceScaleFactor: 1});
    // This is a read-only QA session. Even a regression that auto-starts a run
    // cannot reach the Python execution endpoint or any remote model provider.
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== base) {
        externalRequests.push(request.url());
        await route.abort();
      } else if (request.method() === 'POST') {
        if (url.pathname === '/assignment-2/api/run' && expectSubmission) {
          submissions.push(request.postDataJSON());
        } else unexpectedPosts.push({label, path: url.pathname});
        await route.fulfill({status: 400, contentType: 'application/json',
          body: JSON.stringify({error: '测试未启动执行'})});
      } else await route.continue();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror', error => errors.push({label, message: error.message}));
    return {context, page};
  }

  async function ready(page, route = '/assignment-2/') {
    await page.goto(urlFor(route));
    await page.waitForFunction(() => document.getElementById('connectionLabel')?.textContent
      .includes('本地后端已连接'));
    await page.waitForFunction(() => document.getElementById('specCount')?.textContent !== '');
  }

  async function openPicker(page) {
    await page.locator('#importA1').click();
    await page.waitForFunction(() => document.getElementById('handoffDialog').open);
  }

  async function readyChoice(page) {
    await page.waitForFunction(() => !document.getElementById('confirmA1Import').disabled);
  }

  async function checkImported(page, original, source) {
    await page.locator('#specView').waitFor({state: 'visible'});
    assert.equal(await page.locator('#runTitle').innerText(), original.title);
    assert.equal(await page.locator('#runBadge').innerText(), '待执行');
    assert.equal(await page.locator('#specView .source-tasks tbody tr').count(), original.tasks.length);
    assert.equal(await page.locator('#specView .spec-requirements li').count(), original.requirements.length);
    assert.match(await page.locator('#specView .source-banner').innerText(), /来自作业一/);
    assert.ok((await page.locator('#specView .source-banner').innerText()).includes(source.run_id));
    assert.deepEqual(await page.locator('#specView .source-tasks tbody tr').evaluateAll(rows => rows.map(row => {
      const cells = [...row.querySelectorAll('td')].map(cell => cell.textContent);
      return {task_id: cells[0], name: cells[1], depends_on: cells[2] === '无' ? [] : cells[2].split('、'),
        description: cells[3]};
    })), original.tasks);
    assert.deepEqual(await page.evaluate(() => ({id: state.run.id, status: state.run.status,
      historical: state.run.historical, liveId: state.liveId, executionTasks: state.run.tasks.length})),
    {id: 'imported', status: 'pending', historical: false, liveId: null, executionTasks: 0});
  }

  try {
    const desktop = await newPage('desktop');
    const {page, context} = desktop;
    const listResponse = await context.request.get(urlFor(prefix));
    assert.ok(listResponse.ok(), `Handoff list HTTP ${listResponse.status()}; restart the unified server first.`);
    const list = await listResponse.json();
    assert.ok(list.items?.length, 'At least one completed assignment-one source is needed.');
    const source = list.items[0];
    const detailResponse = await context.request.get(urlFor(`${prefix}/${source.id}`));
    assert.ok(detailResponse.ok());
    const detail = await detailResponse.json();
    const sourceFile = path.resolve(workspace, source.path);
    assert.ok(sourceFile.startsWith(workspace + path.sep), 'Source path must stay inside the workspace.');
    const original = JSON.parse(fs.readFileSync(sourceFile, 'utf8').replace(/^\uFEFF/, ''));
    assert.deepEqual(detail.spec, original, 'Backend must preserve the original design contract.');
    assert.deepEqual(Object.keys(detail.spec).sort(),
      ['acceptance', 'goal', 'requirements', 'spec_id', 'tasks', 'title']);

    await ready(page);
    const initialCount = Number(await page.locator('#specCount').innerText());
    await openPicker(page);
    await readyChoice(page);
    assert.equal(await page.locator('#handoffSelect').inputValue(), source.id,
      'The current/latest completed source should be the default choice.');
    assert.match(await page.locator('#handoffSelect option').first().innerText(), /最新/);
    assert.deepEqual(JSON.parse(await page.locator('#handoffPreview pre').textContent()), original);
    assert.equal(await page.locator('#handoffPreview .handoff-counts strong').nth(0).innerText(),
      String(original.requirements.length));
    assert.equal(await page.locator('#handoffPreview .handoff-counts strong').nth(1).innerText(),
      String(original.tasks.length));
    await page.locator('#confirmA1Import').click();
    await checkImported(page, original, source);
    assert.equal(Number(await page.locator('#specCount').innerText()), initialCount + 1);
    const stored = await page.evaluate(() => JSON.parse(localStorage.getItem('flowpilot-imported-specs-v1')));
    assert.deepEqual(stored.find(row => row.source?.id === source.id).spec, original);
    assert.equal(unexpectedPosts.length, 0, 'Importing must never automatically start execution.');

    await page.locator('#scenarios [data-scenario]').first().click();
    assert.equal(await page.locator('#specView .source-banner').count(), 0);
    await page.locator('#scenarios [data-scenario]').last().click();
    await checkImported(page, original, source);

    await openPicker(page);
    await readyChoice(page);
    await page.locator('#handoffSelect').selectOption(source.id);
    await readyChoice(page);
    await page.locator('#confirmA1Import').click();
    assert.equal(Number(await page.locator('#specCount').innerText()), initialCount + 1,
      'Importing the same source twice must update its existing entry.');

    await page.reload();
    await page.waitForFunction(() => document.getElementById('connectionLabel').textContent.includes('已连接'));
    await checkImported(page, original, source);
    assert.equal(Number(await page.locator('#specCount').innerText()), initialCount + 1);
    assert.equal(await page.evaluate(() => localStorage.getItem('flowpilot-run')), null);
    await page.screenshot({path: path.join(output, 'preview-handoff.png'), fullPage: true});

    // Inspect the actual start payload while returning an error before the local
    // Python handler can see it. No execution process or model request is made.
    await page.locator('#modeSelect').selectOption('offline');
    expectSubmission = true;
    const stopped = page.waitForResponse(response => new URL(response.url()).pathname === '/assignment-2/api/run'
      && response.request().method() === 'POST');
    await page.locator('#startBtn').click();
    assert.equal((await stopped).status(), 400);
    expectSubmission = false;
    assert.equal(submissions.length, 1);
    assert.deepEqual(submissions[0].spec_json, original);
    assert.equal(submissions[0].mode, 'offline');
    assert.equal(submissions[0].spec_json.tasks.length, original.tasks.length);
    assert.equal('execution_plan' in submissions[0].spec_json, false);
    await page.waitForFunction(() => document.getElementById('toast').textContent === '测试未启动执行');

    const mobile = await newPage('mobile', {width: 390, height: 844});
    await ready(mobile.page);
    const importRect = await mobile.page.locator('#importA1').boundingBox();
    assert.ok(importRect.x >= 0 && importRect.x + importRect.width <= 391, 'Mobile import button must fit.');
    await openPicker(mobile.page);
    await readyChoice(mobile.page);
    const mobileLayout = await mobile.page.evaluate(() => {
      const dialog = document.getElementById('handoffDialog');
      const rect = dialog.getBoundingClientRect();
      return {left: rect.left, right: rect.right, viewport: innerWidth,
        pageWidth: document.documentElement.scrollWidth, dialogWidth: dialog.clientWidth,
        dialogScrollWidth: dialog.scrollWidth};
    });
    assert.ok(mobileLayout.left >= -1 && mobileLayout.right <= mobileLayout.viewport + 1,
      `Mobile dialog must fit: ${JSON.stringify(mobileLayout)}`);
    assert.ok(mobileLayout.pageWidth <= mobileLayout.viewport + 1, 'Mobile page must not overflow horizontally.');
    assert.ok(mobileLayout.dialogScrollWidth <= mobileLayout.dialogWidth + 1, 'Mobile dialog must not overflow.');

    const empty = await newPage('empty-list');
    await empty.context.route(urlFor(prefix), route => route.fulfill({status: 200,
      contentType: 'application/json', body: JSON.stringify({items: [], running: false})}));
    await ready(empty.page);
    await openPicker(empty.page);
    await empty.page.waitForFunction(() => document.getElementById('handoffMessage').textContent.includes('还没有可导入'));
    assert.equal(await empty.page.locator('#confirmA1Import').isDisabled(), true);
    assert.equal(await empty.page.locator('#handoffSelect').isDisabled(), true);

    const invalid = await newPage('invalid-source');
    await invalid.context.route(urlFor(`${prefix}/*`), route => route.fulfill({status: 404,
      contentType: 'application/json', body: JSON.stringify({error: '源产物已失效，请刷新后重试。'})}));
    await ready(invalid.page);
    await openPicker(invalid.page);
    await invalid.page.locator('#handoffError').waitFor({state: 'visible'});
    assert.match(await invalid.page.locator('#handoffError').innerText(), /源产物已失效/);
    assert.equal(await invalid.page.locator('#confirmA1Import').isDisabled(), true);

    const busy = await newPage('active-run');
    const fakeRun = {id: 'handoff-busy-test', title: original.title, mode: 'offline', status: 'running',
      spec_data: original, plan: {tasks: []}, state: {tasks: {}}, events: [], files: []};
    await busy.context.route(urlFor('/assignment-2/api/runs'), route => route.fulfill({status: 200,
      contentType: 'application/json', body: JSON.stringify({runs: [{id: fakeRun.id}]})}));
    await busy.context.route(urlFor('/assignment-2/api/run/' + fakeRun.id), route => route.fulfill({status: 200,
      contentType: 'application/json', body: JSON.stringify(fakeRun)}));
    await ready(busy.page, '/assignment-2/?run=' + fakeRun.id);
    await busy.page.waitForFunction(() => document.getElementById('runBadge').textContent === '运行中');
    assert.equal(await busy.page.locator('#importA1').isDisabled(), true);
    await busy.page.locator('#importA1').dispatchEvent('click');
    assert.equal(await busy.page.locator('#handoffDialog').evaluate(dialog => dialog.open), false);

    assert.deepEqual(unexpectedPosts, [], 'No automatic or unintended execution requests are allowed.');
    assert.deepEqual(externalRequests, [], 'No remote/model requests are allowed.');
    assert.deepEqual(errors, [], 'The browser must have no uncaught JavaScript errors.');
    console.log(`PASS artifact handoff: ${original.requirements.length} original requirements / `
      + `${original.tasks.length} original tasks; preview, exact import/start payload, persistence, duplicate/switching, `
      + '390px layout, empty/invalid source and active-run guard. All execution POSTs intercepted; zero model calls.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
