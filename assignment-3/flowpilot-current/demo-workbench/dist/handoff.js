/* Contract-only handoff. Importing never starts an execution or a model call. */
const IMPORTED_SPECS_KEY = 'flowpilot-imported-specs-v1';
const SPEC_SELECTION_KEY = 'flowpilot-selected-spec-v1';
let handoffItems = [];
let handoffPrepared = null;
let handoffRequest = 0;

function readSpecSelection() {
  try { return localStorage.getItem(SPEC_SELECTION_KEY); } catch { return null; }
}

function rememberSpecSelection(name) {
  try {
    if (name) localStorage.setItem(SPEC_SELECTION_KEY, name);
    else localStorage.removeItem(SPEC_SELECTION_KEY);
  } catch { /* The selection remains usable in this page. */ }
}

function validateImportedSpec(spec) {
  if (!spec || typeof spec !== 'object' || typeof spec.title !== 'string' || !spec.title.trim()
      || !Array.isArray(spec.requirements) || !spec.requirements.length
      || !spec.requirements.every(r => typeof r === 'string' ? r.trim() :
        typeof r?.id === 'string' && r.id.trim() && typeof r.text === 'string' && r.text.trim())) {
    throw Error('请提供项目标题和需求列表。需求可以是文本，也可以是包含 id 和 text 的对象。');
  }
  if (spec.tasks !== undefined && !Array.isArray(spec.tasks)) throw Error('设计任务 tasks 必须是数组。');
}

function restoreImportedSpecs() {
  try {
    const saved = JSON.parse(localStorage.getItem(IMPORTED_SPECS_KEY) || '[]');
    if (!Array.isArray(saved)) return;
    for (const row of saved.slice(-20)) {
      try {
        validateImportedSpec(row.spec);
        if (row.business !== 'custom' || typeof row.name !== 'string') continue;
        if (!state.data.specs.some(s => s.name === row.name)) state.data.specs.push(row);
      } catch { /* Skip a malformed stored entry without losing other specs. */ }
    }
  } catch { /* A fresh browser has no imports. */ }
}

function saveImportedSpecs() {
  try {
    localStorage.setItem(IMPORTED_SPECS_KEY, JSON.stringify(
      state.data.specs.filter(s => s.business === 'custom').slice(-20)));
    return true;
  } catch { return false; }
}

function findSpecIndex(spec) {
  const value = JSON.stringify(spec);
  const exact = state.data.specs.findIndex(s => JSON.stringify(s.spec) === value);
  if (exact >= 0) return exact;
  return state.data.specs.findIndex(s => s.business !== 'custom' && s.spec.spec_id === spec?.spec_id);
}

function matchingSpecEntry(spec) {
  const value = JSON.stringify(spec);
  const selected = state.data.specs[state.scenario];
  if (selected?.source && JSON.stringify(selected.spec) === value) return selected;
  const matches = state.data.specs.filter(s => JSON.stringify(s.spec) === value);
  return matches.find(s => s.source) || matches[0];
}

function selectImportedScenario(index) {
  state.scenario = index;
  state.liveId = null;
  localStorage.removeItem('flowpilot-run');
  state.positions = {};
  state.lastSignature = '';
  state.selected = null;
  const entry = state.data.specs[index];
  state.run = normalize({id: 'imported', title: entry.title, spec_data: entry.spec,
    status: 'pending', web_pipeline: true, mode: document.getElementById('modeSelect').value});
  rememberSpecSelection(entry.name);
  render();
  setView('spec');
}

function registerImportedSpec(spec, entry) {
  if (isActive() || isPaused() || state.busy) throw Error('请先完成当前运行，再导入另一份设计规格。');
  validateImportedSpec(spec);
  const index = state.data.specs.findIndex(s => s.name === entry.name);
  const row = {...entry, title: spec.title, spec, business: 'custom'};
  if (index >= 0) state.data.specs[index] = row;
  else state.data.specs.push(row);
  const persisted = saveImportedSpecs();
  selectImportedScenario(index >= 0 ? index : state.data.specs.length - 1);
  // A direct run link must not override this newly selected input on refresh.
  const url = new URL(location.href);
  url.searchParams.delete('run');
  history.replaceState(null, '', url);
  if (!persisted) toast('已导入；浏览器存储不足，刷新后需要重新导入。');
}

function sourceTime(source) {
  const value = new Date(source.finished);
  return Number.isNaN(value.getTime()) ? '时间未记录' : value.toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai', hour12: false});
}

function sourceBanner(source) {
  const warnings = Array.isArray(source.warnings) ? source.warnings : [];
  return `<div class="source-banner"><div><span class="badge blue">来自作业一</span>
    <strong>${esc(source.title || '设计规格')}</strong></div>
    <p>${esc(source.run_id)} · ${source.mode === 'live' ? '在线模型' : source.mode === 'offline' ? '离线规则' : source.mode === 'manual' ? '人工确认版' : '已保存产物'}
    ${source.model ? ' · ' + esc(source.model) : ''} · ${esc(sourceTime(source))}</p>
    ${warnings.length ? `<ul class="handoff-warnings">${warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : ''}</div>`;
}

function updateHandoffButton() {
  const button = document.getElementById('importA1');
  if (button) button.disabled = !state.connected || !state.data || isActive() || isPaused() || state.busy;
}

function handoffError(message) {
  const el = document.getElementById('handoffError');
  el.textContent = message || '';
  el.hidden = !message;
}

async function loadHandoffChoice() {
  const ticket = ++handoffRequest;
  const id = document.getElementById('handoffSelect').value;
  handoffPrepared = null;
  document.getElementById('confirmA1Import').disabled = true;
  document.getElementById('handoffPreview').innerHTML = '';
  handoffError('');
  if (!id) return;
  document.getElementById('handoffMessage').textContent = '正在读取设计规格…';
  try {
    const data = await api('/api/assignment-1/specs/' + encodeURIComponent(id));
    if (ticket !== handoffRequest) return;
    validateImportedSpec(data.spec);
    handoffPrepared = data;
    const source = data.source;
    document.getElementById('handoffPreview').innerHTML = sourceBanner(source)
      + `<div class="handoff-counts"><span><strong>${data.spec.requirements.length}</strong>条需求</span>
      <span><strong>${data.spec.tasks?.length ?? 0}</strong>个设计任务</span>
      <span><strong>${data.spec.acceptance.length}</strong>条验收</span>
      <span><strong>${source.review_score == null ? '—' : esc(source.review_score)}</strong>评审得分</span></div>
      <p class="handoff-goal">${esc(data.spec.goal)}</p>
      <details class="handoff-content"><summary>查看完整设计规格</summary><pre>${esc(JSON.stringify(data.spec, null, 2))}</pre></details>`;
    document.getElementById('handoffMessage').textContent = '导入会保留原始需求、设计任务和依赖，不会立即开始执行。';
    document.getElementById('confirmA1Import').disabled = false;
  } catch (err) {
    if (ticket !== handoffRequest) return;
    document.getElementById('handoffMessage').textContent = '';
    handoffError(err.message);
  }
}

async function refreshHandoff() {
  const ticket = ++handoffRequest;
  const select = document.getElementById('handoffSelect');
  const before = select.value;
  handoffPrepared = null;
  handoffError('');
  select.disabled = true;
  document.getElementById('confirmA1Import').disabled = true;
  document.getElementById('refreshA1').disabled = true;
  document.getElementById('handoffMessage').textContent = '正在查找作业一已完成的运行…';
  document.getElementById('handoffPreview').innerHTML = '';
  try {
    const data = await api('/api/assignment-1/specs');
    if (ticket !== handoffRequest) return;
    handoffItems = Array.isArray(data.items) ? data.items : [];
    select.replaceChildren();
    handoffItems.forEach((item, index) => {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = `${index === 0 ? '最新 · ' : ''}${item.title} · ${item.mode === 'live' ? '在线' : item.mode === 'offline' ? '离线' : item.mode === 'manual' ? '人工确认' : '产物'} · ${sourceTime(item)}`;
      select.append(option);
    });
    if (!handoffItems.length) {
      document.getElementById('handoffMessage').textContent = data.running
        ? '作业一正在运行，目前还没有已完成的设计规格。完成后刷新列表。'
        : '还没有可导入的设计规格。请先前往作业一，完成一次运行。';
      return;
    }
    select.disabled = false;
    if (handoffItems.some(item => item.id === before)) select.value = before;
    await loadHandoffChoice();
    if (data.running) document.getElementById('handoffMessage').textContent = '作业一正在生成新产物，当前可导入的是此前已完成的版本。';
  } catch (err) {
    if (ticket === handoffRequest) {
      document.getElementById('handoffMessage').textContent = '';
      handoffError(err.message);
    }
  } finally {
    document.getElementById('refreshA1').disabled = false;
  }
}

document.getElementById('importA1').onclick = () => {
  if (!state.connected || isActive() || isPaused() || state.busy) return;
  document.getElementById('handoffDialog').showModal();
  refreshHandoff();
};
document.getElementById('handoffSelect').onchange = loadHandoffChoice;
document.getElementById('refreshA1').onclick = refreshHandoff;
document.getElementById('confirmA1Import').onclick = () => {
  if (!handoffPrepared) return;
  try {
    const {spec, source, frontend, frontend_warning} = handoffPrepared;
    registerImportedSpec(spec, {name: 'assignment-1:' + source.id, source, frontend, frontend_warning});
    document.getElementById('handoffDialog').close();
    toast('已导入作业一设计规格，可核对后开始编排。');
  } catch (err) { handoffError(err.message); }
};
