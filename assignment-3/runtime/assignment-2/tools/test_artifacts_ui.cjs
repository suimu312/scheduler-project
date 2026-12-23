const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../dist/app.js'), 'utf8');
const start = source.indexOf('function businessAcceptanceState(');
const end = source.indexOf('function renderEvents(', start);
assert.ok(start !== -1 && end > start, 'artifact rendering functions must exist');
const listeners = {};
const view = { dataset:{}, closest: () => ({}), innerHTML: '', addEventListener: (event, callback) => { listeners[event] = callback; } };
const headerRework = {};
const billingNotice = {};
let reruns = [];
let selectedView;
const context = vm.createContext({
  state: { run: { test: {}, tasks: [], state: {}, results: {} }, liveId: null },
  $: (selector) => selector === '#reworkFailedBtn' ? headerRework : selector === '#modelBillingNotice' ? billingNotice : view,
  $$: () => [],
  fileNames: () => [],
  canEdit: () => false,
  isActive: () => ['running', 'starting'].includes(context.state.run.status),
  isPaused: () => context.state.run.status === 'paused',
  setView: (value) => { selectedView = value; },
  rerunTask: (id) => { reruns.push(id); },
  sourceLabels: { llm: '大模型生成', none: '未生成' },
  statusLabels: { failed: '失败', done: '已完成', skipped: '已跳过' },
  roleLabels: { dev: '编码实现', qa: '测试验证' },
  roleIcon: {},
  dashboard: {testLink: () => ''},
  functionalLabels: { failed: '待修复', implemented: '已实现' },
  updateHandoffButton: () => {},
  icon: (name) => `<svg data-icon="${name}"></svg>`,
  esc: (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char])),
});
vm.runInContext(source.slice(source.indexOf('function taskName('), source.indexOf('function toast(')), context);
vm.runInContext(source.slice(source.indexOf('function taskFunctionalStatus('), source.indexOf('const functionalLabels=')), context);
vm.runInContext(source.slice(source.indexOf('function taskInfo('), source.indexOf('function setScenario(')), context);
vm.runInContext(source.slice(source.indexOf('function canRerun('), source.indexOf('function renderScenarios(')), context);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../dist/quality.js'), 'utf8'), context);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../dist/review.js'), 'utf8'), context);
vm.runInContext(source.slice(source.indexOf('function deliveryStatus('), source.indexOf('function renderDelivery(')), context);
vm.runInContext(source.slice(start, end), context);
const metricsStart = source.indexOf('function renderMetrics(');
const metricsEnd = source.indexOf('const NODE_WIDTH=', metricsStart);
assert.ok(metricsStart !== -1 && metricsEnd > metricsStart, 'metrics rendering function must exist');
vm.runInContext(source.slice(metricsStart, metricsEnd), context);

const pending = {
  name: 'business-acceptance', exit_code: -1, status: '待验收',
  reason: 'unsupported-business-contract', evidence: '该规格尚无匹配的业务验收器',
};
assert.equal(context.artifactCheckState(pending).label, '待验收');
assert.equal(context.artifactCheckState({ ...pending, status: undefined }).label, '待验收');
assert.equal(context.artifactCheckState({ ...pending, reason: undefined }).label, '待验收');
assert.equal(context.artifactCheckState({ name: 'unit-test', exit_code: 1 }).label, '未通过');
assert.equal(context.artifactCheckState({ name: 'run-project', exit_code: 0 }).label, '通过');
assert.equal(context.artifactCheckLabel({ name: 'run-project', cmd: 'python app.py --help' }), '入口参数检查');
assert.equal(context.artifactCheckLabel({ name: 'run-project', cmd: 'python todo.py list' }), '项目入口运行');
const skeleton = {
  name: 'business-acceptance', exit_code: -1, status: '功能未完成',
  reason: 'skeleton-artifacts', skeleton_files: ['app.py', 'test_e2e.py'],
  evidence: '存在未实现的模板骨架',
};
assert.equal(context.artifactCheckState(skeleton).className, 'failed');
const output = context.artifactCheckOutput({
  ...skeleton, cmd: 'python app.py', stdout: 'stdout text', stderr: 'traceback',
  checks: [{ name: 'nested-check', exit_code: 1 }],
});
for (const value of ['功能未完成', 'skeleton-artifacts', 'app.py', 'test_e2e.py',
  '存在未实现的模板骨架', 'python app.py', 'stdout text', 'traceback', 'nested-check']) {
  assert.ok(output.includes(value), `report must show ${value}`);
}
assert.equal(context.artifactCheckOutput({ exit_code: 2 }), '检查已结束，退出码：2');

context.state.run.test = { passed: false, checks: [{ ...pending, evidence: '<script>alert(1)</script>' }] };
context.renderArtifacts();
assert.match(view.innerHTML, /check-card info-box/);
assert.match(view.innerHTML, /data-icon="clock"/);
assert.match(view.innerHTML, /待验收 · 展开/);
assert.doesNotMatch(view.innerHTML, /未通过 · 展开|check-card failed/);
assert.match(view.innerHTML, /unsupported-business-contract/);
assert.match(view.innerHTML, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
assert.doesNotMatch(view.innerHTML, /<script>/);
context.state.run.test = { passed: true, checks: [{ name: 'run-project', exit_code: 0, cmd: 'python app.py --help' }] };
context.renderArtifacts();
assert.match(view.innerHTML, /入口参数检查/);
assert.doesNotMatch(view.innerHTML, /项目入口运行/);
context.state.run = { tasks: [], files: [], plan: {}, test: {}, state: {}, results: {} };
const checkBusinessMetric = (test, expected) => {
  context.state.run.test = test;
  context.renderMetrics();
  assert.ok(view.innerHTML.includes(`<small>业务验收</small><div class="metric-value">${expected}<span>`),
    `business metric must show ${expected}`);
};
checkBusinessMetric({ passed: false, checks: [pending] }, '待验收');
checkBusinessMetric({ passed: false, checks: [{ name: 'business-acceptance', exit_code: 0 }] }, '通过');
checkBusinessMetric({ passed: true, checks: [skeleton] }, '未通过');
checkBusinessMetric({ passed: false, checks: [] }, '待验收');
checkBusinessMetric({ passed: true }, '待验收');
checkBusinessMetric({}, '未开始');
assert.match(view.innerHTML, /id="businessMetric" type="button"/);
listeners.click();
assert.equal(selectedView, 'artifacts');

const failed = { task_id: 'T9', name: '集成入口', role: 'dev', outputs: ['app.py'], depends_on: ['T6'] };
const skipped = { task_id: 'T10', role: 'qa', outputs: ['test_app.py'], depends_on: ['T9'] };
const detail = '真实入口业务探针失败：' + '完整错误细节'.repeat(100) + '<script>unsafe</script>';
context.state.run = {
  status: 'failed', tasks: [failed, skipped], files: [], plan: {}, test: {}, integration: {}, state: {
    tasks: { T9: { status: 'failed', attempts: 2, feedback: detail }, T10: { status: 'skipped', attempts: 0 } },
  }, results: { T9: { source: 'llm', source_detail: '原子写入失败', summary: '入口校验失败', functional_status: 'implemented' } },
};
context.state.liveId = 'failed-run';
assert.equal(context.canReworkFailed(), true);
assert.equal(context.firstFailedTask().task_id, 'T9');
assert.equal(context.taskSourceLabel(skipped), '上游失败，未执行');
assert.match(context.taskExecutionReason(skipped), /上游 T9 失败或未执行/);
context.renderArtifacts();
assert.match(view.innerHTML, /编码阶段检查失败 · T9/);
assert.match(view.innerHTML, /编码任务未完成，尚未进入自动功能验收/);
assert.match(view.innerHTML, /系统会自动按原规格检查实际业务行为/);
assert.match(view.innerHTML, /无需另行提交验收/);
assert.ok(view.innerHTML.includes(context.esc(detail)), 'full failure evidence must remain inspectable');
assert.doesNotMatch(view.innerHTML, /<script>/);
assert.doesNotMatch(view.innerHTML, /业务功能验收.*通过/);

vm.runInContext(fs.readFileSync(path.join(__dirname, '../dist/task-editor.js'), 'utf8'), context);
vm.runInContext(source.slice(source.indexOf('function renderInspector('), source.indexOf('function renderSpec(')), context);
context.state.selected = 'T9';
context.renderInspector();
assert.match(view.innerHTML, /已重试 1 次/);
assert.match(view.innerHTML, /失败原因/);
assert.match(view.innerHTML, /待修复/);
assert.doesNotMatch(view.innerHTML, /已实现/);
assert.equal(context.taskFunctionalStatus({ status: 'done', functional_status: 'implemented' }), 'implemented');
assert.ok(view.innerHTML.includes(context.esc(detail)), 'inspector must not truncate error details');
assert.match(view.innerHTML, /返工此任务及下游/);
context.state.selected = 'T10';
context.renderInspector();
assert.match(view.innerHTML, /未执行，未调用模型/);
assert.match(view.innerHTML, /请先返工上游失败任务/);
assert.equal(reruns.length, 0, 'rendering must never trigger another model run');
context.reworkFailedTask();
assert.deepEqual(reruns, ['T9'], 'only clicking rework invokes the existing rerun action');
assert.equal(context.state.selected, 'T9');
context.state.run.status = 'running';
context.reworkFailedTask();
assert.equal(reruns.length, 1, 'active runs cannot be reworked');
context.state.run.status = 'failed';
context.state.liveId = null;
assert.equal(context.canReworkFailed(), false, 'historical views do not expose live rework');

vm.runInContext(source.slice(source.indexOf('function renderHeader('), source.indexOf('function renderStages(')), context);
context.state.liveId = 'failed-run';
context.renderHeader();
assert.equal(headerRework.hidden, false, 'settled failed run exposes the header rework button');
assert.match(headerRework.innerHTML, /返工失败任务/);
assert.equal(billingNotice.hidden, true, 'normal code failures have no billing notice');
context.state.run.status = 'running';
context.renderHeader();
assert.equal(headerRework.hidden, true, 'running hides the header rework button');
context.state.run.status = 'failed';

// The stage status comes from the contract's state file. Task failures alone
// cannot stand in for missing stage evidence.
const contract = JSON.parse(fs.readFileSync(path.join(__dirname, '../backend/assignment-2/可视化组-阶段命名契约.json'), 'utf8'));
const pipeline = {};
const stageContext = vm.createContext({
  document:{addEventListener() {}}, clearInterval, esc:context.esc, icon:context.icon,
  $: id => id==='#pipeline' ? pipeline : {dataset:{},querySelectorAll:()=>[],querySelector:()=>null}, isActive:()=>false, isPaused:()=>false,
  api:async()=>({contract, runs:[]}), statusLabels:context.statusLabels,
  state:{run:{...context.state.run, events:[], stage_files:{}}}
});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../dist/pipeline.js'),'utf8'),stageContext);
vm.runInContext('dashboard.catalog()',stageContext).then(()=>{
  vm.runInContext('dashboard.renderStages()',stageContext);
  assert.match(pipeline.innerHTML, /class="vr-node idle" data-stage="execute"/);
  stageContext.state.run.stage_files.execute={status:'failed'};
  vm.runInContext('dashboard.renderStages()',stageContext);
  assert.match(pipeline.innerHTML, /class="vr-node bad" data-stage="execute"/);
  assert.equal((pipeline.innerHTML.match(/data-stage=/g)||[]).length,contract.total_stages);
}).catch(e=>{console.error(e);process.exitCode=1});
assert.match(fs.readFileSync(path.join(__dirname, '../dist/index.html'), 'utf8'), /id="reworkFailedBtn" hidden/);
assert.match(source, /\$\('#reworkFailedBtn'\)\.onclick=reworkFailedTask/);

assert.equal(context.isModelBillingFailure({ feedback: 'HTTP 403: forbidden' }), false);
assert.equal(context.isModelBillingFailure({ feedback: 'HTTP 403: overdue balance' }), false,
  'billing diagnosis requires the precise provider error code');
assert.equal(context.isModelBillingFailure({ feedback: 'HTTP 403: AccountOverdueError: overdue balance' }), true);
const billingTask = { task_id: 'T1', name: '生成存储模块', role: 'dev', outputs: ['storage.py'], depends_on: [] };
const billingDetail = 'HTTP 403 AccountOverdueError: overdue balance <script>bad</script>';
context.state.run = {
  status: 'failed', tasks: [billingTask], files: [], plan: {}, test: {}, integration: {}, events: [],
  state: { tasks: { T1: { status: 'failed', attempts: 1, feedback: billingDetail } } }, results: { T1: { source: 'none' } },
};
context.state.selected = 'T1';
const runsBeforeBillingRender = reruns.length;
context.renderHeader();
assert.equal(headerRework.hidden, false);
assert.match(headerRework.innerHTML, /服务恢复后重试/);
assert.equal(billingNotice.hidden, false);
assert.match(billingNotice.innerHTML, /模型账户欠费，无法生成代码/);
assert.match(billingNotice.innerHTML, /请先恢复模型 API 账户可用额度，再重试；修改代码无法解决此错误/);
context.renderInspector();
assert.match(view.innerHTML, /模型账户欠费，无法生成代码/);
assert.match(view.innerHTML, /服务恢复后重试/);
assert.match(view.innerHTML, /未生成/);
assert.ok(view.innerHTML.includes(context.esc(billingDetail)), 'provider evidence is retained and escaped');
assert.doesNotMatch(view.innerHTML, /该任务未通过校验|<script>/);
context.renderArtifacts();
assert.match(view.innerHTML, /模型账户欠费，无法生成代码 · T1/);
assert.match(view.innerHTML, /修改代码无法解决此错误/);
assert.doesNotMatch(view.innerHTML, /编码阶段检查失败 · T1/);
vm.runInContext(source.slice(source.indexOf('function renderActivity('), source.indexOf('async function startRun(')), context);
context.renderActivity();
assert.match(view.textContent, /模型账户欠费，无法生成代码/);
assert.equal(reruns.length, runsBeforeBillingRender, 'billing displays never perform an automatic model call');
context.reworkFailedTask();
assert.equal(reruns.at(-1), 'T1', 'service recovery retry remains an explicit manual action');
const callsBeforePlanningFailure = reruns.length;
context.state.run = {
  status: 'failed', tasks: [], files: [], plan: {}, test: {}, integration: {}, events: [],
  state: { tasks: {}, error: { code: 'AccountOverdueError', message: 'overdue balance' } }, results: {},
};
context.renderHeader();
assert.equal(headerRework.hidden, true, 'a planning failure has no task that can be reworked');
assert.equal(billingNotice.hidden, false);
assert.match(billingNotice.innerHTML, /额度恢复后，点击“开始运行”/);
context.renderArtifacts();
assert.match(view.innerHTML, /模型账户欠费，无法生成代码/);
assert.match(view.innerHTML, /AccountOverdueError/);
assert.match(view.innerHTML, /尚未完成代码生成，未进入自动功能验收/);
context.renderActivity();
assert.match(view.textContent, /额度恢复后点击“开始运行”/);
context.reworkFailedTask();
assert.equal(reruns.length, callsBeforePlanningFailure, 'taskless planning errors never auto-start or invent task reruns');
context.state.run.state = { tasks: {}, feedback: 'AccountOverdueError' };
assert.equal(context.hasModelBillingFailure(), true, 'state feedback supports planning failures');
context.state.run.state = { tasks: {} };
context.state.run.logs = ['provider rejected request: AccountOverdueError'];
assert.equal(context.hasModelBillingFailure(), true, 'provider errors in current failed-run logs remain visible');
context.state.run.status = 'done';
assert.equal(context.hasModelBillingFailure(), false, 'historical provider logs do not override a later successful state');
console.log('Artifact evidence, business status, manual rework and exact billing diagnosis checks passed.');
