/* 作业 2 编排工作台前端：只做展示和指令，所有调度逻辑都在后端 main.py 里。 */

const STAGES = ["规格读入", "规格评审", "任务分解", "编排计划", "智能体执行", "集成", "测试", "最终成果"];
const STATUS_LABEL = {
  done: "完成", failed: "失败", skipped: "跳过", blocked: "阻塞",
  running: "执行中", retrying: "重试中", needs_human: "待确认", rejected: "已驳回",
  pending: "待开始", ready: "就绪",
};
const CONCLUSION = { go: "通过", "go-with-risks": "通过（有风险）", "no-go": "不通过" };

const state = {
  specs: [],
  current: null,
  snap: null,
  runs: [],
  tab: "overview",
  mode: "auto",
  selectedTask: null,
  timer: null,
  customSpec: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[ch]));
const statusLabel = (value) => STATUS_LABEL[value] || value || "—";
const statusChip = (value) => `<span class="status ${esc(value)}">${esc(statusLabel(value))}</span>`;

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || `HTTP ${response.status}`);
    error.errors = data.errors || null;
    throw error;
  }
  return data;
}

/* ---------------------------------------------------------------- 初始化 */

document.addEventListener("DOMContentLoaded", () => {
  bindTabs();
  bindMode();
  bindActions();
  const hash = new URLSearchParams(location.hash.slice(1));
  if (hash.get("run")) state.current = hash.get("run");
  loadSpecs();
  loadRuns();
  loadHistoryList();
  if (state.current) poll();
  setInterval(loadRuns, 5000);
  setInterval(poll, 1000);
});

function bindTabs() {
  $$(".tabs button").forEach((button) => {
    button.addEventListener("click", () => {
      state.tab = button.dataset.tab;
      $$(".tabs button").forEach((item) => item.classList.toggle("active", item === button));
      $$(".tab").forEach((tab) => tab.classList.toggle("active", tab.id === `tab-${state.tab}`));
    });
  });
}

function bindMode() {
  $$("#mode button").forEach((button) => {
    button.addEventListener("click", () => {
      state.mode = button.dataset.mode;
      $$("#mode button").forEach((item) => item.classList.toggle("active", item === button));
    });
  });
}

function bindActions() {
  $("#start").addEventListener("click", startRun);
  $("#stop").addEventListener("click", stopRun);
  $("#fileClose").addEventListener("click", () => $("#fileModal").classList.add("hidden"));
  $$("#gateModal [data-action]").forEach((button) => {
    button.addEventListener("click", () => decideGate(button.dataset.action));
  });
  $("#spec").addEventListener("change", () => {
    if ($("#spec").value === "__custom__") return;
    state.customSpec = null;
    syncCustomOption();
    $("#customSpecHint").textContent = "已切回下拉框里的内置规格";
    updateSpecHint();
  });
  $("#specFile").addEventListener("change", async () => {
    const file = $("#specFile").files[0];
    if (file) $("#specJson").value = await file.text();
  });
  $("#useCustomSpec").addEventListener("click", useCustomSpec);
  $("#gateSaveApprove").addEventListener("click", saveAndApprove);
  $("#pause").addEventListener("click", requestPause);
  $("#resume").addEventListener("click", openResumeModal);
  $("#loadHistory").addEventListener("click", loadHistorySnapshot);
  $("#gateFile").addEventListener("change", () => {
    loadGateFile($("#gateFile").value);
    if (state.resumeMode) showResumeImpact();
  });
  $("#runs").addEventListener("click", (event) => {
    const row = event.target.closest("[data-run]");
    if (!row) return;
    state.current = row.dataset.run;
    state.snap = null;
    history.replaceState(null, "", "#run=" + state.current);
    poll();
  });
  $("#tab-result").addEventListener("click", (event) => {
    const item = event.target.closest("[data-file]");
    if (!item) return;
    openFile(item.dataset.file);
  });
}

/* ---------------------------------------------------------------- 数据 */

async function loadSpecs() {
  try {
    const data = await api("/api/specs");
    state.specs = data.specs || [];
    $("#spec").innerHTML = state.specs
      .map((spec) => `<option value="${esc(spec.path)}">${esc(spec.title)}（${esc(spec.id)}）</option>`)
      .join("");
    syncCustomOption();
    updateSpecHint();
  } catch (error) {
    $("#spec").innerHTML = `<option value="">加载失败：${esc(error.message)}</option>`;
  }
}

function syncCustomOption() {
  const select = $("#spec");
  const existing = select.querySelector('option[value="__custom__"]');
  if (state.customSpec) {
    if (!existing) select.prepend(new Option("（自定义规格已启用）", "__custom__"));
    select.value = "__custom__";
  } else if (existing) {
    existing.remove();
  }
}

function updateSpecHint() {
  if (state.customSpec) {
    $("#specHint").textContent = `自定义规格 · ${state.customSpec.spec_id || "未命名"} · ${state.customSpec.requirements.length} 条需求`;
    return;
  }
  const path = $("#spec").value;
  const spec = state.specs.find((item) => item.path === path);
  $("#specHint").textContent = spec ? `${spec.source} · ${spec.path}` : "—";
}

function useCustomSpec() {
  try {
    const data = JSON.parse($("#specJson").value);
    if (!data || typeof data !== "object" || !Array.isArray(data.requirements) || !data.requirements.length) {
      throw new Error("至少要有一个 requirements 数组");
    }
    state.customSpec = data;
    $("#customSpecHint").textContent =
      `已启用自定义规格：${data.spec_id || "未命名"}（${data.requirements.length} 条需求）`;
    syncCustomOption();
    updateSpecHint();
  } catch (error) {
    state.customSpec = null;
    $("#customSpecHint").textContent = `JSON 解析失败：${error.message}`;
    updateSpecHint();
  }
}

async function loadRuns() {
  try {
    const data = await api("/api/runs");
    state.runs = data.runs || [];
    if (!state.runs.length) {
      $("#runs").innerHTML = '<li class="muted">暂无</li>';
      return;
    }
    $("#runs").innerHTML = state.runs
      .map(
        (run) => `<li data-run="${esc(run.id)}" class="${run.id === state.current ? "active" : ""}">
          <span>${esc(run.id)}</span>
          <span class="status ${esc(run.status)}">${esc(statusLabel(run.status))}</span>
        </li>`
      )
      .join("");
  } catch (error) {
    /* 服务没起来时静默 */
  }
}

async function loadHistoryList() {
  try {
    const data = await api("/api/history");
    const items = data.items || [];
    $("#history").innerHTML = items
      .map((item) => `<option value="${esc(item.dir)}">${esc(item.name)} · ${esc(item.kind)} · ${item.task_count} 任务</option>`)
      .join("") || '<option value="">（没有可加载的运行）</option>';
  } catch (error) {
    /* 服务未就绪时忽略 */
  }
}

async function loadHistorySnapshot() {
  const dir = $("#history").value;
  if (!dir) return;
  try {
    const snap = await api(`/api/history/snapshot?dir=${encodeURIComponent(dir)}`);
    state.current = null;
    state.snap = snap;
    editor.runId = null;
    state.tab = "graph";
    $$(".tabs button").forEach((item) => item.classList.toggle("active", item.dataset.tab === "graph"));
    $$(".tab").forEach((item) => item.classList.toggle("active", item.id === "tab-graph"));
    render();
  } catch (error) {
    $("#tab-overview").innerHTML = `<div class="alert error">加载失败：${esc(error.message)}</div>`;
  }
}

async function startRun() {
  const spec = $("#spec").value;
  const custom = state.customSpec;
  if (!spec && !custom) return;
  $("#start").disabled = true;
  try {
    const data = await api("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        spec: custom ? "" : spec,
        spec_json: custom || undefined,
        mode: state.mode, gates: $("#gates").value,
        dry_run: $("#dryRun").checked,
      }),
    });
    state.current = data.id;
    history.replaceState(null, "", "#run=" + state.current);
    state.snap = null;
    state.selectedTask = null;
    await poll();
    await loadRuns();
  } catch (error) {
    $("#tab-overview").innerHTML = `<div class="alert error">启动失败：${esc(error.message)}</div>`;
  } finally {
    $("#start").disabled = false;
  }
}

async function stopRun() {
  if (!state.current) return;
  try {
    await api(`/api/run/${state.current}/stop`, { method: "POST" });
  } catch (error) {
    /* 忽略 */
  }
}

function isEditingField() {
  const element = document.activeElement;
  if (!element) return false;
  if (!["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName)) return false;
  return Boolean(element.closest("#tab-graph, #tab-decompose"));
}

async function poll() {
  const dot = $("#conn");
  dot.classList.add("on");
  dot.classList.remove("off");
  $("#connText").textContent = "已连接";
  if (!state.current) return;
  // 正在拖动或正在编辑输入框时不要整页重绘，否则会打断操作、丢焦点
  if (editor.dragging || editor.hoverGraph || isEditingField()) return;
  try {
    const snap = await api(`/api/run/${state.current}`);
    state.snap = snap;
    render();
  } catch (error) {
    dot.classList.remove("on");
    dot.classList.add("off");
    $("#connText").textContent = "连接断开";
  }
}

/* ---------------------------------------------------------------- 渲染 */

function render() {
  const snap = state.snap;
  if (!snap) return;
  renderMeta(snap);
  renderStepper(snap);
  renderOverview(snap);
  renderDecompose(snap);
  renderGraph(snap);
  renderExecute(snap);
  renderResult(snap);
  renderLogs(snap);
  renderGate(snap);
}

function renderMeta(snap) {
  $("#mRun").textContent = snap.id || "—";
  $("#mSpec").textContent = snap.spec_id || snap.spec || "—";
  $("#mMode").textContent = snap.mode || "—";
  $("#mStatus").innerHTML = statusChip(snap.status);
  $("#mExit").textContent = snap.exit_code === null ? "—" : snap.exit_code;
}

function renderStepper(snap) {
  const stages = snap.stages || {};
  const names = (snap.stage_names && snap.stage_names.length) ? snap.stage_names : STAGES;
  $("#stepper").innerHTML = names.map((name, index) => {
    const value = stages[name] || "pending";
    const label = value === "done" ? "已完成" : value === "running" ? "进行中" : "待开始";
    const mark = value === "done" ? "✓" : value === "running" ? "●" : "○";
    return `<div class="step ${value}">
      <span class="idx">${index + 1}</span>
      <span class="name">${esc(name)}</span>
      <span class="state">${mark} ${label}</span>
    </div>`;
  }).join("");
}

function renderOverview(snap) {
  const review = snap.review || {};
  const summary = snap.summary || {};
  const status = snap.status;
  const alerts = [];
  if (snap.external) {
    alerts.push(`<div class="alert info">只读回看：加载自 <code>${esc(snap.spec)}</code>（不执行、不能开人工门）</div>`);
  }
  if (status === "failed") {
    alerts.push(`<div class="alert error">运行失败（退出码 ${esc(snap.exit_code)}），看「运行日志」最后几行。</div>`);
  }
  if (snap.gate && snap.gate.ready) {
    alerts.push(`<div class="alert warn">等待人工确认：任务 <b>${esc(snap.gate.task_id)}</b>，到「执行状态」页点通过/驳回/重跑。</div>`);
  }
  if (review.conclusion === "no-go") {
    alerts.push('<div class="alert error">规格评审未通过，流程已停在评审阶段。</div>');
  }

  const cards = [
    ["任务数", summary.task_count || 0],
    ["波次数", summary.wave_count || 0],
    ["最大并行度", summary.max_parallel || 0],
    ["并行收益", summary.parallel_gain || 0],
    ["完成 / 失败 / 跳过", `${summary.done || 0} / ${summary.failed || 0} / ${summary.skipped || 0}`],
    ["测试", summary.test_summary || "未执行"],
  ];

  const scores = review.scores || {};
  const scoreRows = Object.keys(scores)
    .map((key) => {
      const label = { completeness: "完整性", traceability: "可追溯", testability: "可验收", overall: "综合" }[key] || key;
      const percent = Math.round((scores[key] || 0) * 100);
      return `<div class="score"><span>${esc(label)}</span><span class="bar"><i style="width:${percent}%"></i></span><span class="val">${percent}%</span></div>`;
    })
    .join("");

  const risks = (review.risks || []).map((risk) => `<li>${esc(risk)}</li>`).join("");
  const gaps = (review.gaps || []).map((gap) => `<li>${esc(gap)}</li>`).join("");

  $("#tab-overview").innerHTML = `
    ${alerts.join("")}
    <div class="grid cols-3">
      ${cards.map(([label, value]) => `<div class="card"><h4>${esc(label)}</h4><div class="kpi">${esc(value)}</div></div>`).join("")}
    </div>
    <div class="grid cols-2" style="margin-top:14px">
      <div class="card">
        <h4>规格评审</h4>
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:8px">
          <span class="badge ${esc(review.conclusion || "neutral")}">${esc(CONCLUSION[review.conclusion] || "未评审")}</span>
          <span class="hint" style="margin:0">评审依据 ${esc(review.reviewer || "—")} · 模型结论 ${esc(review.model_conclusion || "—")} · 实际模式 ${esc(review.mode || "—")}</span>
        </div>
        ${scoreRows || '<p class="hint">还没有评审结果</p>'}
        ${gaps ? `<h4 style="margin-top:12px">阻塞缺口</h4><ul class="risk-list">${gaps}</ul>` : ""}
        ${risks ? `<h4 style="margin-top:12px">模型提出的风险（不拦流程）</h4><ul class="risk-list">${risks}</ul>` : ""}
      </div>
      <div class="card">
        <h4>流程说明</h4>
        <p class="hint" style="font-size:12px;line-height:1.9">
          规格先过<b>规则评审</b>（字段/编号/验收可验证），过了才拆任务；<br>
          <b>任务分解</b>让模型提候选，程序做八条校验（粒度、产出冲突、依赖无环、需求全覆盖…）；<br>
          <b>编排器</b>按依赖分波次、算关键路径，按策略派发；<br>
          <b>人工门</b>可以在任务完成后停下，等你通过/驳回/重跑；<br>
          最后<b>集成 → 测试 → 成果</b>，测试只看退出码。
        </p>
      </div>
    </div>`;
}

function renderDecompose(snap) {
  const taskList = snap.task_list || {};
  const plan = snap.plan || {};
  const tasks = taskList.tasks || plan.tasks || [];
  const spec = snap.spec_data || {};
  const coverage = (taskList.coverage || {}).requirements || {};
  if (!tasks.length) {
    $("#tab-decompose").innerHTML = '<div class="empty">还没有任务清单（等「任务分解」这一步跑完）。</div>';
    return;
  }

  const requirements = spec.requirements || [];
  const reqRows = requirements
    .map((raw, index) => {
      const text = typeof raw === "string" ? raw : JSON.stringify(raw);
      const match = text.match(/\b(?:REQ|FR|US|SR|R)[-_]?\d+\b/);
      const reqId = match ? match[0] : `${spec.spec_id || "SPEC"}-R${index + 1}`;
      const owners = coverage[reqId] || [];
      return `<div class="req-item ${owners.length ? "covered" : "uncovered"}">
        <div><span class="req-id">${esc(reqId)}</span><span class="req-text">${esc(text)}</span></div>
        <div class="req-tasks">${owners.length
          ? owners.map((task) => `<span class="tag">${esc(task)}</span>`).join("")
          : '<span class="tag" style="background:#ffebe9;color:#cf222e">未覆盖</span>'}</div>
      </div>`;
    })
    .join("");

  const rows = tasks
    .map((task) => {
      const id = task.task_id;
      const runtime = (snap.state && snap.state.tasks && snap.state.tasks[id]) || {};
      return `<tr>
        <td><b>${esc(id)}</b></td>
        <td>${esc(task.role)}</td>
        <td><span class="tag">${esc(task.phase || "—")}</span></td>
        <td class="code">${esc((task.subtasks || []).join("；") || "—")}</td>
        <td>${esc(task.description || "")}</td>
        <td><span class="tag req">${esc(task.spec_ref || "—")}</span></td>
        <td class="code">${esc((task.depends_on || []).join(", ") || "—")}</td>
        <td class="code">${esc((task.outputs || []).join(", ") || "—")}</td>
        <td>${esc(task.estimate || 1)}</td>
        <td>${statusChip(runtime.status || "pending")}</td>
      </tr>`;
    })
    .join("");

  $("#tab-decompose").innerHTML = `
    <div class="grid cols-4">
      <div class="card"><h4>候选来源</h4><div class="kpi" style="font-size:16px">${esc(taskList.source || "—")}</div></div>
      <div class="card"><h4>任务数</h4><div class="kpi">${tasks.length}</div></div>
      <div class="card"><h4>需求覆盖</h4><div class="kpi">${Math.round(((taskList.coverage || {}).coverage_ratio || 0) * 100)}<small>%</small></div></div>
      <div class="card"><h4>角色分布</h4><div class="kpi" style="font-size:14px">${esc(JSON.stringify((taskList.coverage || {}).role_distribution || {}))}</div></div>
    </div>
    <div class="grid cols-2" style="margin-top:14px">
      <div class="card"><h4>需求 → 任务 覆盖矩阵</h4>${reqRows || '<p class="hint">规格里没有 requirements 字段</p>'}</div>
      <div class="card"><h4>规格里的验收标准</h4><ul class="risk-list">${(spec.acceptance || []).map((item) => `<li>${esc(item)}</li>`).join("") || '<li class="hint">无</li>'}</ul></div>
    </div>
    <div class="card" style="margin-top:14px;overflow:auto">
      <h4>任务清单（程序校验后的最终版）</h4>
      <table><thead><tr><th>任务</th><th>角色</th><th>阶段</th><th>子步骤</th><th>描述</th><th>规格引用</th><th>依赖</th><th>产出</th><th>工作量</th><th>状态</th></tr></thead>
      <tbody>${rows}</tbody></table>
    </div>
    <p class="hint" style="margin-top:10px">校验规则：任务号唯一、粒度不超过 2×需求数、同一文件只能由一个任务产出、依赖存在且无环、spec_ref 可追溯、每条需求至少被覆盖一次。</p>`;
}

/* ---------------------------------------------------------------- 编排图（可编辑） */

const editor = {
  runId: null,
  spec: null,
  tasks: [],
  positions: {},
  selected: null,
  errors: [],
  dirty: false,
  layout: "wave",
  dragging: false,
  zoom: 1,
  graphSize: null,
  hoverGraph: false,
};

const cloneTasks = (tasks) => JSON.parse(JSON.stringify(tasks || []));

function computeWaves(tasks) {
  const ids = tasks.map((task) => task.task_id);
  const deps = {};
  tasks.forEach((task) => {
    deps[task.task_id] = (task.depends_on || []).filter((dep) => ids.includes(dep));
  });
  const indegree = {};
  ids.forEach((id) => { indegree[id] = deps[id].length; });
  const waves = [];
  let ready = ids.filter((id) => indegree[id] === 0);
  const seen = new Set();
  while (ready.length) {
    waves.push(ready);
    const next = [];
    ready.forEach((id) => {
      seen.add(id);
      tasks.forEach((task) => {
        if (deps[task.task_id].includes(id) && !seen.has(task.task_id)) {
          indegree[task.task_id] -= 1;
          if (indegree[task.task_id] === 0 && !next.includes(task.task_id)) next.push(task.task_id);
        }
      });
    });
    ready = next;
  }
  const placed = waves.flat();
  const rest = ids.filter((id) => !placed.includes(id));
  if (rest.length) waves.push(rest);
  return waves;
}

function autoPositions(tasks, mode = "wave") {
  const positions = {};
  if (mode === "role") {
    const roles = [];
    tasks.forEach((task) => { if (!roles.includes(task.role)) roles.push(task.role); });
    roles.forEach((role, roleIndex) => {
      tasks.filter((task) => task.role === role).forEach((task, rowIndex) => {
        positions[task.task_id] = { x: 40 + roleIndex * 300, y: 86 + rowIndex * 136 };
      });
    });
    return positions;
  }
  if (mode === "phase") {
    const order = ["需求分析", "架构设计", "实现", "集成", "测试", "评审", "交付"];
    const phases = [];
    tasks.forEach((task) => {
      const phase = task.phase || "实现";
      if (!phases.includes(phase)) phases.push(phase);
    });
    phases.sort((a, b) => order.indexOf(a) - order.indexOf(b));
    phases.forEach((phase, phaseIndex) => {
      tasks.filter((task) => (task.phase || "实现") === phase).forEach((task, rowIndex) => {
        positions[task.task_id] = { x: 40 + phaseIndex * 300, y: 86 + rowIndex * 136 };
      });
    });
    return positions;
  }
  const waves = computeWaves(tasks);
  waves.forEach((wave, waveIndex) => {
    wave.forEach((id, rowIndex) => {
      positions[id] = { x: 40 + waveIndex * 300, y: 86 + rowIndex * 136 };
    });
  });
  return positions;
}

const layoutKey = (id) => `a2-layout-v2-${id}`;

function loadLayout(runId) {
  try {
    return JSON.parse(localStorage.getItem(layoutKey(runId)) || "null");
  } catch (error) {
    return null;
  }
}

function saveLayout() {
  try {
    localStorage.setItem(layoutKey(editor.runId), JSON.stringify(editor.positions));
  } catch (error) {
    /* 隐私模式下忽略 */
  }
}

function initEditor(snap) {
  editor.runId = snap.id;
  editor.spec = snap.spec;
  editor.tasks = cloneTasks(((snap.plan || {}).tasks) || ((snap.task_list || {}).tasks) || []);
  editor.tasks.forEach((task) => {
    task.depends_on = task.depends_on || [];
    task.outputs = task.outputs || [];
    task.acceptance = task.acceptance || [];
    task.estimate = task.estimate || 1;
  });
  const auto = autoPositions(editor.tasks, editor.layout);
  const saved = loadLayout(snap.id) || {};
  editor.positions = {};
  editor.tasks.forEach((task) => {
    editor.positions[task.task_id] = saved[task.task_id] || auto[task.task_id] || { x: 60, y: 60 };
  });
  editor.selected = editor.tasks.length ? editor.tasks[0].task_id : null;
  editor.errors = [];
  editor.dirty = false;
}

function renderGraph(snap) {
  const hasPlan = snap.plan && (snap.plan.tasks || []).length;
  if (!hasPlan) {
    $("#tab-graph").innerHTML = '<div class="empty">还没有编排计划。先跑一次（可勾选「只生成计划」）生成计划，再回来拖节点、改依赖。</div>';
    return;
  }
  if (editor.runId !== snap.id) initEditor(snap);
  if (!editor.tasks.length) initEditor(snap);
  drawGraph(snap);
}

const FLOW_PHASES = ["需求分析", "架构设计", "实现", "集成", "测试", "评审", "交付"];

function flowLanes(tasks) {
  if (editor.layout === "role") {
    const roles = [];
    tasks.forEach((task) => { if (!roles.includes(task.role)) roles.push(task.role); });
    return roles.map((role) => ({
      title: ROLE_TEXT[role] || role,
      subtitle: `${tasks.filter((task) => task.role === role).length} 个任务`,
      ids: tasks.filter((task) => task.role === role).map((task) => task.task_id),
    }));
  }
  if (editor.layout === "phase") {
    const phases = [];
    tasks.forEach((task) => { const phase = task.phase || "实现"; if (!phases.includes(phase)) phases.push(phase); });
    phases.sort((a, b) => FLOW_PHASES.indexOf(a) - FLOW_PHASES.indexOf(b));
    return phases.map((phase) => ({
      title: phase,
      subtitle: `${tasks.filter((task) => (task.phase || "实现") === phase).length} 个任务`,
      ids: tasks.filter((task) => (task.phase || "实现") === phase).map((task) => task.task_id),
    }));
  }
  return computeWaves(tasks).map((ids, index) => ({
    title: `执行批次 ${index + 1}`,
    subtitle: `${ids.length} 个任务 · 可并行`,
    ids,
  }));
}

function flowCardHtml(task, snap, width, height) {
  const info = ((snap.state || {}).tasks || {})[task.task_id] || {};
  const status = info.status || "pending";
  const critical = new Set((snap.plan || {}).critical_path || []);
  const gate = gateMatches(task.task_id, task.role, (snap.plan || {}).policies || {});
  const pos = editor.positions[task.task_id] || { x: 40, y: 80 };
  const selected = task.task_id === editor.selected;
  const description = String(task.description || "").slice(0, 58);
  const outputs = (task.outputs || []).slice(0, 2)
    .map((item) => `<span class="flow-tag">${esc(item)}</span>`).join("");
  return `<div class="flow-card ${esc(status)}${selected ? " selected" : ""}" data-task="${esc(task.task_id)}"
      style="left:${pos.x}px;top:${pos.y}px;width:${width}px;height:${height}px">
    <div class="flow-top">
      <span class="flow-id">${esc(task.task_id)}</span>
      <span class="flow-role">${esc(ROLE_TEXT[task.role] || task.role)}</span>
      ${critical.has(task.task_id) ? '<span class="flow-crit">关键</span>' : ""}
      ${gate ? '<span class="flow-gate">◆ 门</span>' : ""}
    </div>
    <div class="flow-desc">${esc(description)}</div>
    <div class="flow-tags">${outputs || '<span class="flow-tag muted">无产出</span>'}</div>
    <div class="flow-foot">
      <span class="flow-status ${esc(status)}">${esc(statusLabel(status))}</span>
      <span>${esc(task.phase || "")}</span>
      <span>${info.attempts ? `第 ${info.attempts} 次` : "未开始"}</span>
      ${info.model ? `<span class="flow-model">${esc(info.model)}</span>` : ""}
    </div>
  </div>`;
}

function flowCurve(x1, y1, x2, y2, height) {
  if (x2 >= x1) {
    const dx = Math.max(46, (x2 - x1) / 2);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }
  const drop = Math.max(y1, y2) + height / 2 + 52;
  return `M ${x1} ${y1} C ${x1 + 60} ${y1}, ${x1 + 60} ${drop}, ${(x1 + x2) / 2} ${drop}
    S ${x2 - 60} ${drop}, ${x2 - 60} ${y2} L ${x2} ${y2}`;
}

function flowVerifyHtml(task, snap, width, height) {
  const info = ((snap.state || {}).tasks || {})[task.task_id] || {};
  const pos = editor.positions[task.task_id];
  if (!pos) return "";
  const verify = info.verify || {};
  const state = verify.passed ? "passed" : (info.status === "done" || info.status === "failed") ? "failed" : "pending";
  const mark = verify.passed ? "✓" : info.status === "failed" ? "✕" : "…";
  const title = verify.detail || (info.status ? "等待校验" : "未执行");
  return `<div class="flow-verify ${state}" data-verify="${esc(task.task_id)}" title="${esc(title)}"
    style="left:${pos.x + width + 8}px;top:${pos.y + height / 2 - 12}px"><span>${mark}</span></div>`;
}

function flowEdgesHtml(tasks, snap, width, height) {
  const critical = new Set((snap.plan || {}).critical_path || []);
  const parts = [`<defs>
    <marker id="flowArrow" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
      <path d="M0,0 L8,3 L0,6 Z" fill="#b8c0cc" /></marker>
    <marker id="flowArrowRed" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
      <path d="M0,0 L8,3 L0,6 Z" fill="#cf222e" /></marker>
  </defs>`];
  tasks.forEach((task) => {
    const pos = editor.positions[task.task_id];
    if (!pos) return;
    const cardRight = pos.x + width;
    const centerY = pos.y + height / 2;
    parts.push(`<path class="flow-edge verify-link" d="M ${cardRight} ${centerY} L ${cardRight + 8} ${centerY}" />`);
    (task.depends_on || []).forEach((dep) => {
      const from = editor.positions[dep];
      if (!from) return;
      const x1 = from.x + width + 32;
      const y1 = from.y + height / 2;
      const x2 = pos.x;
      const y2 = centerY;
      const isCritical = critical.has(dep) && critical.has(task.task_id);
      parts.push(`<path class="flow-edge${isCritical ? " critical" : ""}" d="${flowCurve(x1, y1, x2, y2, height)}"
        marker-end="url(#${isCritical ? "flowArrowRed" : "flowArrow"})" />`);
    });
  });
  return parts.join("");
}

function refreshFlowEdges(snap) {
  const svg = $("#flowEdges");
  if (!svg) return;
  svg.innerHTML = flowEdgesHtml(editor.tasks, snap, 240, 112);
}

function drawGraph(snap) {
  const previousWrap = $("#flowWrap");
  const scrollLeft = previousWrap ? previousWrap.scrollLeft : 0;
  const scrollTop = previousWrap ? previousWrap.scrollTop : 0;
  const tasks = editor.tasks;
  const runtime = (snap.state && snap.state.tasks) || {};
  const plan = snap.plan || {};
  const critical = new Set(plan.critical_path || []);
  const cardW = 240, cardH = 112, laneW = 300;
  const lanes = flowLanes(tasks);
  lanes.forEach((lane, laneIndex) => {
    lane.ids.forEach((id, rowIndex) => {
      if (!editor.positions[id]) editor.positions[id] = { x: 40 + laneIndex * laneW, y: 86 + rowIndex * 136 };
    });
  });

  let maxX = 0, maxY = 0;
  tasks.forEach((task) => {
    const pos = editor.positions[task.task_id] || { x: 40, y: 80 };
    maxX = Math.max(maxX, pos.x + cardW);
    maxY = Math.max(maxY, pos.y + cardH);
  });
  const width = Math.max(960, maxX + 140);
  const height = Math.max(460, maxY + 120);
  editor.graphSize = { width, height };

  const laneHtml = lanes.map((lane, index) => `
    <div class="flow-lane" style="left:${20 + index * laneW}px;width:${laneW - 24}px;height:${height - 40}px">
      <div class="flow-lane-head">
        <b>${esc(lane.title)}</b><span>${esc(lane.subtitle)}</span>
      </div>
    </div>`).join("");

  const cards = tasks.map((task) => flowCardHtml(task, snap, cardW, cardH)).join("");
  const edges = flowEdgesHtml(tasks, snap, cardW, cardH);
  const done = tasks.filter((task) => (runtime[task.task_id] || {}).status === "done").length;
  const failed = tasks.filter((task) => (runtime[task.task_id] || {}).status === "failed").length;
  const schedule = plan.schedule || {};
  const selectedTask = tasks.find((task) => task.task_id === editor.selected);
  const panel = selectedTask ? taskPanel(selectedTask) : '<p class="hint">点一张任务卡开始编辑。</p>';
  const errors = editor.errors.length
    ? `<div class="alert error"><b>计划校验不通过：</b><ul class="risk-list">${editor.errors.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>`
    : "";

  $("#tab-graph").innerHTML = `
    <div class="toolbar">
      <button id="addTask">+ 添加任务</button>
      <button id="autoLayoutBtn">自动布局</button>
      <button id="roleLayoutBtn" class="ghost" style="width:auto;margin:0">排布：按波次</button>
      <span class="zoom">
        <button id="zoomOut" class="ghost" style="width:auto;margin:0">−</button>
        <span id="zoomLabel" class="hint" style="margin:0 4px">100%</span>
        <button id="zoomIn" class="ghost" style="width:auto;margin:0">+</button>
        <button id="zoomFit" class="ghost" style="width:auto;margin:0">适应</button>
      </span>
      <button id="validateBtn">校验计划</button>
      <button id="resetPlanBtn" class="ghost" style="width:auto;margin:0">恢复初始计划</button>
      <button id="runEditedBtn" class="primary" style="width:auto;margin:0">按此计划运行</button>
    </div>
    ${errors}
    <div class="flow-stats">
      <span>任务 <b>${tasks.length}</b></span>
      <span>批次 <b>${(plan.waves || []).length}</b></span>
      <span>阶段 <b>${(plan.phases || []).length}</b></span>
      <span>关键路径 <b>${(plan.critical_path || []).join(" → ") || "—"}</b></span>
      <span>CPM <b>${schedule.total_duration || "—"}</b></span>
      <span class="ok">完成 ${done}</span>
      <span class="bad">失败 ${failed}</span>
      <span class="hint" style="margin-left:auto">拖动卡片调整布局 · 点卡片编辑 · 关键路径红色</span>
    </div>
    <div class="flow-wrap" id="flowWrap">
      <div class="flow-canvas" id="flowCanvas" style="width:${width}px;height:${height}px">
        ${laneHtml}
        <svg id="flowEdges" class="flow-edges" width="${width}" height="${height}">${edges}</svg>
        ${cards}
        ${tasks.map((task) => flowVerifyHtml(task, snap, cardW, cardH)).join("")}
      </div>
    </div>
    <div class="flow-legend">
      <span><i class="dot done"></i>完成</span>
      <span><i class="dot running"></i>执行中</span>
      <span><i class="dot pending"></i>待开始</span>
      <span><i class="dot failed"></i>失败</span>
      <span><i class="diamond"></i>产物校验（✓ 通过 / ✕ 未通过）</span>
      <span><i class="line critical"></i>关键路径</span>
      <span><i class="line"></i>普通依赖</span>
    </div>
    <div class="card" style="margin-top:12px">${panel}</div>
    <p class="hint" style="margin-top:8px">计划版本 v${esc(plan.plan_version || 1)}　人工门：${esc((plan.policies || {}).human_gates || []).toString() || "未配置"}　
      重试上限：${esc((plan.policies || {}).max_retry ?? "—")}　
      失败策略：${esc((plan.policies || {}).on_failure || "—")}　
      拖完/改完点「按此计划运行」，会用 <code>--plan</code> 直接执行这份人工调整过的计划（跳过重新分解）。</p>`;

  bindGraphEvents(snap);
  applyGraphZoom();
  const wrap = $("#flowWrap");
  if (wrap) {
    wrap.scrollLeft = scrollLeft;
    wrap.scrollTop = scrollTop;
  }
}

function maxRetry(snap) {
  return ((snap.plan || {}).policies || {}).max_retry ?? "—";
}

function gateMatches(taskId, role, policies) {
  const gates = policies.human_gates || [];
  return gates.some((rule) => rule === "all" || rule === "*" || rule === taskId || rule === `role:${role}`);
}

const ROLE_TEXT = {
  dev: "开发", qa: "测试", reviewer: "评审/文档",
  analyst: "需求分析", architect: "架构设计", coder: "编码",
  "test-engineer": "测试工程", delivery: "交付",
};

function taskPanel(task) {
  const roleOptions = ["dev", "qa", "reviewer", "analyst", "architect", "coder", "test-engineer", "delivery"]
    .map((role) => `<option value="${role}" ${task.role === role ? "selected" : ""}>${ROLE_TEXT[role] || role}</option>`)
    .join("");
  const phaseOptions = ["需求分析", "架构设计", "实现", "集成", "测试", "评审", "交付"]
    .map((phase) => `<option value="${phase}" ${task.phase === phase ? "selected" : ""}>${phase}</option>`)
    .join("");
  const deps = editor.tasks
    .filter((item) => item.task_id !== task.task_id)
    .map((item) => `<label class="dep"><input type="checkbox" data-dep="${esc(item.task_id)}" ${(task.depends_on || []).includes(item.task_id) ? "checked" : ""}> ${esc(item.task_id)}</label>`)
    .join("");
  return `
    <div class="editor-head">
      <h4>编辑任务 ${esc(task.task_id)}</h4>
      <button class="danger" id="deleteTask" style="width:auto;margin:0">删除任务</button>
    </div>
    <div class="form-grid">
      <label>描述<textarea data-field="description" rows="2">${esc(task.description || "")}</textarea></label>
      <label>角色<select data-field="role">${roleOptions}</select></label>
      <label>WBS 阶段<select data-field="phase">${phaseOptions}</select></label>
      <label>子步骤（一行一条）<textarea data-field="subtasks" rows="2">${esc((task.subtasks || []).join("\n"))}</textarea></label>
      <label>产出文件（逗号分隔）<input data-field="outputs" value="${esc((task.outputs || []).join(", "))}"></label>
      <label>工作量（1~8）<input data-field="estimate" type="number" min="1" max="8" value="${esc(task.estimate || 1)}"></label>
      <label>验收标准（一行一条）<textarea data-field="acceptance" rows="2">${esc((task.acceptance || []).join("\n"))}</textarea></label>
      <label>规格引用<input data-field="spec_ref" value="${esc(task.spec_ref || "")}"></label>
    </div>
    <div class="dep-block"><span class="hint">依赖任务（勾选即改上下游）</span><div class="dep-list">${deps || '<span class="hint">没有其它任务</span>'}</div></div>`;
}

function applyGraphZoom() {
  const canvas = $("#flowCanvas");
  if (!canvas || !editor.graphSize) return;
  canvas.style.zoom = String(editor.zoom);
  const label = $("#zoomLabel");
  if (label) label.textContent = `${Math.round(editor.zoom * 100)}%`;
}

function setGraphZoom(value) {
  editor.zoom = Math.max(0.4, Math.min(1.6, Math.round(value * 10) / 10));
  applyGraphZoom();
}

function bindGraphEvents(snap) {
  const canvas = $("#flowCanvas");
  if (!canvas) return;
  applyGraphZoom();
  $("#zoomIn").addEventListener("click", () => setGraphZoom(editor.zoom + 0.1));
  $("#zoomOut").addEventListener("click", () => setGraphZoom(editor.zoom - 0.1));
  $("#zoomFit").addEventListener("click", () => {
    if (!editor.graphSize) return;
    const wrap = $("#flowWrap");
    const available = (wrap && wrap.clientWidth) || 900;
    setGraphZoom(Math.max(0.4, Math.min(1, (available - 40) / editor.graphSize.width)));
  });

  const wrap = $("#flowWrap");
  if (wrap) {
    // 鼠标在流程图上时（含拖横向滚动条）暂停轮询重绘，避免滚动条被弹回
    wrap.addEventListener("pointerenter", () => { editor.hoverGraph = true; });
    wrap.addEventListener("pointerleave", () => { editor.hoverGraph = false; });
  }

  canvas.querySelectorAll("[data-task]").forEach((node) => {
    node.addEventListener("pointerdown", (event) => startNodeDrag(event, node.dataset.task, snap));
  });

  $("#addTask").addEventListener("click", () => {
    const next = nextTaskId(editor.tasks);
    editor.tasks.push({
      task_id: next, role: "dev", description: "新任务", outputs: [`module_${next.toLowerCase()}.py`],
      depends_on: [], acceptance: [], spec_ref: (editor.tasks[0] || {}).spec_ref || "", estimate: 2,
    });
    editor.positions[next] = { x: 40, y: 86 + editor.tasks.length * 136 };
    editor.selected = next;
    editor.dirty = true;
    drawGraph(snap);
  });
  $("#autoLayoutBtn").addEventListener("click", () => {
    editor.positions = autoPositions(editor.tasks, editor.layout);
    saveLayout();
    drawGraph(snap);
  });
  $("#roleLayoutBtn").addEventListener("click", () => {
    const modes = ["wave", "role", "phase"];
    const labels = { wave: "排布：按波次", role: "排布：按角色", phase: "排布：按阶段" };
    editor.layout = modes[(modes.indexOf(editor.layout) + 1) % modes.length];
    $("#roleLayoutBtn").textContent = labels[editor.layout];
    editor.positions = autoPositions(editor.tasks, editor.layout);
    saveLayout();
    drawGraph(snap);
  });
  $("#validateBtn").addEventListener("click", () => validateEditor(snap));
  $("#runEditedBtn").addEventListener("click", () => runEditedPlan(snap));
  $("#resetPlanBtn").addEventListener("click", () => {
    initEditor(snap);
    drawGraph(snap);
  });
  const deleteBtn = $("#deleteTask");
  if (deleteBtn) {
    deleteBtn.addEventListener("click", () => {
      const id = editor.selected;
      editor.tasks = editor.tasks.filter((task) => task.task_id !== id);
      editor.tasks.forEach((task) => { task.depends_on = (task.depends_on || []).filter((dep) => dep !== id); });
      delete editor.positions[id];
      editor.selected = editor.tasks.length ? editor.tasks[0].task_id : null;
      editor.dirty = true;
      drawGraph(snap);
    });
  }

  $("#tab-graph").querySelectorAll("[data-field]").forEach((input) => {
    input.addEventListener("input", () => {
      const task = editor.tasks.find((item) => item.task_id === editor.selected);
      if (!task) return;
      const field = input.dataset.field;
      if (field === "outputs") {
        task.outputs = input.value.split(",").map((item) => item.trim()).filter(Boolean);
      } else if (field === "acceptance") {
        task.acceptance = input.value.split("\n").map((item) => item.trim()).filter(Boolean);
      } else if (field === "subtasks") {
        task.subtasks = input.value.split("\n").map((item) => item.trim()).filter(Boolean);
      } else if (field === "estimate") {
        task.estimate = Math.max(1, Math.min(8, Number(input.value) || 1));
      } else {
        task[field] = input.value;
      }
      editor.dirty = true;
    });
  });
  $("#tab-graph").querySelectorAll("[data-dep]").forEach((box) => {
    box.addEventListener("change", () => {
      const task = editor.tasks.find((item) => item.task_id === editor.selected);
      if (!task) return;
      const dep = box.dataset.dep;
      task.depends_on = task.depends_on || [];
      if (box.checked) {
        if (!task.depends_on.includes(dep)) task.depends_on.push(dep);
      } else {
        task.depends_on = task.depends_on.filter((item) => item !== dep);
      }
      editor.dirty = true;
      drawGraph(snap);
    });
  });
}

function nextTaskId(tasks) {
  let index = tasks.length + 1;
  const ids = new Set(tasks.map((task) => task.task_id));
  while (ids.has(`T${index}`)) index += 1;
  return `T${index}`;
}

function startNodeDrag(event, taskId, snap) {
  if (event.button !== 0) return;
  event.preventDefault();
  const card = event.currentTarget;
  const startX = parseFloat(card.style.left) || 0;
  const startY = parseFloat(card.style.top) || 0;
  const startClientX = event.clientX;
  const startClientY = event.clientY;
  const scale = editor.zoom || 1;
  editor.dragging = true;
  let moved = false;
  let frame = 0;
  let last = null;
  const onMove = (moveEvent) => {
    moved = true;
    last = moveEvent;
    if (frame) return;
    // 一帧只更新一次：移动卡片 + 重画连线，不重建整块 DOM
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!last) return;
      const dx = (last.clientX - startClientX) / scale;
      const dy = (last.clientY - startClientY) / scale;
      editor.positions[taskId] = { x: Math.max(10, startX + dx), y: Math.max(64, startY + dy) };
      const pos = editor.positions[taskId];
      card.style.left = `${pos.x}px`;
      card.style.top = `${pos.y}px`;
      const diamond = document.querySelector(`[data-verify="${taskId}"]`);
      if (diamond) {
        diamond.style.left = `${pos.x + 248}px`;
        diamond.style.top = `${pos.y + 44}px`;
      }
      refreshFlowEdges(snap);
    });
  };
  const onUp = () => {
    if (frame) cancelAnimationFrame(frame);
    editor.dragging = false;
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    if (moved) saveLayout();
    else { editor.selected = taskId; drawGraph(snap); }
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
}

async function validateEditor(snap) {
  try {
    const data = await api("/api/plan/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec: editor.spec, tasks: editor.tasks }),
    });
    editor.errors = [];
    if (data.plan && data.plan.tasks) editor.tasks = cloneTasks(data.plan.tasks);
    drawGraph(snap);
    if (!editor.errors.length) {
      editor.dirty = false;
      $("#tab-graph").insertAdjacentHTML("afterbegin", '<div class="alert ok">计划校验通过，可以按这份计划运行。</div>');
    }
  } catch (error) {
    editor.errors = error.errors || [error.message];
    drawGraph(snap);
  }
}

async function runEditedPlan(snap) {
  try {
    const data = await api("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        spec: editor.spec,
        mode: state.mode,
        gates: $("#gates").value,
        tasks: editor.tasks,
      }),
    });
    state.current = data.id;
    editor.runId = null;
    history.replaceState(null, "", "#run=" + state.current);
    state.tab = "execute";
    $$(".tabs button").forEach((item) => item.classList.toggle("active", item.dataset.tab === "execute"));
    $$(".tab").forEach((item) => item.classList.toggle("active", item.id === "tab-execute"));
    poll();
  } catch (error) {
    editor.errors = error.errors || [error.message];
    drawGraph(snap);
  }
}

function renderExecute(snap) {
  const plan = snap.plan || {};
  const waves = plan.waves || [];
  const runtime = (snap.state && snap.state.tasks) || {};
  const counters = (snap.state && snap.state.counters) || {};
  if (!waves.length) {
    $("#tab-execute").innerHTML = '<div class="empty">还没有开始执行。</div>';
    return;
  }
  const gate = snap.gate && snap.gate.ready
    ? `<div class="alert warn">人工门等待中：任务 <b>${esc(snap.gate.task_id)}</b> 已完成，请选择 通过 / 驳回返工 / 重跑。</div>`
    : "";
  const SOURCE_LABEL = { llm: "大模型生成", rule: "规则生成", template: "模板骨架", human: "人工修改" };
  const waveRows = waves.map((wave, index) => {
    const cards = wave.map((taskId) => {
      const info = runtime[taskId] || {};
      const status = info.status || "pending";
      const src = info.source || (info.model_called ? "llm" : "template");
      const srcTag = `<span class="badge neutral" title="${esc(info.source_detail || "")}">${esc(SOURCE_LABEL[src] || src)}</span>`;
      return `<div class="task-card ${esc(status)}">
        <div class="head"><b>${esc(taskId)}</b>${srcTag}${statusChip(status)}</div>`
        <div class="role">尝试 ${esc(info.attempts || 0)} 次 · ${esc(Math.round((info.duration_s || 0) * 100) / 100)}s${info.model ? ` · 模型 ${esc(info.model)}` : ""}${info.gate_action ? ` · 人工门 ${esc(info.gate_action)}` : ""}</div>
        <div class="files code">${esc((info.outputs || []).join(", ") || "—")}</div>
        <div class="summary">${esc(info.summary || "")}</div>
        ${info.source_detail ? `<div class="summary" style="color:var(--warn)">回退原因：${esc(info.source_detail)}</div>` : ""}
      </div>`;
    }).join("");
    return `<div class="wave-col"><h5>W${index + 1}</h5>${cards}</div>`;
  }).join("");

  $("#tab-execute").innerHTML = `
    ${gate}
    <div class="grid cols-4">
      <div class="card"><h4>完成</h4><div class="kpi" style="color:var(--ok)">${esc(counters.done || 0)}</div></div>
      <div class="card"><h4>失败</h4><div class="kpi" style="color:var(--bad)">${esc(counters.failed || 0)}</div></div>
      <div class="card"><h4>跳过</h4><div class="kpi" style="color:var(--skip)">${esc(counters.skipped || 0)}</div></div>
      <div class="card"><h4>重试 / 人工门</h4><div class="kpi" style="font-size:16px">${esc(counters.retried || 0)} / ${esc(counters.gated || 0)}</div></div>
    </div>
    <div class="card" style="margin-top:14px">
      <h4>按波次看执行（同一列内的任务可以并行）</h4>
      <div class="wave-row">${waveRows}</div>
    </div>
    <p class="hint" style="margin-top:10px">状态机：pending → ready → running → done / failed → retrying；人工门命中时停在 needs_human，驳回后返工一次，再不过就是 blocked。每次状态变化都写进 run-state.json。</p>`;
}

function renderResult(snap) {
  const test = snap.test || {};
  const integration = snap.integration || {};
  const files = snap.final_files || [];
  const checks = test.checks || [];
  const checkRows = checks.map((check) => `<tr>
      <td>${esc(check.name || "")}</td>
      <td class="${check.exit_code === 0 ? "" : "code"}">${esc(check.exit_code)}</td>
      <td class="code">${esc((check.cmd || "").slice(-70))}</td>
      <td class="code">${esc((check.stderr || "").slice(0, 120))}</td>
    </tr>`).join("");

  $("#tab-result").innerHTML = `
    <div class="grid cols-3">
      <div class="card"><h4>集成</h4><div class="kpi" style="font-size:15px">${esc(integration.summary || "未执行")}</div></div>
      <div class="card"><h4>测试</h4><div class="kpi" style="font-size:15px;color:${test.passed ? "var(--ok)" : "var(--bad)"}">${esc(test.summary || "未执行")}</div></div>
      <div class="card"><h4>成果文件</h4><div class="kpi">${files.length}</div></div>
    </div>
    <div class="alert ${test.functional_status === "功能未完成" ? "warn" : ""}" style="margin-top:10px">
      <b>业务功能验收：${esc(test.functional_status || "未验收")}</b>
      ${test.business_evidence ? `　${esc(test.business_evidence)}` : ""}
    </div>
    <div class="grid cols-2" style="margin-top:14px">
      <div class="card">
        <h4>最终成果 final-project/</h4>
        <ul class="file-list">${files.map((file) => `<li data-file="${esc(file)}">${esc(file)}</li>`).join("") || '<li class="hint">还没有产物</li>'}</ul>
        <p class="hint" style="margin-top:8px">点文件名看源码；右侧是测试明细。</p>
      </div>
      <div class="card">
        <h4>测试明细（只看退出码）</h4>
        <table><thead><tr><th>检查</th><th>退出码</th><th>命令</th><th>错误输出</th></tr></thead>
        <tbody>${checkRows || '<tr><td colspan="4" class="hint">未执行</td></tr>'}</tbody></table>
      </div>
    </div>
    <div class="card" style="margin-top:14px">
      <h4>现场复现命令</h4>
      <pre class="code">cd ${esc(snap.output_dir || "")}/final-project
python todo.py add "演示" high
python todo.py list
python -m unittest discover -p "test_*.py"</pre>
    </div>`;
}

function renderLogs(snap) {
  const box = $("#logBox");
  const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
  box.textContent = (snap.logs || []).join("\n") || "（还没有日志）";
  if (atBottom) box.scrollTop = box.scrollHeight;
}

function renderGate(snap) {
  const modal = $("#gateModal");
  if (state.resumeMode) return; // 「保存并继续」复用同一个弹窗，别被人工门渲染覆盖
  if (!snap.gate || !snap.gate.ready) {
    modal.classList.add("hidden");
    return;
  }
  $("#gateText").textContent = snap.gate.prompt || `任务 ${snap.gate.task_id} 已完成，等待决定。`;
  const info = ((snap.state || {}).tasks || {})[snap.gate.task_id] || {};
  const files = info.outputs || [];
  const select = $("#gateFile");
  const previous = select.value;
  select.innerHTML = files.map((file) => `<option value="${esc(file)}">${esc(file)}</option>`).join("");
  if (!files.length) {
    select.innerHTML = '<option value="">（这次任务没有产出文件）</option>';
    $("#gateArtifact").value = "";
  } else if (previous && files.includes(previous)) {
    select.value = previous;
  } else {
    loadGateFile(files[0]);
  }
  modal.classList.remove("hidden");
}

async function loadGateFile(path) {
  if (!state.current || !path) return;
  try {
    const data = await api(`/api/run/${state.current}/workspace-file?path=${encodeURIComponent(path)}`);
    $("#gateArtifact").value = data.content || "";
  } catch (error) {
    $("#gateArtifact").value = `（读取失败：${error.message}）`;
  }
}

async function requestPause() {
  if (!state.current) return;
  try {
    const data = await api(`/api/run/${state.current}/pause`, { method: "POST" });
    $("#gateText").textContent = data.message || "已请求暂停";
    poll();
  } catch (error) {
    $("#gateText").textContent = `暂停失败：${error.message}`;
  }
}

function downstreamOf(path, tasks) {
  const owner = (tasks || []).find((task) => (task.outputs || []).includes(path));
  if (!owner) return [];
  const children = {};
  (tasks || []).forEach((task) =>
    (task.depends_on || []).forEach((dep) => {
      (children[dep] || (children[dep] = [])).push(task.task_id);
    })
  );
  const seen = new Set();
  const stack = children[owner.task_id] || [];
  while (stack.length) {
    const current = stack.pop();
    if (seen.has(current)) continue;
    seen.add(current);
    (children[current] || []).forEach((next) => stack.push(next));
  }
  return [...seen].sort();
}

function showResumeImpact() {
  const snap = state.resumeSnap || {};
  const tasks = (snap.plan || {}).tasks || [];
  const affected = downstreamOf($("#gateFile").value, tasks);
  $("#gateFeedback").value = affected.length
    ? `改这个文件会影响已完成任务的下游：${affected.join("、")}；续跑时这些任务会自动重跑。`
    : "改这个文件没有下游依赖任务；续跑会沿用其余已完成任务的结果。";
}

async function openResumeModal() {
  if (!state.current) return;
  try {
    const snap = await api(`/api/run/${state.current}`);
    state.resumeMode = true;
    state.resumeSnap = snap;
    const tasks = (snap.plan || {}).tasks || [];
    const files = [...new Set(tasks.flatMap((task) => task.outputs || []))];
    const select = $("#gateFile");
    select.innerHTML = files.length
      ? files.map((file) => `<option value="${esc(file)}">${esc(file)}</option>`).join("")
      : '<option value="">（没有可编辑产物）</option>';
    $("#gateText").textContent = "暂停中：选一个已生成的产物查看并修改，保存后从暂停处继续。改过的文件其下游任务会自动重跑。";
    $("#gateSaveApprove").textContent = "保存并继续";
    showResumeImpact();
    if (files.length) await loadGateFile(files[0]);
    $("#gateModal").classList.remove("hidden");
  } catch (error) {
    $("#gateText").textContent = `读取产物失败：${error.message}`;
  }
}

async function saveAndResume() {
  if (!state.current) return;
  const path = $("#gateFile").value;
  const content = $("#gateArtifact").value;
  try {
    const data = await api(`/api/run/${state.current}/resume`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ artifact: path ? { path, content } : null }),
    });
    const affected = data.affected || [];
    $("#gateText").textContent = affected.length
      ? `已保存并继续；将重跑下游任务：${affected.join("、")}`
      : "已保存并继续；其余已完成任务沿用旧结果。";
    state.resumeMode = false;
    $("#gateModal").classList.add("hidden");
    poll();
  } catch (error) {
    $("#gateText").textContent = `保存并继续失败：${error.message}`;
  }
}

async function saveAndApprove() {
  if (state.resumeMode) return saveAndResume();
  if (!state.current) return;
  const path = $("#gateFile").value;
  const content = $("#gateArtifact").value;
  try {
    await api(`/api/run/${state.current}/gate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "approve",
        feedback: $("#gateFeedback").value,
        artifact: path ? { path, content } : null,
      }),
    });
    $("#gateFeedback").value = "";
    $("#gateModal").classList.add("hidden");
    poll();
  } catch (error) {
    $("#gateText").textContent = `保存失败：${error.message}`;
  }
}

async function decideGate(action) {
  if (!state.current) return;
  const feedback = $("#gateFeedback").value;
  try {
    await api(`/api/run/${state.current}/gate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, feedback }),
    });
    $("#gateFeedback").value = "";
    $("#gateModal").classList.add("hidden");
    poll();
  } catch (error) {
    $("#gateText").textContent = `提交失败：${error.message}`;
  }
}

async function openFile(relative) {
  if (!state.current) {
    if (!state.snap || !state.snap.external) return;
    try {
      const data = await api(
        `/api/history/file?dir=${encodeURIComponent(state.snap.spec)}&path=${encodeURIComponent(relative)}`
      );
      $("#fileName").textContent = data.path;
      $("#fileContent").textContent = data.content;
      $("#fileModal").classList.remove("hidden");
    } catch (error) {
      $("#fileName").textContent = "读取失败";
      $("#fileContent").textContent = error.message;
      $("#fileModal").classList.remove("hidden");
    }
    return;
  }
  try {
    const data = await api(`/api/run/${state.current}/file?path=${encodeURIComponent(relative)}`);
    $("#fileName").textContent = data.path;
    $("#fileContent").textContent = data.content;
    $("#fileModal").classList.remove("hidden");
  } catch (error) {
    $("#fileName").textContent = "读取失败";
    $("#fileContent").textContent = error.message;
    $("#fileModal").classList.remove("hidden");
  }
}
