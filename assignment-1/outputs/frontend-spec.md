# 前端样式契约：玻璃拟态设计系统

- 设计系统编号：`glassmorphism-v1`　版本：`1.0.0`
- 样式资产：`assets/design-system.css`
- 契约指纹：`sha256:6204bd30e07ff369`

> 这份契约是**固定**的：实现方只能引用下面的 token 与组件配方，不得自行发明色值、圆角与阴影。换台电脑、换一个实现者、重新跑一次流水线，界面都必须是同一套样子。

## 一、设计原则

- 玻璃拟态：半透明玻璃卡叠在柔和渐变底上，层次靠模糊与高光，不靠描边堆叠。
- 一套 token 管到底：颜色、圆角、阴影、字体、动效全部走变量，换主题只改变量不改结构。
- 亮暗双主题成对声明：每个颜色 token 在浅色与深色下都要有对应值，不允许只写一半。
- 可离线：只用系统字体与内联 SVG，不引 CDN、不引图标库、不引外部图片。
- 同一种子必长成同一样：同一份规格在不同机器、不同实现者手里产出同样的界面。

## 二、设计 token（浅色 / 深色成对）

| 分组 | token | 浅色 | 深色 |
|---|---|---|---|
| color | `--bg` | `#eef1fc` | `#12162c` |
| color | `--card` | `rgba(255,255,255,.55)` | `rgba(28,34,62,.55)` |
| color | `--pop` | `rgba(255,255,255,.86)` | `rgba(26,31,58,.90)` |
| color | `--input` | `rgba(255,255,255,.55)` | `rgba(255,255,255,.07)` |
| color | `--glass-strong` | `rgba(255,255,255,.70)` | `rgba(26,31,58,.72)` |
| color | `--fg` | `#232842` | `#eef0fa` |
| color | `--fg-muted` | `#5b6480` | `#a8b0cc` |
| color | `--fg-faint` | `#8b93ac` | `#737c9c` |
| color | `--border` | `rgba(255,255,255,.72)` | `rgba(255,255,255,.13)` |
| color | `--border-strong` | `rgba(255,255,255,.96)` | `rgba(255,255,255,.24)` |
| color | `--hairline` | `rgba(80,90,140,.13)` | `rgba(255,255,255,.09)` |
| color | `--accent` | `#4f46e5` | `#8b8bf5` |
| color | `--accent-2` | `#7c6cf0` | `#a78bfa` |
| color | `--accent-3` | `#16a9b8` | `#2dd4bf` |
| color | `--accent-soft` | `rgba(99,102,241,.12)` | `rgba(139,139,245,.16)` |
| color | `--accent-fg` | `#ffffff` | `#0f1226` |
| color | `--ok` | `#2f9e6e` | `#4ade9f` |
| color | `--ok-soft` | `rgba(47,158,110,.13)` | `rgba(74,222,159,.14)` |
| color | `--warn` | `#b7791f` | `#f0c05a` |
| color | `--warn-soft` | `rgba(214,158,46,.16)` | `rgba(240,192,90,.14)` |
| color | `--high` | `#e05a72` | `#ff8fa3` |
| color | `--high-soft` | `rgba(244,115,138,.14)` | `rgba(255,143,163,.14)` |
| color | `--danger` | `#d9455f` | `#ff8fa3` |
| elevation | `--sheen` | `inset 0 1px 0 rgba(255,255,255,.6)` | `inset 0 1px 0 rgba(255,255,255,.08)` |
| elevation | `--shadow-1` | `0 2px 10px rgba(60,70,130,.06)` | `0 2px 10px rgba(0,0,0,.28)` |
| elevation | `--shadow-2` | `0 8px 28px rgba(60,70,130,.10), 0 2px 8px rgba(60,70,130,.05)` | `0 10px 30px rgba(0,0,0,.40)` |
| elevation | `--shadow-3` | `0 22px 54px rgba(60,70,130,.18), 0 6px 16px rgba(60,70,130,.09)` | `0 24px 60px rgba(0,0,0,.58), 0 6px 18px rgba(0,0,0,.38)` |
| elevation | `--shadow-glow` | `0 10px 28px rgba(99,102,241,.30)` | `0 10px 30px rgba(139,139,245,.28)` |
| shape | `--radius` | `16px` | `16px` |
| shape | `--radius-lg` | `20px` | `20px` |
| shape | `--radius-pill` | `999px` | `999px` |
| typography | `--font` | `-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif` | `-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif` |
| typography | `--font-serif` | `Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif` | `Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif` |
| typography | `--mono` | `ui-monospace, SFMono-Regular, Consolas, monospace` | `ui-monospace, SFMono-Regular, Consolas, monospace` |
| motion | `--t-fast` | `.14s ease` | `.14s ease` |
| motion | `--t-med` | `.24s cubic-bezier(.2,.7,.2,1)` | `.24s cubic-bezier(.2,.7,.2,1)` |
| layout | `--sidebar-w` | `236px` | `236px` |
| effect | `--glass-blur` | `18px` | `18px` |

## 三、组件配方

### 应用外壳（`app-shell`）

- 选择器：`.app / .sidebar / .main`
- 用途：左侧固定导航 + 右侧内容区的两栏骨架
- 必须使用：`--sidebar-w`、`--glass-strong`、`--glass-blur`、`--border`
- 交互态：sidebar 在 ≤900px 收窄为 64px 图标条

### 顶栏（`topbar`）

- 选择器：`.topbar / .breadcrumbs / .search / .avatar`
- 用途：页面标题、面包屑、搜索框与用户头像
- 必须使用：`--glass-strong`、`--border`、`--fg-muted`、`--accent`、`--radius`
- 交互态：搜索框 focus 时边框换 --accent-2 并加 3px 焦点环

### 指标卡（`stat-card`）

- 选择器：`.stat / .stat strong / .progress`
- 用途：顶部四个关键指标，数字用衬线渐变字
- 必须使用：`--card`、`--radius-lg`、`--shadow-2`、`--accent`、`--accent-2`、`--accent-3`
- 交互态：hover 上浮 3px 并换 --shadow-3

### 看板列（`board-column`）

- 选择器：`.column / .column[data-drop]`
- 用途：三列并排的工作区容器
- 必须使用：`--radius-lg`、`--border`、`--accent-soft`、`--accent-2`
- 交互态：拖拽悬停时整列换 --accent-soft 底色

### 玻璃卡片（`card`）

- 选择器：`.card / .card-top / .card-desc / .card-meta`
- 用途：承载单条记录的主容器
- 必须使用：`--card`、`--radius`、`--shadow-1`、`--shadow-3`、`--border-strong`、`--glass-blur`
- 交互态：hover 上浮 4px；拖拽中整体半透明

### 状态标签（`badge`）

- 选择器：`.badge.high / .badge.medium / .badge.low`
- 用途：优先级与状态标识
- 必须使用：`--high`、`--high-soft`、`--warn`、`--warn-soft`、`--fg-muted`、`--radius-pill`
- 交互态：标签必须带文字，不许只靠颜色表意

### 按钮（`button`）

- 选择器：`.btn / .btn-primary / .btn-danger / .icon-btn`
- 用途：主次操作与图标操作
- 必须使用：`--accent`、`--accent-2`、`--accent-fg`、`--shadow-glow`、`--radius`
- 交互态：hover 上浮 1-2px；active 下沉 1px；主按钮渐变底

### 表单控件（`form`）

- 选择器：`.field / .search / .editor .field input`
- 用途：输入框、下拉、文本域
- 必须使用：`--input`、`--border`、`--accent-2`、`--radius`、`--fg`
- 交互态：focus 边框换 --accent-2 并加 3px 焦点环

### 列表与表格（`list-table`）

- 选择器：`.list / .row / .row-head`
- 用途：玻璃容器里的表格行
- 必须使用：`--card`、`--radius-lg`、`--hairline`、`--fg-muted`
- 交互态：行 hover 铺 --accent-soft 底

### 空状态（`empty-state`）

- 选择器：`.empty / .empty-mark`
- 用途：没有数据时的占位
- 必须使用：`--card`、`--radius-lg`、`--accent`、`--fg-muted`
- 交互态：静态展示

### 轻提示（`toast`）

- 选择器：`.toast`
- 用途：操作结果的一行反馈
- 必须使用：`--shadow-3`、`--radius`
- 交互态：固定底部居中，自动消失

### 弹层编辑器（`modal`）

- 选择器：`.backdrop / .editor`
- 用途：新建与编辑表单
- 必须使用：`--pop`、`--border-strong`、`--shadow-3`、`--radius-lg`
- 交互态：背景强模糊遮罩，焦点在弹层内

### 图标（`icon`）

- 选择器：`.ico`
- 用途：内联 SVG 线性图标
- 必须使用：`--fg`、`--accent`、`--fg-faint`
- 交互态：默认 1.7px 描边，随文字颜色走

## 四、布局骨架

- **shell**：display:grid; grid-template-columns: var(--sidebar-w) 1fr; min-height:100vh
- **sidebar**：width var(--sidebar-w)（236px），sticky 顶栏、占满一屏高
- **content**：max-width 1320px 居中，padding 24px 26px 40px
- **board**：三列等宽 grid，gap 16px，align-items:start
- **stats**：四列等宽 grid，gap 16px
- **spacing_base**：4px 基数，常用间距 8 / 12 / 16 / 24 / 26
- **breakpoints**：{'900px': '侧栏收为 64px 图标条；指标卡两列；看板单列'}

## 五、硬性规则

1. 颜色只从 token 取：实现里不许出现裸 hex / rgb 色值，色值只能出现在 :root 与 [data-theme="dark"] 两段。
2. 圆角只用 --radius / --radius-lg / --radius-pill 三档，不许自定义中间值。
3. 阴影只用 --shadow-1 / --shadow-2 / --shadow-3 / --shadow-glow / --sheen 五档。
4. 字体只用 --font / --font-serif / --mono 三档：正文用 --font，标题数字可用 --font-serif，编号与代码用 --mono。
5. 玻璃表面必须同时具备半透明底色与 backdrop-filter: blur(var(--glass-blur)) saturate(1.5)，缺一不成立。
6. 亮暗双主题成对声明：新增颜色 token 必须在浅色与深色两段都给出值，否则深色主题会漏底。
7. 动效只用 --t-fast（.14s ease）与 --t-med（.24s cubic-bezier(.2,.7,.2,1)）两档。
8. 图标一律内联 SVG，1.7px 描边、随 currentColor 走，不引第三方图标库。
9. 不引外部字体、CDN 样式与图片资源，界面必须在完全离线的机器上正常显示。
10. 焦点可见：所有可交互元素都要有 :focus-visible 轮廓（2px solid var(--accent)），不许 outline:none 了事。
11. 状态不靠颜色单独表意：标签与提示必须同时有文字。
12. 同一份设计规格产出的界面必须一致：换机器、换实现者、重新跑流水线，token 与组件配方都不许改。

## 六、无障碍

- 正文与背景对比度不低于 4.5:1，次要文字不低于 3:1。
- 键盘可达：Tab 顺序与视觉顺序一致，弹层打开后焦点进入弹层。
- 动效时长不超过 --t-med，不做持续循环动画。
- 表格与列表用语义标签（table / thead / tbody），状态变化有文字说明。

## 七、可直接使用的样式表

下面这段就是入库资产 `assets/design-system.css` 的内容，实现方直接引用或整份贴进项目，不要改写：

```css
/* 标准化设计系统：玻璃拟态（Glassmorphism）。所有颜色/尺寸走 token，亮暗双主题成对声明。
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
.editor { width: min(480px, 100%); background: var(--pop); -webkit-backdrop-filter: blur(30px) saturate(1.6); backdrop-filter: blur(30px) saturate(1.6); border: 1px solid var(--border-strong); border-radius: var(--radius-lg); box-shadow: var(--shadow-3); padding: 22px 24px; }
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
```
