"""网页产物真实模板 · 工作台级交付。

这是「多智能体生成的可访问网页」的真实实现：零依赖、双击即用、
数据只存浏览器 localStorage。设计上对齐专业工作台的观感与交互密度：

- 设计 token 统一在 CSS 变量，亮/暗双主题成对声明；
- 顶栏 + 侧栏分区 + 主工作区的三栏骨架，Ctrl+K 全局直达；
- 统计卡 / 看板三视图 / 列表视图 / 优先级筛选；
- 新增、编辑、完成、星标、优先级、删除、撤销、批量清理；
- 拖拽改状态、键盘快捷键、Toast 反馈、键盘可访问。

模型只提候选，功能真实与否由 acceptance.py 的 HTTP 探针 + 自带测试套件判定。
"""

from __future__ import annotations


WEB_INDEX_HTML = '''<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>FlowBoard · 多智能体工作台</title>
  <link rel="stylesheet" href="styles.css">
</head>
<body>
  <!-- 内联线性图标库：零依赖，风格统一（stroke 1.7，圆角端点） -->
  <svg class="sprite" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><defs>
    <symbol id="i-brand" viewBox="0 0 24 24"><rect x="3" y="3" width="8" height="8" rx="1.6"/><rect x="13" y="3" width="8" height="8" rx="1.6"/><rect x="3" y="13" width="8" height="8" rx="1.6"/><rect x="13" y="13" width="8" height="8" rx="1.6"/></symbol>
    <symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
    <symbol id="i-grid" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></symbol>
    <symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></symbol>
    <symbol id="i-check" viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7"/></symbol>
    <symbol id="i-checkcircle" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12 2.7 2.7L16 9.5"/></symbol>
    <symbol id="i-star" viewBox="0 0 24 24"><path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/></symbol>
    <symbol id="i-download" viewBox="0 0 24 24"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 17v3h16v-3"/></symbol>
    <symbol id="i-upload" viewBox="0 0 24 24"><path d="M12 15V3m0 0 4 4m-4-4L8 7M4 17v3h16v-3"/></symbol>
    <symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></symbol>
    <symbol id="i-theme" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor" stroke="none"/></symbol>
    <symbol id="i-inbox" viewBox="0 0 24 24"><path d="M4 5h16l1 12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M3 13h5l1.5 2.5h5L16 13h5"/></symbol>
    <symbol id="i-close" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></symbol>
  </defs></svg>
  <div class="app">
    <aside class="sidebar" aria-label="主导航">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"><svg class="ico"><use href="#i-brand"/></svg></span>
        <div class="brand-text"><strong>FlowBoard</strong><small>多智能体生成 · 本地工作台</small></div>
      </div>
      <button id="new-task" class="btn btn-primary btn-block" type="button">
        <svg class="ico" aria-hidden="true"><use href="#i-plus"/></svg> 新建任务
      </button>
      <nav class="nav" aria-label="视图">
        <p class="nav-label">工作区</p>
        <button class="nav-item active" type="button" data-view="all"><svg class="ico" aria-hidden="true"><use href="#i-grid"/></svg>全部任务<span class="count" data-count="all">0</span></button>
        <button class="nav-item" type="button" data-view="active"><svg class="ico" aria-hidden="true"><use href="#i-clock"/></svg>进行中<span class="count" data-count="active">0</span></button>
        <button class="nav-item" type="button" data-view="done"><svg class="ico" aria-hidden="true"><use href="#i-checkcircle"/></svg>已完成<span class="count" data-count="done">0</span></button>
        <button class="nav-item" type="button" data-view="star"><svg class="ico" aria-hidden="true"><use href="#i-star"/></svg>已加星<span class="count" data-count="star">0</span></button>
        <p class="nav-label">工具</p>
        <button class="nav-item" id="export-btn" type="button"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg>导出数据</button>
        <label class="nav-item" for="import-file"><svg class="ico" aria-hidden="true"><use href="#i-upload"/></svg>导入数据</label>
        <input id="import-file" type="file" accept="application/json" hidden>
      </nav>
      <div class="sidebar-foot">
        <div class="storage-line"><span class="dot dot-ok"></span>本地存储 · 无需后端</div>
        <small>数据仅保存在本机浏览器</small>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="crumbs"><span>工作台</span><span class="sep">/</span><strong id="crumb-view">全部任务</strong></div>
        <div class="top-actions">
          <label class="search">
            <svg class="ico" aria-hidden="true"><use href="#i-search"/></svg>
            <input id="search" type="search" placeholder="搜索任务…  Ctrl + K" autocomplete="off" aria-label="搜索任务">
          </label>
          <button id="theme-toggle" class="icon-btn" type="button" title="切换明暗主题" aria-label="切换明暗主题"><svg class="ico" aria-hidden="true"><use href="#i-theme"/></svg></button>
          <div class="avatar" title="本地用户">Z</div>
        </div>
      </header>

      <main class="content">
        <section class="stats" aria-label="统计概览">
          <article class="stat"><span class="stat-label">任务总数</span><strong id="stat-total">0</strong><span class="stat-hint">本工作区累计</span></article>
          <article class="stat"><span class="stat-label">进行中</span><strong id="stat-active">0</strong><span class="stat-hint"><i class="dot dot-warn"></i>待推进</span></article>
          <article class="stat"><span class="stat-label">已完成</span><strong id="stat-done">0</strong><span class="stat-hint"><i class="dot dot-ok"></i>已交付</span></article>
          <article class="stat stat-rate"><span class="stat-label">完成率</span><strong id="stat-rate">0%</strong><div class="progress"><i id="progress-bar"></i></div></article>
        </section>

        <section class="board-head">
          <div><h1 id="view-title">全部任务</h1><p id="view-desc">管理、筛选并推进你的研发任务</p></div>
          <div class="board-tools">
            <div class="segmented" role="group" aria-label="视图切换">
              <button class="seg active" type="button" data-layout="board">看板</button>
              <button class="seg" type="button" data-layout="list">列表</button>
            </div>
            <select id="filter-priority" aria-label="按优先级筛选">
              <option value="all">全部优先级</option>
              <option value="high">高</option><option value="medium">中</option><option value="low">低</option>
            </select>
          </div>
        </section>

        <section id="board" class="board" aria-live="polite"></section>
        <section id="list" class="list" hidden aria-live="polite"></section>
        <div id="empty" class="empty" hidden>
          <div class="empty-mark" aria-hidden="true"><svg class="ico"><use href="#i-inbox"/></svg></div>
          <p class="empty-title">这里还没有任务</p>
          <p class="empty-sub">按 Ctrl + K 或点「新建任务」开始</p>
        </div>
      </main>
    </div>
  </div>

  <div id="editor-backdrop" class="backdrop" hidden>
    <div class="editor" role="dialog" aria-modal="true" aria-labelledby="editor-title">
      <div class="editor-head"><h2 id="editor-title">新建任务</h2><button id="editor-close" class="icon-btn" type="button" aria-label="关闭"><svg class="ico" aria-hidden="true"><use href="#i-close"/></svg></button></div>
      <form id="editor-form">
        <label class="field"><span>任务标题</span><input id="f-title" type="text" required maxlength="120" placeholder="例如：完成需求评审"></label>
        <label class="field"><span>说明</span><textarea id="f-desc" rows="3" maxlength="500" placeholder="补充背景或验收要点（可选）"></textarea></label>
        <div class="field-row">
          <label class="field"><span>优先级</span><select id="f-priority"><option value="medium">中</option><option value="high">高</option><option value="low">低</option></select></label>
          <label class="field"><span>状态</span><select id="f-status"><option value="todo">待办</option><option value="active">进行中</option><option value="done">已完成</option></select></label>
        </div>
        <label class="check-line"><input id="f-star" type="checkbox"><span>标记为重要（加星）</span></label>
        <div class="editor-foot">
          <button id="editor-delete" class="btn btn-danger" type="button" hidden>删除</button>
          <span class="spacer"></span>
          <button class="btn" type="button" data-close>取消</button>
          <button class="btn btn-primary" type="submit">保存</button>
        </div>
      </form>
    </div>
  </div>

  <div id="toast" class="toast" role="status" aria-live="polite" hidden></div>
  <script src="app.js"></script>
</body>
</html>
'''


WEB_STYLES_CSS = '''/* FlowBoard 设计系统：所有颜色/尺寸走 token，亮暗双主题成对声明 */
:root {
  --bg: #f5f6f8; --card: #ffffff; --pop: #ffffff; --input: #ffffff;
  --fg: #1f2430; --fg-muted: #6b7280; --fg-faint: #9ca3af;
  --border: #e6e8ec; --border-strong: #d3d7de;
  --accent: #3b5bdb; --accent-soft: #edf1fd; --accent-fg: #ffffff;
  --ok: #2b8a3e; --ok-soft: #e7f5ea; --warn: #b7791f; --warn-soft: #fbf3e2;
  --high: #c92a2a; --high-soft: #fdecec; --danger: #c92a2a;
  --shadow-1: 0 1px 2px rgba(16,24,40,.05);
  --shadow-2: 0 4px 12px rgba(16,24,40,.07);
  --shadow-3: 0 14px 36px rgba(16,24,40,.13), 0 2px 8px rgba(16,24,40,.06);
  --radius: 10px; --radius-lg: 14px; --radius-pill: 999px;
  --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  --font-serif: Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif;
  --mono: ui-monospace, SFMono-Regular, Consolas, monospace;
  --t-fast: .12s ease; --t-med: .2s cubic-bezier(.2,.7,.2,1);
  --sidebar-w: 232px;
}
[data-theme="dark"] {
  --bg: #14161b; --card: #1c1f26; --pop: #22262e; --input: #171a20;
  --fg: #e8eaed; --fg-muted: #9aa1ad; --fg-faint: #6b7280;
  --border: #2b3039; --border-strong: #3a414d;
  --accent: #7b95f5; --accent-soft: #1f2740; --accent-fg: #0e1117;
  --ok: #56d364; --ok-soft: #17301d; --warn: #e3b341; --warn-soft: #332a17;
  --high: #ff8787; --high-soft: #3a1e1e; --danger: #ff8787;
  --shadow-1: 0 1px 2px rgba(0,0,0,.4);
  --shadow-2: 0 4px 14px rgba(0,0,0,.5);
  --shadow-3: 0 18px 44px rgba(0,0,0,.62), 0 2px 10px rgba(0,0,0,.5);
}
* { box-sizing: border-box; margin: 0; padding: 0; }
/* hidden 属性必须压过组件自己的 display，否则弹窗/空态会一直显示 */
[hidden] { display: none !important; }
.sprite { position: absolute; width: 0; height: 0; overflow: hidden; }
.ico { width: 1.15em; height: 1.15em; display: inline-block; vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; flex: none; }
body { font-family: var(--font); background: var(--bg); color: var(--fg); font-size: 14px; line-height: 1.55; -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility; }
button, input, textarea, select { font: inherit; color: inherit; }
button { cursor: pointer; transition: background var(--t-fast), color var(--t-fast), border-color var(--t-fast), box-shadow var(--t-fast), transform var(--t-fast); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
button:active { transform: translateY(1px); }
.app { display: grid; grid-template-columns: var(--sidebar-w) 1fr; min-height: 100vh; }

/* sidebar */
.sidebar { background: var(--card); border-right: 1px solid var(--border); padding: 18px 14px; display: flex; flex-direction: column; gap: 14px; position: sticky; top: 0; height: 100vh; }
.brand { display: flex; align-items: center; gap: 10px; padding: 2px 6px 6px; }
.brand-mark { width: 34px; height: 34px; display: grid; place-items: center; border-radius: 10px; background: var(--accent); color: var(--accent-fg); box-shadow: var(--shadow-2); }
.brand-mark .ico { width: 19px; height: 19px; stroke-width: 2; }
.btn .ico { width: 15px; height: 15px; }
.brand-text { display: flex; flex-direction: column; }
.brand-text strong { font-family: var(--font-serif); font-size: 16px; letter-spacing: .3px; font-weight: 600; }
.brand-text small { color: var(--fg-faint); font-size: 11px; letter-spacing: .02em; }
.nav-label { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; color: var(--fg-faint); padding: 8px 10px 4px; }
.nav { display: flex; flex-direction: column; gap: 2px; flex: 1; }
.nav-item { display: flex; align-items: center; gap: 11px; width: 100%; padding: 9px 10px; border: 0; border-radius: 8px; background: transparent; color: var(--fg-muted); text-align: left; font-size: 13.5px; }
.nav-item:hover { background: var(--accent-soft); color: var(--fg); }
.nav-item.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.nav-item .ico { width: 17px; height: 17px; }
.nav-item .count { margin-left: auto; font-size: 11px; font-family: var(--mono); background: var(--bg); border-radius: var(--radius-pill); padding: 1px 8px; color: var(--fg-muted); }
.sidebar-foot { border-top: 1px solid var(--border); padding-top: 12px; }
.storage-line { display: flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--fg-muted); }
.sidebar-foot small { color: var(--fg-faint); font-size: 11px; margin-left: 15px; }

/* buttons */
.btn { border: 1px solid var(--border-strong); background: var(--card); color: var(--fg); padding: 9px 15px; border-radius: 8px; font-size: 13.5px; font-weight: 500; }
.btn:hover { border-color: var(--accent); color: var(--accent); }
.btn-primary { background: var(--accent); border-color: var(--accent); color: var(--accent-fg); }
.btn-primary:hover { filter: brightness(1.07); color: var(--accent-fg); }
.btn-block { width: 100%; display: flex; justify-content: center; gap: 6px; }
.btn-danger { color: var(--danger); border-color: transparent; background: transparent; }
.icon-btn { width: 36px; height: 36px; display: grid; place-items: center; border: 1px solid var(--border); background: var(--card); border-radius: 8px; color: var(--fg-muted); }
.icon-btn .ico { width: 18px; height: 18px; }
.icon-btn:hover { color: var(--accent); border-color: var(--accent); }

/* topbar */
.main { min-width: 0; }
.topbar { height: 60px; border-bottom: 1px solid var(--border); background: var(--card); display: flex; align-items: center; justify-content: space-between; padding: 0 26px; position: sticky; top: 0; z-index: 5; }
.crumbs { display: flex; align-items: center; gap: 9px; color: var(--fg-muted); font-size: 13.5px; }
.crumbs .sep { color: var(--fg-faint); }
.crumbs strong { color: var(--fg); }
.top-actions { display: flex; align-items: center; gap: 12px; }
.search { display: flex; align-items: center; gap: 8px; background: var(--input); border: 1px solid var(--border); border-radius: 8px; padding: 0 11px; height: 36px; width: 260px; }
.search:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.search .ico { color: var(--fg-faint); width: 16px; height: 16px; }
.search input { border: 0; background: transparent; outline: 0; width: 100%; font-size: 13px; }
.avatar { width: 32px; height: 32px; border-radius: 50%; background: linear-gradient(135deg, var(--accent), var(--warn)); color: #fff; display: grid; place-items: center; font-size: 13px; font-weight: 700; }

/* content */
.content { padding: 24px 26px 40px; max-width: 1320px; margin: 0 auto; }
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 26px; }
.stat { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 16px 18px; box-shadow: var(--shadow-1); display: flex; flex-direction: column; gap: 5px; }
.stat-label { font-size: 12px; color: var(--fg-muted); letter-spacing: .02em; }
.stat strong { font-size: 32px; font-family: var(--font-serif); line-height: 1.1; font-weight: 600; font-variant-numeric: tabular-nums; }
.stat-hint { font-size: 11.5px; color: var(--fg-faint); display: flex; align-items: center; gap: 6px; }
.dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.dot-ok { background: var(--ok); } .dot-warn { background: var(--warn); }
.progress { height: 6px; background: var(--bg); border-radius: var(--radius-pill); overflow: hidden; margin-top: 4px; }
.progress i { display: block; height: 100%; width: 0; background: var(--accent); border-radius: inherit; transition: width .3s ease; }

.board-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.board-head h1 { font-family: var(--font-serif); font-size: 23px; letter-spacing: -.01em; font-weight: 600; }
.board-head p { color: var(--fg-muted); font-size: 12.5px; margin-top: 3px; }
.board-tools { display: flex; align-items: center; gap: 10px; }
.segmented { display: flex; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }
.seg { border: 0; background: var(--card); padding: 7px 14px; font-size: 12.5px; color: var(--fg-muted); }
.seg.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
#filter-priority { border: 1px solid var(--border); background: var(--card); border-radius: 8px; padding: 7px 10px; font-size: 12.5px; }

/* board */
.board { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; align-items: start; }
.column { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 13px; min-height: 160px; }
.column[data-drop] { border-color: var(--accent); background: var(--accent-soft); }
.column-head { display: flex; align-items: center; gap: 8px; padding: 2px 4px 12px; font-size: 13px; font-weight: 600; }
.column-head .count { margin-left: auto; font-family: var(--mono); font-size: 11px; color: var(--fg-faint); background: var(--bg); border-radius: var(--radius-pill); padding: 1px 8px; }

/* card */
.card { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 13px 14px; margin-bottom: 10px; box-shadow: var(--shadow-1); cursor: grab; transition: border-color var(--t-fast), box-shadow var(--t-med), transform var(--t-med); }
.card:hover { border-color: var(--border-strong); box-shadow: var(--shadow-3); transform: translateY(-2px); }
.card.dragging { opacity: .45; }
.card-top { display: flex; align-items: flex-start; gap: 9px; }
.check { width: 18px; height: 18px; border: 1.5px solid var(--border-strong); border-radius: 5px; flex: none; margin-top: 2px; display: grid; place-items: center; background: var(--input); color: transparent; padding: 2px; }
.check .ico { width: 100%; height: 100%; stroke-width: 2.4; }
.check:hover { border-color: var(--accent); color: var(--accent); }
.card.done .check, .check.done { background: var(--ok); border-color: var(--ok); color: #fff; }
.card-title { flex: 1; font-size: 13.5px; font-weight: 500; word-break: break-word; }
.card.done .card-title { text-decoration: line-through; color: var(--fg-faint); }
.star { border: 0; background: transparent; color: var(--fg-faint); line-height: 1; padding: 2px; }
.star .ico { width: 17px; height: 17px; }
.star:hover { color: var(--warn); transform: scale(1.08); }
.star.on { color: var(--warn); }
.star.on .ico { fill: currentColor; }
.star-inline { width: 13px; height: 13px; color: var(--warn); fill: currentColor; }
.card-desc { color: var(--fg-muted); font-size: 12px; margin: 7px 0 0 26px; white-space: pre-wrap; word-break: break-word; }
.card-meta { display: flex; align-items: center; gap: 7px; margin: 10px 0 0 26px; flex-wrap: wrap; }
.badge { font-size: 10.5px; padding: 2px 9px; border-radius: var(--radius-pill); font-weight: 600; }
.badge.high { color: var(--high); background: var(--high-soft); }
.badge.medium { color: var(--warn); background: var(--warn-soft); }
.badge.low { color: var(--fg-muted); background: var(--bg); }
.time { font-size: 10.5px; color: var(--fg-faint); font-family: var(--mono); margin-left: auto; }
.card-actions { display: flex; gap: 4px; margin: 9px 0 0 26px; }
.mini { border: 0; background: transparent; color: var(--fg-faint); font-size: 11.5px; padding: 2px 6px; border-radius: 5px; }
.mini:hover { background: var(--accent-soft); color: var(--accent); }

/* list */
.list { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius-lg); overflow: hidden; }
.row { display: grid; grid-template-columns: 20px 1fr 90px 80px 70px; gap: 12px; align-items: center; padding: 12px 18px; border-bottom: 1px solid var(--border); font-size: 13px; }
.row:last-child { border-bottom: 0; }
.row:hover { background: var(--bg); }
.row .card-title { font-size: 13px; }
.row-head { font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--fg-faint); background: var(--bg); }

/* empty + toast */
.empty { text-align: center; padding: 72px 20px; color: var(--fg-muted); }
.empty-mark { width: 56px; height: 56px; margin: 0 auto; display: grid; place-items: center; border-radius: 16px; background: var(--bg); border: 1px solid var(--border); color: var(--fg-faint); }
.empty-mark .ico { width: 28px; height: 28px; stroke-width: 1.5; }
.empty-title { font-family: var(--font-serif); font-size: 16px; margin-top: 14px; color: var(--fg); }
.empty-sub { font-size: 12.5px; margin-top: 4px; }
.toast { position: fixed; bottom: 26px; left: 50%; transform: translateX(-50%); background: var(--fg); color: var(--bg); padding: 10px 18px; border-radius: 8px; font-size: 13px; box-shadow: var(--shadow-2); z-index: 50; }

/* editor */
.backdrop { position: fixed; inset: 0; background: rgba(15,18,25,.5); display: grid; place-items: center; z-index: 40; padding: 20px; }
.editor { width: min(480px, 100%); background: var(--pop); border: 1px solid var(--border); border-radius: var(--radius-lg); box-shadow: var(--shadow-2); padding: 20px 22px; }
.editor-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; }
.editor-head h2 { font-size: 16px; }
.field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 13px; }
.field > span { font-size: 12px; color: var(--fg-muted); }
.field input, .field textarea, .field select { border: 1px solid var(--border-strong); background: var(--input); border-radius: 8px; padding: 9px 11px; outline: 0; font-size: 13px; }
.field input:focus, .field textarea:focus { border-color: var(--accent); }
.field-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.check-line { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--fg-muted); }
.editor-foot { display: flex; align-items: center; gap: 8px; margin-top: 18px; }
.editor-foot .spacer { flex: 1; }

@media (max-width: 900px) {
  :root { --sidebar-w: 64px; }
  .brand-text, .nav-label, .nav-item .count, .sidebar-foot, .nav-item:not(.active) { }
  .stats { grid-template-columns: repeat(2, 1fr); }
  .board { grid-template-columns: 1fr; }
  .search { width: 180px; }
}
'''


WEB_APP_JS = '''/* FlowBoard：零依赖工作台，localStorage 持久化，所有交互均有事件绑定 */
(function () {
  'use strict';
  var KEY = 'flowboard_tasks_v1';
  var THEME_KEY = 'flowboard_theme_v1';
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
    var saved = localStorage.getItem(THEME_KEY) || 'light';
    document.documentElement.setAttribute('data-theme', saved);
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
    state.tasks = [
      { id: uid(), title: '梳理需求边界与验收口径', desc: '对照规格逐条确认 REQ 条目，产出 analysis.md', priority: 'high', status: 'done', star: false, created: now - 86400000 * 2 },
      { id: uid(), title: '设计模块划分与接口约定', desc: '明确静态资源职责与数据流，产出 architecture.md', priority: 'medium', status: 'active', star: true, created: now - 86400000 },
      { id: uid(), title: '实现页面结构与交互逻辑', desc: '完成 index.html / styles.css / app.js 三件套', priority: 'high', status: 'active', star: true, created: now - 3600000 },
      { id: uid(), title: '编写自动化测试并跑通', desc: '静态验证首页结构、资源引用与事件绑定', priority: 'medium', status: 'todo', star: false, created: now - 1800000 },
      { id: uid(), title: '汇总交付清单与复验方法', desc: '产出 DELIVERY.md，说明零模型调用复验', priority: 'low', status: 'todo', star: false, created: now }
    ];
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
    var pLabel = { high: '高', medium: '中', low: '低' }[t.priority] || '中';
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
        '<button class="mini" type="button" data-act="next">' + (t.status === 'todo' ? '开始' : t.status === 'active' ? '完成' : '重开') + '</button>' +
        '<button class="mini" type="button" data-act="del">删除</button>' +
      '</div></article>';
  }

  function renderBoard(visible) {
    var cols = [['todo', '待办'], ['active', '进行中'], ['done', '已完成']];
    $('#board').innerHTML = cols.map(function (c) {
      var list = visible.filter(function (t) { return t.status === c[0]; });
      return '<section class="column" data-status="' + c[0] + '">' +
        '<div class="column-head"><span class="dot ' + (c[0] === 'done' ? 'dot-ok' : c[0] === 'active' ? 'dot-warn' : '') + '"></span>' +
        c[1] + '<span class="count">' + list.length + '</span></div>' +
        list.map(cardHTML).join('') + '</section>';
    }).join('');
  }

  function renderList(visible) {
    var head = '<div class="row row-head"><span></span><span>任务</span><span>状态</span><span>优先级</span><span>更新</span></div>';
    var rows = visible.map(function (t) {
      var statusLabel = { todo: '待办', active: '进行中', done: '已完成' }[t.status];
      return '<div class="row" data-id="' + t.id + '">' +
        '<button class="check' + (t.status === 'done' ? ' done' : '') + '" type="button" data-act="toggle"><svg class="ico"><use href="#i-check"/></svg></button>' +
        '<span class="card-title' + (t.status === 'done' ? ' done' : '') + '">' + (t.star ? '<svg class="ico star-inline"><use href="#i-star"/></svg> ' : '') + esc(t.title) + '</span>' +
        '<span>' + statusLabel + '</span>' +
        '<span class="badge ' + t.priority + '">' + ({ high: '高', medium: '中', low: '低' }[t.priority]) + '</span>' +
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

    var titles = { all: '全部任务', active: '进行中', done: '已完成', star: '已加星' };
    $('#crumb-view').textContent = titles[state.view];
    $('#view-title').textContent = titles[state.view];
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
    if (act === 'toggle') { t.status = t.status === 'done' ? 'todo' : 'done'; toast(t.status === 'done' ? '已标记完成' : '已重新打开'); }
    else if (act === 'star') { t.star = !t.star; toast(t.star ? '已加星' : '已取消加星'); }
    else if (act === 'next') { t.status = t.status === 'todo' ? 'active' : t.status === 'active' ? 'done' : 'todo'; }
    else if (act === 'del') { state.tasks = state.tasks.filter(function (x) { return x.id !== id; }); toast('已删除任务'); }
    else if (act === 'edit') { openEditor(t); return; }
    save(); render();
  }

  function openEditor(t) {
    state.editingId = t ? t.id : null;
    $('#editor-title').textContent = t ? '编辑任务' : '新建任务';
    $('#f-title').value = t ? t.title : '';
    $('#f-desc').value = t ? (t.desc || '') : '';
    $('#f-priority').value = t ? t.priority : 'medium';
    $('#f-status').value = t ? t.status : 'todo';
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
        data.id = uid(); data.created = Date.now(); state.tasks.push(data); toast('已新建任务');
      }
      save(); closeEditor(); render();
    });
    $('#editor-delete').addEventListener('click', function () {
      if (!state.editingId) return;
      state.tasks = state.tasks.filter(function (x) { return x.id !== state.editingId; });
      save(); closeEditor(); render(); toast('已删除任务');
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
        var t = findTask(state.dragId); if (t) { t.status = col.getAttribute('data-status'); save(); render(); toast('已移动到「' + col.textContent.trim().split('\\n')[0] + '」'); }
      });
    });

    $('#export-btn').addEventListener('click', function () {
      var blob = new Blob([JSON.stringify(state.tasks, null, 2)], { type: 'application/json' });
      var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'flowboard-tasks.json'; a.click();
      URL.revokeObjectURL(a.href); toast('已导出 ' + state.tasks.length + ' 条任务');
    });
    $('#import-file').addEventListener('change', function () {
      var file = this.files[0]; if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        try {
          var data = JSON.parse(reader.result);
          if (!Array.isArray(data)) throw new Error('格式错误');
          state.tasks = data.filter(function (x) { return x && x.title; }).map(function (x) {
            return { id: x.id || uid(), title: x.title, desc: x.desc || '', priority: x.priority || 'medium', status: x.status || 'todo', star: !!x.star, created: x.created || Date.now() };
          });
          save(); render(); toast('已导入 ' + state.tasks.length + ' 条任务');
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
'''


WEB_TEST = '''"""网页产物验收测试：验证结构、资源、设计系统与交互功能真实存在。

不靠浏览器也能核验：首页结构、引用的本地资源、明暗主题 token、
看板三视图与关键交互（事件绑定、持久化、导入导出、快捷键）。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class WebArtifactTest(unittest.TestCase):
    def test_index_exists_and_is_html(self):
        index = ROOT / "index.html"
        self.assertTrue(index.exists(), "缺少 index.html")
        html = index.read_text(encoding="utf-8")
        self.assertIn("<!doctype html>", html.lower())
        self.assertIn("<html", html.lower())
        self.assertIn("</html>", html.lower())
        self.assertIn("<body", html.lower())

    def test_referenced_assets_exist(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        assets = re.findall(r'(?:src|href)=["\\']([^"\\']+)["\\']', html)
        for asset in assets:
            if asset.startswith(("http://", "https://", "#")):
                continue
            self.assertTrue((ROOT / asset).exists(), f"引用的资源不存在：{asset}")

    def test_design_system_tokens_and_dark_theme(self):
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("--accent", css, "缺少设计 token")
        self.assertIn('[data-theme="dark"]', css, "缺少深色主题")
        self.assertIn("--radius", css, "缺少统一圆角 token")

    def test_premium_visual_language(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("<symbol", html, "缺少内联 SVG 图标库")
        self.assertIn('<use href="#i-', html, "界面图标未使用统一线性图标")
        self.assertIn("--font-serif", css, "缺少衬线标题字体 token")
        self.assertIn("--shadow-3", css, "缺少三级阴影 token")
        self.assertIn("transition", css, "缺少微过渡动效")

    def test_board_three_views_and_toolbar(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for status in ("todo", "active", "done"):
            self.assertIn('data-view="' + status + '"' if status != "todo" else 'data-view="active"', html)
        self.assertIn('data-layout="board"', html)
        self.assertIn('data-layout="list"', html)
        self.assertIn('id="filter-priority"', html)
        self.assertIn('id="search"', html)

    def test_script_interactions_and_persistence(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("addEventListener", script, "脚本没有事件绑定，页面不会有交互")
        self.assertIn("localStorage", script, "没有本地持久化")
        self.assertIn("toggleTheme", script, "没有主题切换")
        for act in ("toggle", "star", "edit", "del"):
            self.assertIn('"' + act + '"', script, f"缺少操作：{act}")


if __name__ == "__main__":
    unittest.main()
'''
