/* ============================================================
   框架渲染器（SKELETON RENDERER）
   职责边界：只把 data.js 的占位数据渲染进 index.html 的挂载点。
   ------------------------------------------------------------
   不包含：事件绑定、增删改查、localStorage、任何业务操作。
   后续挂功能时：新增逻辑放在独立模块（如 features/*.js），
   由那里绑定事件；本文件只负责"把数据画出来"，保持骨架稳定。
   ============================================================ */
(function () {
  "use strict";

  var D = window.FRAMEWORK_DATA || {};
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };
  var fill = function (name, html) {
    var el = document.querySelector('[data-slot="' + name + '"]');
    if (el) el.innerHTML = html;
  };

  // 顶栏
  fill("brand-name", esc(D.brand && D.brand.name));
  fill("brand-sub", esc(D.brand && D.brand.sub));
  fill("avatar", esc(D.avatar));

  // 左侧导航
  fill("rail", function () {
    var items = (D.nav || []).map(function (n) {
      return '<button class="nav-item' + (n.active ? " active" : "") + '" type="button">' +
        '<svg class="ico"><use href="#' + esc(n.icon) + '"/></svg>' +
        '<span>' + esc(n.label) + '</span>' +
        (n.count != null ? '<span class="count">' + esc(n.count) + "</span>" : "") + "</button>";
    }).join("");
    return '<div class="nav-label rail-label">工作区</div><nav class="nav">' + items + "</nav>" +
      '<div class="rail-divider"></div><div class="nav-label rail-label">工具</div>' +
      '<div class="rail-tools">' +
      '<button class="nav-item" type="button"><svg class="ico"><use href="#i-download"/></svg><span>导出数据</span></button>' +
      '<button class="nav-item" type="button"><svg class="ico"><use href="#i-upload"/></svg><span>导入数据</span></button>' +
      "</div>";
  }());

  // 标题区
  fill("hero", function () {
    var h = D.hero || {};
    return "<div><h1>" + esc(h.title) + "</h1><p>" + esc(h.subtitle) + "</p></div>" +
      '<button class="btn btn-primary" type="button"><svg class="ico"><use href="#i-plus"/></svg>' + esc(h.action) + "</button>";
  }());

  // 统计块
  fill("stats", (D.stats || []).map(function (s) {
    var h = '<div class="stat' + (s.kind === "ok" ? " stat-ok" : "") + '">' +
      '<div class="stat-label">' + esc(s.label) + "</div>" +
      '<div class="stat-value">' + esc(s.value) + "</div>" +
      (s.progress ? '<div class="progress"><i></i></div>' : "") +
      (s.hint ? '<div class="stat-hint">' + esc(s.hint) + "</div>" : "") + "</div>";
    return h;
  }).join(""));

  // 内容区标题行
  fill("board-head", function () {
    var b = D.boardHead || {};
    return "<div><h2>" + esc(b.title) + "</h2><p>" + esc(b.subtitle) + "</p></div>" +
      '<div class="board-tools">' +
      '<span class="segmented"><span class="on">看板</span><span>列表</span></span>' +
      '<span class="select"><svg class="ico"><use href="#i-filter"/></svg>全部优先级<svg class="ico"><use href="#i-chevron"/></svg></span>' +
      "</div>";
  }());

  // 卡片
  fill("cards", (D.cards || []).map(function (c) {
    var p = c.pill || {};
    return '<article class="card' + (c.done ? " done" : "") + '">' +
      '<div class="card-top">' +
      '<span class="check' + (c.done ? " done" : "") + '"><svg class="ico"><use href="#i-check"/></svg></span>' +
      '<span class="card-title">' + esc(c.title) + "</span>" +
      (c.star ? '<span class="star on"><svg class="ico"><use href="#i-star"/></svg></span>' : "") +
      "</div>" +
      (c.desc ? '<p class="card-desc">' + esc(c.desc) + "</p>" : "") +
      '<div class="card-meta"><span class="pill ' + esc(p.tone) + '">' + esc(p.text) + "</span>" +
      (c.time ? '<span class="time">' + esc(c.time) + "</span>" : "") + "</div>" +
      '<div class="card-actions"><button class="btn btn-text" type="button">编辑</button>' +
      '<button class="btn btn-text" type="button">删除</button></div>' +
      "</article>";
  }).join(""));

  // 详情面板
  fill("detail", function () {
    var d = D.detail || {};
    var fields = (d.fields || []).map(function (f) {
      return '<div class="field"><label>' + esc(f.label) + "</label><input type=\"text\" value=\"" + esc(f.value) + '" readonly></div>';
    }).join("");
    var logs = (d.logs || []).map(function (l) {
      return '<div class="log-row"><span class="log-dot"></span><span class="t">' + esc(l.text) + '</span><span class="d">' + esc(l.time) + "</span></div>";
    }).join("");
    return "<h3>" + esc(d.title) + "</h3><p class=\"detail-sub\">" + esc(d.subtitle) + "</p>" +
      '<div class="detail-section-label">基本信息</div>' + fields +
      '<div class="detail-section-label">动态</div><div class="log-list">' + logs + "</div>" +
      '<div class="detail-foot"><button class="btn btn-secondary" type="button">关闭</button>' +
      '<button class="btn btn-primary" type="button">保存</button></div>';
  }());

  // 底部
  fill("footer", function () {
    var f = D.footer || {};
    return '<div class="footer-group"><span><span class="dot"></span>' + esc(f.storage) + "</span>" +
      "<span>项目 · 网页产品</span></div>" +
      '<div class="footer-group"><span>' + esc(f.version) + "</span></div>";
  }());

  // 组件基线
  fill("baseline", function () {
    var b = D.baseline || {};
    var buttons = '<section class="bpane"><h4>按钮 · 主 / 次 / 文字</h4><div class="bpane-row">' +
      '<button class="btn btn-primary" type="button">主按钮</button>' +
      '<button class="btn btn-secondary" type="button">次按钮</button>' +
      '<button class="btn btn-text" type="button">文字按钮</button></div>' +
      '<h4 style="margin-top:18px">下拉 / 搜索框</h4><div class="bpane-row">' +
      '<span class="select">全部<svg class="ico"><use href="#i-chevron"/></svg></span>' +
      '<span class="search-sm"><svg class="ico"><use href="#i-clock"/></svg>筛选</span></div></section>';
    var pills = '<section class="bpane"><h4>标签 pill · 低饱和淡底深字</h4><div class="bpane-row">' +
      (b.pills || []).map(function (t) { return '<span class="pill ' + esc(t) + '">' + esc(t) + "</span>"; }).join("") +
      "</div>" + '<h4 style="margin-top:18px">列表行</h4><div class="log-list">' +
      '<div class="log-row"><span class="log-dot"></span><span class="t">示例列表行一</span><span class="d">刚刚</span></div>' +
      '<div class="log-row"><span class="log-dot"></span><span class="t">示例列表行二</span><span class="d">昨天</span></div>' +
      "</div></section>";
    var empty = '<section class="bpane"><h4>空状态</h4>' +
      '<div class="empty"><div class="empty-mark"><svg class="ico"><use href="#i-grid"/></svg></div>' +
      "<strong>这里还没有内容</strong><small>占位空状态 · 等待后续填充</small></div></section>";
    var dialog = '<section class="bpane"><h4>弹窗 / 对话框</h4>' +
      '<div class="dialog-mini"><h5>示例标题</h5><p>这是弹窗样式的占位展示，不响应任何操作。</p>' +
      '<div class="dialog-foot"><button class="btn btn-text" type="button">取消</button>' +
      '<button class="btn btn-primary" type="button">确定</button></div></div></section>';
    return buttons + pills + empty + dialog;
  }());
}());
