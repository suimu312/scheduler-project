const $ = (id) => document.getElementById(id);
const esc = (value) => String(value === undefined || value === null ? '' : value)
  .replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const fx = (value, digits = 2) => Number(value === undefined || value === null ? 0 : value).toFixed(digits);
const arr = (value) => Array.isArray(value) ? value : [];
const obj = (value) => value && typeof value === 'object' ? value : {};

let pollTimer = null;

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

function showError(message, kind, traceback) {
  $('error-message').textContent = message;
  $('error').classList.remove('hidden');
  $('btn-retry-offline').classList.toggle('hidden', kind !== 'llm');
  const box = $('traceback-box');
  box.classList.toggle('hidden', !traceback);
  $('traceback-text').textContent = traceback || '';
  $('loading').classList.add('hidden');
  setStatus('运行失败', 'bad');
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
  ['consistency', 'requirements', 'design', 'review', 'files'].forEach((item) => {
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

function render(data) {
  const summary = obj(data.summary);
  const artifacts = obj(data.artifacts);
  const json = obj(artifacts.json);
  $('dashboard').classList.remove('hidden');
  renderKpis(summary);
  renderPipeline(summary);
  renderConsistency(json['discussion-history.json'], obj(summary.convergence));
  renderRequirements(json['requirement-spec.json'], json['requirement-spec.trace.json'], obj(summary.requirement));
  renderDesign(json['design-spec.trace.json'], obj(summary.design));
  renderReview(json['review-report.json'], obj(summary.review));
  renderFiles(arr(artifacts.files).length ? arr(artifacts.files) : arr(summary.artifacts));
  const mode = summary.mode === 'live' ? '已完成 · 真实模型' : '已完成 · 离线规则';
  setStatus(mode, 'ok');
  activateTab('consistency');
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
  const llm = obj(summary.llm);
  const steps = [
    ['输入需求', `${summary.title || '未命名项目'} · ${arr(summary.artifacts).length} 份产物`],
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
  $('panel-requirements').innerHTML = html;
}

function renderDesign(spec, counters) {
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
  $('panel-design').innerHTML = html;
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
