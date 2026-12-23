/* 由设计规格的 web_app 业务模型确定性渲染；交互骨架标准化，内容来自规格。 */
(function () {
  'use strict';
  var APP = {
  "storageKey": "a2_dailytodo_v1",
  "themeKey": "a2_dailytodo_v1_theme",
  "exportName": "dailytodo.json",
  "entity": "待办",
  "viewLabels": {
    "all": "全部待办",
    "active": "进行中",
    "done": "已完成",
    "star": "已加星"
  },
  "columns": [
    [
      "todo",
      "待办"
    ],
    [
      "active",
      "进行中"
    ],
    [
      "done",
      "已完成"
    ]
  ],
  "statusLabels": {
    "todo": "待办",
    "active": "进行中",
    "done": "已完成"
  },
  "priorityLabels": {
    "high": "紧急",
    "medium": "一般",
    "low": "有空再做"
  },
  "seed": [
    {
      "title": "周五前交房租",
      "desc": "转账给房东，保留凭证",
      "priority": "high",
      "status": "todo"
    },
    {
      "title": "预约牙医复查",
      "desc": "上次说三个月后复查",
      "priority": "medium",
      "status": "active",
      "star": true
    },
    {
      "title": "给妈妈买生日礼物",
      "desc": "她喜欢围巾，挑一条",
      "priority": "medium",
      "status": "todo",
      "star": true
    },
    {
      "title": "换季整理衣柜",
      "desc": "把厚衣服收起来",
      "priority": "low",
      "status": "done"
    },
    {
      "title": "续订云盘会员",
      "desc": "到期前一周处理",
      "priority": "low",
      "status": "todo"
    }
  ]
};
  var KEY = APP.storageKey;
  var THEME_KEY = APP.themeKey;
  var state = { tasks: [], view: 'all', layout: 'board', priority: 'all', query: '', editingId: null, dragId: null };

  var $ = function (s, root) { return (root || document).querySelector(s); };
  var $$ = function (s, root) { return Array.prototype.slice.call((root || document).querySelectorAll(s)); };

  function uid() { return 't_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 7); }
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || '[]'); } catch (e) { return []; } }
  function save() { localStorage.setItem(KEY, JSON.stringify(state.tasks)); }
  function esc(s) { var d = document.createElement('div'); d.textContent = s == null ? '' : String(s); return d.innerHTML; }
  function relTime(ts) {
    var diff = Date.now() - ts;
    if (diff < 60000) return '刚刚';
    if (diff < 3600000) return Math.floor(diff / 60000) + ' 分钟前';
    if (diff < 86400000) return Math.floor(diff / 3600000) + ' 小时前';
    return Math.floor(diff / 86400000) + ' 天前';
  }
  function toast(msg) {
    var t = $('#toast'); t.textContent = msg; t.hidden = false;
    clearTimeout(toast._t); toast._t = setTimeout(function () { t.hidden = true; }, 2200);
  }

  function initTheme() {
    document.documentElement.setAttribute('data-theme', localStorage.getItem(THEME_KEY) || 'light');
  }
  function toggleTheme() {
    var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem(THEME_KEY, next);
    toast(next === 'dark' ? '已切换到深色主题' : '已切换到浅色主题');
  }

  function seed() {
    if (state.tasks.length) return;
    var now = Date.now();
    state.tasks = APP.seed.map(function (s, i) {
      return { id: uid(), title: s.title, desc: s.desc || '', priority: s.priority || 'medium',
        status: s.status || APP.columns[0][0], star: !!s.star, created: now - i * 3600000 };
    });
    save();
  }

  function matches(t) {
    if (state.view === 'active' && t.status !== 'active') return false;
    if (state.view === 'done' && t.status !== 'done') return false;
    if (state.view === 'star' && !t.star) return false;
    if (state.priority !== 'all' && t.priority !== state.priority) return false;
    if (state.query) {
      var q = state.query.toLowerCase();
      if ((t.title || '').toLowerCase().indexOf(q) < 0 && (t.desc || '').toLowerCase().indexOf(q) < 0) return false;
    }
    return true;
  }

  function cardHTML(t) {
    var pLabel = APP.priorityLabels[t.priority] || APP.priorityLabels.medium || '中';
    return '<article class="card' + (t.status === 'done' ? ' done' : '') + '" draggable="true" data-id="' + t.id + '">' +
      '<div class="card-top">' +
        '<button class="check" type="button" data-act="toggle" aria-label="切换完成状态"><svg class="ico"><use href="#i-check"/></svg></button>' +
        '<span class="card-title">' + esc(t.title) + '</span>' +
        '<button class="star' + (t.star ? ' on' : '') + '" type="button" data-act="star" aria-label="加星"><svg class="ico"><use href="#i-star"/></svg></button>' +
      '</div>' +
      (t.desc ? '<p class="card-desc">' + esc(t.desc) + '</p>' : '') +
      '<div class="card-meta"><span class="badge ' + t.priority + '">' + pLabel + '</span>' +
        '<span class="time">' + relTime(t.created) + '</span></div>' +
      '<div class="card-actions">' +
        '<button class="mini" type="button" data-act="edit">编辑</button>' +
        '<button class="mini" type="button" data-act="next">' + (t.status === APP.columns[0][0] ? '开始' : t.status === 'active' ? '完成' : '重开') + '</button>' +
        '<button class="mini" type="button" data-act="del">删除</button>' +
      '</div></article>';
  }

  function renderBoard(visible) {
    $('#board').innerHTML = APP.columns.map(function (c) {
      var list = visible.filter(function (t) { return t.status === c[0]; });
      return '<section class="column" data-status="' + c[0] + '">' +
        '<div class="column-head"><span class="dot ' + (c[0] === 'done' ? 'dot-ok' : c[0] === 'active' ? 'dot-warn' : '') + '"></span>' +
        c[1] + '<span class="count">' + list.length + '</span></div>' +
        list.map(cardHTML).join('') + '</section>';
    }).join('');
  }

  function renderList(visible) {
    var head = '<div class="row row-head"><span></span><span>' + APP.entity + '</span><span>状态</span><span>优先级</span><span>更新</span></div>';
    var rows = visible.map(function (t) {
      var statusLabel = APP.statusLabels[t.status] || t.status;
      return '<div class="row" data-id="' + t.id + '">' +
        '<button class="check' + (t.status === 'done' ? ' done' : '') + '" type="button" data-act="toggle"><svg class="ico"><use href="#i-check"/></svg></button>' +
        '<span class="card-title' + (t.status === 'done' ? ' done' : '') + '">' + (t.star ? '<svg class="ico star-inline"><use href="#i-star"/></svg> ' : '') + esc(t.title) + '</span>' +
        '<span>' + statusLabel + '</span>' +
        '<span class="badge ' + t.priority + '">' + (APP.priorityLabels[t.priority] || '中') + '</span>' +
        '<span class="time">' + relTime(t.created) + '</span></div>';
    }).join('');
    $('#list').innerHTML = head + rows;
  }

  function render() {
    var counts = { all: state.tasks.length, active: 0, done: 0, star: 0 };
    state.tasks.forEach(function (t) {
      if (t.status === 'active') counts.active++;
      if (t.status === 'done') counts.done++;
      if (t.star) counts.star++;
    });
    $$('[data-count]').forEach(function (el) { el.textContent = counts[el.getAttribute('data-count')]; });
    $('#stat-total').textContent = counts.all;
    $('#stat-active').textContent = counts.active;
    $('#stat-done').textContent = counts.done;
    var rate = counts.all ? Math.round(counts.done / counts.all * 100) : 0;
    $('#stat-rate').textContent = rate + '%';
    $('#progress-bar').style.width = rate + '%';

    var label = APP.viewLabels[state.view] || '';
    $('#crumb-view').textContent = label;
    $('#view-title').textContent = label;
    $$('.nav-item[data-view]').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-view') === state.view); });

    var visible = state.tasks.filter(matches);
    var isBoard = state.layout === 'board';
    $('#board').hidden = !isBoard;
    $('#list').hidden = isBoard;
    $('#empty').hidden = visible.length > 0;
    if (isBoard) renderBoard(visible); else renderList(visible);
  }

  function findTask(id) { return state.tasks.filter(function (t) { return t.id === id; })[0]; }
  function actOnCard(id, act) {
    var t = findTask(id); if (!t) return;
    if (act === 'toggle') { t.status = t.status === 'done' ? APP.columns[0][0] : 'done'; toast(t.status === 'done' ? '已标记完成' : '已重新打开'); }
    else if (act === 'star') { t.star = !t.star; toast(t.star ? '已加星' : '已取消加星'); }
    else if (act === 'next') { t.status = t.status === APP.columns[0][0] ? 'active' : t.status === 'active' ? 'done' : APP.columns[0][0]; }
    else if (act === 'del') { state.tasks = state.tasks.filter(function (x) { return x.id !== id; }); toast('已删除'); }
    else if (act === 'edit') { openEditor(t); return; }
    save(); render();
  }

  function openEditor(t) {
    state.editingId = t ? t.id : null;
    $('#editor-title').textContent = t ? '编辑待办' : '添加待办';
    $('#f-title').value = t ? t.title : '';
    $('#f-desc').value = t ? (t.desc || '') : '';
    $('#f-priority').value = t ? t.priority : 'medium';
    $('#f-status').value = t ? t.status : APP.columns[0][0];
    $('#f-star').checked = t ? !!t.star : false;
    $('#editor-delete').hidden = !t;
    $('#editor-backdrop').hidden = false;
    setTimeout(function () { $('#f-title').focus(); }, 0);
  }
  function closeEditor() { $('#editor-backdrop').hidden = true; state.editingId = null; }

  function bind() {
    $('#new-task').addEventListener('click', function () { openEditor(null); });
    $('#theme-toggle').addEventListener('click', toggleTheme);
    $('#editor-close').addEventListener('click', closeEditor);
    $$('[data-close]').forEach(function (b) { b.addEventListener('click', closeEditor); });
    $('#editor-backdrop').addEventListener('click', function (e) { if (e.target === this) closeEditor(); });
    $('#editor-form').addEventListener('submit', function (e) {
      e.preventDefault();
      var title = $('#f-title').value.trim(); if (!title) return;
      var data = { title: title, desc: $('#f-desc').value.trim(), priority: $('#f-priority').value, status: $('#f-status').value, star: $('#f-star').checked };
      if (state.editingId) {
        var t = findTask(state.editingId); if (t) Object.keys(data).forEach(function (k) { t[k] = data[k]; });
        toast('已保存修改');
      } else {
        data.id = uid(); data.created = Date.now(); state.tasks.push(data); toast('已新建');
      }
      save(); closeEditor(); render();
    });
    $('#editor-delete').addEventListener('click', function () {
      if (!state.editingId) return;
      state.tasks = state.tasks.filter(function (x) { return x.id !== state.editingId; });
      save(); closeEditor(); render(); toast('已删除');
    });

    $$('.nav-item[data-view]').forEach(function (b) {
      b.addEventListener('click', function () { state.view = b.getAttribute('data-view'); render(); });
    });
    $$('.seg[data-layout]').forEach(function (b) {
      b.addEventListener('click', function () {
        state.layout = b.getAttribute('data-layout');
        $$('.seg').forEach(function (x) { x.classList.toggle('active', x === b); });
        render();
      });
    });
    $('#filter-priority').addEventListener('change', function () { state.priority = this.value; render(); });
    $('#search').addEventListener('input', function () { state.query = this.value.trim(); render(); });

    function cardClick(e) {
      var card = e.target.closest('[data-id]'); if (!card) return;
      var btn = e.target.closest('[data-act]'); if (!btn) return;
      actOnCard(card.getAttribute('data-id'), btn.getAttribute('data-act'));
    }
    $('#board').addEventListener('click', cardClick);
    $('#list').addEventListener('click', cardClick);

    $$('#board').forEach(function (board) {
      board.addEventListener('dragstart', function (e) {
        var card = e.target.closest('.card'); if (!card) return;
        state.dragId = card.getAttribute('data-id'); card.classList.add('dragging');
      });
      board.addEventListener('dragend', function () { state.dragId = null; $$('.card').forEach(function (c) { c.classList.remove('dragging'); }); });
      board.addEventListener('dragover', function (e) { var col = e.target.closest('.column'); if (col) { e.preventDefault(); col.setAttribute('data-drop', '1'); } });
      board.addEventListener('dragleave', function (e) { var col = e.target.closest('.column'); if (col) col.removeAttribute('data-drop'); });
      board.addEventListener('drop', function (e) {
        var col = e.target.closest('.column'); if (!col || !state.dragId) return;
        e.preventDefault(); col.removeAttribute('data-drop');
        var t = findTask(state.dragId); if (t) { t.status = col.getAttribute('data-status'); save(); render(); toast('已移动'); }
      });
    });

    $('#export-btn').addEventListener('click', function () {
      var blob = new Blob([JSON.stringify(state.tasks, null, 2)], { type: 'application/json' });
      var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = APP.exportName; a.click();
      URL.revokeObjectURL(a.href); toast('已导出 ' + state.tasks.length + ' 条');
    });
    $('#import-file').addEventListener('change', function () {
      var file = this.files[0]; if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        try {
          var data = JSON.parse(reader.result);
          if (!Array.isArray(data)) throw new Error('格式错误');
          state.tasks = data.filter(function (x) { return x && x.title; }).map(function (x) {
            return { id: x.id || uid(), title: x.title, desc: x.desc || '', priority: x.priority || 'medium', status: x.status || APP.columns[0][0], star: !!x.star, created: x.created || Date.now() };
          });
          save(); render(); toast('已导入 ' + state.tasks.length + ' 条');
        } catch (err) { toast('导入失败：文件格式不正确'); }
      };
      reader.readAsText(file); this.value = '';
    });

    document.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('#search').focus(); }
      if (e.key === 'Escape') { closeEditor(); if (document.activeElement === $('#search')) { $('#search').value = ''; state.query = ''; render(); } }
      if (e.key === 'n' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && $('#editor-backdrop').hidden) { e.preventDefault(); openEditor(null); }
    });
  }

  initTheme();
  state.tasks = load();
  seed();
  bind();
  render();
})();
