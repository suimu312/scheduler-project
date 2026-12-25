# -*- coding: utf-8 -*-
"""固定前端样式契约：设计规格里的「前端长什么样」由这里说了算。

为什么要有这个模块
------------------
设计规格只写需求与任务时，「界面长什么样」就没人管了：谁去实现谁自由发挥，
换台电脑、换个智能体、重新跑一次，成果的配色、圆角、阴影、字体、间距全都变。
本模块把一套设计系统（玻璃拟态）固化成**数据**：token、组件配方、布局、硬性规则。

三条纪律，跟「模型只是节点、判定归程序」一条线：
1. **样式不由模型写**。token 与组件配方是写死的常量，模型只能在任务描述里引用，
   不能自己发明色值与圆角——这样不同机器、多次运行出来的界面才一致。
2. **契约可核对**。``build()`` 返回的指纹（sha256）写进产物，两次跑必须相同；
   ``validate_frontend`` 按规则反查设计任务有没有真的用上 token。
3. **契约可落地**。``to_css()`` 直接吐出可直接贴进实现的样式表（来自
   ``assets/design-system.css`` 这份入库资产），下游不需要再猜一遍。

CSS 资产是唯一事实来源：``assets/design-system.css``。
``tokens`` 从它里面解析出来，解析不出来才退回内置常量（文件缺失时仍能跑完流水线）。
"""

from __future__ import annotations

import hashlib
import pathlib
import re
from typing import Any, Dict, List, Optional

# 设计系统标识写进产物与需求条目，下游据此判断「用的是哪一套样式」
DESIGN_SYSTEM_ID = "glassmorphism-v1"
DESIGN_SYSTEM_NAME = "玻璃拟态设计系统"
DESIGN_SYSTEM_VERSION = "1.0.0"

ASSET_RELATIVE = "assets/design-system.css"
ASSET_PATH = pathlib.Path(__file__).resolve().parent.parent / ASSET_RELATIVE

# token 分类：决定 md 里怎么分组，也决定「哪类 token 不能硬编码」的检查范围
TOKEN_GROUPS: Dict[str, tuple] = {
    "color": (
        "bg", "card", "pop", "input", "glass-strong",
        "fg", "fg-muted", "fg-faint",
        "border", "border-strong", "hairline",
        "accent", "accent-2", "accent-3", "accent-soft", "accent-fg",
        "ok", "ok-soft", "warn", "warn-soft", "high", "high-soft", "danger",
    ),
    "elevation": ("shadow-1", "shadow-2", "shadow-3", "shadow-glow", "sheen"),
    "shape": ("radius", "radius-lg", "radius-pill"),
    "typography": ("font", "font-serif", "mono"),
    "motion": ("t-fast", "t-med"),
    "layout": ("sidebar-w",),
    "effect": ("glass-blur",),
}
_TOKEN_GROUP_OF: Dict[str, str] = {
    name: group for group, names in TOKEN_GROUPS.items() for name in names
}

# CSS 资产缺失时的兜底 token（值与入库资产一致，解析失败才用）
_FALLBACK_LIGHT: Dict[str, str] = {
    "bg": "#eef1fc", "card": "rgba(255,255,255,.55)", "pop": "rgba(255,255,255,.86)",
    "input": "rgba(255,255,255,.55)", "glass-strong": "rgba(255,255,255,.70)",
    "fg": "#232842", "fg-muted": "#5b6480", "fg-faint": "#8b93ac",
    "border": "rgba(255,255,255,.72)", "border-strong": "rgba(255,255,255,.96)",
    "hairline": "rgba(80,90,140,.13)",
    "accent": "#4f46e5", "accent-2": "#7c6cf0", "accent-3": "#16a9b8",
    "accent-soft": "rgba(99,102,241,.12)", "accent-fg": "#ffffff",
    "ok": "#2f9e6e", "ok-soft": "rgba(47,158,110,.13)",
    "warn": "#b7791f", "warn-soft": "rgba(214,158,46,.16)",
    "high": "#e05a72", "high-soft": "rgba(244,115,138,.14)", "danger": "#d9455f",
    "glass-blur": "18px",
    "sheen": "inset 0 1px 0 rgba(255,255,255,.6)",
    "shadow-1": "0 2px 10px rgba(60,70,130,.06)",
    "shadow-2": "0 8px 28px rgba(60,70,130,.10), 0 2px 8px rgba(60,70,130,.05)",
    "shadow-3": "0 22px 54px rgba(60,70,130,.18), 0 6px 16px rgba(60,70,130,.09)",
    "shadow-glow": "0 10px 28px rgba(99,102,241,.30)",
    "radius": "16px", "radius-lg": "20px", "radius-pill": "999px",
    "font": '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif',
    "font-serif": 'Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif',
    "mono": "ui-monospace, SFMono-Regular, Consolas, monospace",
    "t-fast": ".14s ease", "t-med": ".24s cubic-bezier(.2,.7,.2,1)",
    "sidebar-w": "236px",
}
_FALLBACK_DARK: Dict[str, str] = {
    "bg": "#12162c", "card": "rgba(28,34,62,.55)", "pop": "rgba(26,31,58,.90)",
    "input": "rgba(255,255,255,.07)", "glass-strong": "rgba(26,31,58,.72)",
    "fg": "#eef0fa", "fg-muted": "#a8b0cc", "fg-faint": "#737c9c",
    "border": "rgba(255,255,255,.13)", "border-strong": "rgba(255,255,255,.24)",
    "hairline": "rgba(255,255,255,.09)",
    "accent": "#8b8bf5", "accent-2": "#a78bfa", "accent-3": "#2dd4bf",
    "accent-soft": "rgba(139,139,245,.16)", "accent-fg": "#0f1226",
    "ok": "#4ade9f", "ok-soft": "rgba(74,222,159,.14)",
    "warn": "#f0c05a", "warn-soft": "rgba(240,192,90,.14)",
    "high": "#ff8fa3", "high-soft": "rgba(255,143,163,.14)", "danger": "#ff8fa3",
    "sheen": "inset 0 1px 0 rgba(255,255,255,.08)",
    "shadow-1": "0 2px 10px rgba(0,0,0,.28)",
    "shadow-2": "0 10px 30px rgba(0,0,0,.40)",
    "shadow-3": "0 24px 60px rgba(0,0,0,.58), 0 6px 18px rgba(0,0,0,.38)",
    "shadow-glow": "0 10px 30px rgba(139,139,245,.28)",
}

# 设计原则：写在最前面，是下面所有 token 与规则的理由
PRINCIPLES: List[str] = [
    "玻璃拟态：半透明玻璃卡叠在柔和渐变底上，层次靠模糊与高光，不靠描边堆叠。",
    "一套 token 管到底：颜色、圆角、阴影、字体、动效全部走变量，换主题只改变量不改结构。",
    "亮暗双主题成对声明：每个颜色 token 在浅色与深色下都要有对应值，不允许只写一半。",
    "可离线：只用系统字体与内联 SVG，不引 CDN、不引图标库、不引外部图片。",
    "同一种子必长成同一样：同一份规格在不同机器、不同实现者手里产出同样的界面。",
]

# 组件配方：每个组件写清选择器、用途、必须用到的 token、必备交互态
COMPONENTS: List[Dict[str, Any]] = [
    {
        "id": "app-shell",
        "name": "应用外壳",
        "selector": ".app / .sidebar / .main",
        "usage": "左侧固定导航 + 右侧内容区的两栏骨架",
        "tokens": ["--sidebar-w", "--glass-strong", "--glass-blur", "--border"],
        "states": ["sidebar 在 ≤900px 收窄为 64px 图标条"],
    },
    {
        "id": "topbar",
        "name": "顶栏",
        "selector": ".topbar / .breadcrumbs / .search / .avatar",
        "usage": "页面标题、面包屑、搜索框与用户头像",
        "tokens": ["--glass-strong", "--border", "--fg-muted", "--accent", "--radius"],
        "states": ["搜索框 focus 时边框换 --accent-2 并加 3px 焦点环"],
    },
    {
        "id": "stat-card",
        "name": "指标卡",
        "selector": ".stat / .stat strong / .progress",
        "usage": "顶部四个关键指标，数字用衬线渐变字",
        "tokens": ["--card", "--radius-lg", "--shadow-2", "--accent", "--accent-2", "--accent-3"],
        "states": ["hover 上浮 3px 并换 --shadow-3"],
    },
    {
        "id": "board-column",
        "name": "看板列",
        "selector": ".column / .column[data-drop]",
        "usage": "三列并排的工作区容器",
        "tokens": ["--radius-lg", "--border", "--accent-soft", "--accent-2"],
        "states": ["拖拽悬停时整列换 --accent-soft 底色"],
    },
    {
        "id": "card",
        "name": "玻璃卡片",
        "selector": ".card / .card-top / .card-desc / .card-meta",
        "usage": "承载单条记录的主容器",
        "tokens": ["--card", "--radius", "--shadow-1", "--shadow-3", "--border-strong", "--glass-blur"],
        "states": ["hover 上浮 4px；拖拽中整体半透明"],
    },
    {
        "id": "badge",
        "name": "状态标签",
        "selector": ".badge.high / .badge.medium / .badge.low",
        "usage": "优先级与状态标识",
        "tokens": ["--high", "--high-soft", "--warn", "--warn-soft", "--fg-muted", "--radius-pill"],
        "states": ["标签必须带文字，不许只靠颜色表意"],
    },
    {
        "id": "button",
        "name": "按钮",
        "selector": ".btn / .btn-primary / .btn-danger / .icon-btn",
        "usage": "主次操作与图标操作",
        "tokens": ["--accent", "--accent-2", "--accent-fg", "--shadow-glow", "--radius"],
        "states": ["hover 上浮 1-2px；active 下沉 1px；主按钮渐变底"],
    },
    {
        "id": "form",
        "name": "表单控件",
        "selector": ".field / .search / .editor .field input",
        "usage": "输入框、下拉、文本域",
        "tokens": ["--input", "--border", "--accent-2", "--radius", "--fg"],
        "states": ["focus 边框换 --accent-2 并加 3px 焦点环"],
    },
    {
        "id": "list-table",
        "name": "列表与表格",
        "selector": ".list / .row / .row-head",
        "usage": "玻璃容器里的表格行",
        "tokens": ["--card", "--radius-lg", "--hairline", "--fg-muted"],
        "states": ["行 hover 铺 --accent-soft 底"],
    },
    {
        "id": "empty-state",
        "name": "空状态",
        "selector": ".empty / .empty-mark",
        "usage": "没有数据时的占位",
        "tokens": ["--card", "--radius-lg", "--accent", "--fg-muted"],
        "states": ["静态展示"],
    },
    {
        "id": "toast",
        "name": "轻提示",
        "selector": ".toast",
        "usage": "操作结果的一行反馈",
        "tokens": ["--shadow-3", "--radius"],
        "states": ["固定底部居中，自动消失"],
    },
    {
        "id": "modal",
        "name": "弹层编辑器",
        "selector": ".backdrop / .editor",
        "usage": "新建与编辑表单",
        "tokens": ["--pop", "--border-strong", "--shadow-3", "--radius-lg"],
        "states": ["背景强模糊遮罩，焦点在弹层内"],
    },
    {
        "id": "icon",
        "name": "图标",
        "selector": ".ico",
        "usage": "内联 SVG 线性图标",
        "tokens": ["--fg", "--accent", "--fg-faint"],
        "states": ["默认 1.7px 描边，随文字颜色走"],
    },
]

# 布局骨架：栅格、间距、响应式断点
LAYOUT: Dict[str, Any] = {
    "shell": "display:grid; grid-template-columns: var(--sidebar-w) 1fr; min-height:100vh",
    "sidebar": "width var(--sidebar-w)（236px），sticky 顶栏、占满一屏高",
    "content": "max-width 1320px 居中，padding 24px 26px 40px",
    "board": "三列等宽 grid，gap 16px，align-items:start",
    "stats": "四列等宽 grid，gap 16px",
    "spacing_base": "4px 基数，常用间距 8 / 12 / 16 / 24 / 26",
    "breakpoints": {"900px": "侧栏收为 64px 图标条；指标卡两列；看板单列"},
}

# 硬性规则：实现时逐条对照，违反就是「样式会随机」
RULES: List[str] = [
    "颜色只从 token 取：实现里不许出现裸 hex / rgb 色值，色值只能出现在 :root 与 [data-theme=\"dark\"] 两段。",
    "圆角只用 --radius / --radius-lg / --radius-pill 三档，不许自定义中间值。",
    "阴影只用 --shadow-1 / --shadow-2 / --shadow-3 / --shadow-glow / --sheen 五档。",
    "字体只用 --font / --font-serif / --mono 三档：正文用 --font，标题数字可用 --font-serif，编号与代码用 --mono。",
    "玻璃表面必须同时具备半透明底色与 backdrop-filter: blur(var(--glass-blur)) saturate(1.5)，缺一不成立。",
    "亮暗双主题成对声明：新增颜色 token 必须在浅色与深色两段都给出值，否则深色主题会漏底。",
    "动效只用 --t-fast（.14s ease）与 --t-med（.24s cubic-bezier(.2,.7,.2,1)）两档。",
    "图标一律内联 SVG，1.7px 描边、随 currentColor 走，不引第三方图标库。",
    "不引外部字体、CDN 样式与图片资源，界面必须在完全离线的机器上正常显示。",
    "焦点可见：所有可交互元素都要有 :focus-visible 轮廓（2px solid var(--accent)），不许 outline:none 了事。",
    "状态不靠颜色单独表意：标签与提示必须同时有文字。",
    "同一份设计规格产出的界面必须一致：换机器、换实现者、重新跑流水线，token 与组件配方都不许改。",
]

# 无障碍与可用性
A11Y: List[str] = [
    "正文与背景对比度不低于 4.5:1，次要文字不低于 3:1。",
    "键盘可达：Tab 顺序与视觉顺序一致，弹层打开后焦点进入弹层。",
    "动效时长不超过 --t-med，不做持续循环动画。",
    "表格与列表用语义标签（table / thead / tbody），状态变化有文字说明。",
]

_VAR_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")


def _read_asset() -> str:
    try:
        return ASSET_PATH.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def _block(css: str, selector: str) -> str:
    """取出某个选择器后面第一个 {...} 里的内容（这份 CSS 里块内没有嵌套）。"""
    index = css.find(selector)
    if index < 0:
        return ""
    start = css.find("{", index)
    if start < 0:
        return ""
    depth, position = 0, start
    while position < len(css):
        char = css[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return css[start + 1:position]
        position += 1
    return ""


def _tokens_in(block: str) -> Dict[str, str]:
    return {name.lstrip("-"): value.strip()
            for name, value in _VAR_RE.findall(block)}


def parse_tokens(css: str) -> Dict[str, Dict[str, str]]:
    """从 CSS 资产里解析浅色/深色两套 token。解析不到就用内置兜底。"""
    light = _tokens_in(_block(css, ":root"))
    dark = _tokens_in(_block(css, '[data-theme="dark"]'))
    return {
        "light": light or dict(_FALLBACK_LIGHT),
        "dark": dark or dict(_FALLBACK_DARK),
    }


def _grouped(tokens: Dict[str, str]) -> Dict[str, Dict[str, str]]:
    grouped: Dict[str, Dict[str, str]] = {group: {} for group in TOKEN_GROUPS}
    for name, value in tokens.items():
        grouped[_TOKEN_GROUP_OF.get(name, "other")][name] = value
    return {group: values for group, values in grouped.items() if values}


def build() -> Dict[str, Any]:
    """构造前端样式契约（纯数据，调用方不该改它）。"""
    css = _read_asset()
    parsed = parse_tokens(css)
    light, dark = parsed["light"], parsed["dark"]
    spec: Dict[str, Any] = {
        "id": DESIGN_SYSTEM_ID,
        "name": DESIGN_SYSTEM_NAME,
        "version": DESIGN_SYSTEM_VERSION,
        "asset": ASSET_RELATIVE,
        "asset_sha256": hashlib.sha256(css.encode("utf-8")).hexdigest() if css else "",
        "principles": list(PRINCIPLES),
        "tokens": {
            "light": _grouped(light),
            "dark": _grouped(dark),
        },
        "components": [dict(component) for component in COMPONENTS],
        "layout": dict(LAYOUT),
        "rules": list(RULES),
        "a11y": list(A11Y),
    }
    spec["fingerprint"] = fingerprint(spec)
    return spec


def fingerprint(spec: Dict[str, Any]) -> str:
    """契约指纹：同一套设计系统必须同一个指纹，两次跑产物可核对。"""
    payload = {
        "id": spec.get("id"),
        "version": spec.get("version"),
        "asset_sha256": spec.get("asset_sha256"),
        "tokens": spec.get("tokens"),
        "components": spec.get("components"),
        "layout": spec.get("layout"),
        "rules": spec.get("rules"),
    }
    raw = repr(sorted(payload.items(), key=lambda item: item[0])).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()[:16]


def token_table(spec: Dict[str, Any]) -> List[Dict[str, str]]:
    """浅色/深色并排的 token 表，md 与需求条目都用它。

    深色段没重声明的 token（圆角、字体、动效等）按 CSS 层叠规则继承浅色值，
    这里补成同一个值——表里写的是「该主题下的实际取值」，不是「是否被重写」。
    """
    rows: List[Dict[str, str]] = []
    light = spec.get("tokens", {}).get("light", {})
    dark = spec.get("tokens", {}).get("dark", {})
    for group, values in light.items():
        for name, value in values.items():
            dark_value = dark.get(group, {}).get(name) or value
            rows.append({
                "group": group,
                "token": "--" + name,
                "light": value,
                "dark": dark_value,
            })
    return rows


def css_text(spec: Optional[Dict[str, Any]] = None) -> str:
    """可直接贴进实现的样式表（来自入库资产 assets/design-system.css）。"""
    css = _read_asset()
    if css:
        return css
    # 资产缺失时至少给出 token 段，别让下游拿到空文件
    tokens = (spec or build()).get("tokens", {})
    lines = [":root {"]
    for name, value in (tokens.get("light") or {}).items():
        for group_values in [value]:
            if isinstance(group_values, dict):
                for inner, inner_value in group_values.items():
                    lines.append(f"  --{inner}: {inner_value};")
    lines.append("}")
    lines.append("")
    lines.append('[data-theme="dark"] {')
    for group_values in (tokens.get("dark") or {}).values():
        for inner, inner_value in group_values.items():
            lines.append(f"  --{inner}: {inner_value};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def requirement_item(spec: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """需求规格里那条「前端样式固定」的条目。

    由程序生成而不是模型写：样式约束必须是确定的一条，不能每次措辞都不一样。
    """
    current = spec or build()
    system_id = current.get("id", DESIGN_SYSTEM_ID)
    return {
        "title": "固定前端样式",
        "ears": (
            f"WHEN 用户打开本系统的任一界面, THE SYSTEM SHALL 按固定设计系统 "
            f"{system_id} 呈现界面（颜色、圆角、阴影、字体、模糊与动效一律取自 "
            f"frontend-spec.json 中定义的 token，禁止在实现里硬编码色值与尺寸）"
        ),
        "priority": "must",
        "source": f"作业1 固定前端契约（{system_id}）",
        "origin": "design-system",
        "design_system": system_id,
        "acceptance": [
            "GIVEN 打开任一界面, WHEN 统计该界面声明的颜色值, "
            "THEN 全部来自 frontend-spec.json 的 CSS 变量且没有硬编码色值",
            "GIVEN 在浅色主题与深色主题之间切换, WHEN 任一界面重新渲染, "
            "THEN 表面、边框与文字颜色全部随主题变量变化且布局尺寸保持不变",
            "GIVEN 检查任一界面的圆角与阴影, WHEN 对照 frontend-spec.json 的 token 表, "
            "THEN 取值只有 --radius、--radius-lg、--radius-pill 与五档阴影变量",
        ],
    }


def validate_frontend(spec: Dict[str, Any], requirement: Dict[str, Any],
                      cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    """反查设计规格有没有真的用上这套样式。

    只报 major 不报 blocker：样式没写好可以改，但不该让整条流水线判失败。
    """
    findings: List[Dict[str, str]] = []
    contract = spec.get("frontend") if isinstance(spec, dict) else None
    system_id = (contract or {}).get("id", DESIGN_SYSTEM_ID)
    token_names = [row["token"] for row in token_table(contract or build())]
    tasks = spec.get("tasks", []) if isinstance(spec, dict) else []
    ui_tasks = [t for t in tasks
                if str(t.get("module", "")).lower() in ("ui", "web", "frontend", "view")
                or str(t.get("kind", "")).lower() in ("ui", "frontend")]
    if not ui_tasks:
        findings.append({
            "severity": "major", "target": "tasks",
            "message": f"设计规格没有任何前端界面任务，界面样式将由实现方自由发挥，成果会随机",
            "fix": f"补一个前端任务，模块标 ui，描述里写明按 {system_id} 的 token 实现",
        })
        return findings
    for task in ui_tasks:
        text = " ".join([
            str(task.get("description", "")),
            " ".join(str(x) for x in task.get("acceptance", []) or []),
        ])
        hit = [name for name in token_names if name in text]
        if len(hit) < 3:
            findings.append({
                "severity": "major", "target": task.get("task_id", "ui"),
                "message": f"前端任务只引用了 {len(hit)} 个设计 token，样式细节仍可能各自发挥",
                "fix": f"在描述里写明所用 token（至少 --accent、--card、--radius、--shadow-2 等）"
                       f"，并附上 {system_id} 的 frontend-spec.json 引用",
            })
    return findings


def to_markdown(spec: Optional[Dict[str, Any]] = None) -> str:
    """前端样式契约 → Markdown（人读版，也是交付说明书的一部分）。"""
    current = spec or build()
    lines = [
        f"# 前端样式契约：{current.get('name', DESIGN_SYSTEM_NAME)}",
        "",
        f"- 设计系统编号：`{current.get('id', '')}`　版本：`{current.get('version', '')}`",
        f"- 样式资产：`{current.get('asset', '')}`",
        f"- 契约指纹：`{current.get('fingerprint', '')}`",
        "",
        "> 这份契约是**固定**的：实现方只能引用下面的 token 与组件配方，不得自行发明色值、"
        "圆角与阴影。换台电脑、换一个实现者、重新跑一次流水线，界面都必须是同一套样子。",
        "",
        "## 一、设计原则",
        "",
    ]
    for item in current.get("principles", []):
        lines.append(f"- {item}")
    lines += ["", "## 二、设计 token（浅色 / 深色成对）", "",
              "| 分组 | token | 浅色 | 深色 |", "|---|---|---|---|"]
    for row in token_table(current):
        lines.append(f"| {row['group']} | `{row['token']}` | `{row['light']}` | `{row['dark']}` |")
    lines += ["", "## 三、组件配方", ""]
    for component in current.get("components", []):
        lines.append(f"### {component.get('name', '')}（`{component.get('id', '')}`）")
        lines.append("")
        lines.append(f"- 选择器：`{component.get('selector', '')}`")
        lines.append(f"- 用途：{component.get('usage', '')}")
        lines.append(f"- 必须使用：{'、'.join('`' + t + '`' for t in component.get('tokens', []))}")
        for state in component.get("states", []):
            lines.append(f"- 交互态：{state}")
        lines.append("")
    lines += ["## 四、布局骨架", ""]
    for key, value in (current.get("layout") or {}).items():
        lines.append(f"- **{key}**：{value}")
    lines += ["", "## 五、硬性规则", ""]
    for index, rule in enumerate(current.get("rules", []), start=1):
        lines.append(f"{index}. {rule}")
    lines += ["", "## 六、无障碍", ""]
    for item in current.get("a11y", []):
        lines.append(f"- {item}")
    lines += ["", "## 七、可直接使用的样式表", "",
              "下面这段就是入库资产 `assets/design-system.css` 的内容，"
              "实现方直接引用或整份贴进项目，不要改写：", "", "```css"]
    lines.append(css_text(current).rstrip())
    lines.append("```")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def prompt_summary(spec: Optional[Dict[str, Any]] = None, limit: int = 40) -> str:
    """给模型看的紧凑版：token 清单 + 组件清单 + 规则。

    live 模式把这段塞进设计提示词，模型照着写任务描述，不会自己发明样式。
    """
    current = spec or build()
    rows = token_table(current)
    shown = rows[:limit]
    lines = [
        f"固定设计系统 {current.get('id', '')}（{current.get('name', '')}）"
        f"，样式资产 {current.get('asset', '')}，契约指纹 {current.get('fingerprint', '')}",
        "所有颜色/圆角/阴影/字体/动效必须取自下面的 token，禁止硬编码色值与尺寸：",
    ]
    for row in shown:
        lines.append(f"  {row['token']}：浅色 {row['light']}｜深色 {row['dark']}")
    if len(rows) > limit:
        lines.append(f"  （其余 {len(rows) - limit} 个 token 见 frontend-spec.json）")
    lines.append("组件配方：" + "；".join(
        f"{c.get('name')}({c.get('selector')})" for c in current.get("components", [])))
    lines.append("硬性规则：")
    for rule in current.get("rules", [])[:6]:
        lines.append("  - " + rule)
    return "\n".join(lines)
