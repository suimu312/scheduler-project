// 单文件可视化页黑盒校验：Node + mini DOM 驱动页面内置引擎，真实点按钮、跑流程、比对产物。
// 用法：node assignment-2/tools/verify_html.js
const fs = require('fs');
const vm = require('vm');

const path = require('path');
const HTML = path.join(__dirname, '..', '作业2-可视化执行.html');
const js = fs.readFileSync(HTML, 'utf8').split('<script>')[1].split('</script>')[0];

const els = {};
function classListOf(el) {
  const set = new Set((el.className || '').split(/\s+/).filter(Boolean));
  return {
    add(c) { set.add(c); el.className = [...set].join(' '); },
    remove(c) { set.delete(c); el.className = [...set].join(' '); },
    contains(c) { return set.has(c); },
    toggle(c) { set.has(c) ? set.delete(c) : set.add(c); el.className = [...set].join(' '); }
  };
}
function mkEl(sel) {
  const el = {
    _sel: sel || '', value: '', textContent: '', innerHTML: '', className: '', title: '',
    disabled: false, dataset: {}, style: {}, attrs: {},
    appendChild() {}, select() {}, click() {}, focus() {}, scrollIntoView() {},
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener() {}, scrollTop: 0, scrollHeight: 0,
    onclick: null, onchange: null
  };
  el.classList = classListOf(el);
  return el;
}
function get(sel) { return els[sel] || (els[sel] = mkEl(sel)); }

function camel(s) { return s.replace(/-([a-z])/g, (m, c) => c.toUpperCase()); }
function parseChildren(html) {
  const out = [];
  const re = /<(\w+)([^>]*)>/g;
  let m;
  while ((m = re.exec(html))) {
    const tag = m[1], attrs = m[2];
    const cls = (attrs.match(/class="([^"]*)"/) || [])[1] || '';
    const dataset = {};
    const dre = /data-([\w-]+)="([^"]*)"/g;
    let d;
    while ((d = dre.exec(attrs))) dataset[camel(d[1])] = d[2];
    out.push({ tag, cls, dataset });
  }
  return out;
}
function qsa(sel) {
  // 形如 "#id .cls" / "#id button" / "#id button[data-k]" / ".cls"
  const idm = sel.match(/^#([\w-]+)/);
  const container = idm ? get('#' + idm[1]) : null;
  const html = container ? container.innerHTML : '';
  const cid = idm ? idm[1] : null;
  qsa._cache = qsa._cache || {};
  const hit = qsa._cache[sel];
  // 同一容器的同一份 innerHTML 复用同一批实例，保证 onclick 绑定后仍能触发
  if (hit && hit.html === html && hit.cid === cid) return hit.list;
  let target = sel.replace(/^#[\w-]+\s*/, '').trim();
  let wantClass = null, wantTag = null, wantData = null;
  const cm = target.match(/^\.([\w-]+)/);
  if (cm) wantClass = cm[1];
  const tm = target.match(/^(\w+)/);
  if (tm) wantTag = tm[1];
  const dm = target.match(/\[data-([\w-]+)\]/);
  if (dm) wantData = camel(dm[1]);
  let list = [];
  if (!(!wantClass && !wantTag && !wantData && idm)) {
    list = parseChildren(html).filter(e => {
      if (wantClass && !e.cls.split(/\s+/).includes(wantClass)) return false;
      if (wantTag && e.tag !== wantTag) return false;
      if (wantData && !(wantData in e.dataset)) return false;
      return true;
    }).map(e => {
      const el = mkEl(sel + ':' + JSON.stringify(e.dataset));
      el.className = e.cls; el.classList = classListOf(el);
      el.dataset = e.dataset; el.tag = e.tag;
      return el;
    });
  }
  qsa._cache[sel] = { html: html, cid: cid, list: list };
  return list;
}
global.document = {
  querySelector(sel) {
    if (sel.startsWith('#') && !sel.includes(' ') && !sel.includes('.')) return get(sel);
    const r = qsa(sel); return r.length ? r[0] : get(sel);
  },
  querySelectorAll: qsa,
  createElement() { return mkEl(); },
  addEventListener() {}, execCommand() {}
};
global.window = global;
global.navigator = { clipboard: null };
global.performance = { now: () => Date.now() };
global.Blob = function () {};
global.URL = { createObjectURL: () => 'blob:x', revokeObjectURL() {} };

// 预置静态容器内容，使 tabs / viewSw / evFilter 的按钮可被绑定与触发
get('#tabs').innerHTML = '<button data-tab="spec" class="on">规格</button><button data-tab="test">测试</button><button data-tab="code">代码</button><button data-tab="report">报告</button>';
get('#viewSw').innerHTML = '<button data-v="waves" class="on">波次</button><button data-v="dag">DAG</button>';
get('#evFilter').innerHTML = '<button data-f="all" class="on">全部</button><button data-f="gate">人工门</button><button data-f="model">智能体</button><button data-f="ok">通过</button><button data-f="err">失败</button>';

vm.runInThisContext(js, { filename: 'engine-v2.js' });

const K = () => ({
  stage: get('#kStage').textContent, tasks: get('#kTask').textContent,
  waves: get('#kWave').textContent, evt: get('#kEvt').textContent,
  test: get('#kTest').textContent, files: get('#kFile').textContent,
  badge: get('#modeBadge').textContent, back: get('#backBtn').textContent
});
function strip(s) { return String(s || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(); }
async function waitDone(maxMs) {
  const t0 = Date.now();
  while (Date.now() - t0 < (maxMs || 25000)) {
    if (get('#modeBadge').textContent === '已完成' || get('#modeBadge').textContent === '已失败') return;
    await new Promise(r => setTimeout(r, 120));
  }
}
function trigger(sel, idx, key) {
  const list = qsa(sel);
  if (!list.length) return null;
  const el = list[idx || 0];
  const fn = key ? el[key] : el.onclick;
  if (typeof fn === 'function') return fn.call(el, { target: el, preventDefault() {} });
  return null;
}
const log = (...a) => console.log(...a);
let FAIL = 0;
function check(name, cond, extra) {
  log((cond ? '  PASS ' : '  FAIL ') + name + (extra ? ' | ' + extra : ''));
  if (!cond) FAIL++;
}

(async () => {
  // 加速
  get('#speedSel').value = '0.35';
  if (get('#speedSel').onchange) get('#speedSel').onchange();

  log('\n=== A. 三份规格真实跑通 ===');
  const specs = [
    ['todo', 'todo.js'], ['wordcount', 'wordcount.js'], ['calculator', 'calc.js']
  ];
  for (const [name, mod] of specs) {
    get('#specSel').value = name;
    await get('#specSel').onchange();
    get('#runBtn').onclick();
    await waitDone();
    const k = K();
    check(name + ' 8/8 阶段', k.stage === '8/8', JSON.stringify(k));
    check(name + ' 测试通过', k.test === '通过');
    check(name + ' 生成 ' + mod, get('#codeFiles').innerHTML.includes(mod));
    check(name + ' 任务数>0 / 波次>1', +k.tasks > 0 && +k.waves >= 1, k.tasks + '任务/' + k.waves + '波次');
    check(name + ' 事件流有记录', +k.evt > 10, k.evt + ' 条');
    log('   ' + name + ' 摘要:', JSON.stringify(k));
  }

  log('\n=== B. 单步 + 上一步逐级回退 ===');
  get('#specSel').value = 'todo';
  await get('#specSel').onchange();
  for (let i = 1; i <= 4; i++) {
    get('#stepBtn').onclick();
    await waitDone(8000);
    log('   单步 ' + i + ' → ' + K().stage + ' | ' + K().back);
  }
  check('单步 4 次到 4/8', K().stage === '4/8');
  for (let i = 3; i >= 0; i--) {
    get('#backBtn').onclick();
    await new Promise(r => setTimeout(r, 120));
    check('回退到 ' + i + '/8', K().stage === i + '/8', K().stage);
  }
  check('回到起点后上一步按钮禁用', get('#backBtn').disabled === true);
  get('#stepBtn').onclick(); await waitDone(8000);
  check('回退后仍可继续前进', K().stage === '1/8');
  get('#backBtn').onclick(); await new Promise(r => setTimeout(r, 120));
  get('#runBtn').onclick(); await waitDone();
  check('回退后跑全流程仍到 8/8', K().stage === '8/8', K().stage);

  log('\n=== C. 主流程节点点击展开详情 ===');
  trigger('#flow .node', 3); // 编排DAG
  const drawerEl = get('#drawer');
  const drawerHtml = drawerEl.innerHTML;
  check('抽屉已展开', drawerEl.classList.contains('open'));
  check('详情含阶段摘要', drawerHtml.includes('阶段摘要'));
  check('详情含编排计划产物', drawerHtml.includes('orchestration-plan.json'));
  check('详情含该阶段事件', drawerHtml.includes('该阶段事件'));
  check('详情含产物内容区', drawerHtml.includes('drawerPre'));
  check('详情含查看全部产物按钮', drawerHtml.includes('drawerAll'));
  const allBtn = get('#drawerAll');
  if (allBtn && allBtn.onclick) allBtn.onclick();
  check('查看全部产物打开模态', get('#mask').classList.contains('show'));
  check('模态标题是阶段产物', get('#mTitle').textContent.includes('阶段产物'), get('#mTitle').textContent);
  check('阶段产物含文件按钮', get('#mFiles').innerHTML.includes('<button'));
  check('阶段产物内容真实', get('#mPre').textContent.includes('critical_path'), strip(get('#mPre').textContent).slice(0, 60));
  get('#mClose').onclick();

  log('\n=== D. 智能体卡片点击查看生成产物 ===');
  const ags = document.querySelectorAll('#waves .agent');
  check('波次卡片已渲染', ags.length > 0, ags.length + ' 张');
  if (ags.length && ags[0].onclick) ags[0].onclick();
  check('点智能体打开模态', get('#mask').classList.contains('show'));
  check('模态标题是智能体产物', get('#mTitle').textContent.includes('智能体产物'), get('#mTitle').textContent);
  check('模态含任务信息', get('#mInfo').innerHTML.includes('所属波次'));
  check('模态含产出文件按钮', get('#mFiles').innerHTML.includes('<button'));
  const mpre = get('#mPre').textContent;
  check('产物内容是真实文件（非占位）', mpre.length > 40 && !mpre.includes('尚未生成'), strip(mpre).slice(0, 80));
  check('提供重跑该智能体', get('#mRerun').style.display === '', String(get('#mRerun').style.display));
  get('#mClose').onclick();

  log('\n=== E. DAG 视图切换 ===');
  trigger('#viewSw button', 1);
  check('DAG 视图已切换', get('#wavesPane').style.display === 'none' && get('#dagPane').style.display !== 'none');
  check('DAG 含任务节点', get('#dag').innerHTML.includes('dagn'));

  log('\n=== F. 测试脚本改错真实失败 ===');
  get('#testText').value = "assert(false, '故意失败');";
  get('#runTestBtn').onclick();
  check('改错后测试失败', K().test === '失败', strip(get('#testReport').innerHTML).slice(0, 80));
  get('#testText').value = "assert(1===1,'恢复通过');";
  get('#runTestBtn').onclick();
  check('改回后测试通过', K().test === '通过');

  log('\n=== G. 阶段卡片与事件筛选 ===');
  trigger('#stageGrid .stagecard', 5); // 测试阶段
  check('阶段卡片点击展开', get('#drawer').classList.contains('open') && get('#curStage').textContent === '测试', '当前=' + get('#curStage').textContent);
  get('#evStageSel').value = 'execute';
  if (get('#evStageSel').onchange) get('#evStageSel').onchange();
  check('事件流按阶段筛选', strip(get('#events').innerHTML).length > 0);

  log('\n================ 结果 ================');
  log(FAIL === 0 ? '全部通过（0 失败）' : (FAIL + ' 项失败'));
  process.exit(FAIL === 0 ? 0 : 1);
})().catch(e => { console.error('验证脚本异常：', e); process.exit(2); });
