/* Real browser + actual confirmation API, confined to a temporary copied run. */
const assert = require('assert/strict');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const {spawn} = require('child_process');
const readline = require('readline');

let playwright;
try {playwright = require('playwright');}
catch {playwright = require(path.join(process.env.USERPROFILE,
  '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));}
const python = process.env.FLOWPILOT_PYTHON || path.join(process.env.USERPROFILE,
  '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe');
const output = path.resolve(__dirname, '..');
const workspace = path.resolve(output, '..');
const source = path.join(workspace, 'assignment-1-check', 'assignment-1', 'runs', 'web',
  'a1-20261211-142411-f992a1');
const digest = value => crypto.createHash('sha256').update(value).digest('hex');

function startFixture() {
  const child = spawn(python, [path.join(__dirname, 'confirmation_fixture.py')], {
    cwd: workspace, windowsHide: true, env: {...process.env, PYTHONIOENCODING: 'utf-8'},
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let stderr = '';
  child.stderr.on('data', value => {stderr += value.toString();});
  const lines = readline.createInterface({input: child.stdout});
  const ready = new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Fixture startup timed out: ' + stderr)), 20000);
    child.once('error', error => {clearTimeout(timeout);reject(error);});
    child.once('exit', code => {clearTimeout(timeout);if(code !== 0)reject(new Error('Fixture exited ' + code + ': ' + stderr));});
    lines.once('line', line => {
      clearTimeout(timeout);
      try {resolve(JSON.parse(line));} catch(error) {reject(error);}
    });
  });
  return {child, lines, ready, stderr:() => stderr};
}

(async () => {
  const fixture = startFixture();
  let browser, info;
  const errors = [], external = [], forbidden = [], posts = [];
  const checks = [];
  try {
    info = await fixture.ready;
    assert.match(info.url, /^http:\/\/127\.0\.0\.1:\d+$/);
    assert.ok(!path.resolve(info.root).startsWith(path.resolve(workspace) + path.sep),
      'Fixture writes must be outside the real saved-run workspace.');
    const base = new URL(info.url).origin;
    browser = await playwright.chromium.launch({channel: 'msedge', headless: true});
    const context = await browser.newContext({viewport:{width:1600,height:1050},deviceScaleFactor:1});
    await context.route('**/*', async route => {
      const request = route.request(), url = new URL(request.url());
      if (url.origin !== base) {external.push(request.url());await route.abort();}
      else if (!['GET','HEAD'].includes(request.method()) &&
               !(request.method() === 'POST' && url.pathname === '/api/confirmations')) {
        forbidden.push({method:request.method(),path:url.pathname});await route.abort();
      } else {
        if(request.method() === 'POST') posts.push(request.postDataJSON());
        await route.continue();
      }
    });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    page.on('pageerror', error => errors.push(error.message));
    const get = async route => {
      const response = await context.request.get(base + route, {maxRedirects:0});
      assert.equal(response.status(), 200, route);
      return response.json();
    };
    const snapshot = id => get('/api/runs/' + encodeURIComponent(id));
    const catalog = id => get('/api/confirmations?run=' + encodeURIComponent(id));
    const open = async () => {
      await page.locator('#btn-confirm').click();
      await page.waitForFunction(() => document.getElementById('confirmation-dialog').open &&
        document.querySelectorAll('[data-confirmation-id]').length > 0 &&
        !document.getElementById('confirmation-action-0').disabled);
    };
    const row = id => page.locator('[data-confirmation-id="'+id+'"]');
    const choose = async (id, action, text, note) => {
      await row(id).locator('[data-field="action"]').selectOption(action);
      if(text !== undefined)await row(id).locator('[data-field="text"]').fill(text);
      if(note !== undefined)await row(id).locator('[data-field="note"]').fill(note);
    };
    const save = async () => {
      const result = page.waitForResponse(response => new URL(response.url()).pathname === '/api/confirmations' &&
        response.request().method() === 'POST');
      await page.locator('#confirmation-save').click();
      const response = await result;
      assert.equal(response.status(),200,await response.text());
      const data = await response.json();
      await page.waitForFunction(id => new URLSearchParams(location.search).get('run') === id &&
        !document.getElementById('confirmation-dialog').open, data.snapshot.history_id);
      return data;
    };
    const noOverflow = async label => {
      const sizes = await page.evaluate(() => ({width:innerWidth,
        body:document.body.scrollWidth,document:document.documentElement.scrollWidth}));
      assert.ok(sizes.body <= sizes.width + 1 && sizes.document <= sizes.width + 1,
        label + ' overflows: ' + JSON.stringify(sizes));
    };
    const original = await snapshot(info.history_id), initial = await catalog(info.history_id);
    assert.equal(initial.counts.required,10);
    assert.equal(initial.counts.pending,10);
    await page.goto(base + '/?run=' + info.history_id);
    await page.locator('#history-list .history-item.selected').waitFor();
    await page.waitForFunction(() => document.getElementById('btn-confirm')?.textContent.includes('10'));
    await noOverflow('initial desktop');
    await open();
    const first = initial.items.find(item => item.required);
    const explicit = '删除前使用浏览器原生确认框，取消时保留任务及统计数据。';
    await choose(first.id,'modify',explicit);
    const partial = await save();
    const draftId = partial.snapshot.history_id;
    assert.notEqual(draftId,info.history_id);
    assert.equal(partial.confirmation.counts.pending,9);
    assert.equal(partial.confirmation.status,'draft');
    assert.equal(partial.snapshot.summary.status,'draft');
    assert.equal(partial.snapshot.summary.mode,'manual');
    assert.equal(partial.snapshot.summary.llm.calls,0);
    assert.equal(partial.snapshot.summary.review.verdict,'needs_revalidation');
    assert.equal(new URL(page.url()).searchParams.get('run'),draftId);
    const draftBefore = await snapshot(draftId);
    checks.push('real UI partial save creates an isolated draft with 9 remaining');

    await open();
    const next = await catalog(draftId);
    for(const item of next.items.filter(item => item.required && !item.decision)) {
      if(item.text.startsWith('D22 ')) {
        await choose(item.id,'reject',undefined,'不展示具体文件路径，保留“数据在本浏览器本地”的简洁说明。');
      } else await choose(item.id,'accept');
    }
    const advisory = next.items.find(item => !item.required && item.proposal && !item.requires_text);
    assert.ok(advisory,'Real sample should include a review fix that can be adopted.');
    await choose(advisory.id,'accept');
    const complete = await save();
    const finalId = complete.snapshot.history_id;
    assert.equal(complete.confirmation.status,'confirmed');
    assert.equal(complete.confirmation.counts.pending,0);
    assert.deepEqual(complete.confirmation.conflicts,[]);
    assert.deepEqual(complete.confirmation.blockers,[]);
    assert.equal(complete.snapshot.summary.status,'finished');
    assert.equal(complete.snapshot.summary.mode,'manual');
    assert.equal(complete.snapshot.summary.llm.calls,0);
    assert.equal(complete.snapshot.summary.review.verdict,'needs_revalidation');
    const contract = complete.snapshot.artifacts.json['design-spec.json'];
    assert.equal(contract.requirements.length,original.artifacts.json['design-spec.json'].requirements.length);
    assert.equal(contract.tasks.length,original.artifacts.json['design-spec.json'].tasks.length);
    assert.match(contract.goal,/删除前使用浏览器原生确认框/);
    assert.match(contract.goal,/不采纳/);
    assert.match(contract.goal,/不展示具体文件路径/);
    assert.ok(contract.tasks.some(task => task.description.includes(explicit)));
    assert.ok(contract.goal.includes(advisory.proposal));
    const reviewKpi = page.locator('#kpis .kpi').filter({has:page.locator('.kpi-label',{hasText:'评审结论'})});
    await reviewKpi.locator('.kpi-value').filter({hasText:'待复核'}).waitFor();
    assert.doesNotMatch(await reviewKpi.innerText(),/得分 7|有条件通过/);
    assert.match(await page.locator('#status-pill').innerText(),/人工确认版.*待复核/);
    checks.push('real UI completion updates strict contract, review fix, human provenance and pending-review KPI');

    const finalSnapshot = await snapshot(finalId);
    assert.deepEqual(await snapshot(info.history_id),original,'Original snapshot must not change.');
    assert.deepEqual(await snapshot(draftId),draftBefore,'Earlier draft must not change.');
    for(const name of info.copied) {
      const response = await context.request.get(base + '/api/file/' + encodeURIComponent(name) + '?run=' + info.history_id);
      assert.equal(response.status(),200,name);
      assert.equal(digest(await response.body()),info.source_hashes[name],name + ' unchanged through file API');
      assert.equal(digest(fs.readFileSync(path.join(source,name))),info.source_hashes[name],name + ' real source unchanged');
    }
    checks.push('original real files, fixture source and earlier draft remain unchanged');

    await page.reload();
    await page.waitForFunction(id => document.querySelector('#history-list .history-item.selected')?.dataset.run === id,finalId);
    await page.waitForFunction(() => document.getElementById('status-pill').textContent.includes('待复核'));
    await page.waitForFunction(() => document.getElementById('btn-confirm').textContent.includes('确认记录') &&
      !document.getElementById('btn-confirm').disabled);
    assert.equal(new URL(page.url()).searchParams.get('run'),finalId);
    assert.deepEqual(await snapshot(finalId),finalSnapshot);
    await noOverflow('confirmed desktop');
    await page.screenshot({path:path.join(output,'preview-confirmed-spec.png'),fullPage:true});
    checks.push('selected revision survives reload and desktop has no page overflow');

    await page.goto(base + '/?run=' + info.history_id);
    await page.waitForFunction(id => document.querySelector('#history-list .history-item.selected')?.dataset.run === id,info.history_id);
    await page.locator('#btn-confirm').click();
    await page.locator('#confirmation-open-latest').waitFor({state:'visible'});
    assert.equal(await page.locator('#confirmation-save').isDisabled(),true);
    assert.equal(await page.locator('#confirmation-action-0').isDisabled(),true);
    const postsBeforeLatest = posts.length;
    await page.locator('#confirmation-open-latest').click();
    await page.waitForFunction(id => new URLSearchParams(location.search).get('run') === id &&
      !document.getElementById('confirmation-action-0').disabled,finalId);
    assert.equal(posts.length,postsBeforeLatest,'Opening latest must not submit a decision.');
    assert.equal((await catalog(info.history_id)).latest_history_id,finalId);
    checks.push('old source is read-only and opens the latest revision without a POST');

    await page.setViewportSize({width:390,height:844});
    await noOverflow('mobile confirmation dialog');
    const dialogSize = await page.locator('#confirmation-dialog').evaluate(element => ({
      width:element.getBoundingClientRect().width,scroll:element.scrollWidth,client:element.clientWidth,
    }));
    assert.ok(dialogSize.width <= 390 && dialogSize.scroll <= dialogSize.client + 1,
      'Mobile dialog overflows: ' + JSON.stringify(dialogSize));
    await page.locator('#confirmation-close').click();
    await noOverflow('mobile confirmed page');
    checks.push('390px page and confirmation dialog have no horizontal overflow');
    assert.equal(posts.length,2,'Only the two explicit UI saves may POST.');
    assert.deepEqual(errors,[],'Browser errors');
    assert.deepEqual(external,[],'External requests');
    assert.deepEqual(forbidden,[],'Workflow/model execution requests');
    process.stdout.write(JSON.stringify({ok:true,checks,posts:posts.length,
      screenshot:path.join(output,'preview-confirmed-spec.png'),modelsCalled:0,realRunsWritten:0},null,2)+'\n');
  } finally {
    if(browser)await browser.close();
    if(!fixture.child.killed && fixture.child.exitCode === null) {
      const ended = new Promise(resolve => fixture.child.once('exit',resolve));
      fixture.child.stdin.end('stop\n');
      let timer;
      await Promise.race([ended,new Promise(resolve => {timer=setTimeout(()=>{
        fixture.child.kill();resolve();
      },10000);})]);
      if(timer)clearTimeout(timer);
    }
    fixture.lines.close();
    if(info)assert.equal(fs.existsSync(info.root),false,'Temporary fixture must clean itself up.');
    if(fixture.stderr())process.stderr.write(fixture.stderr());
  }
})().catch(error => {process.stderr.write(error.stack+'\n');process.exitCode=1;});
