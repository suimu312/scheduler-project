"""规格驱动的网页产物渲染器（确定性，不调用大模型）。

设计原则
--------
业务内容来自设计规格的 ``web_app`` 业务模型；这里只提供**标准化骨架**：
设计系统（CSS token / 明暗双主题 / 三级阴影 / 衬线标题 / 微动效）、
三栏布局、看板 + 列表双视图、CRUD / 拖拽 / 导入导出 / 快捷键等交互。

换一份规格（改 web_app）就换一个业务网页（标题、实体、状态、示例数据、
localStorage key 全部随之改变），但骨架与质感统一。这是"网页的初始标准化"，
不是让大模型凭空写 HTML——模型只提候选，最终产物由本模块确定性渲染。
"""

from __future__ import annotations

import html as _html
import hashlib
import json
from typing import Any

# ---------------------------------------------------------------------------
# 业务模型：默认值（规格里没写 web_app 时用；写了就逐字段覆盖）
# ---------------------------------------------------------------------------

DEFAULT_APP: dict[str, Any] = {
    "name": "待办清单",
    "brand": "TaskFlow",
    "tagline": "本地工作台",
    "entity": "任务",
    "entity_plural": "任务",
    "storage_key": "a2_web_tasks_v1",
    "views": [
        {"key": "all", "label": "全部任务", "icon": "i-grid"},
        {"key": "active", "label": "进行中", "icon": "i-clock"},
        {"key": "done", "label": "已完成", "icon": "i-checkcircle"},
        {"key": "star", "label": "已加星", "icon": "i-star"},
    ],
    "columns": [
        {"key": "todo", "label": "待办"},
        {"key": "active", "label": "进行中"},
        {"key": "done", "label": "已完成"},
    ],
    "priorities": [
        {"key": "high", "label": "高"},
        {"key": "medium", "label": "中"},
        {"key": "low", "label": "低"},
    ],
    "stats": [
        {"key": "total", "label": "任务总数", "hint": "本工作区累计"},
        {"key": "active", "label": "进行中", "hint": "待推进", "dot": "warn"},
        {"key": "done", "label": "已完成", "hint": "已交付", "dot": "ok"},
        {"key": "rate", "label": "完成率", "hint": ""},
    ],
    "new_button": "新建任务",
    "search_hint": "任务",
    "empty_title": "这里还没有任务",
    "empty_sub": "按 Ctrl + K 或点「新建任务」开始",
    "new_title": "新建任务",
    "edit_title": "编辑任务",
    "field_title": "任务标题",
    "field_desc": "说明",
    "field_priority": "优先级",
    "field_status": "状态",
    "field_star": "标记为重要（加星）",
    "export_name": "web-tasks.json",
    "seed": [
        {"title": "梳理需求边界与验收口径", "desc": "对照规格逐条确认 REQ 条目，产出 analysis.md", "priority": "high", "status": "done"},
        {"title": "设计模块划分与接口约定", "desc": "明确静态资源职责与数据流，产出 architecture.md", "priority": "medium", "status": "active", "star": True},
        {"title": "实现页面结构与交互逻辑", "desc": "完成 index.html / styles.css / app.js 三件套", "priority": "high", "status": "active", "star": True},
        {"title": "编写自动化测试并跑通", "desc": "静态验证首页结构、资源引用与事件绑定", "priority": "medium", "status": "todo"},
        {"title": "汇总交付清单与复验方法", "desc": "产出 DELIVERY.md，说明零模型调用复验", "priority": "low", "status": "todo"},
    ],
}


def build_model(spec: dict[str, Any] | None) -> dict[str, Any]:
    """把规格里的 web_app 合并到标准骨架，得到完整业务模型（确定性）。"""
    model = json.loads(json.dumps(DEFAULT_APP))  # deep copy
    if not spec:
        return model
    requirements = str(spec.get("requirements") or [])
    model["assignments"] = "负责人" in requirements or "多人分工" in requirements
    model["deadlines"] = "截止" in requirements or "临期" in requirements
    app = spec.get("web_app")
    if not isinstance(app, dict):
        if spec.get("title") and not spec.get("execution_plan"):
            # Six-field design handoffs have no demo data or configured storage key.
            name = str(spec["title"]).removesuffix("设计规格").removesuffix("施工规格").strip() or spec["title"]
            key = f"{spec.get('spec_id', '')}:{name}".encode("utf-8")
            model.update(name=name, seed=[], storage_key="flowpilot_" + hashlib.sha256(key).hexdigest()[:16])
        return model
    # 标量字段：规格给了就覆盖
    scalar_keys = (
        "name", "brand", "tagline", "entity", "entity_plural", "storage_key",
        "new_button", "search_hint", "empty_title", "empty_sub", "new_title",
        "edit_title", "field_title", "field_desc", "field_priority",
        "field_status", "field_star", "export_name",
    )
    for key in scalar_keys:
        if key in app and isinstance(app[key], str) and app[key].strip():
            model[key] = app[key]
    # 列表字段：整体替换（结构约定见 DEFAULT_APP）
    for key in ("views", "columns", "priorities", "stats", "seed"):
        if key in app and isinstance(app[key], list) and app[key]:
            model[key] = app[key]
    # 标题兜底：规格没给 name 时用 spec.title
    if not isinstance(app.get("name"), str) and spec.get("title"):
        model["name"] = str(spec["title"]).split("：")[0].strip()[:40]
    return model


def _e(value: Any) -> str:
    """HTML 文本转义。"""
    return _html.escape(str(value), quote=True)


# ---------------------------------------------------------------------------
# 设计系统骨架（CSS）：与业务无关，全站统一
# ---------------------------------------------------------------------------

STYLES_CSS = '''/* 标准化设计系统：玻璃拟态（Glassmorphism）。所有颜色/尺寸走 token，亮暗双主题成对声明。
   与业务内容无关——换规格不改这里，保证交付网页质感统一。
   浅色用很浅的蓝紫渐变底 + 透明白玻璃卡；深色用深蓝紫渐变 + 深色玻璃卡。 */
:root {
  --bg: #eef1fc;
  --card: rgba(255,255,255,.55); --pop: rgba(255,255,255,.86); --input: rgba(255,255,255,.55);
  --glass-strong: rgba(255,255,255,.70);
  --fg: #232842; --fg-muted: #5b6480; --fg-faint: #8b93ac;
  --border: rgba(255,255,255,.72); --border-strong: rgba(255,255,255,.96);
  --hairline: rgba(80,90,140,.13);
  --accent: #4f46e5; --accent-2: #7c6cf0; --accent-3: #16a9b8;
  --accent-soft: rgba(99,102,241,.12); --accent-fg: #ffffff;
  --ok: #2f9e6e; --ok-soft: rgba(47,158,110,.13);
  --warn: #b7791f; --warn-soft: rgba(214,158,46,.16);
  --high: #e05a72; --high-soft: rgba(244,115,138,.14); --danger: #d9455f;
  --glass-blur: 18px;
  --sheen: inset 0 1px 0 rgba(255,255,255,.6);
  --shadow-1: 0 2px 10px rgba(60,70,130,.06);
  --shadow-2: 0 8px 28px rgba(60,70,130,.10), 0 2px 8px rgba(60,70,130,.05);
  --shadow-3: 0 22px 54px rgba(60,70,130,.18), 0 6px 16px rgba(60,70,130,.09);
  --shadow-glow: 0 10px 28px rgba(99,102,241,.30);
  --radius: 16px; --radius-lg: 20px; --radius-pill: 999px;
  --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  --font-serif: Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif;
  --mono: ui-monospace, SFMono-Regular, Consolas, monospace;
  --t-fast: .14s ease; --t-med: .24s cubic-bezier(.2,.7,.2,1);
  --sidebar-w: 236px;
}
[data-theme="dark"] {
  --bg: #12162c;
  --card: rgba(28,34,62,.55); --pop: rgba(26,31,58,.90); --input: rgba(255,255,255,.07);
  --glass-strong: rgba(26,31,58,.72);
  --fg: #eef0fa; --fg-muted: #a8b0cc; --fg-faint: #737c9c;
  --border: rgba(255,255,255,.13); --border-strong: rgba(255,255,255,.24);
  --hairline: rgba(255,255,255,.09);
  --accent: #8b8bf5; --accent-2: #a78bfa; --accent-3: #2dd4bf;
  --accent-soft: rgba(139,139,245,.16); --accent-fg: #0f1226;
  --ok: #4ade9f; --ok-soft: rgba(74,222,159,.14);
  --warn: #f0c05a; --warn-soft: rgba(240,192,90,.14);
  --high: #ff8fa3; --high-soft: rgba(255,143,163,.14); --danger: #ff8fa3;
  --sheen: inset 0 1px 0 rgba(255,255,255,.08);
  --shadow-1: 0 2px 10px rgba(0,0,0,.28);
  --shadow-2: 0 10px 30px rgba(0,0,0,.40);
  --shadow-3: 0 24px 60px rgba(0,0,0,.58), 0 6px 18px rgba(0,0,0,.38);
  --shadow-glow: 0 10px 30px rgba(139,139,245,.28);
}
* { box-sizing: border-box; margin: 0; padding: 0; }
[hidden] { display: none !important; }
.sprite { position: absolute; width: 0; height: 0; overflow: hidden; }
.ico { width: 1.15em; height: 1.15em; display: inline-block; vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; flex: none; }
body {
  font-family: var(--font); color: var(--fg); font-size: 14px; line-height: 1.55;
  -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility;
  min-height: 100vh;
  background:
    radial-gradient(680px 520px at 10% 4%, rgba(124,108,240,.20), transparent 66%),
    radial-gradient(760px 600px at 94% 10%, rgba(22,169,184,.15), transparent 64%),
    radial-gradient(720px 620px at 68% 96%, rgba(236,120,170,.13), transparent 66%),
    linear-gradient(135deg, #eef1fc 0%, #e9eafb 46%, #f4eefa 100%);
  background-attachment: fixed;
}
[data-theme="dark"] body {
  background:
    radial-gradient(680px 520px at 10% 4%, rgba(99,80,220,.30), transparent 66%),
    radial-gradient(760px 600px at 94% 10%, rgba(20,150,175,.20), transparent 64%),
    radial-gradient(720px 620px at 68% 96%, rgba(190,70,140,.18), transparent 66%),
    linear-gradient(135deg, #0f1226 0%, #151a35 50%, #17132c 100%);
}
button, input, textarea, select { font: inherit; }
button { cursor: pointer; transition: color var(--t-fast), background var(--t-fast), border-color var(--t-fast), box-shadow var(--t-fast), transform var(--t-fast); }
button:active { transform: translateY(1px); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.app { display: grid; grid-template-columns: var(--sidebar-w) 1fr; min-height: 100vh; }

.sidebar { background: var(--glass-strong); -webkit-backdrop-filter: blur(24px) saturate(1.5); backdrop-filter: blur(24px) saturate(1.5); border-right: 1px solid var(--border); padding: 18px 14px; display: flex; flex-direction: column; gap: 14px; position: sticky; top: 0; height: 100vh; z-index: 6; }
[data-theme="dark"] .sidebar { background: rgba(24,28,54,.62); }
.brand { display: flex; align-items: center; gap: 10px; padding: 2px 6px 6px; }
.brand-mark { width: 36px; height: 36px; display: grid; place-items: center; border-radius: 12px; background: linear-gradient(135deg, var(--accent), var(--accent-2)); color: var(--accent-fg); box-shadow: var(--shadow-glow); }
[data-theme="dark"] .brand-mark { color: #ffffff; }
.brand-mark .ico { width: 19px; height: 19px; stroke-width: 2; }
.btn .ico { width: 15px; height: 15px; }
.brand-text { display: flex; flex-direction: column; min-width: 0; }
.brand-text strong { font-family: var(--font-serif); font-size: 16px; letter-spacing: .3px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.brand-text small { color: var(--fg-faint); font-size: 11px; letter-spacing: .02em; }
.nav-label { font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--fg-faint); padding: 8px 10px 4px; }
.nav { display: flex; flex-direction: column; gap: 3px; flex: 1; }
.nav-item { display: flex; align-items: center; gap: 11px; width: 100%; padding: 9px 10px; border: 1px solid transparent; border-radius: 11px; background: transparent; color: var(--fg-muted); text-align: left; font-size: 13.5px; }
.nav-item:hover { background: rgba(124,108,240,.08); color: var(--fg); }
.nav-item.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; border-color: rgba(124,108,240,.28); box-shadow: var(--sheen); }
.nav-item .ico { width: 17px; height: 17px; }
.nav-item .count { margin-left: auto; font-size: 11px; font-family: var(--mono); background: rgba(124,108,240,.10); border-radius: var(--radius-pill); padding: 1px 8px; color: var(--fg-muted); }
.sidebar-foot { border-top: 1px solid var(--hairline); padding-top: 12px; }
.storage-line { display: flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--fg-muted); }
.sidebar-foot small { color: var(--fg-faint); font-size: 11px; margin-left: 15px; }
.dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; flex: none; }
.dot-ok { background: var(--ok); } .dot-warn { background: var(--warn); }

.btn { border: 1px solid var(--border); background: var(--card); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); color: var(--fg); padding: 9px 15px; border-radius: 11px; font-size: 13.5px; font-weight: 500; box-shadow: var(--sheen); }
.btn:hover { border-color: var(--accent-2); color: var(--accent); transform: translateY(-1px); box-shadow: var(--shadow-1); }
.btn-primary { background: linear-gradient(135deg, var(--accent), var(--accent-2)); border-color: transparent; color: var(--accent-fg); box-shadow: var(--shadow-glow); }
[data-theme="dark"] .btn-primary { color: #ffffff; }
.btn-primary:hover { filter: brightness(1.08); color: var(--accent-fg); transform: translateY(-2px); box-shadow: 0 14px 32px rgba(99,102,241,.38); }
[data-theme="dark"] .btn-primary:hover { color: #ffffff; }
.btn-block { width: 100%; display: flex; justify-content: center; gap: 6px; }
.btn-danger { color: var(--danger); border-color: transparent; background: transparent; box-shadow: none; }
.icon-btn { width: 36px; height: 36px; display: grid; place-items: center; border: 1px solid var(--border); background: var(--card); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border-radius: 11px; color: var(--fg-muted); box-shadow: var(--sheen); }
.icon-btn .ico { width: 18px; height: 18px; }
.icon-btn:hover { color: var(--accent); border-color: var(--accent-2); }

.main { min-width: 0; }
.topbar { height: 62px; border-bottom: 1px solid var(--border); background: var(--glass-strong); -webkit-backdrop-filter: blur(20px) saturate(1.5); backdrop-filter: blur(20px) saturate(1.5); display: flex; align-items: center; justify-content: space-between; padding: 0 26px; position: sticky; top: 0; z-index: 5; }
[data-theme="dark"] .topbar { background: rgba(26,31,58,.70); }
.crumbs { display: flex; align-items: center; gap: 9px; color: var(--fg-muted); font-size: 13.5px; }
.crumbs .sep { color: var(--fg-faint); }
.crumbs strong { color: var(--fg); }
.top-actions { display: flex; align-items: center; gap: 12px; }
.search { display: flex; align-items: center; gap: 8px; background: var(--input); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border: 1px solid var(--border); border-radius: 11px; padding: 0 11px; height: 36px; width: 260px; }
.search:focus-within { border-color: var(--accent-2); box-shadow: 0 0 0 3px rgba(124,108,240,.16); }
.search .ico { color: var(--fg-faint); width: 16px; height: 16px; }
.search input { border: 0; background: transparent; outline: 0; width: 100%; font-size: 13px; color: var(--fg); }
.avatar { width: 32px; height: 32px; border-radius: 50%; background: linear-gradient(135deg, var(--accent), var(--accent-3)); color: #fff; display: grid; place-items: center; font-size: 13px; font-weight: 700; box-shadow: var(--shadow-glow); }

.content { padding: 24px 26px 40px; max-width: 1320px; margin: 0 auto; }
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 26px; }
.stat { background: var(--card); -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(1.5); backdrop-filter: blur(var(--glass-blur)) saturate(1.5); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 17px 19px; box-shadow: var(--shadow-2), var(--sheen); display: flex; flex-direction: column; gap: 5px; transition: transform var(--t-med), box-shadow var(--t-med), border-color var(--t-fast); }
.stat:hover { transform: translateY(-3px); box-shadow: var(--shadow-3); border-color: var(--border-strong); }
.stat-label { font-size: 12px; color: var(--fg-faint); letter-spacing: .02em; }
.stat strong { font-size: 38px; font-family: var(--font-serif); line-height: 1.1; font-weight: 500; font-variant-numeric: tabular-nums; background: linear-gradient(135deg, var(--accent), var(--accent-2)); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.stat-hint { font-size: 11.5px; color: var(--fg-faint); display: flex; align-items: center; gap: 6px; }
.progress { height: 7px; background: rgba(124,108,240,.12); border-radius: var(--radius-pill); overflow: hidden; margin-top: 4px; }
.progress i { display: block; height: 100%; width: 0; background: linear-gradient(90deg, var(--accent), var(--accent-2), var(--accent-3)); border-radius: inherit; transition: width .3s ease; }

.board-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.board-head h1 { font-family: var(--font-serif); font-size: 23px; letter-spacing: -.01em; font-weight: 600; }
.board-head p { color: var(--fg-muted); font-size: 12.5px; margin-top: 3px; }
.board-tools { display: flex; align-items: center; gap: 10px; }
.segmented { display: flex; border: 1px solid var(--border); background: var(--card); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border-radius: 11px; overflow: hidden; padding: 2px; }
.seg { border: 0; background: transparent; padding: 6px 14px; font-size: 12.5px; color: var(--fg-muted); border-radius: 9px; }
.seg:hover { color: var(--fg); }
.seg.active { background: linear-gradient(135deg, var(--accent), var(--accent-2)); color: #fff; font-weight: 500; box-shadow: 0 4px 12px rgba(99,102,241,.28); }
#filter-priority { border: 1px solid var(--border); background: var(--card); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border-radius: 11px; padding: 7px 11px; font-size: 12.5px; color: var(--fg); }

.board { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; align-items: start; }
.column { background: rgba(255,255,255,.32); -webkit-backdrop-filter: blur(16px) saturate(1.4); backdrop-filter: blur(16px) saturate(1.4); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 14px; min-height: 160px; transition: border-color var(--t-fast), background var(--t-fast); }
[data-theme="dark"] .column { background: rgba(30,36,70,.40); }
.column[data-drop] { border-color: var(--accent-2); background: var(--accent-soft); }
.column-head { display: flex; align-items: center; gap: 8px; padding: 2px 4px 12px; font-size: 13px; font-weight: 600; }
.column-head .count { margin-left: auto; font-family: var(--mono); font-size: 11px; color: var(--fg-muted); background: rgba(124,108,240,.10); border-radius: var(--radius-pill); padding: 1px 8px; }

.card { background: rgba(255,255,255,.58); -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(1.6); backdrop-filter: blur(var(--glass-blur)) saturate(1.6); border: 1px solid rgba(255,255,255,.85); border-radius: var(--radius); padding: 14px 15px; margin-bottom: 11px; box-shadow: var(--shadow-1); cursor: grab; transition: border-color var(--t-med), box-shadow var(--t-med), transform var(--t-med); }
[data-theme="dark"] .card { background: rgba(40,46,82,.56); border-color: rgba(255,255,255,.16); }
.card:hover { border-color: #fff; box-shadow: var(--shadow-3); transform: translateY(-4px); }
[data-theme="dark"] .card:hover { border-color: rgba(255,255,255,.34); }
.card.dragging { opacity: .45; }
.card-top { display: flex; align-items: flex-start; gap: 9px; }
.check { width: 19px; height: 19px; border: 1.5px solid var(--border-strong); border-radius: 6px; flex: none; margin-top: 2px; display: grid; place-items: center; background: var(--input); color: transparent; padding: 2px; }
.check .ico { width: 100%; height: 100%; stroke-width: 2.4; }
.check:hover { border-color: var(--accent); color: var(--accent); }
.card.done .check, .check.done { background: linear-gradient(135deg, var(--ok), #4fbf8a); border-color: transparent; color: #fff; }
.card-title { flex: 1; font-size: 13.5px; font-weight: 500; word-break: break-word; }
.card.done .card-title { text-decoration: line-through; color: var(--fg-faint); }
.star { border: 0; background: transparent; color: var(--fg-faint); line-height: 1; padding: 2px; }
.star .ico { width: 17px; height: 17px; }
.star:hover { color: #f0a04b; transform: scale(1.08); }
.star.on { color: #f0a04b; filter: drop-shadow(0 1px 4px rgba(240,160,75,.45)); }
.star.on .ico { fill: currentColor; }
.star-inline { width: 13px; height: 13px; color: #f0a04b; fill: currentColor; }
.card-desc { color: var(--fg-muted); font-size: 12px; margin: 7px 0 0 26px; white-space: pre-wrap; word-break: break-word; }
.card-meta { display: flex; align-items: center; gap: 7px; margin: 10px 0 0 26px; flex-wrap: wrap; }
.badge { font-size: 10.5px; padding: 3px 11px; border-radius: var(--radius-pill); font-weight: 600; border: 1px solid transparent; }
.badge.high { color: var(--high); background: var(--high-soft); border-color: rgba(224,90,114,.18); }
.badge.medium { color: var(--warn); background: var(--warn-soft); border-color: rgba(183,121,31,.16); }
.badge.low { color: var(--fg-muted); background: rgba(124,108,240,.08); border-color: rgba(124,108,240,.12); }
.time { font-size: 10.5px; color: var(--fg-faint); font-family: var(--mono); margin-left: auto; }
.card-actions { display: flex; gap: 4px; margin: 9px 0 0 26px; }
.mini { border: 0; background: transparent; color: var(--fg-faint); font-size: 11.5px; padding: 2px 6px; border-radius: 6px; }
.mini:hover { background: var(--accent-soft); color: var(--accent); }

.list { background: var(--card); -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(1.5); backdrop-filter: blur(var(--glass-blur)) saturate(1.5); border: 1px solid var(--border); border-radius: var(--radius-lg); overflow: hidden; box-shadow: var(--shadow-2); }
.row { display: grid; grid-template-columns: 20px 1fr 90px 80px 70px; gap: 12px; align-items: center; padding: 12px 18px; border-bottom: 1px solid var(--hairline); font-size: 13px; }
.row:last-child { border-bottom: 0; }
.row:hover { background: rgba(124,108,240,.06); }
.row .card-title { font-size: 13px; }
.row-head { font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--fg-faint); background: rgba(124,108,240,.06); }

.empty { text-align: center; padding: 72px 20px; color: var(--fg-muted); background: var(--card); -webkit-backdrop-filter: blur(var(--glass-blur)); backdrop-filter: blur(var(--glass-blur)); border: 1px solid var(--border); border-radius: var(--radius-lg); }
.empty-mark { width: 56px; height: 56px; margin: 0 auto; display: grid; place-items: center; border-radius: 18px; background: linear-gradient(135deg, rgba(124,108,240,.16), rgba(22,169,184,.12)); border: 1px solid var(--border); color: var(--accent); }
.empty-mark .ico { width: 28px; height: 28px; stroke-width: 1.5; }
.empty-title { font-family: var(--font-serif); font-size: 16px; margin-top: 14px; color: var(--fg); }
.empty-sub { font-size: 12.5px; margin-top: 4px; }
.toast { position: fixed; bottom: 26px; left: 50%; transform: translateX(-50%); background: rgba(35,40,66,.92); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); color: #fff; padding: 10px 18px; border-radius: 11px; font-size: 13px; box-shadow: var(--shadow-3); z-index: 50; }

.backdrop { position: fixed; inset: 0; background: rgba(20,22,44,.42); -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px); display: grid; place-items: center; z-index: 40; padding: 20px; }
.editor { max-height: 94vh; overflow-y: auto; width: min(480px, 100%); background: var(--pop); -webkit-backdrop-filter: blur(30px) saturate(1.6); backdrop-filter: blur(30px) saturate(1.6); border: 1px solid var(--border-strong); border-radius: var(--radius-lg); box-shadow: var(--shadow-3); padding: 22px 24px; }
.editor-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; }
.editor-head h2 { font-size: 16px; }
.field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 13px; }
.field > span { font-size: 12px; color: var(--fg-muted); }
.field input, .field textarea, .field select { border: 1px solid var(--border); background: var(--input); border-radius: 11px; padding: 9px 11px; outline: 0; font-size: 13px; color: var(--fg); }
.field input:focus, .field textarea:focus, .field select:focus { border-color: var(--accent-2); box-shadow: 0 0 0 3px rgba(124,108,240,.14); }
.field-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.check-line { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--fg-muted); }
.editor-foot { display: flex; align-items: center; gap: 8px; margin-top: 18px; }
.editor-foot .spacer { flex: 1; }

@media (max-width: 900px) {
  :root { --sidebar-w: 64px; }
  .stats { grid-template-columns: repeat(2, 1fr); }
  .board { grid-template-columns: 1fr; }
  .search { width: 180px; }
}
'''


SPRITE = '''  <svg class="sprite" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><defs>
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
  </defs></svg>'''


def render_index_html(model: dict[str, Any]) -> str:
    """按业务模型渲染首页——所有可见业务文案都来自 model。"""
    extra_fields = ""
    if model.get("assignments"):
        extra_fields += '<label class="field"><span>负责人</span><input id="f-assignees" maxlength="200" placeholder="多人用顿号或逗号分隔"></label>'
    if model.get("deadlines"):
        extra_fields += ('<div class="field-row"><label class="field"><span>截止时间（本机时间）</span>'
                         '<input id="f-due" type="datetime-local"></label>'
                         '<label class="field"><span>页面内提醒</span><select id="f-before">'
                         '<option value="1">提前 1 小时</option><option value="24" selected>提前 24 小时</option>'
                         '<option value="48">提前 2 天</option></select></label></div>')
    nav_items = "\n".join(
        f'        <button class="nav-item{" active" if v["key"] == "all" else ""}" type="button" data-view="{_e(v["key"])}">'
        f'<svg class="ico" aria-hidden="true"><use href="#{_e(v.get("icon", "i-grid"))}"/></svg>'
        f'{_e(v["label"])}<span class="count" data-count="{_e(v["key"])}">0</span></button>'
        for v in model["views"]
    )
    stats = "\n".join(
        (
            f'          <article class="stat"><span class="stat-label">{_e(s["label"])}</span>'
            f'<strong id="stat-{_e(s["key"])}">0</strong>'
            f'<span class="stat-hint">'
            + (f'<i class="dot dot-{_e(s["dot"])}"></i>' if s.get("dot") else "")
            + f'{_e(s.get("hint", ""))}</span></article>'
        ) if s["key"] != "rate" else
        (
            f'          <article class="stat"><span class="stat-label">{_e(s["label"])}</span>'
            f'<strong id="stat-rate">0%</strong><div class="progress"><i id="progress-bar"></i></div></article>'
        )
        for s in model["stats"]
    )
    priority_options = "\n".join(
        f'              <option value="{_e(p["key"])}">{_e(p["label"])}</option>'
        for p in model["priorities"]
    )
    status_options = "\n".join(
        f'<option value="{_e(c["key"])}">{_e(c["label"])}</option>'
        for c in model["columns"]
    )
    return f'''<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_e(model["name"])} · {_e(model["brand"])}</title>
  <link rel="stylesheet" href="styles.css">
</head>
<body>
{SPRITE}
  <div class="app">
    <aside class="sidebar" aria-label="主导航">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"><svg class="ico"><use href="#i-brand"/></svg></span>
        <div class="brand-text"><strong>{_e(model["brand"])}</strong><small>{_e(model["tagline"])}</small></div>
      </div>
      <button id="new-task" class="btn btn-primary btn-block" type="button">
        <svg class="ico" aria-hidden="true"><use href="#i-plus"/></svg> {_e(model["new_button"])}
      </button>
      <nav class="nav" aria-label="视图">
        <p class="nav-label">工作区</p>
{nav_items}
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
        <div class="crumbs"><span>{_e(model["name"])}</span><span class="sep">/</span><strong id="crumb-view">{_e(model["views"][0]["label"])}</strong></div>
        <div class="top-actions">
          <label class="search">
            <svg class="ico" aria-hidden="true"><use href="#i-search"/></svg>
            <input id="search" type="search" placeholder="搜索{_e(model["search_hint"])}…  Ctrl + K" autocomplete="off" aria-label="搜索{_e(model["search_hint"])}">
          </label>
          <button id="theme-toggle" class="icon-btn" type="button" title="切换明暗主题" aria-label="切换明暗主题"><svg class="ico" aria-hidden="true"><use href="#i-theme"/></svg></button>
          <div class="avatar" title="本地用户">{_e(model["brand"][:1])}</div>
        </div>
      </header>

      <main class="content">
        <section class="stats" aria-label="统计概览">
{stats}
        </section>

        <section class="board-head">
          <div><h1 id="view-title">{_e(model["views"][0]["label"])}</h1><p id="view-desc">管理、筛选并推进你的{_e(model["entity_plural"])}</p></div>
          <div class="board-tools">
            <div class="segmented" role="group" aria-label="视图切换">
              <button class="seg active" type="button" data-layout="board">看板</button>
              <button class="seg" type="button" data-layout="list">列表</button>
            </div>
            <select id="filter-priority" aria-label="按优先级筛选">
              <option value="all">全部优先级</option>
{priority_options}
            </select>
          </div>
        </section>

        <section id="board" class="board" aria-live="polite"></section>
        <section id="list" class="list" hidden aria-live="polite"></section>
        <div id="empty" class="empty" hidden>
          <div class="empty-mark" aria-hidden="true"><svg class="ico"><use href="#i-inbox"/></svg></div>
          <p class="empty-title">{_e(model["empty_title"])}</p>
          <p class="empty-sub">{_e(model["empty_sub"])}</p>
        </div>
      </main>
    </div>
  </div>

  <div id="editor-backdrop" class="backdrop" hidden>
    <div class="editor" role="dialog" aria-modal="true" aria-labelledby="editor-title">
      <div class="editor-head"><h2 id="editor-title">{_e(model["new_title"])}</h2><button id="editor-close" class="icon-btn" type="button" aria-label="关闭"><svg class="ico" aria-hidden="true"><use href="#i-close"/></svg></button></div>
      <form id="editor-form">
        <label class="field"><span>{_e(model["field_title"])}</span><input id="f-title" type="text" required maxlength="120" placeholder="例如：{_e(model["entity"])}示例"></label>
        {extra_fields}
        <label class="field"><span>{_e(model["field_desc"])}</span><textarea id="f-desc" rows="3" maxlength="500" placeholder="补充背景或验收要点（可选）"></textarea></label>
        <div class="field-row">
          <label class="field"><span>{_e(model["field_priority"])}</span><select id="f-priority">{status_to_priority(model)}</select></label>
          <label class="field"><span>{_e(model["field_status"])}</span><select id="f-status">{status_options}</select></label>
        </div>
        <label class="check-line"><input id="f-star" type="checkbox"><span>{_e(model["field_star"])}</span></label>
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


def status_to_priority(model: dict[str, Any]) -> str:
    """编辑器里的优先级下拉（与筛选保持一致，默认中）。"""
    parts = []
    for p in model["priorities"]:
        sel = " selected" if p["key"] == "medium" else ""
        parts.append(f'<option value="{_e(p["key"])}"{sel}>{_e(p["label"])}</option>')
    return "".join(parts)


def render_app_js(model: dict[str, Any]) -> str:
    """按业务模型渲染交互脚本：key、示例数据、视图/状态文案全部注入。"""
    config = {
        "storageKey": model["storage_key"],
        "themeKey": model["storage_key"] + "_theme",
        "exportName": model["export_name"],
        "entity": model["entity"],
        "viewLabels": {v["key"]: v["label"] for v in model["views"]},
        "columns": [[c["key"], c["label"]] for c in model["columns"]],
        "statusLabels": {c["key"]: c["label"] for c in model["columns"]},
        "priorityLabels": {p["key"]: p["label"] for p in model["priorities"]},
        "seed": model["seed"],
    }
    restore, collect = [], []
    timer = ""
    if model.get("assignments"):
        restore.append("$('#f-assignees').value = t && t.assignees ? t.assignees.join('、') : '';")
        collect.append("data.assignees = Array.from(new Set($('#f-assignees').value.split(/[,，、;；]/)"
                       ".map(function (s) { return s.trim(); }).filter(Boolean)));")
    if model.get("deadlines"):
        restore.extend(["$('#f-due').value = t && t.due || '';", "$('#f-before').value = t && t.before || 24;"])
        collect.extend(["data.due = $('#f-due').value;", "data.before = Number($('#f-before').value);"])
        timer = "setInterval(function () { if (!state.dragId) render(); }, 30000);"
    restore_fields = "\n    ".join(restore)
    collect_fields = "\n      ".join(collect)
    cfg = json.dumps(config, ensure_ascii=False, indent=2)
    return f'''/* 由设计规格的 web_app 业务模型确定性渲染；交互骨架标准化，内容来自规格。 */
(function () {{
  'use strict';
  var APP = {cfg};
  var KEY = APP.storageKey;
  var THEME_KEY = APP.themeKey;
  var state = {{ tasks: [], view: 'all', layout: 'board', priority: 'all', query: '', editingId: null, dragId: null }};

  var $ = function (s, root) {{ return (root || document).querySelector(s); }};
  var $$ = function (s, root) {{ return Array.prototype.slice.call((root || document).querySelectorAll(s)); }};

  function uid() {{ return 't_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 7); }}
  function load() {{ try {{ return JSON.parse(localStorage.getItem(KEY) || '[]'); }} catch (e) {{ return []; }} }}
  function save() {{ localStorage.setItem(KEY, JSON.stringify(state.tasks)); }}
  function esc(s) {{ var d = document.createElement('div'); d.textContent = s == null ? '' : String(s); return d.innerHTML; }}
  function relTime(ts) {{
    var diff = Date.now() - ts;
    if (diff < 60000) return '刚刚';
    if (diff < 3600000) return Math.floor(diff / 60000) + ' 分钟前';
    if (diff < 86400000) return Math.floor(diff / 3600000) + ' 小时前';
    return Math.floor(diff / 86400000) + ' 天前';
  }}
  function toast(msg) {{
    var t = $('#toast'); t.textContent = msg; t.hidden = false;
    clearTimeout(toast._t); toast._t = setTimeout(function () {{ t.hidden = true; }}, 2200);
  }}

  function initTheme() {{
    document.documentElement.setAttribute('data-theme', localStorage.getItem(THEME_KEY) || 'light');
  }}
  function toggleTheme() {{
    var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem(THEME_KEY, next);
    toast(next === 'dark' ? '已切换到深色主题' : '已切换到浅色主题');
  }}

  function seed() {{
    if (state.tasks.length) return;
    var now = Date.now();
    state.tasks = APP.seed.map(function (s, i) {{
      return {{ id: uid(), title: s.title, desc: s.desc || '', priority: s.priority || 'medium',
        status: s.status || APP.columns[0][0], star: !!s.star, created: now - i * 3600000 }};
    }});
    save();
  }}

  function matches(t) {{
    if (state.view === 'active' && t.status !== 'active') return false;
    if (state.view === 'done' && t.status !== 'done') return false;
    if (state.view === 'star' && !t.star) return false;
    if (state.priority !== 'all' && t.priority !== state.priority) return false;
    if (state.query) {{
      var q = state.query.toLowerCase();
      if ((t.title || '').toLowerCase().indexOf(q) < 0 && (t.desc || '').toLowerCase().indexOf(q) < 0) return false;
    }}
    return true;
  }}

  function taskInfo(t) {{
    var info = [];
    if (t.assignees && t.assignees.length) info.push('负责人 ' + esc(t.assignees.join('、')));
    if (t.due) {{
      var delta = new Date(t.due).getTime() - Date.now();
      var warning = t.status === 'done' ? '' : delta < 0 ? '已逾期' : delta <= (t.before || 24) * 3600000 ? '即将截止' : '';
      info.push('截止 ' + esc(t.due.replace('T',' ')) + (warning ? ' <b class="priority high">' + warning + '</b>' : ''));
    }}
    return info.length ? '<small class="card-desc" style="display:block">' + info.join('<br>') + '</small>' : '';
  }}
  function cardHTML(t) {{
    var pLabel = APP.priorityLabels[t.priority] || APP.priorityLabels.medium || '中';
    return '<article class="card' + (t.status === 'done' ? ' done' : '') + '" draggable="true" data-id="' + t.id + '">' +
      '<div class="card-top">' +
        '<button class="check" type="button" data-act="toggle" aria-label="切换完成状态"><svg class="ico"><use href="#i-check"/></svg></button>' +
        '<span class="card-title">' + esc(t.title) + '</span>' +
        '<button class="star' + (t.star ? ' on' : '') + '" type="button" data-act="star" aria-label="加星"><svg class="ico"><use href="#i-star"/></svg></button>' +
      '</div>' +
      taskInfo(t) +
      (t.desc ? '<p class="card-desc">' + esc(t.desc) + '</p>' : '') +
      '<div class="card-meta"><span class="badge ' + t.priority + '">' + pLabel + '</span>' +
        '<span class="time">' + relTime(t.created) + '</span></div>' +
      '<div class="card-actions">' +
        '<button class="mini" type="button" data-act="edit">编辑</button>' +
        '<button class="mini" type="button" data-act="next">' + (t.status === APP.columns[0][0] ? '开始' : t.status === 'active' ? '完成' : '重开') + '</button>' +
        '<button class="mini" type="button" data-act="del">删除</button>' +
      '</div></article>';
  }}

  function renderBoard(visible) {{
    $('#board').innerHTML = APP.columns.map(function (c) {{
      var list = visible.filter(function (t) {{ return t.status === c[0]; }});
      return '<section class="column" data-status="' + c[0] + '">' +
        '<div class="column-head"><span class="dot ' + (c[0] === 'done' ? 'dot-ok' : c[0] === 'active' ? 'dot-warn' : '') + '"></span>' +
        c[1] + '<span class="count">' + list.length + '</span></div>' +
        list.map(cardHTML).join('') + '</section>';
    }}).join('');
  }}

  function renderList(visible) {{
    var head = '<div class="row row-head"><span></span><span>' + APP.entity + '</span><span>状态</span><span>优先级</span><span>更新</span></div>';
    var rows = visible.map(function (t) {{
      var statusLabel = APP.statusLabels[t.status] || t.status;
      return '<div class="row" data-id="' + t.id + '">' +
        '<button class="check' + (t.status === 'done' ? ' done' : '') + '" type="button" data-act="toggle"><svg class="ico"><use href="#i-check"/></svg></button>' +
        '<span class="card-title' + (t.status === 'done' ? ' done' : '') + '">' + (t.star ? '<svg class="ico star-inline"><use href="#i-star"/></svg> ' : '') + esc(t.title) + taskInfo(t) + '</span>' +
        '<span>' + statusLabel + '</span>' +
        '<span class="badge ' + t.priority + '">' + (APP.priorityLabels[t.priority] || '中') + '</span>' +
        '<span class="time">' + relTime(t.created) + '</span></div>';
    }}).join('');
    $('#list').innerHTML = head + rows;
  }}

  function render() {{
    var counts = {{ all: state.tasks.length, active: 0, done: 0, star: 0 }};
    state.tasks.forEach(function (t) {{
      if (t.status === 'active') counts.active++;
      if (t.status === 'done') counts.done++;
      if (t.star) counts.star++;
    }});
    $$('[data-count]').forEach(function (el) {{ el.textContent = counts[el.getAttribute('data-count')]; }});
    $('#stat-total').textContent = counts.all;
    $('#stat-active').textContent = counts.active;
    $('#stat-done').textContent = counts.done;
    var rate = counts.all ? Math.round(counts.done / counts.all * 100) : 0;
    $('#stat-rate').textContent = rate + '%';
    $('#progress-bar').style.width = rate + '%';

    var label = APP.viewLabels[state.view] || '';
    $('#crumb-view').textContent = label;
    $('#view-title').textContent = label;
    $$('.nav-item[data-view]').forEach(function (b) {{ b.classList.toggle('active', b.getAttribute('data-view') === state.view); }});

    var visible = state.tasks.filter(matches);
    var isBoard = state.layout === 'board';
    $('#board').hidden = !isBoard;
    $('#list').hidden = isBoard;
    $('#empty').hidden = visible.length > 0;
    if (isBoard) renderBoard(visible); else renderList(visible);
  }}

  function findTask(id) {{ return state.tasks.filter(function (t) {{ return t.id === id; }})[0]; }}
  function actOnCard(id, act) {{
    var t = findTask(id); if (!t) return;
    if (act === 'toggle') {{ t.status = t.status === 'done' ? APP.columns[0][0] : 'done'; toast(t.status === 'done' ? '已标记完成' : '已重新打开'); }}
    else if (act === 'star') {{ t.star = !t.star; toast(t.star ? '已加星' : '已取消加星'); }}
    else if (act === 'next') {{ t.status = t.status === APP.columns[0][0] ? 'active' : t.status === 'active' ? 'done' : APP.columns[0][0]; }}
    else if (act === 'del') {{ state.tasks = state.tasks.filter(function (x) {{ return x.id !== id; }}); toast('已删除'); }}
    else if (act === 'edit') {{ openEditor(t); return; }}
    save(); render();
  }}

  function openEditor(t) {{
    state.editingId = t ? t.id : null;
    $('#editor-title').textContent = t ? '{_e(model["edit_title"])}' : '{_e(model["new_title"])}';
    $('#f-title').value = t ? t.title : '';
    $('#f-desc').value = t ? (t.desc || '') : '';
    {restore_fields}
    $('#f-priority').value = t ? t.priority : 'medium';
    $('#f-status').value = t ? t.status : APP.columns[0][0];
    $('#f-star').checked = t ? !!t.star : false;
    $('#editor-delete').hidden = !t;
    $('#editor-backdrop').hidden = false;
    setTimeout(function () {{ $('#f-title').focus(); }}, 0);
  }}
  function closeEditor() {{ $('#editor-backdrop').hidden = true; state.editingId = null; }}

  function bind() {{
    $('#new-task').addEventListener('click', function () {{ openEditor(null); }});
    $('#theme-toggle').addEventListener('click', toggleTheme);
    $('#editor-close').addEventListener('click', closeEditor);
    $$('[data-close]').forEach(function (b) {{ b.addEventListener('click', closeEditor); }});
    $('#editor-backdrop').addEventListener('click', function (e) {{ if (e.target === this) closeEditor(); }});
    $('#editor-form').addEventListener('submit', function (e) {{
      e.preventDefault();
      var title = $('#f-title').value.trim(); if (!title) return;
      var data = {{ title: title, desc: $('#f-desc').value.trim(), priority: $('#f-priority').value, status: $('#f-status').value, star: $('#f-star').checked }};
      {collect_fields}
      if (state.editingId) {{
        var t = findTask(state.editingId); if (t) Object.keys(data).forEach(function (k) {{ t[k] = data[k]; }});
        toast('已保存修改');
      }} else {{
        data.id = uid(); data.created = Date.now(); state.tasks.push(data); toast('已新建');
      }}
      save(); closeEditor(); render();
    }});
    $('#editor-delete').addEventListener('click', function () {{
      if (!state.editingId) return;
      state.tasks = state.tasks.filter(function (x) {{ return x.id !== state.editingId; }});
      save(); closeEditor(); render(); toast('已删除');
    }});

    $$('.nav-item[data-view]').forEach(function (b) {{
      b.addEventListener('click', function () {{ state.view = b.getAttribute('data-view'); render(); }});
    }});
    $$('.seg[data-layout]').forEach(function (b) {{
      b.addEventListener('click', function () {{
        state.layout = b.getAttribute('data-layout');
        $$('.seg').forEach(function (x) {{ x.classList.toggle('active', x === b); }});
        render();
      }});
    }});
    $('#filter-priority').addEventListener('change', function () {{ state.priority = this.value; render(); }});
    $('#search').addEventListener('input', function () {{ state.query = this.value.trim(); render(); }});

    function cardClick(e) {{
      var card = e.target.closest('[data-id]'); if (!card) return;
      var btn = e.target.closest('[data-act]'); if (!btn) return;
      actOnCard(card.getAttribute('data-id'), btn.getAttribute('data-act'));
    }}
    $('#board').addEventListener('click', cardClick);
    $('#list').addEventListener('click', cardClick);

    $$('#board').forEach(function (board) {{
      board.addEventListener('dragstart', function (e) {{
        var card = e.target.closest('.card'); if (!card) return;
        state.dragId = card.getAttribute('data-id'); card.classList.add('dragging');
      }});
      board.addEventListener('dragend', function () {{ state.dragId = null; $$('.card').forEach(function (c) {{ c.classList.remove('dragging'); }}); }});
      board.addEventListener('dragover', function (e) {{ var col = e.target.closest('.column'); if (col) {{ e.preventDefault(); col.setAttribute('data-drop', '1'); }} }});
      board.addEventListener('dragleave', function (e) {{ var col = e.target.closest('.column'); if (col) col.removeAttribute('data-drop'); }});
      board.addEventListener('drop', function (e) {{
        var col = e.target.closest('.column'); if (!col || !state.dragId) return;
        e.preventDefault(); col.removeAttribute('data-drop');
        var t = findTask(state.dragId); if (t) {{ t.status = col.getAttribute('data-status'); save(); render(); toast('已移动'); }}
      }});
    }});

    $('#export-btn').addEventListener('click', function () {{
      var blob = new Blob([JSON.stringify(state.tasks, null, 2)], {{ type: 'application/json' }});
      var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = APP.exportName; a.click();
      URL.revokeObjectURL(a.href); toast('已导出 ' + state.tasks.length + ' 条');
    }});
    $('#import-file').addEventListener('change', function () {{
      var file = this.files[0]; if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {{
        try {{
          var data = JSON.parse(reader.result);
          if (!Array.isArray(data)) throw new Error('格式错误');
          state.tasks = data.filter(function (x) {{ return x && x.title; }}).map(function (x) {{
            return {{ id: uid(), assignees: Array.isArray(x.assignees) ? x.assignees.filter(function (name) {{ return typeof name === 'string'; }}) : [], due: typeof x.due === 'string' ? x.due : '', before: Number(x.before) || 24, title: x.title, desc: x.desc || '', priority: x.priority || 'medium', status: x.status || APP.columns[0][0], star: !!x.star, created: x.created || Date.now() }};
          }});
          save(); render(); toast('已导入 ' + state.tasks.length + ' 条');
        }} catch (err) {{ toast('导入失败：文件格式不正确'); }}
      }};
      reader.readAsText(file); this.value = '';
    }});

    document.addEventListener('keydown', function (e) {{
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {{ e.preventDefault(); $('#search').focus(); }}
      if (e.key === 'Escape') {{ closeEditor(); if (document.activeElement === $('#search')) {{ $('#search').value = ''; state.query = ''; render(); }} }}
      if (e.key === 'n' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && $('#editor-backdrop').hidden) {{ e.preventDefault(); openEditor(null); }}
    }});
  }}

  initTheme();
  state.tasks = load();
  seed();
  {timer}
  bind();
  render();
}})();
'''


def render_test(model: dict[str, Any]) -> str:
    """渲染自带测试：既验骨架，也验业务内容确实来自规格。"""
    first_seed = model["seed"][0]["title"] if model["seed"] else ""
    return f'''"""网页产物验收测试：骨架 + 业务内容都真实存在。
业务断言确保网页内容确实来自设计规格，而不是写死的通用壳。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = {json.dumps(model["name"], ensure_ascii=False)}
SEED_TITLE = {json.dumps(first_seed, ensure_ascii=False)}


class WebArtifactTest(unittest.TestCase):
    def test_index_exists_and_is_html(self):
        index = ROOT / "index.html"
        self.assertTrue(index.exists(), "缺少 index.html")
        html = index.read_text(encoding="utf-8")
        for tag in ("<!doctype html>", "<html", "</html>", "<body"):
            self.assertIn(tag, html.lower())

    def test_referenced_assets_exist(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for asset in re.findall(r'(?:src|href)=["\\']([^"\\']+)["\\']', html):
            if asset.startswith(("http://", "https://", "#", "data:")):
                continue
            self.assertTrue((ROOT / asset).exists(), f"引用的资源不存在：{{asset}}")

    def test_design_system_tokens_and_dark_theme(self):
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        for token in ("--accent", "--radius", "--font-serif", "--shadow-3", "transition"):
            self.assertIn(token, css, f"缺少设计 token：{{token}}")
        self.assertIn('[data-theme="dark"]', css, "缺少深色主题")

    def test_premium_visual_language(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("<symbol", html, "缺少内联 SVG 图标库")
        self.assertIn('<use href="#i-', html, "界面图标未使用统一线性图标")

    def test_glassmorphism_visual_system(self):
        """玻璃拟态骨架：半透明模糊、渐变氛围底、柔和阴影、大圆角必须齐全。"""
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("backdrop-filter: blur", css, "缺少卡片毛玻璃模糊")
        self.assertIn("rgba(255,255,255,.55)", css, "缺少半透明白卡片底色")
        self.assertIn("radial-gradient", css, "缺少氛围光斑渐变")
        self.assertIn("linear-gradient", css, "缺少品牌色渐变点缀")
        self.assertIn("--glass-blur: 18px", css, "缺少统一玻璃模糊刻度")
        self.assertIn("--shadow-3", css, "缺少柔和扩散投影")
        self.assertIn("--radius: 16px", css, "卡片圆角未放大")

    def test_board_three_views_and_toolbar(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-view="active"', html)
        self.assertIn('data-view="done"', html)
        self.assertIn('data-layout="board"', html)
        self.assertIn('id="filter-priority"', html)
        self.assertIn('id="search"', html)

    def test_script_interactions_and_persistence(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("addEventListener", script)
        self.assertIn("localStorage", script)
        self.assertIn("toggleTheme", script)
        for act in ("toggle", "star", "edit", "del"):
            self.assertIn('"' + act + '"', script)

    def test_business_content_from_spec(self):
        """网页标题与示例数据必须来自设计规格，不能是写死的通用壳。"""
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn(APP_NAME, html, "网页标题未采用规格中的应用名")
        if SEED_TITLE:
            self.assertIn(SEED_TITLE, script, "示例数据未来自规格 web_app.seed")


if __name__ == "__main__":
    unittest.main()
'''


def render_web(filename: str, spec: dict[str, Any] | None) -> str | None:
    """按规格渲染指定的网页文件；识别不出返回 None。"""
    name = filename.replace("\\", "/").split("/")[-1].lower()
    model = build_model(spec)
    if name == "index.html":
        return render_index_html(model)
    if name in ("styles.css", "style.css"):
        return STYLES_CSS
    if name in ("app.js", "main.js"):
        return render_app_js(model)
    if name.startswith("test_") and name.endswith(".py"):
        return render_test(model)
    return None
