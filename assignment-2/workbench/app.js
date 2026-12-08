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
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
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
  $("#spec").addEventListener("change", updateSpecHint);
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
    updateSpecHint();
  } catch (error) {
    $("#spec").innerHTML = `<option value="">加载失败：${esc(error.message)}</option>`;
  }
}

function updateSpecHint() {
  const path = $("#spec").value;
  const spec = state.specs.find((item) => item.path === path);
  $("#specHint").textContent = spec ? `${spec.source} · ${spec.path}` : "—";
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

async function startRun() {
  const spec = $("#spec").value;
  if (!spec) return;
  $("#start").disabled = true;
  try {
    const data = await api("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec, mode: state.mode, gates: $("#gates").value }),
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

async function poll() {
  const dot = $("#conn");
  dot.classList.add("on");
  dot.classList.remove("off");
  $("#connText").textContent = "已连接";
  if (!state.current) return;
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
  $("#stepper").innerHTML = STAGES.map((name, index) => {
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
      <table><thead><tr><th>任务</th><th>角色</th><th>描述</th><th>规格引用</th><th>依赖</th><th>产出</th><th>工作量</th><th>状态</th></tr></thead>
      <tbody>${rows}</tbody></table>
    </div>
    <p class="hint" style="margin-top:10px">校验规则：任务号唯一、粒度不超过 2×需求数、同一文件只能由一个任务产出、依赖存在且无环、spec_ref 可追溯、每条需求至少被覆盖一次。</p>`;
}

function renderGraph(snap) {
  const plan = snap.plan || {};
  const waves = plan.waves || [];
  const tasks = plan.tasks || [];
  if (!tasks.length) {
    $("#tab-graph").innerHTML = '<div class="empty">还没有编排计划。</div>';
    return;
  }
  const byId = {};
  tasks.forEach((task) => { byId[task.task_id] = task; });
  const runtime = (snap.state && snap.state.tasks) || {};
  const critical = new Set(plan.critical_path || []);

  const nodeW = 190, nodeH = 74, gapX = 260, gapY = 108, padX = 30, padY = 24;
  const positions = {};
  waves.forEach((wave, waveIndex) => {
    wave.forEach((taskId, rowIndex) => {
      positions[taskId] = { x: padX + waveIndex * gapX, y: padY + rowIndex * gapY };
    });
  });
  const width = padX * 2 + Math.max(1, waves.length) * gapX;
  const maxRows = Math.max(1, ...waves.map((wave) => wave.length));
  const height = padY * 2 + maxRows * gapY + 10;

  const colors = {
    done: ["#e8f5ec", "#2da44e"],
    failed: ["#ffebe9", "#cf222e"],
    blocked: ["#ffebe9", "#cf222e"],
    skipped: ["#f1f2f4", "#8b949e"],
    running: ["#e7f0ff", "#1f6feb"],
    retrying: ["#e7f0ff", "#1f6feb"],
    needs_human: ["#fff6d6", "#9a6700"],
    rejected: ["#fff6d6", "#9a6700"],
    pending: ["#ffffff", "#c9d1d9"],
  };

  const edges = [];
  tasks.forEach((task) => {
    (task.depends_on || []).forEach((dep) => {
      const from = positions[dep], to = positions[task.task_id];
      if (!from || !to) return;
      const x1 = from.x + nodeW, y1 = from.y + nodeH / 2;
      const x2 = to.x, y2 = to.y + nodeH / 2;
      const mid = (x1 + x2) / 2;
      const isCritical = critical.has(dep) && critical.has(task.task_id);
      edges.push(`<path d="M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}"
        fill="none" stroke="${isCritical ? "#cf222e" : "#b8c0cc"}" stroke-width="${isCritical ? 2.2 : 1.4}"
        marker-end="url(#arrow${isCritical ? "Red" : ""})" />`);
    });
  });

  const nodes = tasks.map((task) => {
    const pos = positions[task.task_id];
    if (!pos) return "";
    const status = (runtime[task.task_id] || {}).status || "pending";
    const [fill, stroke] = colors[status] || colors.pending;
    const selected = task.task_id === state.selectedTask;
    return `<g class="node" data-task="${esc(task.task_id)}" style="cursor:pointer">
      <rect x="${pos.x}" y="${pos.y}" width="${nodeW}" height="${nodeH}" rx="10"
        fill="${fill}" stroke="${selected ? "#1f6feb" : stroke}" stroke-width="${selected ? 2.4 : 1.4}" />
      <text x="${pos.x + 12}" y="${pos.y + 24}" font-size="13" font-weight="700" fill="#1f2328">${esc(task.task_id)}</text>
      <text x="${pos.x + 12}" y="${pos.y + 42}" font-size="11" fill="#57606a">${esc(task.role)} · ${esc((task.outputs || []).join(", ").slice(0, 24))}</text>
      <text x="${pos.x + 12}" y="${pos.y + 60}" font-size="10" fill="#8b949e">${esc(statusLabel(status))}${critical.has(task.task_id) ? " · 关键路径" : ""}</text>
    </g>`;
  }).join("");

  const detail = state.selectedTask && byId[state.selectedTask] ? `
    <div class="card" style="margin-top:12px">
      <h4>任务 ${esc(state.selectedTask)} 的完整信封（A 下发给 B 的内容）</h4>
      <table><tbody>
        <tr><th style="width:90px">描述</th><td>${esc(byId[state.selectedTask].description || "")}</td></tr>
        <tr><th>角色 / 规格引用</th><td>${esc(byId[state.selectedTask].role)}　<span class="tag req">${esc(byId[state.selectedTask].spec_ref)}</span></td></tr>
        <tr><th>依赖</th><td class="code">${esc((byId[state.selectedTask].depends_on || []).join(", ") || "无")}</td></tr>
        <tr><th>产出</th><td class="code">${esc((byId[state.selectedTask].outputs || []).join(", "))}</td></tr>
        <tr><th>验收标准</th><td>${esc((byId[state.selectedTask].acceptance || []).join("；") || "—")}</td></tr>
        <tr><th>上游输入</th><td class="code">${esc(JSON.stringify(byId[state.selectedTask].inputs || {}))}</td></tr>
      </tbody></table>
    </div>` : '<p class="hint" style="margin-top:8px">点任意节点看它的任务信封。</p>';

  $("#tab-graph").innerHTML = `
    <div class="grid cols-4">
      <div class="card"><h4>关键路径</h4><div class="kpi" style="font-size:14px">${esc((plan.critical_path || []).join(" → ") || "—")}</div></div>
      <div class="card"><h4>波次 / 最大并行</h4><div class="kpi">${waves.length}<small> / ${esc((plan.metrics || {}).max_parallel || 0)}</small></div></div>
      <div class="card"><h4>并行收益</h4><div class="kpi">${esc((plan.metrics || {}).parallel_gain || 0)}</div></div>
      <div class="card"><h4>总工作量 / 关键路径</h4><div class="kpi" style="font-size:16px">${esc((plan.metrics || {}).total_estimate || 0)} / ${esc((plan.metrics || {}).critical_path_estimate || 0)}</div></div>
    </div>
    <div class="graph-wrap" style="margin-top:14px">
      <div class="graph">
        <svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
          <defs>
            <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
              <path d="M0,0 L7,3 L0,6 Z" fill="#b8c0cc" />
            </marker>
            <marker id="arrowRed" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
              <path d="M0,0 L7,3 L0,6 Z" fill="#cf222e" />
            </marker>
          </defs>
          ${waves.map((wave, index) => `<text x="${padX + index * gapX}" y="14" font-size="11" fill="#8b949e">W${index + 1} · 可并行 ${wave.length} 个</text>`).join("")}
          ${edges.join("")}
          ${nodes}
        </svg>
      </div>
      <div class="graph-legend">
        <span><i style="background:#e8f5ec;border:1px solid #2da44e"></i>完成</span>
        <span><i style="background:#e7f0ff;border:1px solid #1f6feb"></i>执行中</span>
        <span><i style="background:#fff6d6;border:1px solid #9a6700"></i>待人工确认</span>
        <span><i style="background:#ffebe9;border:1px solid #cf222e"></i>失败</span>
        <span><i style="background:#f1f2f4;border:1px solid #8b949e"></i>跳过</span>
        <span><i style="background:#cf222e;height:3px"></i>关键路径</span>
      </div>
    </div>
    ${detail}`;

  $$("#tab-graph .node").forEach((node) => {
    node.addEventListener("click", () => {
      state.selectedTask = node.dataset.task;
      renderGraph(state.snap);
    });
  });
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
  const waveRows = waves.map((wave, index) => {
    const cards = wave.map((taskId) => {
      const info = runtime[taskId] || {};
      const status = info.status || "pending";
      return `<div class="task-card ${esc(status)}">
        <div class="head"><b>${esc(taskId)}</b>${statusChip(status)}</div>
        <div class="role">尝试 ${esc(info.attempts || 0)} 次 · ${esc(Math.round((info.duration_s || 0) * 100) / 100)}s${info.gate_action ? ` · 人工门 ${esc(info.gate_action)}` : ""}</div>
        <div class="files code">${esc((info.outputs || []).join(", ") || "—")}</div>
        <div class="summary">${esc(info.summary || "")}</div>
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
  if (!snap.gate || !snap.gate.ready) {
    modal.classList.add("hidden");
    return;
  }
  $("#gateText").textContent = snap.gate.prompt || `任务 ${snap.gate.task_id} 已完成，等待决定。`;
  modal.classList.remove("hidden");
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
  if (!state.current) return;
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
