/* 作业2 可视化界面前端：轮询后端真实状态并渲染；所有操作走后端 API。 */
"use strict";

const $ = (id) => document.getElementById(id);
const api = async (path, options) => {
  const opt = Object.assign({ headers: { "Content-Type": "application/json" } }, options || {});
  const res = await fetch(path, opt);
  let data;
  try { data = await res.json(); } catch (e) { data = { ok: false, error: "响应不是合法 JSON" }; }
  if (!res.ok || data.ok === false) throw new Error(data.error || ("HTTP " + res.status));
  return data;
};
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

let state = null;
let selectedStage = null;
let specs = [];
let lastEventCount = 0;
let lastArtifact = "";

const STATUS_TEXT = {
  pending: "待执行", running: "执行中", waiting: "待决策", done: "完成",
  failed: "失败", skipped: "跳过", rejected: "已驳回", configured: "已配置", idle: "未启动",
  paused: "已暂停", waiting_gate: "待决策",
};

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 2200);
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

/* ---------- 初始化 ---------- */
async function init() {
  try {
    const data = await api("/api/specs");
    specs = data.specs;
    const sel = $("specSelect");
    sel.innerHTML = specs.map((s) =>
      `<option value="${esc(s.name)}">${esc(s.name)} · ${esc(s.title || s.spec_id)}（${s.tasks}任务）</option>`
    ).join("");
    if (data.default) {
      const idx = specs.findIndex((s) => s.name === data.default);
      if (idx >= 0) sel.selectedIndex = idx;
    }
    await loadSpecToEditor();
    await applyConfig();  // 初始同步：让编辑器里的规格成为本轮真实输入
  } catch (e) {
    toast("加载规格失败：" + e.message);
  }
  bind();
  refresh();
  setInterval(() => { if ($("autoRefreshChk").checked) refresh(); }, 900);
}

async function loadSpecToEditor() {
  const name = $("specSelect").value;
  if (!name || !name.endsWith(".json")) return;
  try {
    const d = await api("/api/spec?name=" + encodeURIComponent(name));
    $("specEditor").value = d.content;
  } catch (e) {
    toast("读取规格失败：" + e.message);
  }
}

/* ---------- 事件绑定 ---------- */
function bind() {
  $("loadSpecBtn").onclick = async () => { await loadSpecToEditor(); toast("规格已载入编辑器，可编辑后点应用配置"); };
  $("applyBtn").onclick = async () => { try { await applyConfig(); toast("配置已应用，流程状态已重置"); } catch (e) { toast(e.message); } };

  $("runBtn").onclick = async () => {
    try {
      await post("/api/run", {});
      toast("流程已启动，观察下方节点变化");
      refresh();
    } catch (e) { toast(e.message); }
  };

  $("stepBtn").onclick = async () => {
    try {
      await post("/api/step", {});
      toast("单步执行已启动");
      refresh();
    } catch (e) { toast(e.message); }
  };

  $("resetBtn").onclick = async () => {
    try { await post("/api/reset", {}); toast("已重置"); refresh(); }
    catch (e) { toast(e.message); }
  };

  document.querySelectorAll("[data-decision]").forEach((btn) => {
    btn.onclick = async () => {
      try { await post("/api/decision", { decision: btn.dataset.decision }); toast("已提交决策：" + btn.dataset.decision); refresh(); }
      catch (e) { toast(e.message); }
    };
  });

  $("saveTestBtn").onclick = async () => {
    try {
      await post("/api/tests/save", {
        name: $("testFileSelect").value,
        content: $("testEditor").value,
      });
      toast("测试脚本已保存");
    } catch (e) { toast(e.message); }
  };

  $("runTestBtn").onclick = async () => {
    try {
      const d = await post("/api/tests/run", {});
      renderTestReport(d.report);
      toast("测试已重跑：" + d.report.summary);
      refresh();
    } catch (e) { toast(e.message); }
  };

  $("testFileSelect").onchange = () => {
    const s = (state && state.test && state.test.scripts || []).find((x) => x.name === $("testFileSelect").value);
    if (s) $("testEditor").value = s.content;
  };

  $("eventFilter").onchange = renderEvents;
  $("modelOnlyChk").onchange = renderEvents;
}

async function applyConfig() {
  let spec = null;
  const raw = $("specEditor").value.trim();
  if (raw) {
    try { spec = JSON.parse(raw); }
    catch (e) { throw new Error("规格 JSON 解析失败：" + e.message); }
  }
  const d = await post("/api/configure", {
    spec,
    mode: $("modeSelect").value,
    auto_approve: $("autoGateChk").checked,
    pause_at_test: $("pauseTestChk").checked,
    max_retry: parseInt($("retryInput").value || "1", 10),
  });
  state = d.state;
}

/* ---------- 轮询渲染 ---------- */
async function refresh() {
  try {
    const d = await api("/api/state");
    state = d;
    $("lastUpdate").textContent = new Date().toLocaleTimeString("zh-CN");
    renderAll();
  } catch (e) {
    $("lastUpdate").textContent = "连接失败：" + e.message;
  }
}

function renderAll() {
  if (!state) return;
  renderBadge();
  renderFlow();
  renderDag();
  renderGate();
  renderTestCard();
  renderEvents();
  if (selectedStage != null) renderDetail(selectedStage);
}

function renderBadge() {
  const s = state.status || "idle";
  $("runStatusText").textContent = STATUS_TEXT[s] || s;
  const badge = $("runBadge");
  badge.className = "run-badge " + (s === "waiting_gate" ? "waiting" : s);
  $("runBtn").disabled = s === "running" || s === "waiting_gate";
  $("stepBtn").disabled = s === "running" || s === "waiting_gate";
}

function renderFlow() {
  const stages = state.stages || [];
  let html = "";
  stages.forEach((st, i) => {
    const status = st.status === "waiting_gate" ? "waiting" : st.status;
    html += `<div class="flow-node side-${esc(st.side)} status-${esc(status)} ${selectedStage === i ? "selected" : ""}" data-idx="${i}">
      <span class="side-tag">${esc(st.side)}侧</span>
      <div class="num">S${String(st.index).padStart(2, "0")}</div>
      <div class="name">${esc(st.name)}</div>
      <span class="st">${esc(STATUS_TEXT[status] || status)}</span>
      <div class="meta">${st.duration_s ? st.duration_s + "s" : "—"} · 尝试 ${st.attempts || 0}</div>
    </div>`;
    if (i < stages.length - 1) html += `<div class="flow-arrow">›</div>`;
  });
  $("flowChart").innerHTML = html;
  document.querySelectorAll(".flow-node").forEach((n) => {
    n.onclick = () => { selectedStage = parseInt(n.dataset.idx, 10); renderFlow(); renderDetail(selectedStage); };
  });
}

function renderDag() {
  const tasks = state.tasks || [];
  const waves = state.waves || [];
  const critical = state.critical_path || [];
  $("dagMeta").textContent = `${tasks.length} 任务 · ${waves.length} 波次 · ${critical.length} 角色`;
  if (!tasks.length) {
    $("dagChart").innerHTML = '<div class="empty">任务分解后显示 DAG 波次</div>';
    return;
  }
  let html = "";
  if (waves.length) {
    waves.forEach((wave, wi) => {
      html += `<div class="wave"><div class="wave-label">波次 ${wi + 1}</div><div class="wave-tasks">`;
      wave.forEach((tid) => {
        const t = tasks.find((x) => x.task_id === tid);
        if (!t) return;
        const inCritical = critical.indexOf(tid) >= 0;
        html += `<div class="task-chip status-${esc(t.status)}">
          <div><span class="tid">${esc(t.task_id)}</span> <span class="role">${esc(t.role)}</span>${inCritical ? " ★" : ""}</div>
          <div class="tst">${esc(STATUS_TEXT[t.status] || t.status)}</div>
          <div class="model-tag">${t.model_called ? "● " + esc(t.model || "模型") : "○ 模板"}${t.duration_s ? " · " + t.duration_s + "s" : ""}</div>
        </div>`;
      });
      html += "</div></div>";
    });
  } else {
    tasks.forEach((t) => {
      html += `<div class="wave"><div class="wave-label">任务</div><div class="wave-tasks">
        <div class="task-chip"><span class="tid">${esc(t.task_id)}</span> <span class="role">${esc(t.role)}</span></div>
      </div></div>`;
    });
  }
  html += `<div class="critical">关键路径：${esc(critical.join(" → ") || "—")}　★ = 关键路径节点</div>`;
  $("dagChart").innerHTML = html;
}

function renderDetail(idx) {
  const st = (state.stages || [])[idx];
  const box = $("stageDetail");
  if (!st) { box.innerHTML = '<div class="empty">阶段不存在</div>'; return; }
  const detail = st.detail || {};
  let html = `<h3>S${String(st.index).padStart(2, "0")} · ${esc(st.name)}</h3>`;
  html += `<div class="kv">
    <div class="k">状态</div><div>${esc(STATUS_TEXT[st.status] || st.status)}</div>
    <div class="k">所属侧</div><div>成员${esc(st.side)} · ${st.side === "A" ? "规划编排" : "执行交付"}</div>
    <div class="k">决策</div><div>${esc(st.decision || "—")}</div>
    <div class="k">尝试次数</div><div>${st.attempts || 0}</div>
    <div class="k">耗时</div><div>${st.duration_s || 0}s</div>
    <div class="k">时间</div><div>${esc(st.started_at || "—")}${st.finished_at ? " → " + esc(st.finished_at) : ""}</div>
  </div>`;
  if (st.summary) html += `<div class="summary-box">${esc(st.summary)}</div>`;

  if (detail.conclusion) {
    html += `<div class="kv"><div class="k">评审结论</div><div><b>${esc(detail.conclusion)}</b></div></div>`;
    if (detail.gaps && detail.gaps.length) html += `<div class="summary-box">缺口：<br>${detail.gaps.map(esc).join("<br>")}</div>`;
  }
  if (detail.requirements) {
    html += `<div class="summary-box">需求 ${detail.requirements.length} 条：<br>${detail.requirements.map((r) => "· " + esc(typeof r === "string" ? r : JSON.stringify(r))).join("<br>")}</div>`;
  }
  if (detail.results) {
    html += `<div class="summary-box">任务结果：<br>${detail.results.map((r) =>
      `· ${esc(r.task_id)} ${esc(r.status)} · ${r.model_called ? esc(r.model) : "模板"} · ${esc((r.summary || "").slice(0, 80))}`
    ).join("<br>")}</div>`;
  }
  if (detail.checks) {
    html += `<div class="summary-box">检查项：<br>${detail.checks.map((c) =>
      `· ${esc(c.name)} → exit ${c.exit_code}`
    ).join("<br>")}</div>`;
  }
  if (st.artifacts && st.artifacts.length) {
    html += `<div class="lbl">产物（点击查看）</div><div class="artifact-list">`;
    st.artifacts.forEach((a) => {
      const clean = String(a).replace(/^\.\//, "");
      if (clean.endsWith(".json") || clean.endsWith(".py") || clean.endsWith(".jsonl") || clean.endsWith(".md")) {
        html += `<span class="artifact-btn" data-artifact="${esc(clean)}">${esc(clean)}</span>`;
      }
    });
    html += "</div>";
  }
  html += '<div id="artifactBox"></div>';
  box.innerHTML = html;
  box.querySelectorAll("[data-artifact]").forEach((btn) => {
    btn.onclick = async () => {
      const name = btn.dataset.artifact;
      try {
        const d = await api("/api/artifact?name=" + encodeURIComponent(name));
        lastArtifact = name;
        $("artifactBox").innerHTML = `<div class="artifact-body">${esc(d.content.slice(0, 6000))}</div>`;
      } catch (e) { toast("读取产物失败：" + e.message); }
    };
  });
  if (lastArtifact && $("artifactBox")) {
    // 保留上次查看（重新渲染时清空，避免过期内容）
    lastArtifact = "";
  }
}

function renderGate() {
  const gate = state.gate;
  const card = $("gateCard");
  if (!gate) { card.style.display = "none"; return; }
  card.style.display = "block";
  $("gateInfo").innerHTML = `<b>S${String(gate.index).padStart(2, "0")} ${esc(gate.stage_name)}</b><br>
    状态：${esc(STATUS_TEXT[gate.status] || gate.status)}<br>
    ${esc(gate.summary || "")}<br>
    <span class="muted">产物：${esc((gate.artifacts || []).join(", ") || "无")}</span>`;
}

function renderTestCard() {
  const scripts = (state.test && state.test.scripts) || [];
  const card = $("testCard");
  if (!scripts.length) { card.style.display = "none"; return; }
  card.style.display = "block";
  const sel = $("testFileSelect");
  const current = sel.value;
  sel.innerHTML = scripts.map((s) => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join("");
  if (current && scripts.some((s) => s.name === current)) sel.value = current;
  const chosen = scripts.find((s) => s.name === sel.value);
  if (chosen && document.activeElement !== $("testEditor")) $("testEditor").value = chosen.content;
  if (state.test.report) renderTestReport(state.test.report);
}

function renderTestReport(report) {
  if (!report) return;
  let html = `<div class="summary-box"><b>${esc(report.summary)}</b></div>`;
  (report.checks || []).forEach((c) => {
    const ok = c.exit_code === 0;
    html += `<div class="check-line ${ok ? "ok" : "bad"}">
      <span>${ok ? "✓" : "✗"}</span><b>${esc(c.name)}</b><span>exit ${c.exit_code}</span>
      ${!ok && c.stderr ? `<pre>${esc(c.stderr.slice(0, 800))}</pre>` : ""}
    </div>`;
  });
  $("testReport").innerHTML = html;
}

function renderEvents() {
  const events = state.events || [];
  const filter = $("eventFilter").value;
  const modelOnly = $("modelOnlyChk").checked;
  const rows = events.filter((e) => (filter === "all" || e.stage === filter) && (!modelOnly || e.model_called));
  if (!rows.length) {
    $("eventList").innerHTML = '<div class="empty">暂无匹配的事件</div>';
    return;
  }
  const html = rows.slice().reverse().map((e) => `
    <div class="event-row">
      <span class="ts">${esc(e.ts)}</span>
      <span class="tag tag-${esc(e.stage)}">${esc(e.stage)}</span>
      <span class="act">${esc(e.actor)} · ${esc(e.action)}${e.model_called ? ' <span class="model-badge">●' + esc(e.model || "") + "</span>" : ""}</span>
      <span class="res">${esc(e.result || "")}</span>
    </div>`).join("");
  $("eventList").innerHTML = html;
  lastEventCount = events.length;
}

init();
