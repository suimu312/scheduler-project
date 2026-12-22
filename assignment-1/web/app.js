const $ = (id) => document.getElementById(id);
const esc = (value) => String(value === undefined || value === null ? '' : value)
  .replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const fx = (value, digits = 2) => Number(value === undefined || value === null ? 0 : value).toFixed(digits);
const arr = (value) => Array.isArray(value) ? value : [];
const obj = (value) => value && typeof value === 'object' ? value : {};

let pollTimer = null;

// ---- 主题：浅色 / 深色。切换只改变量不改结构，这是设计系统的硬性规则 ----
const THEME_KEY = 'a1-theme';

function currentTheme() {
  return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
}

function setTheme(theme) {
  if (theme === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
  else document.documentElement.removeAttribute('data-theme');
  try { localStorage.setItem(THEME_KEY, theme); } catch (err) { /* 隐私模式下写不进去也不影响使用 */ }
  const button = $('btn-theme');
  if (button) button.title = theme === 'dark' ? '切换到浅色主题' : '切换到深色主题';
}

function initTheme() {
  const button = $('btn-theme');
  if (button) {
    button.title = currentTheme() === 'dark' ? '切换到浅色主题' : '切换到深色主题';
    button.addEventListener('click', () => {
      setTheme(currentTheme() === 'dark' ? 'light' : 'dark');
    });
  }
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  let data = {};
  try { data = await response.json(); } catch (err) { data = {}; }
  if (!response.ok) throw Object.assign(new Error(data.error || `请求失败（${response.status}）`), {
    kind: data.kind || 'unknown', traceback: data.traceback || '', retry: !!data.retry_offline,
  });
  return data;
}

function setStatus(text, kind) {
  const pill = $('status-pill');
  pill.textContent = text;
  pill.className = 'status-pill' + (kind ? ' ' + kind : '');
}

function showError(message, kind, traceback, soft) {
  $('error-message').textContent = message;
  $('error').classList.remove('hidden');
  $('btn-retry-offline').classList.toggle('hidden', kind !== 'llm');
  const box = $('traceback-box');
  box.classList.toggle('hidden', !traceback);
  $('traceback-text').textContent = traceback || '';
  $('loading').classList.add('hidden');
  if (!soft) setStatus('运行失败', 'bad');
}

function clearError() {
  $('error').classList.add('hidden');
  $('btn-retry-offline').classList.add('hidden');
  $('traceback-box').classList.add('hidden');
}

function activateTab(name) {
  document.querySelectorAll('#tabs button').forEach((button) => {
    button.classList.toggle('active', button.dataset.tab === name);
  });
  ['consistency', 'prompt', 'requirements', 'design', 'review', 'files'].forEach((item) => {
    $('panel-' + item).classList.toggle('hidden', item !== name);
  });
}

async function loadSample() {
  const data = await api('/api/sample');
  $('ideas').value = data.ideas || '';
  const config = obj(data.config);
  $('cfg-title').value = config.title || '';
  $('cfg-threshold').value = config.consistency_threshold || 0.6;
  $('cfg-rounds').value = config.max_rounds || 4;
  $('cfg-candidates').value = config.candidate_count || 3;
  $('cfg-review-score').value = config.review_pass_score || 7;
  $('threshold-value').textContent = fx($('cfg-threshold').value);
}

function collectPayload(forceOffline) {
  return {
    title: $('cfg-title').value.trim(),
    ideas: $('ideas').value,
    mode: forceOffline ? 'offline' : $('cfg-mode').value,
    threshold: Number($('cfg-threshold').value),
    max_rounds: Number($('cfg-rounds').value),
    candidate_count: Number($('cfg-candidates').value),
    review_score: Number($('cfg-review-score').value),
  };
}

function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}

async function pollStatus() {
  try {
    const state = await api('/api/status');
    if (!state.running) { stopPolling(); return; }
    if (state.model_calls > 0) {
      $('loading-title').textContent = `正在调用模型（第 ${state.model_calls} 次）`;
      $('loading-detail').textContent = `第 ${state.run_id || '—'} 次运行 · ${state.mode === 'live' ? '真实模型' : '规则引擎'}`;
    } else if (state.message) {
      $('loading-title').textContent = '正在运行工作流';
      $('loading-detail').textContent = state.message;
    }
  } catch (err) { stopPolling(); }
}

document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  $('cfg-threshold').addEventListener('input', (event) => {
    $('threshold-value').textContent = fx(event.target.value);
  });
  $('btn-run').addEventListener('click', () => runWorkflow(false));
  $('btn-sample').addEventListener('click', () => {
    loadSample().catch((err) => showError(err.message, err.kind, err.traceback));
  });
  $('btn-download').addEventListener('click', () => {
    window.location.href = '/api/download';
  });
  $('btn-retry-offline').addEventListener('click', () => {
    $('cfg-mode').value = 'offline';
    runWorkflow(false);
  });
  $('tabs').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-tab]');
    if (button) activateTab(button.dataset.tab);
  });
  loadSample().catch((err) => showError(err.message, err.kind, err.traceback));
});

async function runWorkflow(forceOffline) {
  if (!$('ideas').value.trim()) {
    showError('请先输入至少一条零散需求', 'runner', '');
    return;
  }
  clearError();
  $('empty-state').classList.add('hidden');
  $('dashboard').classList.add('hidden');
  $('loading').classList.remove('hidden');
  $('loading-title').textContent = '正在运行工作流';
  $('loading-detail').textContent = '多轮讨论 → 需求规格 → 设计规格 → 评审修订';
  $('btn-run').disabled = true;
  setStatus('运行中', 'running');
  stopPolling();
  pollTimer = setInterval(pollStatus, 500);

  try {
    const data = await api('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(collectPayload(forceOffline)),
    });
    render(data);
  } catch (err) {
    $('empty-state').classList.remove('hidden');
    showError(err.message, err.kind, err.traceback);
  } finally {
    stopPolling();
    $('loading').classList.add('hidden');
    $('btn-run').disabled = false;
  }
}

function verdictInfo(verdict) {
  if (verdict === 'passed') return ['通过', 'ok'];
  if (verdict === 'passed_with_warnings') return ['有条件通过', 'warn'];
  if (verdict === 'needs_human') return ['需人工介入', 'bad'];
  return [verdict || '—', ''];
}

function render(data, activeTab) {
  const summary = obj(data.summary);
  const artifacts = obj(data.artifacts);
  const json = obj(artifacts.json);
  $('dashboard').classList.remove('hidden');
  renderKpis(summary);
  renderPipeline(summary);
  renderConsistency(json['discussion-history.json'], obj(summary.convergence));
  renderPrompt(json['prompt-spec.json']);
  renderRequirements(json['requirement-spec.json'], json['requirement-spec.trace.json'], obj(summary.requirement));
  renderDesign(json['design-spec.trace.json'], obj(summary.design), json['frontend-spec.json']);
  renderReview(json['review-report.json'], obj(summary.review));
  renderFiles(arr(artifacts.files).length ? arr(artifacts.files) : arr(summary.artifacts));
  const mode = summary.mode === 'live' ? '已完成 · 真实模型' : '已完成 · 离线规则';
  setStatus(mode, 'ok');
  activateTab(activeTab || 'consistency');
  loadRequirementEditor();
}

// 结构化简报：想法输入之后、讨论之前的那一步
function renderPrompt(brief) {
  const data = obj(brief);
  if (!data.brief_id) {
    $('panel-prompt').innerHTML = '<div class="round-card"><div class="subtle">本次运行没有结构化简报（旧产物）。</div></div>';
    return;
  }
  const rows = arr(data.capabilities);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(data.title || '结构化简报')}</h4>
    <span class="badge info">${esc(data.brief_id)}</span></div>
    <div class="subtle">${esc(data.intent || '')}</div>
    <div class="chips">
      <span class="chip">能力项 ${rows.length}</span>
      <span class="chip">使用者 ${arr(data.actors).length}</span>
      <span class="chip">约束 ${arr(data.constraints).length}</span>
      <span class="chip">口径不明 ${arr(data.ambiguities).length}</span>
      <span class="chip">待确认 ${arr(data.questions).length}</span>
    </div></div>`;
  html += `<div class="round-card"><div class="round-head"><h4>能力项</h4></div>
    <table><thead><tr><th>编号</th><th>能力项</th><th>要达到什么</th><th>来源</th></tr></thead><tbody>
    ${rows.map((row) => `<tr><td>${esc(row.id)}</td><td>${esc(row.name)}</td>
      <td>${esc(row.intent || '')}</td><td>${esc(row.source || '')}</td></tr>`).join('')
      || '<tr><td colspan="4" class="subtle">没有识别出能力项</td></tr>'}
    </tbody></table></div>`;
  html += `<div class="round-card"><div class="round-head"><h4>约束与明确不做</h4></div>
    <div class="chips">${arr(data.constraints).map((item) => `<span class="chip core">${esc(item)}</span>`).join('')}</div>
    <div class="chips">${arr(data.out_of_scope).map((item) => `<span class="chip">${esc(item)}</span>`).join('')}</div></div>`;
  if (arr(data.questions).length) {
    html += `<div class="round-card"><div class="round-head"><h4>待确认问题</h4></div>
      <ul class="goal-list">${arr(data.questions).map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>`;
  }
  html += `<div class="round-card"><div class="round-head"><h4>结构化提示词（讨论环节实际吃进去的内容）</h4></div>
    <pre><code>${esc(data.structured_prompt || '')}</code></pre></div>`;
  $('panel-prompt').innerHTML = html;
}

function renderKpis(summary) {
  const convergence = obj(summary.convergence);
  const review = obj(summary.review);
  const verdict = verdictInfo(review.verdict);
  const items = [
    ['讨论轮次', convergence.rounds_used + ' 轮', convergence.status === 'converged' ? '已收敛' : '未收敛',
      convergence.status === 'converged' ? 'ok' : 'warn'],
    ['一致性分数', fx(convergence.final_score, 3), '阈值 ' + fx(convergence.threshold) + ' · 未决 ' + (convergence.open_disputes || 0), ''],
    ['需求 / 验收', (obj(summary.requirement).count || 0) + ' / ' + (obj(summary.requirement).acceptance_count || 0),
      '未决项 ' + (obj(summary.requirement).open_items || 0) + ' · 漏标 ' + (obj(summary.requirement).uncovered || 0), ''],
    ['评审结论', verdict[0], '得分 ' + fx(review.score) + ' · ' + (review.rounds || 0) + ' 轮 · 模型调用 ' + (obj(summary.llm).calls || 0) + ' 次', verdict[1]],
  ];
  $('kpis').innerHTML = items.map((item) => `
    <div class="kpi">
      <div class="kpi-label">${esc(item[0])}</div>
      <div class="kpi-value small">${esc(item[1])}</div>
      <div class="kpi-note">${esc(item[2])}</div>
    </div>`).join('');
}

function renderPipeline(summary) {
  const convergence = obj(summary.convergence);
  const requirement = obj(summary.requirement);
  const design = obj(summary.design);
  const prompt = obj(summary.prompt);
  const llm = obj(summary.llm);
  const steps = [
    ['输入需求', `${summary.title || '未命名项目'} · ${arr(summary.artifacts).length} 份产物`],
    ['提示词结构化', prompt.brief_id
      ? `${prompt.brief_id} · ${prompt.capabilities || 0} 个能力项 · ${prompt.ambiguities || 0} 处口径不明`
      : '未记录'],
    ['多轮讨论', `${convergence.rounds_used || 0} 轮 · 最终 ${fx(convergence.final_score, 3)}`],
    ['需求规格', `${requirement.count || 0} 条需求 · ${requirement.acceptance_count || 0} 条验收`],
    ['设计规格', `${design.tasks || 0} 个任务 · ${design.waves || 0} 个波次 · 覆盖 ${design.coverage || 0}/${design.coverage_total || 0}`],
    ['评审完成', `${verdictInfo(obj(summary.review).verdict)[0]} · 模型调用 ${llm.calls || 0} 次`],
  ];
  $('pipeline').innerHTML = steps.map((step) => `
    <div class="step done">
      <span class="step-mark">✓</span>
      <div class="step-title">${esc(step[0])}</div>
      <div class="step-detail" title="${esc(step[1])}">${esc(step[1])}</div>
    </div>`).join('');
}

function renderConsistency(history, convergence) {
  const rounds = arr(obj(history).rounds);
  const threshold = Number(convergence.threshold === undefined ? 0.6 : convergence.threshold);
  const width = 720, height = 240, left = 46, right = 18, top = 18, bottom = 34;
  const innerWidth = width - left - right, innerHeight = height - top - bottom;
  const X = (index) => rounds.length <= 1 ? left + innerWidth / 2 : left + index * innerWidth / (rounds.length - 1);
  const Y = (value) => top + (1 - Math.max(0, Math.min(1, Number(value || 0)))) * innerHeight;

  let svg = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="每轮一致性变化曲线">`;
  [0, 0.25, 0.5, 0.75, 1].forEach((value) => {
    const y = Y(value);
    svg += `<line class="grid-line" x1="${left}" y1="${y}" x2="${width - right}" y2="${y}"/>`;
    svg += `<text class="axis-label" x="${left - 8}" y="${y + 4}" text-anchor="end">${value.toFixed(2)}</text>`;
  });
  svg += `<line class="threshold-line" x1="${left}" y1="${Y(threshold)}" x2="${width - right}" y2="${Y(threshold)}"/>`;
  svg += `<text class="threshold-label" x="${width - right - 2}" y="${Y(threshold) - 5}" text-anchor="end">阈值 ${fx(threshold)}</text>`;
  if (rounds.length > 1) {
    svg += `<polyline class="trend" points="${rounds.map((r, i) => X(i) + ',' + Y(obj(r.consistency).mean)).join(' ')}"/>`;
  }
  rounds.forEach((r, index) => {
    const mean = obj(r.consistency).mean;
    const x = X(index), y = Y(mean);
    svg += `<circle class="point-ok" cx="${x}" cy="${y}" r="5"/>`;
    svg += `<text class="point-label" x="${x}" y="${y - 10}" text-anchor="middle">${fx(mean, 3)}</text>`;
    svg += `<text class="axis-label" x="${x}" y="${height - 10}" text-anchor="middle">第 ${r.round} 轮</text>`;
  });
  svg += '</svg>';

  let html = `<div class="chart-card"><h4>每轮一致性（${esc(convergenceStatus(convergence.status))}）</h4>${svg}</div>`;
  const state = obj(history);
  html += rounds.map((r) => `
    <div class="round-card">
      <div class="round-head"><h4>第 ${esc(r.round)} 轮</h4>
        <span class="badge ${r.decision === 'converged' ? 'ok' : 'warn'}">${esc(r.decision || '—')}</span></div>
      <div class="subtle">均值 ${fx(obj(r.consistency).mean, 3)} · 最低对 ${fx(obj(r.consistency).min, 3)} · 未决分歧 ${arr(r.open_disputes).length} 条</div>
      <div class="chips">${arr(r.solutions).map((s) => `<span class="chip">${esc(obj(s).solution_id)} · ${esc(obj(s).persona)}</span>`).join('')}</div>
    </div>`).join('');
  const ledger = arr(obj(state).ledger);
  html += `<div class="round-card"><div class="round-head"><h4>分歧账本</h4><span class="badge info">${ledger.length} 条</span></div>
    ${ledger.length ? '<ul class="goal-list">' + ledger.map((item) => {
      const row = obj(item);
      const owners = arr(row.holders).join('、') || '—';
      const missing = arr(row.missing_in).join('、') || '—';
      return `<li>${esc(row.topic || row.description || row.detail || '（无标题）')}
        <span class="subtle">（提出：${esc(owners)}；缺失：${esc(missing)}；状态：${esc(row.status || '—')}）</span></li>`;
    }).join('') + '</ul>' : '<div class="subtle">无未决分歧。</div>'}</div>`;
  $('panel-consistency').innerHTML = html;
}

function convergenceStatus(status) {
  return status === 'converged' ? '已收敛' : (status === 'unconverged' ? '未收敛' : '—');
}

function renderRequirements(spec, trace, counters) {
  const requirement = obj(spec);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(requirement.title || '需求规格')}</h4>
    <span class="badge info">${arr(requirement.requirements).length} 条需求 · ${counters.acceptance_count || 0} 条验收</span></div>
    <div class="subtle">状态 ${esc(requirement.status || '—')} · 未决项 ${counters.open_items || 0} 条</div></div>`;
  html += `<div class="round-card"><div class="round-head"><h4>需求条目</h4></div>
    <table><thead><tr><th>编号</th><th>标题</th><th>EARS 需求</th><th>优先级</th><th>验收</th></tr></thead><tbody>
    ${arr(requirement.requirements).map((item) => `<tr><td>${esc(item.id)}</td><td>${esc(item.title)}</td>
      <td>${esc(item.ears)}</td><td>${esc(item.priority)}</td>
      <td>${arr(item.acceptance).map((a) => esc(a)).join('<br>')}</td></tr>`).join('')}
    </tbody></table></div>`;
  // 左栏溯源小表：landed_on 为 null 标红，但不拦流程。
  const rows = arr(obj(trace).traceability);
  html += `<div class="round-card"><div class="round-head"><h4>原始需求溯源</h4>
    <span class="badge ${rows.filter((r) => !obj(r).landed_on).length ? 'bad' : 'ok'}">未落地 ${rows.filter((r) => !obj(r).landed_on).length} 条</span></div>
    <table><thead><tr><th>原始需求</th><th>落到</th><th>得分</th><th>依据</th></tr></thead><tbody>
    ${rows.map((row) => `<tr><td>${esc(row.line)}</td>
      <td class="${row.landed_on ? '' : 'trace-lost'}">${esc(row.landed_on || '未落地')}</td>
      <td>${esc(row.score)}</td><td>${esc(row.by || '—')}</td></tr>`).join('') || '<tr><td colspan="4" class="subtle">没有溯源数据</td></tr>'}
    </tbody></table></div>`;
  // 可编辑区：改条目、追加新需求都在这里
  html += '<div id="requirement-editor"></div>';
  $('panel-requirements').innerHTML = html;
}

// ---- 需求规格编辑器：改条目 + 追加新需求，保存后落成一个新的修订版本 ----
const requirementEditor = {
  version: '', run: '', items: [], baseline: {}, additions: [], busy: false,
};

async function loadRequirementEditor() {
  let run = '';
  try {
    const state = await api('/api/status');
    run = state.history_id || '';
  } catch (err) { return; }
  if (!run) {
    $('requirement-editor').innerHTML = '<div class="round-card"><div class="subtle">还没有可编辑的运行记录。</div></div>';
    return;
  }
  try {
    const data = await api('/api/requirements?run=' + encodeURIComponent(run));
    requirementEditor.version = data.version;
    requirementEditor.run = data.run;
    requirementEditor.items = arr(data.items).map((item) => ({ ...item, acceptance: arr(item.acceptance) }));
    requirementEditor.baseline = {};
    arr(data.items).forEach((item) => {
      requirementEditor.baseline[item.id] = {
        title: item.title, ears: item.ears, priority: item.priority,
        acceptance: arr(item.acceptance).join('\n'),
      };
    });
    requirementEditor.additions = [];
    renderRequirementEditor(data);
  } catch (err) {
    $('requirement-editor').innerHTML = `<div class="round-card"><div class="trace-lost">${esc(err.message)}</div></div>`;
  }
}

function renderRequirementEditor(catalog) {
  const items = requirementEditor.items;
  let html = `<div class="round-card editor-panel">
    <div class="round-head"><h4>编辑需求规格</h4>
      <span class="badge ${requirementEditor.additions.length ? 'warn' : 'info'}">${items.length} 条可改 · 新增 ${requirementEditor.additions.length} 条</span></div>
    <div class="subtle">改完点「保存修改」：程序会重新校验结构，并按新需求重新生成设计规格与评审。
      原运行不会被覆盖，保存结果是一个新的修订版本。</div>`;
  html += items.map((item) => `
    <div class="req-item" data-id="${esc(item.id)}">
      <div class="req-head"><span class="req-id">${esc(item.id)}</span>
        <span class="req-origin">${esc(item.source || '')}</span>
        ${item.editable === false ? '<span class="badge info">固定项，不改</span>' : ''}</div>
      <div class="field-grid two">
        <label class="field"><span>标题</span>
          <input type="text" data-field="title" value="${esc(item.title)}" ${item.editable === false ? 'disabled' : ''}></label>
        <label class="field"><span>优先级</span>
          <select data-field="priority" ${item.editable === false ? 'disabled' : ''}>
            ${['must', 'should', 'could'].map((p) => `<option value="${p}" ${p === item.priority ? 'selected' : ''}>${p}</option>`).join('')}
          </select></label>
      </div>
      <label class="field"><span>EARS 需求</span>
        <textarea data-field="ears" rows="2" ${item.editable === false ? 'disabled' : ''}>${esc(item.ears)}</textarea></label>
      <label class="field"><span>验收（每行一条 GIVEN/WHEN/THEN）</span>
        <textarea data-field="acceptance" rows="3" ${item.editable === false ? 'disabled' : ''}>${esc(arr(item.acceptance).join('\n'))}</textarea></label>
    </div>`).join('');
  if (requirementEditor.additions.length) {
    html += requirementEditor.additions.map((item, index) => `
      <div class="req-item new" data-new="${index}">
        <div class="req-head"><span class="req-id">新增</span>
          <span class="req-origin">${esc(item.source || '人工追加')}</span>
          <button class="btn ghost small" type="button" data-remove-new="${index}">移除</button></div>
        <label class="field"><span>标题</span><input type="text" data-new-field="title" value="${esc(item.title)}"></label>
        <label class="field"><span>EARS 需求（留空则由程序按原话补句式）</span>
          <textarea data-new-field="ears" rows="2">${esc(item.ears)}</textarea></label>
        <label class="field"><span>验收（每行一条，留空则由程序补草稿并标注需人工细化）</span>
          <textarea data-new-field="acceptance" rows="2">${esc(arr(item.acceptance).join('\n'))}</textarea></label>
      </div>`).join('');
  }
  html += `<div class="append-box">
    <label class="field"><span>追加新需求 <em>每行一条；可用「标题 | EARS 正文 | 验收1;验收2」写全</em></span>
      <textarea id="new-requirement-input" rows="3" placeholder="例如：希望能按实验室导出设备使用时长报表"></textarea></label>
    <div class="btn-row">
      <button class="btn small" type="button" id="btn-add-requirement">加入待保存</button>
      <button class="btn small ghost" type="button" id="btn-reset-requirements">放弃未保存改动</button>
    </div>
  </div>`;
  html += `<div class="btn-row editor-actions">
    <button class="btn primary small" type="button" id="btn-save-requirements" ${requirementEditor.busy ? 'disabled' : ''}>保存修改</button>
    <span class="subtle" id="requirement-save-hint">${requirementEditor.additions.length ? '有未保存的新增需求' : '暂无未保存改动'}</span>
  </div>`;
  html += '</div>';
  $('requirement-editor').innerHTML = html;
  bindRequirementEditor();
}

function bindRequirementEditor() {
  const root = $('requirement-editor');
  if (!root) return;
  root.querySelectorAll('.req-item:not(.new)').forEach((box) => {
    const id = box.dataset.id;
    const item = requirementEditor.items.find((row) => row.id === id);
    if (!item) return;
    box.querySelectorAll('[data-field]').forEach((input) => {
      input.addEventListener('input', () => {
        const field = input.dataset.field;
        item[field] = field === 'acceptance'
          ? input.value.split('\n').map((line) => line.trim()).filter(Boolean)
          : input.value;
        markRequirementDirty();
      });
    });
  });
  root.querySelectorAll('.req-item.new').forEach((box) => {
    const index = Number(box.dataset.new);
    const item = requirementEditor.additions[index];
    if (!item) return;
    box.querySelectorAll('[data-new-field]').forEach((input) => {
      input.addEventListener('input', () => {
        const field = input.dataset.newField;
        item[field] = field === 'acceptance'
          ? input.value.split('\n').map((line) => line.trim()).filter(Boolean)
          : input.value;
      });
    });
  });
  root.querySelectorAll('[data-remove-new]').forEach((button) => {
    button.addEventListener('click', () => {
      requirementEditor.additions.splice(Number(button.dataset.removeNew), 1);
      renderRequirementEditor();
    });
  });
  const add = $('btn-add-requirement');
  if (add) add.addEventListener('click', addRequirementDraft);
  const reset = $('btn-reset-requirements');
  if (reset) reset.addEventListener('click', () => loadRequirementEditor());
  const save = $('btn-save-requirements');
  if (save) save.addEventListener('click', saveRequirementEdits);
}

function markRequirementDirty() {
  const hint = $('requirement-save-hint');
  if (hint) hint.textContent = '有未保存的改动';
}

function parseAdditionLine(line) {
  const parts = line.split('|').map((part) => part.trim());
  if (parts.length === 1) {
    return { title: parts[0].slice(0, 24), ears: parts[0], acceptance: [] };
  }
  const acceptance = parts.slice(2)
    .flatMap((part) => part.split(/[;；]/))
    .map((part) => part.trim())
    .filter(Boolean);
  return { title: parts[0], ears: parts[1], acceptance };
}

function addRequirementDraft() {
  const input = $('new-requirement-input');
  if (!input) return;
  const lines = input.value.split('\n').map((line) => line.trim()).filter(Boolean);
  if (!lines.length) {
    showError('请先写至少一条新需求', 'requirement', '', true);
    return;
  }
  lines.forEach((line) => requirementEditor.additions.push(parseAdditionLine(line)));
  input.value = '';
  renderRequirementEditor();
  const hint = $('requirement-save-hint');
  if (hint) hint.textContent = '有未保存的新增需求';
}

function collectRequirementEdits() {
  const edits = requirementEditor.items.filter((item) => {
    const base = requirementEditor.baseline[item.id];
    if (!base) return false;
    return base.title !== item.title || base.ears !== item.ears
      || base.priority !== item.priority
      || base.acceptance !== arr(item.acceptance).join('\n');
  }).map((item) => ({
    id: item.id, title: item.title, ears: item.ears,
    priority: item.priority, acceptance: arr(item.acceptance),
  }));
  const additions = requirementEditor.additions.map((item) => ({
    title: item.title, ears: item.ears, priority: 'must', acceptance: arr(item.acceptance),
  }));
  return { edits, additions };
}

async function saveRequirementEdits() {
  const { edits, additions } = collectRequirementEdits();
  if (!edits.length && !additions.length) {
    showError('没有改动可保存', 'requirement', '', true);
    return;
  }
  const button = $('btn-save-requirements');
  if (button) { button.disabled = true; button.textContent = '保存中…'; }
  requirementEditor.busy = true;
  try {
    const result = await api('/api/requirements', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        run: requirementEditor.run, version: requirementEditor.version,
        edits, additions,
      }),
    });
    setStatus('已保存需求修订', 'ok');
    await refreshDashboard();
    setStatus('已保存需求修订', 'ok');
    await loadRequirementEditor();
  } catch (err) {
    showError(err.message, err.kind || 'requirement', err.traceback, true);
  } finally {
    requirementEditor.busy = false;
    const again = $('btn-save-requirements');
    if (again) { again.disabled = false; again.textContent = '保存修改'; }
  }
}

async function refreshDashboard() {
  try {
    const state = await api('/api/status');
    if (!state.artifacts || !Object.keys(obj(state.artifacts.json)).length) return;
    // 停在需求规格页签：保存后别把人弹回收敛曲线
    render({ summary: obj(state.summary), artifacts: obj(state.artifacts) }, 'requirements');
  } catch (err) { /* 刷新失败不打断当前页面 */ }
}

function renderDesign(spec, counters, frontend) {
  const design = obj(spec);
  const tasks = arr(design.tasks);
  const path = arr(counters.critical_path);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(design.title || '设计规格')}</h4>
    <span class="badge ok">${tasks.length} 个任务</span></div>
    <div class="subtle">${esc(design.goal || '')} · ${counters.waves || 0} 个并行波次 · 关键路径 ${esc(path.join(' → ') || '—')}（${counters.critical_path_points || 0} 点）</div></div>`;
  html += `<div class="round-card"><div class="round-head"><h4>任务清单与依赖</h4>
    <span class="badge info">覆盖 ${counters.coverage || 0}/${counters.coverage_total || 0}</span></div>
    <table><thead><tr><th>任务</th><th>名称</th><th>模块</th><th>依赖</th><th>承接需求</th><th>验证</th></tr></thead><tbody>
    ${tasks.map((t) => `<tr><td>${esc(t.task_id)}</td><td>${esc(t.name)}</td><td>${esc(t.module)}</td>
      <td>${arr(t.depends_on).join('、') || '—'}</td><td>${arr(t.requirement_refs).join('、') || '—'}</td>
      <td>${esc(t.verification)}</td></tr>`).join('')}
    </tbody></table></div>`;
  html += `<div class="round-card"><div class="round-head"><h4>施工说明</h4></div>
    ${tasks.map((t) => `<div class="proposal"><div class="proposal-role">${esc(t.task_id)} · ${esc(t.name)}</div>
      <div class="subtle">${esc(t.description || '')}</div>
      <div class="chips">${arr(t.acceptance).map((a) => `<span class="chip">${esc(a)}</span>`).join('')}</div></div>`).join('')}</div>`;
  html += renderFrontendContract(frontend);
  $('panel-design').innerHTML = html;
}

// 前端样式契约：设计规格里固定下来的那套样式，实现方只能照着用
function renderFrontendContract(frontend) {
  const data = obj(frontend);
  if (!data.id) return '';
  const groups = obj(data.tokens);
  const light = obj(groups.light);
  const dark = obj(groups.dark);
  let rows = '';
  Object.keys(light).forEach((group) => {
    const lightValues = obj(light[group]);
    const darkValues = obj(dark[group]);
    Object.keys(lightValues).forEach((name) => {
      const darkValue = obj(darkValues)[name] || lightValues[name];
      rows += `<tr><td>${esc(group)}</td><td><code>--${esc(name)}</code></td>
        <td><code>${esc(lightValues[name])}</code></td><td><code>${esc(darkValue)}</code></td></tr>`;
    });
  });
  return `<div class="round-card"><div class="round-head"><h4>前端样式契约（固定）</h4>
    <span class="badge ok">${esc(data.id)}</span></div>
    <div class="subtle">${esc(data.name || '')} · 契约指纹 <code>${esc(data.fingerprint || '')}</code>
      · 样式资产 <code>${esc(data.asset || '')}</code></div>
    <div class="chips">${arr(data.components).map((c) => `<span class="chip core">${esc(c.name)}</span>`).join('')}</div>
    <table><thead><tr><th>分组</th><th>token</th><th>浅色</th><th>深色</th></tr></thead><tbody>${rows}</tbody></table>
    <div class="proposal"><div class="proposal-role">硬性规则</div>
      <ul class="goal-list">${arr(data.rules).map((rule) => `<li>${esc(rule)}</li>`).join('')}</ul></div>
    <div class="chips"><span class="chip">完整契约：frontend-spec.json / frontend-spec.md</span>
      <span class="chip">可直接引用：frontend-style.css</span></div></div>`;
}

function renderReview(report, counters) {
  const data = obj(report);
  const verdict = verdictInfo(counters.verdict || data.verdict);
  let html = `<div class="round-card"><div class="round-head"><h4>${esc(data.verdict_label || verdict[0])}</h4>
    <span class="badge ${verdict[1]}">${esc(verdict[0])}</span></div>
    <div class="subtle">最终得分 ${fx(counters.score === undefined ? data.final_score : counters.score)} · 分数线 ${fx(data.pass_score)} · 共 ${counters.rounds || arr(data.rounds).length} 轮</div></div>`;
  html += arr(data.rounds).map((r) => {
    const issues = arr(r.blockers).length + arr(r.majors).length + arr(r.minors).length;
    return `<div class="review-card"><div class="review-head"><h4>第 ${esc(r.round)} 轮评审</h4>
      <span class="badge ${r.passed ? 'ok' : 'bad'}">${r.passed ? '通过' : '驳回'}</span></div>
      <div class="subtle">得分 ${fx(r.score)} · 问题 ${issues} 项</div>
      ${issues ? `<table><thead><tr><th>严重度</th><th>问题</th></tr></thead><tbody>
        ${arr(r.blockers).map((f) => `<tr><td>blocker</td><td>${esc(obj(f).message || f)}</td></tr>`).join('')}
        ${arr(r.majors).map((f) => `<tr><td>major</td><td>${esc(obj(f).message || f)}</td></tr>`).join('')}
        ${arr(r.minors).map((f) => `<tr><td>minor</td><td>${esc(obj(f).message || f)}</td></tr>`).join('')}
        </tbody></table>` : ''}</div>`;
  }).join('');
  const open = arr(data.open_for_human);
  if (open.length) {
    html += `<div class="round-card"><div class="round-head"><h4>需人工确认</h4></div>
      <ul class="goal-list">${open.map((item) => `<li>${esc(obj(item).message || item)}</li>`).join('')}</ul></div>`;
  }
  $('panel-review').innerHTML = html || '<div class="subtle">没有评审数据。</div>';
}

function renderFiles(files) {
  $('panel-files').innerHTML = `<div class="round-card">
    <div class="round-head"><h4>本次运行生成的产物</h4><span class="badge ok">${files.length} 个文件</span></div>
    <div class="subtle">产物写在 runs/web/&lt;run_id&gt;/；点击右上角「下载全部产物」获取 ZIP。</div>
    ${files.map((name) => `<div class="file-card"><span>${esc(name)}</span>
      <a href="/api/file/${encodeURIComponent(name)}" target="_blank" rel="noopener">打开</a></div>`).join('')}
    </div>`;
}
