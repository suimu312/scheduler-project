"use strict";

(() => {
  const STORAGE_KEY = "flowpilot-campus-v1";
  const $ = id => document.getElementById(id);
  const clone = value => JSON.parse(JSON.stringify(value));
  const uid = prefix => `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;
  const now = () => new Date().toISOString();
  const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const labels = {
    draft: "草稿", preparing: "筹备中", ongoing: "进行中", ended: "已结束", cancelled: "已取消",
    todo: "待开始", blocked: "依赖阻塞", in_progress: "进行中", submitted: "待验收", returned: "已退回", accepted: "已验收",
    reserved: "已预约", borrowed: "借出未还清", released: "已释放",
    member: "普通成员", organizer: "活动负责人", "material-admin": "物资管理员",
    normal: "普通", high: "高", urgent: "紧急"
  };
  const ui = { view: "dashboard", pages: {}, month: new Date(new Date().getFullYear(), new Date().getMonth(), 1), day: "", search: null, audit: {}, detail: null, pendingImport: null, confirm: null };
  let state;
  let storageBroken = false;

  function localDate(date = new Date()) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }
  function localTime(date) {
    const d = new Date(date);
    if (!Number.isFinite(d.getTime())) return "";
    return `${localDate(d)}T${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  function shifted(days, hour = 9) {
    const d = new Date();
    d.setDate(d.getDate() + days);
    d.setHours(hour, 0, 0, 0);
    return localTime(d);
  }
  function fmt(value) {
    const d = new Date(value);
    return Number.isFinite(d.getTime()) ? d.toLocaleString("zh-CN", { hour12: false }) : "未设置";
  }
  function integer(value, min = 0) {
    if (String(value).trim() === "") throw new Error("数量不能为空。");
    const n = Number(value);
    if (!Number.isSafeInteger(n) || n < min) throw new Error(`数量必须是大于等于 ${min} 的整数。`);
    return n;
  }
  function cents(value) {
    const text = String(value).trim();
    if (!/^\d+(\.\d{1,2})?$/.test(text)) throw new Error("金额必须为非负数，最多两位小数。");
    const [a, b = ""] = text.split(".");
    const n = Number(a) * 100 + Number(b.padEnd(2, "0"));
    if (!Number.isSafeInteger(n)) throw new Error("金额超出可保存范围。");
    return n;
  }
  const money = value => (value / 100).toFixed(2);
  function period(start, end) {
    if (!Number.isFinite(Date.parse(start)) || !Number.isFinite(Date.parse(end)) || Date.parse(start) >= Date.parse(end)) {
      throw new Error("请填写有效时间，结束时间必须晚于开始时间。");
    }
  }
  function seed() {
    const people = [
      { id: "p1", name: "林老师", role: "organizer", contact: "学生工作办公室", active: true },
      { id: "p2", name: "陈同学", role: "member", contact: "宣传组", active: true },
      { id: "p3", name: "周老师", role: "material-admin", contact: "物资室", active: true },
      { id: "p4", name: "王同学", role: "member", contact: "现场组", active: true }
    ];
    const activities = [
      { id: "a1", name: "校园文化节", startAt: shifted(3), endAt: shifted(3, 18), location: "中心广场", ownerId: "p1", expectedAttendees: 300, description: "社团展示、舞台演出与互动体验。", status: "preparing", budgetCents: 100000, updatedAt: now() },
      { id: "a2", name: "志愿服务交流会", startAt: shifted(7), endAt: shifted(7, 12), location: "学生活动中心", ownerId: "p1", expectedAttendees: 80, description: "交流服务经验并安排后续工作。", status: "preparing", budgetCents: 50000, updatedAt: now() },
      { id: "a3", name: "秋季社团迎新", startAt: shifted(-12), endAt: shifted(-12, 18), location: "体育馆", ownerId: "p1", expectedAttendees: 200, description: "保留迎新活动历史资料及借还记录。", status: "ended", budgetCents: 10000, updatedAt: now() }
    ];
    const names = ["海报设计", "采购物资", "场地确认", "志愿者培训", "现场布置"];
    const tasks = activities.flatMap((a, ai) => names.map((name, i) => ({
      id: `t${ai * 5 + i + 1}`, activityId: a.id, name,
      ownerId: i % 2 ? "p4" : "p2", collaboratorIds: ["p1"],
      dueAt: shifted(ai === 2 ? -13 : i === 0 ? -1 : ai * 3 + i),
      priority: i === 0 ? "urgent" : "normal", acceptanceCriteria: `${name}完成后提交成果，经活动负责人确认。`,
      dependencyIds: i === 4 ? [`t${ai * 5 + 1}`] : [],
      status: ai === 2 ? "accepted" : "todo", records: [], updatedAt: now()
    })));
    return {
      schemaVersion: 1, people, activities, tasks,
      materials: [
        { id: "m1", name: "折叠椅", totalQuantity: 10, damagedQuantity: 0, location: "物资室 A 区", damageNotes: "" },
        { id: "m2", name: "无线话筒", totalQuantity: 8, damagedQuantity: 1, location: "设备柜 B", damageNotes: "1 支电池仓损坏" }
      ],
      reservations: [
        { id: "r1", activityId: "a1", materialId: "m1", responsiblePersonId: "p2", startAt: shifted(3, 8), endAt: shifted(3, 19), quantity: 6, status: "reserved", loans: [], returns: [] },
        { id: "r2", activityId: "a2", materialId: "m1", responsiblePersonId: "p4", startAt: shifted(3, 10), endAt: shifted(3, 14), quantity: 5, status: "reserved", loans: [], returns: [], demoConflict: true },
        { id: "r3", activityId: "a3", materialId: "m2", responsiblePersonId: "p4", startAt: shifted(-12, 8), endAt: shifted(-12, 19), quantity: 2, status: "borrowed", loans: [{ id: "l1", quantity: 2, at: now(), actorId: "p3" }], returns: [] }
      ],
      expenses: [{ id: "e1", activityId: "a3", category: "宣传", name: "迎新宣传印刷", estimatedCents: 9000, actualCents: 10001, personId: "p1", date: localDate(), notes: "超预算示例" }],
      audit: [{ id: "audit-seed", at: now(), actorId: "p3", actorName: "周老师", activityId: "a2", action: "demo-data", content: "初始化历史预约冲突示例：折叠椅同一时段预约 6 件与 5 件，总容量 10 件。新预约始终进行容量校验。" }],
      settings: { identityId: "p1", theme: "light", warningPercent: 80, warningBasis: "actual", confirmed: false }
    };
  }
  const activity = (id, s = state) => s.activities.find(x => x.id === id);
  const material = (id, s = state) => s.materials.find(x => x.id === id);
  const person = (id, s = state) => s.people.find(x => x.id === id);
  const reservation = (id, s = state) => s.reservations.find(x => x.id === id);
  const task = (id, s = state) => s.tasks.find(x => x.id === id);
  const personName = id => person(id)?.name || "未知人员";
  const activityName = id => activity(id)?.name || "公共记录";
  const sum = (items, key) => items.reduce((n, x) => n + x[key], 0);
  const borrowed = r => sum(r.loans, "quantity");
  const returned = r => sum(r.returns, "quantity");
  const outstanding = r => borrowed(r) - returned(r);
  const pending = r => r.status === "released" ? 0 : r.quantity - borrowed(r);
  const good = m => m.totalQuantity - m.damagedQuantity;
  const onHand = (m, s = state) => good(m) - s.reservations.filter(r => r.materialId === m.id).reduce((n, r) => n + outstanding(r), 0);
  function reservationStatus(r) {
    if (outstanding(r) > 0) return "borrowed";
    if (r.status === "released") return "released";
    if (borrowed(r) === r.quantity && returned(r) === borrowed(r)) return "returned";
    return "reserved";
  }
  function blocked(t, s = state) {
    return t.dependencyIds.map(id => task(id, s)).filter(t2 => t2 && t2.status !== "accepted");
  }
  function taskStatus(t) {
    return t.status === "todo" && blocked(t).length ? "blocked" : t.status;
  }
  function log(s, action, activityId, content) {
    const p = person(s.settings.identityId, s);
    s.audit.push({ id: uid("audit"), at: now(), actorId: p?.id || "", actorName: p?.name || "本机操作者", activityId: activityId || "", action, content });
  }
  function error(message) {
    $("app-error").textContent = message;
    $("app-error").hidden = !message;
  }
  function toast(message) {
    $("toast-region").textContent = message;
  }
  function transact(fn, message = "已保存") {
    const next = clone(state);
    fn(next);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    state = next;
    storageBroken = false;
    error("");
    render();
    $("save-status").textContent = `已保存到本机 · ${fmt(now())}`;
    toast(message);
  }
  function safe(fn, errorId) {
    try {
      fn();
      if (errorId) $(errorId).textContent = "";
    } catch (e) {
      if (errorId) $(errorId).textContent = e.message;
      else error(e.message);
    }
  }

  /*
   * 使用区间为 [startAt, endAt)。相邻时段不冲突。
   * 已借未还物资从实际借出开始持续占用至登记归还，
   * 超期后不假设已经归还。尚未借出的预约只占用预约时段。
   */
  function segments(mId, s = state, excludeId = "") {
    const list = [];
    for (const r of s.reservations.filter(x => x.materialId === mId && x.id !== excludeId)) {
      const open = outstanding(r);
      if (open) {
        const firstLoan = Math.min(...r.loans.map(l => Date.parse(l.at)));
        list.push({ start: firstLoan, end: Infinity, quantity: open, reservationId: r.id });
      }
      if (pending(r)) list.push({ start: Date.parse(r.startAt), end: Date.parse(r.endAt), quantity: pending(r), reservationId: r.id });
    }
    return list;
  }
  function peakBetween(mId, start, end, s = state, excludeId = "") {
    const a = Date.parse(start), b = Date.parse(end);
    const intervals = segments(mId, s, excludeId).filter(x => x.start < b && x.end > a);
    const points = [a, ...intervals.flatMap(x => [Math.max(a, x.start), Math.min(b, x.end)])].filter(x => x < b);
    return Math.max(0, ...points.map(p => intervals.reduce((n, x) => n + (x.start <= p && p < x.end ? x.quantity : 0), 0)));
  }
  function capacity(r, s = state, excludeId = r.id || "") {
    period(r.startAt, r.endAt);
    const m = material(r.materialId, s);
    if (!m || m.active === false) throw new Error("物资不存在或已停用。");
    return Math.max(0, good(m) - peakBetween(m.id, r.startAt, r.endAt, s, excludeId));
  }
  function assertMaterialCapacity(mId, s) {
    const m = material(mId, s);
    if (onHand(m, s) < 0) throw new Error("完好数量不能少于尚未归还的数量。");
    const list = segments(mId, s);
    const points = list.flatMap(x => [x.start, x.end]).filter(Number.isFinite);
    for (const p of points) {
      const n = list.reduce((v, x) => v + (x.start <= p && p < x.end ? x.quantity : 0), 0);
      if (n > good(m)) throw new Error("修改后会使已有预约或借出责任超过完好容量，请先调整预约。");
    }
  }
  function dependencyCheck(tasks) {
    const map = new Map(tasks.map(t => [t.id, t]));
    const visiting = new Set(), visited = new Set();
    function visit(id) {
      if (visiting.has(id)) throw new Error("不能保存：存在循环依赖。");
      if (visited.has(id)) return;
      visiting.add(id);
      for (const dep of map.get(id).dependencyIds) {
        if (dep === id) throw new Error("不能保存：任务不能依赖自己。");
        if (!map.has(dep)) throw new Error("前置任务不存在。");
        visit(dep);
      }
      visiting.delete(id);
      visited.add(id);
    }
    tasks.forEach(t => visit(t.id));
  }
  function cancelActivity(s, id) {
    const a = activity(id, s);
    if (!a) throw new Error("活动不存在。");
    const released = [];
    for (const r of s.reservations.filter(x => x.activityId === id)) {
      const unborrowed = pending(r);
      if (unborrowed > 0) {
        r.status = "released";
        r.releasedAt = now();
        r.releasedQuantity = (r.releasedQuantity || 0) + unborrowed;
        released.push(`${material(r.materialId, s).name} ${unborrowed} 件`);
      }
    }
    a.status = "cancelled";
    a.updatedAt = now();
    log(s, "activity-status", id, `取消活动；释放尚未借出的预约：${released.join("、") || "无"}；所有已借物资继续保留归还责任。`);
  }
  function button(text, action, id = "", extra = "") {
    return `<button type="button" class="button button-secondary" data-action="${escape(action)}" data-id="${escape(id)}" ${extra}>${escape(text)}</button>`;
  }
  function badge(status) {
    return `<span class="badge${status === "blocked" || status === "cancelled" ? " badge-danger" : ""}">${escape(labels[status] || status)}</span>`;
  }
  function put(id, html) {
    const node = $(id);
    if (node) node.innerHTML = html;
  }
  const empty = text => `<p class="text-muted">${escape(text)}</p>`;
  function showDialog(id) {
    const d = $(id);
    if (!d.open) d.showModal();
  }
  function closeDialog(id) {
    $(id)?.close();
  }
  function options(id, items, selected = "", blank = null) {
    const el = $(id);
    if (!el) return;
    const old = selected === null ? el.value : selected;
    el.innerHTML = `${blank !== null ? `<option value="">${escape(blank)}</option>` : ""}${items.map(x => `<option value="${escape(x.id)}">${escape(x.name)}</option>`).join("")}`;
    el.value = old;
    if (!el.value && blank === null && items.length) el.value = items[0].id;
  }
  function fill(formId, values) {
    const f = $(formId);
    f.reset();
    for (const [key, value] of Object.entries(values)) {
      const el = f.elements.namedItem(key);
      if (!el) continue;
      if (el instanceof HTMLSelectElement && el.multiple) {
        [...el.options].forEach(o => { o.selected = (value || []).includes(o.value); });
      } else if (el.type === "checkbox") el.checked = !!value;
      else el.value = value ?? "";
    }
  }
  function formValues(form) {
    return Object.fromEntries(new FormData(form));
  }
  function page(items, key, size = 10) {
    const selector = document.querySelector(`[data-pagination-size="${key}"]`);
    size = selector ? Number(selector.value) : size;
    const pages = Math.max(1, Math.ceil(items.length / size));
    ui.pages[key] = Math.min(Math.max(1, ui.pages[key] || 1), pages);
    const p = ui.pages[key];
    const host = key === "activities" ? "activity-pagination" : key === "tasks" ? "task-pagination" : key === "reservations" ? "reservation-pagination" : `${key}-pagination`;
    put(host, pages > 1 ? `${button("上一页", "page", key, `data-page="${p - 1}" ${p === 1 ? "disabled" : ""}`)}<span>${p} / ${pages} 页，共 ${items.length} 条</span>${button("下一页", "page", key, `data-page="${p + 1}" ${p === pages ? "disabled" : ""}`)}` : `<span>共 ${items.length} 条</span>`);
    return items.slice((p - 1) * size, p * size);
  }
  function budgetInfo(a) {
    const expenses = state.expenses.filter(e => e.activityId === a.id);
    const actual = sum(expenses, "actualCents"), estimated = sum(expenses, "estimatedCents");
    const over = actual > a.budgetCents;
    const basis = state.settings.warningBasis === "actual" ? actual : estimated;
    const near = state.settings.confirmed && !over && a.budgetCents > 0 && basis * 100 >= a.budgetCents * state.settings.warningPercent;
    return { actual, estimated, over, near };
  }
  function budgetText(a) {
    const b = budgetInfo(a);
    return `<p>预算 ¥${money(a.budgetCents)} · 预计 ¥${money(b.estimated)} · 实际 ¥${money(b.actual)}</p>${b.over ? '<strong class="badge badge-danger">预算超支</strong>' : b.near ? '<strong class="badge">预算接近用完</strong>' : ""}`;
  }
  function activityCard(a) {
    return `<article class="activity-card glass-panel"><div class="section-heading"><h3>${button(a.name, "open-activity", a.id)}</h3>${badge(a.status)}</div><dl><dt>时间</dt><dd>${escape(fmt(a.startAt))} — ${escape(fmt(a.endAt))}</dd><dt>地点</dt><dd>${escape(a.location)}</dd><dt>负责人</dt><dd>${escape(personName(a.ownerId))}</dd><dt>预计人数</dt><dd>${a.expectedAttendees}</dd></dl><p>${escape(a.description)}</p>${budgetText(a)}<div class="toolbar">${button("编辑", "edit-activity", a.id)}${button("查看详情", "open-activity", a.id)}</div></article>`;
  }
  function selectors() {
    const activePeople = state.people.filter(p => p.active !== false);
    options("identity-select", activePeople, state.settings.identityId);
    for (const id of ["search-owner"]) options(id, state.people, null, "全部负责人");
    for (const id of ["task-activity-filter", "calendar-activity-filter", "reservation-activity-filter", "expense-activity-filter", "audit-activity-filter"]) {
      options(id, state.activities, null, id === "audit-activity-filter" ? "全部活动及公共记录" : "全部活动");
    }
    $("identity-description").textContent = `${personName(state.settings.identityId)} · ${labels[person(state.settings.identityId)?.role] || "普通成员"}。身份切换用于演示业务入口，不是真实登录权限。`;
  }
  function renderActivities() {
    let list = state.activities.filter(a => !$("activity-status-filter").value || a.status === $("activity-status-filter").value);
    const order = $("activity-sort").value;
    list.sort((a, b) => order === "nameAsc" ? a.name.localeCompare(b.name, "zh-CN") : order === "updatedDesc" ? Date.parse(b.updatedAt) - Date.parse(a.updatedAt) : (Date.parse(a.startAt) - Date.parse(b.startAt)) * (order === "startDesc" ? -1 : 1));
    put("activity-list", page(list, "activities").map(activityCard).join("") || empty("暂无活动。"));
    $("activity-list-summary").textContent = `共 ${list.length} 个活动，包含保留的历史资料。`;
  }
  function renderTasks() {
    const scope = $("task-scope-filter").value;
    let list = state.tasks.filter(t => {
      if ($("task-activity-filter").value && t.activityId !== $("task-activity-filter").value) return false;
      if (scope === "mine") return t.ownerId === state.settings.identityId || t.collaboratorIds.includes(state.settings.identityId);
      if (scope === "unfinished") return t.status !== "accepted";
      if (scope === "overdue") return t.status !== "accepted" && Date.parse(t.dueAt) < Date.now();
      if (scope === "blocked") return blocked(t).length > 0 && t.status !== "accepted";
      if (scope === "submitted") return t.status === "submitted" && activity(t.activityId)?.ownerId === state.settings.identityId;
      return true;
    });
    const order = $("task-sort").value, priorities = { normal: 0, high: 1, urgent: 2 };
    list.sort((a, b) => order === "priorityDesc" ? priorities[b.priority] - priorities[a.priority] : order === "updatedDesc" ? Date.parse(b.updatedAt) - Date.parse(a.updatedAt) : Date.parse(a.dueAt) - Date.parse(b.dueAt));
    put("task-table-body", page(list, "tasks").map(t => `<tr><td>${button(t.name, "open-task", t.id)}<p>${escape(activityName(t.activityId))}</p></td><td>${escape(personName(t.ownerId))}<p>${escape(t.collaboratorIds.map(personName).join("、"))}</p></td><td>${escape(fmt(t.dueAt))}</td><td>${escape(labels[t.priority])}</td><td>${badge(taskStatus(t))}${blocked(t).length ? `<p>前置未验收：${escape(blocked(t).map(x => x.name).join("、"))}</p>` : ""}</td><td>${button("编辑", "edit-task", t.id)}${button("查看与操作", "open-task", t.id)}</td></tr>`).join("") || '<tr><td colspan="6">没有符合条件的任务。</td></tr>');
    $("task-list-summary").textContent = `共 ${list.length} 项任务。`;
  }
  function renderMaterials() {
    put("material-table-body", state.materials.map(m => `<tr><td>${escape(m.name)}${m.active === false ? badge("已停用") : ""}</td><td>${m.totalQuantity}</td><td>${good(m)}</td><td>${onHand(m)}</td><td>${m.damagedQuantity}<p>${escape(m.damageNotes)}</p></td><td>${escape(m.location)}</td><td>${button("编辑", "edit-material", m.id)}${button("删除 / 停用", "delete-material", m.id)}</td></tr>`).join("") || '<tr><td colspan="7">暂无物资。</td></tr>');
    const list = state.reservations.filter(r => (!$("reservation-activity-filter").value || r.activityId === $("reservation-activity-filter").value) && (!$("reservation-status-filter").value || reservationStatus(r) === $("reservation-status-filter").value)).sort((a, b) => Date.parse(b.startAt) - Date.parse(a.startAt));
    put("reservation-table-body", page(list, "reservations").map(r => `<tr><td>${button(material(r.materialId)?.name || "物资", "open-reservation", r.id)}<p>${escape(activityName(r.activityId))}</p></td><td>${escape(fmt(r.startAt))}<br>${escape(fmt(r.endAt))}</td><td>${r.quantity}${r.releasedQuantity ? `<p>已释放 ${r.releasedQuantity}</p>` : ""}</td><td>${borrowed(r)} / ${returned(r)} / ${outstanding(r)}</td><td>${escape(personName(r.responsiblePersonId))}</td><td>${badge(reservationStatus(r))}</td><td>${button("详情", "open-reservation", r.id)}${borrowed(r) === 0 && r.status !== "released" ? button("编辑", "edit-reservation", r.id) : ""}${pending(r) > 0 && activity(r.activityId)?.status !== "cancelled" ? button("借出", "borrow", r.id) : ""}${outstanding(r) > 0 ? button("归还", "return", r.id) : ""}${pending(r) > 0 ? button("释放未借预约", "release-reservation", r.id) : ""}</td></tr>`).join("") || '<tr><td colspan="7">暂无符合条件的预约。</td></tr>');
  }
  function risks() {
    const result = [];
    for (const t of state.tasks.filter(t => t.status !== "accepted")) {
      if (Date.parse(t.dueAt) < Date.now()) result.push({ type: "overdue", title: t.name, content: `任务逾期：${fmt(t.dueAt)}`, action: "open-task", id: t.id });
      if (blocked(t).length) result.push({ type: "blocked", title: t.name, content: `前置任务未验收：${blocked(t).map(x => x.name).join("、")}`, action: "open-task", id: t.id });
    }
    for (const r of state.reservations) {
      if (pending(r) && peakBetween(r.materialId, r.startAt, r.endAt) > good(material(r.materialId))) result.push({ type: "reservation-conflict", title: `${material(r.materialId).name} · ${activityName(r.activityId)}`, content: "该时段预约承诺超过完好容量，请调整或释放预约。", action: "open-reservation", id: r.id });
      if (outstanding(r) && (Date.parse(r.endAt) < Date.now() || activity(r.activityId)?.status === "cancelled")) result.push({ type: "unreturned", title: activityName(r.activityId), content: `${material(r.materialId).name} 尚未归还 ${outstanding(r)} 件，责任人：${personName(r.responsiblePersonId)}`, action: "open-reservation", id: r.id });
    }
    for (const a of state.activities) {
      const b = budgetInfo(a);
      if (b.over || b.near) result.push({ type: b.over ? "over-budget" : "near-budget", title: a.name, content: `预算 ¥${money(a.budgetCents)}，实际 ¥${money(b.actual)}，预计 ¥${money(b.estimated)}`, action: "open-activity", id: a.id });
    }
    return result;
  }
  function renderDashboard() {
    const allRisks = risks();
    put("dashboard-stats", [
      ["活动", state.activities.length], ["未验收任务", state.tasks.filter(t => t.status !== "accepted").length],
      ["未归还物资", state.reservations.reduce((n, r) => n + outstanding(r), 0)], ["风险", allRisks.length]
    ].map(([name, n]) => `<article class="glass-panel"><h3>${name}</h3><strong>${n}</strong></article>`).join(""));
    put("recent-activities", [...state.activities].sort((a, b) => Math.abs(Date.parse(a.startAt) - Date.now()) - Math.abs(Date.parse(b.startAt) - Date.now())).slice(0, 3).map(activityCard).join(""));
    put("upcoming-activities", state.activities.filter(a => ["preparing", "ongoing"].includes(a.status) && Date.parse(a.startAt) >= Date.now()).sort((a, b) => Date.parse(a.startAt) - Date.parse(b.startAt)).slice(0, 3).map(activityCard).join("") || empty("暂无即将开始的已发布活动。"));
    put("unfinished-tasks", state.tasks.filter(t => t.status !== "accepted").sort((a, b) => Date.parse(a.dueAt) - Date.parse(b.dueAt)).slice(0, 6).map(t => `<article>${button(t.name, "open-task", t.id)} ${badge(taskStatus(t))}<p>${escape(activityName(t.activityId))} · ${escape(fmt(t.dueAt))}</p></article>`).join("") || empty("全部任务已验收。"));
    const names = { overdue: "任务逾期", blocked: "依赖阻塞", "reservation-conflict": "预约冲突", unreturned: "物资未还", "over-budget": "预算超支", "near-budget": "预算接近用完" };
    $("risk-count").textContent = allRisks.length;
    put("risk-list", allRisks.filter(r => !$("risk-type").value || r.type === $("risk-type").value).map(r => `<article class="risk-item"><span class="badge badge-danger">${names[r.type]}</span><h4>${escape(r.title)}</h4><p>${escape(r.content)}</p>${button("查看并处理", r.action, r.id)}</article>`).join("") || empty("当前筛选下没有风险。"));
  }
  function renderBudgets() {
    $("budget-policy-notice").textContent = state.settings.confirmed ? `已确认：${state.settings.warningBasis === "actual" ? "实际" : "预计"}支出达到预算 ${state.settings.warningPercent}% 时提醒；实际支出超过预算始终标示超支。` : "预算接近用完规则尚未确认，请在备份与设置中确认阈值和口径。实际超预算标示始终生效。";
    put("budget-overview", state.activities.map(a => `<article class="glass-panel"><h3>${button(a.name, "open-activity", a.id)}</h3>${budgetText(a)}${button("修改预算", "edit-activity", a.id)}</article>`).join(""));
    put("expense-table-body", state.expenses.filter(e => !$("expense-activity-filter").value || e.activityId === $("expense-activity-filter").value).map(e => `<tr><td>${escape(activityName(e.activityId))}</td><td>${escape(e.category)}</td><td>${escape(e.name)}</td><td>${money(e.estimatedCents)}</td><td>${money(e.actualCents)}</td><td>${escape(personName(e.personId))} / ${escape(e.date)}</td><td>${button("编辑", "edit-expense", e.id)}${button("删除", "delete-expense", e.id)}</td></tr>`).join("") || '<tr><td colspan="7">暂无支出。</td></tr>');
  }
  function renderPeople() {
    put("people-list", state.people.map(p => `<article class="glass-panel"><h3>${escape(p.name)}</h3><p>${escape(labels[p.role])} · ${p.active === false ? "已停用" : "启用"}</p><p>${escape(p.contact)}</p>${button("编辑", "edit-person", p.id)}${button("删除 / 停用", "delete-person", p.id)}</article>`).join(""));
  }
  function renderAudit() {
    put("archived-activities", state.activities.filter(a => ["ended", "cancelled"].includes(a.status)).map(activityCard).join("") || empty("暂无归档活动。"));
    const list = state.audit.filter(x => (!ui.audit.activityId || x.activityId === ui.audit.activityId) && (!ui.audit.action || x.action === ui.audit.action)).sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
    put("audit-table-body", page(list, "audit").map(x => `<tr><td>${escape(fmt(x.at))}</td><td>${escape(x.actorName)}</td><td>${escape(activityName(x.activityId))}</td><td>${escape(x.action)}</td><td>${escape(x.content)}</td></tr>`).join("") || '<tr><td colspan="5">暂无操作记录。</td></tr>');
  }
  function calendarEvents() {
    const selected = [...document.querySelectorAll('[name="calendarType"]:checked')].map(x => x.value);
    const aid = $("calendar-activity-filter").value;
    const list = [];
    if (selected.includes("activity")) state.activities.forEach(a => list.push({ type: "activity", id: a.id, activityId: a.id, name: a.name, start: a.startAt, end: a.endAt, action: "open-activity" }));
    if (selected.includes("task")) state.tasks.forEach(t => list.push({ type: "task", id: t.id, activityId: t.activityId, name: t.name, start: t.dueAt, end: t.dueAt, action: "open-task" }));
    if (selected.includes("reservation")) state.reservations.forEach(r => list.push({ type: "reservation", id: r.id, activityId: r.activityId, name: `${material(r.materialId).name} · ${activityName(r.activityId)}`, start: r.startAt, end: r.endAt, action: "open-reservation" }));
    return list.filter(x => !aid || x.activityId === aid);
  }
  function dayEvents(day, events) {
    const start = new Date(`${day}T00:00:00`), end = new Date(start);
    end.setDate(end.getDate() + 1);
    return events.filter(e => e.type === "task" ? Date.parse(e.start) >= +start && Date.parse(e.start) < +end : Date.parse(e.start) < +end && Date.parse(e.end) > +start);
  }
  function eventHtml(e) {
    const names = { activity: "活动", task: "任务截止", reservation: "物资预约" };
    return `<article class="result-card"><span class="badge">${names[e.type]}</span>${button(e.name, e.action, e.id)}<p>${escape(fmt(e.start))}${e.type === "task" ? "" : ` — ${escape(fmt(e.end))}`}</p></article>`;
  }
  function renderCalendar() {
    const year = ui.month.getFullYear(), month = ui.month.getMonth();
    $("calendar-month-label").textContent = `${year} 年 ${month + 1} 月`;
    $("calendar-month").value = `${year}-${String(month + 1).padStart(2, "0")}`;
    const events = calendarEvents();
    const first = new Date(year, month, 1), days = new Date(year, month + 1, 0).getDate();
    let html = ["一", "二", "三", "四", "五", "六", "日"].map(d => `<div class="calendar-weekday">${d}</div>`).join("");
    for (let i = 0; i < (first.getDay() + 6) % 7; i++) html += '<div class="calendar-day" aria-hidden="true"></div>';
    for (let d = 1; d <= days; d++) {
      const day = localDate(new Date(year, month, d));
      const list = dayEvents(day, events);
      html += `<section class="calendar-day">${button(String(d), "calendar-day", day, `aria-label="${day}，${list.length} 项事项" aria-pressed="${day === ui.day}"`)}${list.map(e => `<button type="button" class="calendar-event" data-action="${e.action}" data-id="${escape(e.id)}"><span class="badge">${e.type === "activity" ? "活动" : e.type === "task" ? "截止" : "预约"}</span><span>${escape(e.name)}</span><time>${escape(localTime(e.start).replace("T", " "))}</time></button>`).join("")}</section>`;
    }
    put("calendar-grid", html);
    if (!ui.day) ui.day = localDate();
    $("calendar-selected-date").textContent = ui.day;
    put("calendar-agenda", dayEvents(ui.day, events).map(eventHtml).join("") || empty("该日期没有事项。"));
  }
  function allSearchItems() {
    return [
      ...state.activities.map(a => ({ type: "activity", id: a.id, name: a.name, description: a.description, activityId: a.id, ownerId: a.ownerId, status: a.status, start: a.startAt, end: a.endAt, action: "open-activity" })),
      ...state.tasks.map(t => ({ type: "task", id: t.id, name: t.name, description: t.acceptanceCriteria, activityId: t.activityId, ownerId: t.ownerId, status: taskStatus(t), start: t.dueAt, end: t.dueAt, action: "open-task" })),
      ...state.reservations.map(r => ({ type: "reservation", id: r.id, name: `${material(r.materialId).name} · ${activityName(r.activityId)}`, description: "", activityId: r.activityId, ownerId: r.responsiblePersonId, status: reservationStatus(r), start: r.startAt, end: r.endAt, action: "open-reservation" }))
    ];
  }
  function renderSearch() {
    $("search-results-panel").hidden = !ui.search;
    if (!ui.search) return;
    const f = ui.search;
    const list = allSearchItems().filter(x => {
      if (f.entityType !== "all" && x.type !== f.entityType) return false;
      if (f.query && !`${x.name} ${x.description}`.toLowerCase().includes(f.query.trim().toLowerCase())) return false;
      if (f.ownerId && x.ownerId !== f.ownerId) return false;
      if (f.status && `${x.type}:${x.status}` !== f.status) return false;
      if (f.dateFrom && Date.parse(x.end) < Date.parse(`${f.dateFrom}T00:00:00`)) return false;
      if (f.dateTo && Date.parse(x.start) > Date.parse(`${f.dateTo}T23:59:59.999`)) return false;
      return true;
    });
    $("search-result-count").textContent = list.length;
    $("search-summary").textContent = `找到 ${list.length} 条信息。`;
    put("search-results", page(list, "search").map(x => `<article class="result-card"><span class="badge">${{ activity: "活动", task: "任务", reservation: "物资预约" }[x.type]}</span>${badge(x.status)}<h4>${button(x.name, x.action, x.id)}</h4><p>${escape(activityName(x.activityId))}</p><p>${escape(fmt(x.start))} — ${escape(fmt(x.end))}</p><p>${escape(personName(x.ownerId))}</p></article>`).join("") || empty("没有符合条件的结果。"));
  }
  function counts(s) {
    return [["活动", s.activities.length], ["任务", s.tasks.length], ["人员", s.people.length], ["物资", s.materials.length], ["预约借还", s.reservations.length], ["支出", s.expenses.length], ["操作记录", s.audit.length]].map(([name, count]) => `<article><strong>${count}</strong><p>${name}</p></article>`).join("");
  }
  function renderSettings() {
    put("data-counts", counts(state));
    const f = $("budget-policy-form");
    f.elements.warningPercent.value = state.settings.warningPercent;
    f.elements.warningBasis.value = state.settings.warningBasis;
    f.elements.confirmed.checked = state.settings.confirmed;
    $("acceptance-status").textContent = `预算预警规则：${state.settings.confirmed ? "已确认" : "待确认"}。手机使用范围及设计 token 完整性尚需人工确认与验证；本页面不宣告完整验收通过。`;
    document.documentElement.dataset.theme = state.settings.theme;
    $("theme-toggle").setAttribute("aria-pressed", String(state.settings.theme === "dark"));
  }
  function render() {
    selectors();
    renderActivities();
    renderTasks();
    renderMaterials();
    renderDashboard();
    renderBudgets();
    renderPeople();
    renderAudit();
    renderCalendar();
    renderSearch();
    renderSettings();
  }
  function navigate(view) {
    const el = $(`view-${view}`);
    if (!el) return;
    ui.view = view;
    document.querySelectorAll("[data-view-panel]").forEach(p => { p.hidden = p.dataset.viewPanel !== view; });
    document.querySelectorAll(".nav-item").forEach(b => {
      b.classList.toggle("is-active", b.dataset.view === view);
      if (b.dataset.view === view) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    $("page-title").textContent = el.querySelector("h2")?.textContent || "校园活动筹备";
  }

  function openActivityForm(id = "") {
    const a = activity(id);
    options("activity-owner", state.people.filter(p => p.active !== false || p.id === a?.ownerId), a?.ownerId || state.settings.identityId);
    fill("activity-form", a ? { ...a, startAt: localTime(a.startAt), endAt: localTime(a.endAt), budget: money(a.budgetCents) } : { id: "", ownerId: state.settings.identityId, startAt: shifted(1), endAt: shifted(1, 12), expectedAttendees: 0, budget: "0.00" });
    $("activity-form-error").textContent = "";
    showDialog("activity-dialog");
  }
  function openTaskForm(id = "") {
    const t = task(id);
    options("task-activity", state.activities.filter(a => a.status !== "cancelled" || a.id === t?.activityId), t?.activityId || "");
    options("task-owner", state.people.filter(p => p.active !== false || p.id === t?.ownerId), t?.ownerId || "");
    options("task-collaborators", state.people, "");
    options("task-dependencies", state.tasks.map(x => ({ id: x.id, name: `${x.name} · ${activityName(x.activityId)}` })), "");
    fill("task-form", t ? { ...t, dueAt: localTime(t.dueAt) } : { id: "", activityId: $("task-activity").value, ownerId: $("task-owner").value, dueAt: shifted(1), priority: "normal", dependencyIds: [], collaboratorIds: [] });
    $("task-form-error").textContent = "";
    showDialog("task-dialog");
  }
  function openMaterialForm(id = "") {
    fill("material-form", material(id) || { id: "", totalQuantity: 0, damagedQuantity: 0 });
    $("material-form-error").textContent = "";
    showDialog("material-dialog");
  }
  function openReservationForm(id = "") {
    const r = reservation(id);
    if (r && (borrowed(r) > 0 || r.status === "released")) throw new Error("已有借还记录或已释放的预约不能修改，请保留原记录。");
    options("reservation-activity", state.activities.filter(a => a.status !== "cancelled" && a.status !== "ended"), r?.activityId || "");
    options("reservation-material", state.materials.filter(m => m.active !== false), r?.materialId || "");
    options("reservation-person", state.people.filter(p => p.active !== false), r?.responsiblePersonId || "");
    fill("reservation-form", r || { id: "", activityId: $("reservation-activity").value, materialId: $("reservation-material").value, responsiblePersonId: $("reservation-person").value, startAt: shifted(1), endAt: shifted(1, 12), quantity: 1 });
    $("reservation-form-error").textContent = "";
    updateCapacity();
    showDialog("reservation-dialog");
  }
  function updateCapacity() {
    try {
      const values = formValues($("reservation-form"));
      const m = material(values.materialId);
      const available = capacity(values);
      $("reservation-capacity").textContent = `${m.name}：总量 ${m.totalQuantity}，损坏 ${m.damagedQuantity}，当前在库 ${onHand(m)}；所选时段还可预约 ${available} 件。结束时刻与下一预约开始时刻相同时不冲突；未归还物资持续占用容量。`;
    } catch (e) {
      $("reservation-capacity").textContent = e.message;
    }
  }
  function openLoan(id, action) {
    const r = reservation(id);
    if (!r) throw new Error("预约不存在。");
    const isReturn = action === "return";
    if (isReturn ? outstanding(r) < 1 : pending(r) < 1 || activity(r.activityId)?.status === "cancelled") throw new Error("当前记录不能执行该借还操作。");
    fill("loan-form", { reservationId: id, action, quantity: isReturn ? outstanding(r) : pending(r), damagedQuantity: 0 });
    $("loan-dialog-title").textContent = isReturn ? "分批归还登记" : "物资借出登记";
    $("loan-context").textContent = `${material(r.materialId).name} · ${activityName(r.activityId)}；责任人 ${personName(r.responsiblePersonId)}；预约 ${r.quantity}，已借 ${borrowed(r)}，已还 ${returned(r)}，未还 ${outstanding(r)}。`;
    $("loan-quantity").max = isReturn ? outstanding(r) : pending(r);
    $("return-damage-fields").hidden = !isReturn;
    $("return-damaged").disabled = !isReturn;
    $("return-damage-description").disabled = !isReturn;
    $("loan-form-error").textContent = "";
    showDialog("loan-dialog");
  }
  function openExpenseForm(id = "") {
    const e = state.expenses.find(x => x.id === id);
    options("expense-activity", state.activities, e?.activityId || "");
    fill("expense-form", e ? { ...e, estimated: money(e.estimatedCents), actual: money(e.actualCents) } : { id: "", activityId: $("expense-activity").value, category: "宣传", date: localDate(), estimated: "0.00", actual: "0.00" });
    $("expense-form-error").textContent = "";
    showDialog("expense-dialog");
  }
  function openPersonForm(id = "") {
    fill("person-form", person(id) || { id: "", role: "member" });
    $("person-form-error").textContent = "";
    showDialog("person-dialog");
  }
  function detail(title, html, actions = "") {
    $("detail-title").textContent = title;
    put("detail-content", html);
    put("detail-actions", actions);
    showDialog("detail-dialog");
  }
  function openActivity(id) {
    const a = activity(id);
    if (!a) throw new Error("活动不存在。");
    ui.detail = { type: "activity", id };
    detail(a.name, `${activityCard(a)}<h3>任务</h3>${state.tasks.filter(t => t.activityId === id).map(t => `<p>${button(t.name, "open-task", t.id)} ${badge(taskStatus(t))}</p>`).join("") || empty("暂无任务。")}<h3>物资预约与归还责任</h3>${state.reservations.filter(r => r.activityId === id).map(r => `<p>${button(material(r.materialId).name, "open-reservation", r.id)}：已借 ${borrowed(r)} / 已还 ${returned(r)} / 未还 ${outstanding(r)} ${badge(reservationStatus(r))}</p>`).join("") || empty("暂无预约。")}`,
      `${button("编辑活动", "edit-activity", id)}${["draft", "preparing", "ongoing", "ended", "cancelled"].filter(s => s !== a.status && a.status !== "cancelled").map(s => button(labels[s], "activity-status", id, `data-status="${s}"`)).join("")}${button("删除 / 保留关联", "delete-activity", id)}`);
  }
  function openTask(id) {
    const t = task(id);
    if (!t) throw new Error("任务不存在。");
    ui.detail = { type: "task", id };
    const b = blocked(t);
    const canAccept = activity(t.activityId)?.ownerId === state.settings.identityId;
    detail(t.name, `<p>活动：${escape(activityName(t.activityId))}</p><p>主要负责人：${escape(personName(t.ownerId))}</p><p>协作者：${escape(t.collaboratorIds.map(personName).join("、"))}</p><p>截止：${escape(fmt(t.dueAt))} · 优先级：${escape(labels[t.priority])}</p>${badge(taskStatus(t))}<h3>完成标准</h3><p>${escape(t.acceptanceCriteria)}</p><h3>依赖与阻塞</h3><p>${escape(t.dependencyIds.map(x => task(x)?.name).join("、") || "无前置任务")}</p>${b.length ? `<p class="notice">阻塞原因：${escape(b.map(x => x.name).join("、"))} 尚未验收通过。强行开始必须填写原因。</p>` : ""}<h3>修改要求与操作记录</h3>${t.records.map(r => `<article><p>${escape(fmt(r.at))} · ${escape(r.actorName)} · ${escape(r.action)}</p><p>${escape(r.reason || "无附加说明")}</p></article>`).join("") || empty("暂无验收或操作记录。")}`,
      `${button("编辑", "edit-task", id)}${["todo", "returned"].includes(t.status) ? button(b.length ? "强行开始" : "开始任务", b.length ? "task-force-start" : "task-start", id) : ""}${t.status === "in_progress" ? button("提交完成", "task-submit", id) : ""}${t.status === "submitted" && canAccept ? `${button("验收通过", "task-accept", id)}${button("填写修改要求并退回", "task-return", id)}` : ""}`);
  }
  function openReservation(id) {
    const r = reservation(id);
    if (!r) throw new Error("预约不存在。");
    ui.detail = { type: "reservation", id };
    detail(`${material(r.materialId).name} · 借还详情`, `<p>活动：${escape(activityName(r.activityId))}</p><p>使用开始：${escape(fmt(r.startAt))}</p><p>使用结束：${escape(fmt(r.endAt))}</p><p>责任人：${escape(personName(r.responsiblePersonId))}</p><p>预约 ${r.quantity} 件；已借 ${borrowed(r)}；已还 ${returned(r)}；未还 ${outstanding(r)}；已释放 ${r.releasedQuantity || 0}。</p>${badge(reservationStatus(r))}${activity(r.activityId)?.status === "cancelled" && outstanding(r) ? '<p class="notice">活动已取消，已借物资的归还责任仍有效。</p>' : ""}<h3>借出记录</h3>${r.loans.map(l => `<p>${escape(fmt(l.at))}：借出 ${l.quantity} 件，登记人 ${escape(l.actorName || personName(l.actorId))}</p>`).join("") || empty("尚未借出。")}<h3>分批归还记录</h3>${r.returns.map(x => `<article><p>${escape(fmt(x.at))}：归还 ${x.quantity} 件，其中损坏 ${x.damagedQuantity} 件；登记人 ${escape(x.actorName || personName(x.actorId))}</p><p>${escape(x.damageNotes)}</p></article>`).join("") || empty("暂无归还记录。")}`,
      `${pending(r) > 0 && activity(r.activityId)?.status !== "cancelled" ? button("借出", "borrow", id) : ""}${outstanding(r) > 0 ? button("分批归还", "return", id) : ""}${pending(r) > 0 ? button("释放尚未借出的预约", "release-reservation", id) : ""}`);
  }
  function taskAction(id, action) {
    const t = task(id);
    if (!t) throw new Error("任务不存在。");
    const required = ["task-force-start", "task-return"].includes(action);
    fill("task-action-form", { taskId: id, action, reason: "" });
    const title = { "task-force-start": "强行开始任务", "task-start": "开始任务", "task-submit": "提交完成", "task-accept": "验收通过", "task-return": "退回修改" }[action];
    $("task-action-title").textContent = title;
    $("task-action-context").textContent = `${t.name}；${blocked(t).length ? `前置未验收：${blocked(t).map(x => x.name).join("、")}` : "没有未验收的前置任务"}。${required ? "必须填写原因或修改要求。" : "可填写操作说明。"}`;
    $("task-action-reason-label").textContent = action === "task-return" ? "修改要求（必填）" : required ? "强行开始原因（必填）" : "操作说明";
    $("task-action-reason").required = required;
    $("task-action-error").textContent = "";
    showDialog("task-action-dialog");
  }
  function confirmAction(title, message, fn, related = "") {
    ui.confirm = fn;
    $("confirm-title").textContent = title;
    $("confirm-message").textContent = message;
    $("confirm-related-records").textContent = related;
    $("confirm-related-records").hidden = !related;
    $("confirm-error").textContent = "";
    showDialog("confirm-dialog");
  }
  function references(type, id) {
    if (type === "activity") return state.tasks.some(t => t.activityId === id) || state.reservations.some(r => r.activityId === id) || state.expenses.some(e => e.activityId === id) || state.audit.some(a => a.activityId === id);
    if (type === "material") return state.reservations.some(r => r.materialId === id);
    return state.activities.some(a => a.ownerId === id) || state.tasks.some(t => t.ownerId === id || t.collaboratorIds.includes(id) || t.records.some(r => r.actorId === id)) || state.reservations.some(r => r.responsiblePersonId === id || [...r.loans, ...r.returns].some(x => x.actorId === id)) || state.expenses.some(e => e.personId === id) || state.audit.some(a => a.actorId === id);
  }
  function deleteEntity(type, id) {
    const linked = references(type, id);
    confirmAction("删除与关联保护", linked ? "该对象存在关联数据，将保留全部记录。活动转为已取消，人员或物资转为停用。" : "确认删除此记录？", () => transact(s => {
      if (type === "activity") {
        if (linked) cancelActivity(s, id);
        else {
          const name = activity(id, s).name;
          s.activities = s.activities.filter(a => a.id !== id);
          log(s, "activity-delete", "", `删除无关联活动：${name}`);
        }
      } else {
        const key = type === "person" ? "people" : "materials";
        const item = s[key].find(x => x.id === id);
        if (!item) throw new Error("记录不存在。");
        if (type === "person" && id === s.settings.identityId) throw new Error("请先切换到其他启用身份，再删除或停用当前身份。");
        if (linked) item.active = false;
        else s[key] = s[key].filter(x => x.id !== id);
        log(s, `${type}-delete`, "", `${linked ? "保留关联并停用" : "删除"}：${item.name}`);
      }
    }), linked ? "保护关联：任务、历史、借还及操作记录仍可查询。" : "");
  }

  function installForms() {
    $("activity-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget), intent = e.submitter?.value || "save";
        period(v.startAt, v.endAt);
        const old = activity(v.id), id = v.id || uid("activity");
        const data = { id, name: v.name.trim(), ownerId: v.ownerId, startAt: v.startAt, endAt: v.endAt, location: v.location.trim(), expectedAttendees: integer(v.expectedAttendees), description: v.description.trim(), budgetCents: cents(v.budget), status: old?.status || "draft", updatedAt: now() };
        if (!data.name || !data.location || !person(v.ownerId)) throw new Error("请填写活动名称、地点及有效负责人。");
        if (intent === "draft") data.status = "draft";
        if (intent === "publish") {
          if (old?.status === "cancelled") throw new Error("已取消活动不能重新发布，请新建活动。");
          data.status = "preparing";
        }
        transact(s => {
          const index = s.activities.findIndex(a => a.id === id);
          if (index < 0) s.activities.push(data);
          else s.activities[index] = data;
          log(s, "activity-update", id, old ? `修改活动：${JSON.stringify(old)} → ${JSON.stringify(data)}` : `新建活动：${JSON.stringify(data)}`);
        });
        closeDialog("activity-dialog");
      }, "activity-form-error");
    });
    $("task-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const f = e.currentTarget, v = formValues(f), old = task(v.id), id = v.id || uid("task");
        const data = { id, name: v.name.trim(), activityId: v.activityId, ownerId: v.ownerId, collaboratorIds: [...f.elements.collaboratorIds.selectedOptions].map(x => x.value), dependencyIds: [...f.elements.dependencyIds.selectedOptions].map(x => x.value), dueAt: v.dueAt, priority: v.priority, acceptanceCriteria: v.acceptanceCriteria.trim(), status: old?.status || "todo", records: old?.records || [], updatedAt: now() };
        if (!data.name || !data.acceptanceCriteria || !Number.isFinite(Date.parse(data.dueAt)) || !activity(data.activityId) || !person(data.ownerId)) throw new Error("请完整填写任务、负责人、截止时间和完成标准。");
        if (activity(data.activityId).status === "cancelled") throw new Error("不能向已取消活动分配任务。");
        const tasks = state.tasks.filter(t => t.id !== id).concat(data);
        dependencyCheck(tasks);
        transact(s => {
          s.tasks = tasks;
          log(s, "task-update", data.activityId, `保存任务：${JSON.stringify(data)}`);
        });
        closeDialog("task-dialog");
      }, "task-form-error");
    });
    $("task-action-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget), reason = v.reason.trim();
        transact(s => {
          const t = task(v.taskId, s), a = activity(t?.activityId, s);
          if (!t || !a) throw new Error("任务或活动不存在。");
          if (a.status === "cancelled") throw new Error("活动已取消，保留任务记录，不再推进任务状态。");
          if (["task-force-start", "task-return"].includes(v.action) && !reason) throw new Error("必须填写强行开始原因或修改要求。");
          if (["task-start", "task-force-start"].includes(v.action)) {
            if (!["todo", "returned"].includes(t.status)) throw new Error("当前任务状态不能开始。");
            if (v.action === "task-start" && blocked(t, s).length) throw new Error("任务被前置依赖阻塞，请填写原因后强行开始。");
            t.status = "in_progress";
          } else if (v.action === "task-submit") {
            if (t.status !== "in_progress") throw new Error("仅进行中的任务可以提交验收。");
            t.status = "submitted";
          } else if (["task-accept", "task-return"].includes(v.action)) {
            if (a.ownerId !== s.settings.identityId) throw new Error("请切换为本活动负责人进行验收。演示身份不是真实登录权限。");
            if (t.status !== "submitted") throw new Error("仅待验收任务可以验收或退回。");
            t.status = v.action === "task-accept" ? "accepted" : "returned";
          } else throw new Error("不支持的任务操作。");
          const p = person(s.settings.identityId, s);
          t.records.push({ id: uid("record"), at: now(), actorId: p.id, actorName: p.name, action: v.action, reason });
          t.updatedAt = now();
          log(s, v.action, t.activityId, `任务“${t.name}”：${v.action}；${reason || "无附加说明"}`);
        });
        closeDialog("task-action-dialog");
        openTask(v.taskId);
      }, "task-action-error");
    });
    $("material-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget), old = material(v.id);
        const data = { ...(old || {}), id: v.id || uid("material"), name: v.name.trim(), totalQuantity: integer(v.totalQuantity), damagedQuantity: integer(v.damagedQuantity), location: v.location.trim(), damageNotes: v.damageNotes.trim() };
        if (!data.name || !data.location) throw new Error("请填写物资名称和存放位置。");
        if (data.damagedQuantity > data.totalQuantity) throw new Error("损坏数量不能超过总数量。");
        if (data.damagedQuantity && !data.damageNotes) throw new Error("存在损坏物资时必须填写损坏情况。");
        const historicalDamaged = state.reservations.filter(r => r.materialId === data.id).reduce((n, r) => n + sum(r.returns, "damagedQuantity"), 0);
        if (data.damagedQuantity < historicalDamaged) throw new Error("不能抹除已登记的归还损坏数量；本轮不包含维修核销流程。");
        transact(s => {
          const index = s.materials.findIndex(m => m.id === data.id);
          if (index < 0) s.materials.push(data);
          else s.materials[index] = data;
          if (!old || data.totalQuantity !== old.totalQuantity || data.damagedQuantity !== old.damagedQuantity) assertMaterialCapacity(data.id, s);
          log(s, "material-update", "", `物资信息：${JSON.stringify(old || null)} → ${JSON.stringify(data)}`);
          if (old && data.damagedQuantity !== old.damagedQuantity) log(s, "material-damage", "", `${data.name} 损坏数量 ${old.damagedQuantity} → ${data.damagedQuantity}；${data.damageNotes}`);
        });
        closeDialog("material-dialog");
      }, "material-form-error");
    });
    $("reservation-form").addEventListener("input", updateCapacity);
    $("reservation-form").addEventListener("change", updateCapacity);
    $("reservation-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget);
        transact(s => {
          const a = activity(v.activityId, s), old = reservation(v.id, s);
          if (!a || ["ended", "cancelled"].includes(a.status)) throw new Error("只能为未结束且未取消的活动预约物资。");
          if (!person(v.responsiblePersonId, s) || person(v.responsiblePersonId, s).active === false) throw new Error("请选择启用的借还责任人。");
          if (old && (borrowed(old) || old.status === "released")) throw new Error("已有借还记录或已释放预约不可修改。");
          const data = { id: v.id || uid("reservation"), activityId: v.activityId, materialId: v.materialId, responsiblePersonId: v.responsiblePersonId, startAt: v.startAt, endAt: v.endAt, quantity: integer(v.quantity, 1), status: "reserved", loans: [], returns: [] };
          const available = capacity(data, s);
          if (data.quantity > available) throw new Error(`预约容量不足：所选时段最多还可预约 ${available} 件，申请 ${data.quantity} 件。`);
          if (old) s.reservations[s.reservations.findIndex(r => r.id === old.id)] = data;
          else s.reservations.push(data);
          log(s, "reservation-update", data.activityId, `${old ? "修改" : "新建"}预约：${JSON.stringify(data)}`);
        });
        closeDialog("reservation-dialog");
      }, "reservation-form-error");
    });
    $("loan-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget);
        transact(s => {
          const r = reservation(v.reservationId, s);
          if (!r) throw new Error("预约不存在。");
          const m = material(r.materialId, s), p = person(s.settings.identityId, s);
          const quantity = integer(v.quantity, 1);
          if (v.action === "borrow") {
            if (activity(r.activityId, s).status === "cancelled" || r.status === "released") throw new Error("已取消活动或已释放预约不能借出。");
            if (quantity > pending(r)) throw new Error("本次借出不能超过尚未借出的预约数量。");
            if (quantity > onHand(m, s)) throw new Error(`当前在库完好数量只有 ${onHand(m, s)} 件，不能借出。`);
            r.loans.push({ id: uid("loan"), quantity, at: now(), actorId: p.id, actorName: p.name });
            assertMaterialCapacity(m.id, s);
            r.status = "borrowed";
            log(s, "material-borrow", r.activityId, `${m.name} 借出 ${quantity} 件；责任人 ${person(r.responsiblePersonId, s).name}；未还 ${outstanding(r)} 件。`);
          } else if (v.action === "return") {
            if (quantity > outstanding(r)) throw new Error("本次归还不能超过未归还数量。");
            const damagedQuantity = integer(v.damagedQuantity || 0);
            const notes = (v.damageNotes || "").trim();
            if (damagedQuantity > quantity) throw new Error("本次损坏数量不能超过本次归还数量。");
            if (damagedQuantity && !notes) throw new Error("请填写归还损坏情况。");
            r.returns.push({ id: uid("return"), quantity, damagedQuantity, damageNotes: notes, at: now(), actorId: p.id, actorName: p.name });
            m.damagedQuantity += damagedQuantity;
            if (m.damagedQuantity > m.totalQuantity) throw new Error("损坏数量异常，操作未保存。");
            if (damagedQuantity) {
              m.damageNotes = [m.damageNotes, `${fmt(now())} ${activity(r.activityId, s).name}归还损坏 ${damagedQuantity} 件：${notes}`].filter(Boolean).join("\n");
              log(s, "material-damage", r.activityId, `${m.name} 归还损坏 ${damagedQuantity} 件；${notes}；损坏物资已排除出可预约容量。`);
            }
            if (r.status !== "released") r.status = outstanding(r) ? "borrowed" : pending(r) ? "reserved" : "returned";
            log(s, "material-return", r.activityId, `${m.name} 本次归还 ${quantity} 件，其中损坏 ${damagedQuantity}；累计归还 ${returned(r)}，未还 ${outstanding(r)}；${notes}`);
          } else throw new Error("未知借还操作。");
        }, "借还登记已保存");
        closeDialog("loan-dialog");
        openReservation(v.reservationId);
      }, "loan-form-error");
    });
    $("expense-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget);
        if (!activity(v.activityId) || !v.name.trim() || !/^\d{4}-\d{2}-\d{2}$/.test(v.date)) throw new Error("请填写活动、支出项目和日期。");
        const data = { id: v.id || uid("expense"), activityId: v.activityId, category: v.category, name: v.name.trim(), estimatedCents: cents(v.estimated), actualCents: cents(v.actual), date: v.date, notes: v.notes.trim(), personId: state.settings.identityId };
        transact(s => {
          const i = s.expenses.findIndex(x => x.id === data.id);
          if (i < 0) s.expenses.push(data);
          else s.expenses[i] = data;
          log(s, "expense-update", data.activityId, `登记支出：${JSON.stringify(data)}`);
        });
        closeDialog("expense-dialog");
      }, "expense-form-error");
    });
    $("person-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget);
        if (!v.name.trim()) throw new Error("姓名不能为空。");
        transact(s => {
          const old = person(v.id, s), data = { ...(old || {}), id: v.id || uid("person"), name: v.name.trim(), role: v.role, contact: v.contact.trim(), active: old?.active !== false };
          const index = s.people.findIndex(p => p.id === data.id);
          if (index < 0) s.people.push(data);
          else s.people[index] = data;
          log(s, "person-update", "", `保存人员：${JSON.stringify(data)}`);
        });
        closeDialog("person-dialog");
      }, "person-form-error");
    });
    $("confirm-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        if (ui.confirm) ui.confirm();
        ui.confirm = null;
        closeDialog("confirm-dialog");
        if ($("detail-dialog").open) closeDialog("detail-dialog");
      }, "confirm-error");
    });
    $("search-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget);
        if (v.dateFrom && v.dateTo && v.dateFrom > v.dateTo) throw new Error("检索结束日期不能早于开始日期。");
        ui.search = v;
        ui.pages.search = 1;
        renderSearch();
      });
    });
    $("search-form").addEventListener("reset", () => {
      ui.search = null;
      renderSearch();
    });
    $("audit-filter-form").addEventListener("submit", e => {
      e.preventDefault();
      ui.audit = formValues(e.currentTarget);
      ui.pages.audit = 1;
      renderAudit();
    });
    $("audit-filter-form").addEventListener("reset", () => {
      ui.audit = {};
      ui.pages.audit = 1;
      renderAudit();
    });
    $("budget-policy-form").addEventListener("submit", e => {
      e.preventDefault();
      safe(() => {
        const v = formValues(e.currentTarget), percent = integer(v.warningPercent, 1);
        if (percent > 100 || !v.confirmed || !["actual", "estimated"].includes(v.warningBasis)) throw new Error("请确认 1–100% 阈值及有效口径。");
        transact(s => {
          Object.assign(s.settings, { warningPercent: percent, warningBasis: v.warningBasis, confirmed: true });
          log(s, "budget-policy", "", `确认预算预警：${percent}%，口径 ${v.warningBasis}。`);
        });
      });
    });
  }

  function validateData(data) {
    const fail = message => { throw new Error(`备份格式检查失败：${message}`); };
    if (!data || typeof data !== "object" || Array.isArray(data) || data.schemaVersion !== 1) fail("不支持的版本或根对象。");
    const keys = ["people", "activities", "tasks", "materials", "reservations", "expenses", "audit"];
    const maps = {};
    for (const key of keys) {
      if (!Array.isArray(data[key])) fail(`${key} 必须为数组。`);
      maps[key] = new Map();
      for (const x of data[key]) {
        if (!x || typeof x !== "object" || typeof x.id !== "string" || !x.id || maps[key].has(x.id)) fail(`${key} 含无效或重复 ID。`);
        maps[key].set(x.id, x);
      }
    }
    const text = (x, key, max = 10000) => {
      if (typeof x[key] !== "string" || x[key].length > max) fail(`${x.id} 的 ${key} 无效。`);
    };
    const num = (x, key, min = 0) => {
      if (!Number.isSafeInteger(x[key]) || x[key] < min) fail(`${x.id} 的 ${key} 必须为有效整数。`);
    };
    const ref = (key, id) => { if (!maps[key].has(id)) fail(`缺少 ${key} 关联记录 ${id}。`); };
    const date = (x, key) => {
      if (typeof x[key] !== "string" || !Number.isFinite(Date.parse(x[key]))) fail(`${x.id} 的 ${key} 时间无效。`);
    };
    const enumValue = (x, key, values) => { if (!values.includes(x[key])) fail(`${x.id} 的 ${key} 无效。`); };
    for (const p of data.people) {
      text(p, "name", 80); text(p, "contact", 200);
      if (!p.name.trim()) fail("人员姓名不能为空。");
      enumValue(p, "role", ["member", "organizer", "material-admin"]);
      if (p.active !== undefined && typeof p.active !== "boolean") fail("人员启用标记无效。");
    }
    for (const a of data.activities) {
      for (const key of ["name", "location", "description"]) text(a, key);
      ref("people", a.ownerId);
      date(a, "startAt"); date(a, "endAt"); date(a, "updatedAt");
      if (Date.parse(a.startAt) >= Date.parse(a.endAt)) fail("活动时间顺序无效。");
      num(a, "expectedAttendees"); num(a, "budgetCents");
      enumValue(a, "status", ["draft", "preparing", "ongoing", "ended", "cancelled"]);
    }
    for (const t of data.tasks) {
      text(t, "name"); text(t, "acceptanceCriteria");
      ref("activities", t.activityId); ref("people", t.ownerId);
      date(t, "dueAt"); date(t, "updatedAt");
      enumValue(t, "priority", ["normal", "high", "urgent"]);
      enumValue(t, "status", ["todo", "in_progress", "submitted", "returned", "accepted"]);
      if (!Array.isArray(t.collaboratorIds) || !Array.isArray(t.dependencyIds) || !Array.isArray(t.records)) fail("任务关联与记录必须为数组。");
      t.collaboratorIds.forEach(id => ref("people", id));
      t.dependencyIds.forEach(id => ref("tasks", id));
      for (const r of t.records) {
        date(r, "at"); ref("people", r.actorId);
        text(r, "actorName"); text(r, "action"); text(r, "reason");
      }
    }
    dependencyCheck(data.tasks);
    for (const m of data.materials) {
      text(m, "name"); text(m, "location"); text(m, "damageNotes");
      num(m, "totalQuantity"); num(m, "damagedQuantity");
      if (m.damagedQuantity > m.totalQuantity) fail("损坏数量超过总量。");
      if (m.active !== undefined && typeof m.active !== "boolean") fail("物资启用标记无效。");
    }
    const transactionIds = new Set();
    for (const r of data.reservations) {
      ref("activities", r.activityId); ref("materials", r.materialId); ref("people", r.responsiblePersonId);
      num(r, "quantity", 1); date(r, "startAt"); date(r, "endAt");
      if (Date.parse(r.startAt) >= Date.parse(r.endAt)) fail("预约时间顺序无效。");
      enumValue(r, "status", ["reserved", "borrowed", "returned", "released"]);
      if (!Array.isArray(r.loans) || !Array.isArray(r.returns)) fail("借还明细必须为数组。");
      for (const entry of [...r.loans, ...r.returns]) {
        if (!entry || typeof entry.id !== "string" || !entry.id || transactionIds.has(entry.id)) fail("借还记录 ID 无效或重复。");
        transactionIds.add(entry.id);
        num(entry, "quantity", 1); date(entry, "at"); ref("people", entry.actorId);
      }
      for (const entry of r.returns) {
        num(entry, "damagedQuantity"); text(entry, "damageNotes");
        if (entry.damagedQuantity > entry.quantity || (entry.damagedQuantity && !entry.damageNotes.trim())) fail("归还损坏明细无效。");
      }
      if (borrowed(r) > r.quantity || returned(r) > borrowed(r)) fail("累计借还数量不一致。");
      if (r.releasedQuantity !== undefined) {
        num(r, "releasedQuantity");
        if (r.releasedQuantity > r.quantity - borrowed(r)) fail("释放数量超过未借数量。");
      }
      if (activity(r.activityId, data).status === "cancelled" && pending(r) > 0) fail("已取消活动仍包含未释放预约。");
    }
    for (const m of data.materials) {
      if (onHand(m, data) < 0) fail(`${m.name} 的在库数量为负。`);
      const damaged = data.reservations.filter(r => r.materialId === m.id).reduce((n, r) => n + sum(r.returns, "damagedQuantity"), 0);
      if (damaged > m.damagedQuantity) fail("物资损坏总数小于归还损坏记录。");
    }
    for (const e of data.expenses) {
      ref("activities", e.activityId); ref("people", e.personId);
      text(e, "name"); text(e, "notes"); date(e, "date");
      enumValue(e, "category", ["宣传", "场地", "物资", "餐饮", "其他"]);
      num(e, "estimatedCents"); num(e, "actualCents");
    }
    for (const a of data.audit) {
      date(a, "at"); text(a, "actorName"); text(a, "action"); text(a, "content", 100000);
      if (a.actorId) ref("people", a.actorId);
      if (a.activityId) ref("activities", a.activityId);
    }
    const settings = data.settings;
    if (!settings || typeof settings !== "object") fail("缺少设置。");
    ref("people", settings.identityId);
    if (person(settings.identityId, data).active === false) fail("当前身份已停用。");
    if (!["light", "dark"].includes(settings.theme) || !["actual", "estimated"].includes(settings.warningBasis) || !Number.isInteger(settings.warningPercent) || settings.warningPercent < 1 || settings.warningPercent > 100 || typeof settings.confirmed !== "boolean") fail("设置字段无效。");
    return data;
  }
  function importedCandidate(mode) {
    if (!ui.pendingImport) throw new Error("请先选择并校验备份文件。");
    if (mode === "replace") return clone(ui.pendingImport);
    const combined = clone(state);
    for (const key of ["people", "activities", "tasks", "materials", "reservations", "expenses", "audit"]) {
      const map = new Map(combined[key].map(x => [x.id, x]));
      ui.pendingImport[key].forEach(x => map.set(x.id, clone(x)));
      combined[key] = [...map.values()];
    }
    combined.settings = clone(ui.pendingImport.settings);
    return combined;
  }
  function importWarnings(data) {
    const conflicts = [];
    for (const r of data.reservations) {
      if (pending(r) && peakBetween(r.materialId, r.startAt, r.endAt, data) > good(material(r.materialId, data))) conflicts.push(r.id);
    }
    return conflicts.length ? `注意：备份保留 ${conflicts.length} 条历史容量冲突预约，恢复后会在风险区域列出；新增预约仍严格校验容量。` : "预约容量检查未发现历史冲突。";
  }
  async function previewImport(file) {
    ui.pendingImport = null;
    $("import-preview").hidden = true;
    $("import-apply").disabled = true;
    $("import-confirm").checked = false;
    if (!file) return;
    try {
      if (file.size > 20 * 1024 * 1024) throw new Error("备份文件超过 20 MB，请使用较小的备份文件。");
      const parsed = JSON.parse(await file.text());
      validateData(parsed);
      ui.pendingImport = clone(parsed);
      let conflicts = 0;
      for (const key of ["people", "activities", "tasks", "materials", "reservations", "expenses", "audit"]) {
        const ids = new Set(state[key].map(x => x.id));
        conflicts += parsed[key].filter(x => ids.has(x.id)).length;
      }
      put("import-record-counts", counts(parsed));
      $("import-validation-status").textContent = "格式、字段及跨实体关联检查通过；尚未写入任何数据。";
      $("import-conflicts").textContent = `存在 ${conflicts} 个同 ID 记录。合并保留现有独有记录，同 ID 以备份为准，设置使用备份值；替换将完整覆盖当前数据。写入前重新校验全部关联与库存账目。${importWarnings(parsed)}`;
      $("import-preview").hidden = false;
    } catch (e) {
      $("import-validation-status").textContent = `导入未执行：${e.message}`;
    }
  }
  function exportData() {
    const blob = new Blob([JSON.stringify(state, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob), a = document.createElement("a");
    a.href = url;
    a.download = `校园活动备份-${localDate()}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("已生成包含全部业务数据的 JSON 备份。");
  }
  function releaseReservation(id) {
    const r = reservation(id);
    if (!r || !pending(r)) throw new Error("没有尚未借出的预约数量。");
    confirmAction("释放预约", "仅释放尚未借出的数量，已借未还物资继续保留责任及归还入口。", () => transact(s => {
      const item = reservation(id, s), n = pending(item);
      item.status = "released";
      item.releasedQuantity = (item.releasedQuantity || 0) + n;
      item.releasedAt = now();
      log(s, "reservation-release", item.activityId, `${material(item.materialId, s).name} 释放未借 ${n} 件；未还 ${outstanding(item)} 件。`);
    }));
  }
  function handleAction(action, id, node) {
    const actions = {
      "create-activity": () => openActivityForm(),
      "edit-activity": () => openActivityForm(id),
      "open-activity": () => openActivity(id),
      "create-task": () => openTaskForm(),
      "edit-task": () => openTaskForm(id),
      "open-task": () => openTask(id),
      "create-material": () => openMaterialForm(),
      "edit-material": () => openMaterialForm(id),
      "create-reservation": () => openReservationForm(),
      "edit-reservation": () => openReservationForm(id),
      "open-reservation": () => openReservation(id),
      borrow: () => openLoan(id, "borrow"),
      return: () => openLoan(id, "return"),
      "release-reservation": () => releaseReservation(id),
      "create-expense": () => openExpenseForm(),
      "edit-expense": () => openExpenseForm(id),
      "create-person": () => openPersonForm(),
      "edit-person": () => openPersonForm(id),
      "delete-person": () => deleteEntity("person", id),
      "delete-material": () => deleteEntity("material", id),
      "delete-activity": () => deleteEntity("activity", id),
      "delete-expense": () => confirmAction("删除支出", "确认删除该支出？操作记录会保留。", () => transact(s => {
        const item = s.expenses.find(x => x.id === id);
        if (!item) throw new Error("支出不存在。");
        s.expenses = s.expenses.filter(x => x.id !== id);
        log(s, "expense-delete", item.activityId, `删除支出：${JSON.stringify(item)}`);
      })),
      "toggle-theme": () => transact(s => { s.settings.theme = s.settings.theme === "light" ? "dark" : "light"; }),
      "open-role-home": () => {
        const role = person(state.settings.identityId)?.role;
        if (role === "material-admin") navigate("materials");
        else if (role === "organizer") {
          navigate("activities");
          const own = state.activities.filter(a => a.ownerId === state.settings.identityId);
          put("activity-list", own.map(activityCard).join("") || empty("当前身份没有负责的活动。"));
          put("activity-pagination", "");
          $("activity-list-summary").textContent = `我负责的活动：${own.length} 个。`;
        } else {
          $("task-scope-filter").value = "mine";
          navigate("tasks");
          renderTasks();
        }
      },
      "activity-status": () => {
        const status = node.dataset.status;
        if (!["draft", "preparing", "ongoing", "ended", "cancelled"].includes(status)) throw new Error("活动状态无效。");
        confirmAction("变更活动状态", status === "cancelled" ? "取消活动会释放所有尚未借出的预约，并保留已借物资的归还责任和历史资料。" : `确认将活动状态改为“${labels[status]}”？`, () => transact(s => {
          if (status === "cancelled") cancelActivity(s, id);
          else {
            const a = activity(id, s);
            if (!a || a.status === "cancelled") throw new Error("已取消活动保留历史，请新建活动。");
            a.status = status;
            a.updatedAt = now();
            log(s, "activity-status", id, `活动状态变更为 ${labels[status]}`);
          }
        }));
      },
      page: () => { ui.pages[id] = Number(node.dataset.page); render(); },
      "calendar-prev": () => { ui.month = new Date(ui.month.getFullYear(), ui.month.getMonth() - 1, 1); renderCalendar(); },
      "calendar-next": () => { ui.month = new Date(ui.month.getFullYear(), ui.month.getMonth() + 1, 1); renderCalendar(); },
      "calendar-today": () => { ui.month = new Date(new Date().getFullYear(), new Date().getMonth(), 1); ui.day = localDate(); renderCalendar(); },
      "calendar-day": () => { ui.day = id; renderCalendar(); },
      "export-data": exportData,
      "cancel-import": () => {
        ui.pendingImport = null;
        $("import-preview").hidden = true;
        $("import-file").value = "";
        $("import-validation-status").textContent = "已取消，当前数据未改变。";
        $("import-confirm").checked = false;
        $("import-apply").disabled = true;
      },
      "apply-import": () => {
        if (!$("import-confirm").checked) throw new Error("请先核对并确认导入方式和记录数量。");
        const mode = document.querySelector('[name="importMode"]:checked')?.value;
        if (!["merge", "replace"].includes(mode)) throw new Error("请选择有效导入方式。");
        const candidate = importedCandidate(mode);
        validateData(candidate);
        log(candidate, "data-import", "", `${mode === "merge" ? "合并" : "替换"}恢复全部数据。${importWarnings(candidate)}`);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(candidate));
        state = candidate;
        ui.pendingImport = null;
        ui.search = null;
        ui.audit = {};
        ui.pages = {};
        $("import-preview").hidden = true;
        $("import-file").value = "";
        $("import-confirm").checked = false;
        $("import-apply").disabled = true;
        $("import-validation-status").textContent = "已重新校验并完成恢复。";
        render();
        toast("数据恢复完成。");
      }
    };
    if (action.startsWith("task-") && ["task-force-start", "task-start", "task-submit", "task-accept", "task-return"].includes(action)) taskAction(id, action);
    else actions[action]?.();
  }
  function installEvents() {
    document.addEventListener("click", e => {
      const close = e.target.closest("[data-close-dialog]");
      if (close) {
        close.closest("dialog")?.close();
        return;
      }
      const view = e.target.closest("[data-view]");
      if (view) {
        navigate(view.dataset.view);
        if (view.dataset.taskFilter) {
          $("task-scope-filter").value = view.dataset.taskFilter;
          renderTasks();
        }
        return;
      }
      const node = e.target.closest("button[data-action]");
      if (node) safe(() => handleAction(node.dataset.action, node.dataset.id || "", node));
    });
    document.addEventListener("change", e => {
      const el = e.target;
      safe(() => {
        if (el.id === "identity-select") {
          transact(s => {
            const p = person(el.value, s);
            if (!p || p.active === false) throw new Error("请选择启用身份。");
            s.settings.identityId = p.id;
          }, "演示身份已切换；不是真实登录权限。");
        } else if (el.id === "import-file") previewImport(el.files[0]);
        else if (el.id === "import-confirm") $("import-apply").disabled = !el.checked || !ui.pendingImport;
        else if (el.name === "importMode") {
          $("import-confirm").checked = false;
          $("import-apply").disabled = true;
        } else if (el.id === "calendar-month" && /^\d{4}-\d{2}$/.test(el.value)) {
          const [y, m] = el.value.split("-").map(Number);
          ui.month = new Date(y, m - 1, 1);
          renderCalendar();
        } else if (el.name === "calendarType" || el.id === "calendar-activity-filter") renderCalendar();
        else if (el.dataset.paginationSize) {
          ui.pages[el.dataset.paginationSize] = 1;
          render();
        } else if (["activity-status-filter", "activity-sort"].includes(el.id)) {
          ui.pages.activities = 1;
          renderActivities();
        } else if (["task-activity-filter", "task-scope-filter", "task-sort"].includes(el.id)) {
          ui.pages.tasks = 1;
          renderTasks();
        } else if (["reservation-activity-filter", "reservation-status-filter"].includes(el.id)) {
          ui.pages.reservations = 1;
          renderMaterials();
        } else if (el.id === "risk-type") renderDashboard();
        else if (el.id === "expense-activity-filter") renderBudgets();
      });
    });
    window.addEventListener("storage", e => {
      if (e.key === STORAGE_KEY) {
        error("其他窗口修改了本机数据。请先记录尚未保存的表单内容，然后刷新页面读取最新数据。");
      }
    });
    window.addEventListener("error", e => {
      if ($("app-error")) error(`页面发生错误：${e.message}。已保存数据仍保留，可刷新后重试。`);
    });
  }
  function init() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw !== null) {
        state = validateData(JSON.parse(raw));
      } else {
        state = seed();
        validateData(state);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      }
    } catch (e) {
      storageBroken = true;
      error(`无法读取或保存本机数据：${e.message}。未覆盖原有存储；当前使用临时演示数据。请保留原备份并检查浏览器存储设置。`);
      state = seed();
    }
    installForms();
    installEvents();
    render();
    navigate("dashboard");
    $("save-status").textContent = storageBroken ? "存储异常：当前演示数据尚未保存" : "本机数据已读取";
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();