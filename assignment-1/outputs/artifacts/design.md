---
id: a1-20261222-121838-e7ef1a/design
kind: design
status: approved
version: 1
inputs: [requirement.v1]
created: 2026-12-22T12:22:41+08:00
---

# 设计规格（施工图）：实验室设备借用登记与管理平台设计规格

- 规格编号：`SPEC-001`　需求基线：`REQ-001`
- 目标：确保实验室设备借用管理的便捷性和准确性
- 任务数：10　并行波次：5　关键路径：T1 → T2 → T6 → T9 → T10（12 点）

## 一、任务清单

| 任务 | 名称 | 模块 | 依赖 | 承接需求 | 验证方式 | 工作量 |
|---|---|---|---|---|---|---|
| T1 | 设备借用登记功能实现 | store | — | R1 | 验证系统是否正确记录了所有必要信息 | M |
| T2 | 设备状态查询功能实现 | query | T1 | R2 | 验证系统是否正确显示了设备状态 | M |
| T3 | 设备超期提醒功能实现 | notify | T1 | R3 | 验证系统是否在设备借用超期时发送了提醒 | M |
| T4 | 贵重设备审批流程实现 | approve | T1 | R4 | 验证系统是否正确启动了审批流程 | M |
| T5 | 设备使用次数报表生成功能实现 | report | T1 | R5 | 验证系统是否正确生成了报表 | M |
| T6 | 手机端兼容性测试 | test | T1, T2, T3, T4, T5 | R6 | 在手机端执行所有功能测试 | M |
| T7 | 实验室电脑端兼容性测试 | test | T1, T2, T3, T4, T5 | R7 | 在实验室电脑端执行所有功能测试 | M |
| T8 | 前端界面设计实现 | ui | T1, T2, T3, T4, T5 | R8 | 验证界面是否符合前端样式契约 | M |
| T9 | 系统整体测试 | test | T1, T2, T3, T4, T5, T6, T7, T8 | R1, R2, R3, R4, R5, R6, R7, R8 | 执行所有测试用例，确保系统稳定性和功能正确性 | L |
| T10 | 系统交付 | docs | T9 | R1, R2, R3, R4, R5, R6, R7, R8 | 检查交付文档的完整性和准确性 | L |

## 二、依赖与并行波次

- 波次 1（可并行）：T1
- 波次 2（可并行）：T2、T3、T4、T5
- 波次 3（可并行）：T6、T7、T8
- 波次 4（可并行）：T9
- 波次 5（可并行）：T10
- 关键路径（决定工期）：T1 → T2 → T6 → T9 → T10

```mermaid
flowchart LR
    T1 --> T2
    T1 --> T3
    T1 --> T4
    T1 --> T5
    T1 --> T6
    T2 --> T6
    T3 --> T6
    T4 --> T6
    T5 --> T6
    T1 --> T7
    T2 --> T7
    T3 --> T7
    T4 --> T7
    T5 --> T7
    T1 --> T8
    T2 --> T8
    T3 --> T8
    T4 --> T8
    T5 --> T8
    T1 --> T9
    T2 --> T9
    T3 --> T9
    T4 --> T9
    T5 --> T9
    T6 --> T9
    T7 --> T9
    T8 --> T9
    T9 --> T10
```

## 三、需求覆盖矩阵

| 需求 | 内容 | 承接任务 | 覆盖 |
|---|---|---|---|
| R1 | 设备借用登记 | T1, T9, T10 | 是 |
| R2 | 设备状态查询 | T2, T9, T10 | 是 |
| R3 | 超期提醒 | T3, T9, T10 | 是 |
| R4 | 贵重设备审批 | T4, T9, T10 | 是 |
| R5 | 报表生成 | T5, T9, T10 | 是 |
| R6 | 手机端应用 | T6, T9, T10 | 是 |
| R7 | 系统兼容性 | T7, T9, T10 | 是 |
| R8 | 固定前端样式 | T8, T9, T10 | 是 |

## 四、每个任务的施工说明

### T1 设备借用登记功能实现

- 做法：实现用户设备借用登记功能，记录借用人、设备名称、借用时间和预计归还时间
- 验证：`验证系统是否正确记录了所有必要信息`
- 验收：GIVEN 用户完成设备借用登记 WHEN 系统记录信息 THEN 系统记录了借用人、设备名称、借用时间和预计归还时间

### T2 设备状态查询功能实现

- 做法：实现用户查询设备状态功能，显示设备当前的空闲或借用状态
- 验证：`验证系统是否正确显示了设备状态`
- 验收：GIVEN 用户查询设备状态 WHEN 系统显示信息 THEN 系统正确显示了设备当前的空闲或借用状态

### T3 设备超期提醒功能实现

- 做法：实现设备借用超期自动发送提醒给借用人功能
- 验证：`验证系统是否在设备借用超期时发送了提醒`
- 验收：GIVEN 设备借用超期 WHEN 系统发送提醒 THEN 系统自动发送了提醒给借用人

### T4 贵重设备审批流程实现

- 做法：实现用户申请借用贵重设备时的审批流程
- 验证：`验证系统是否正确启动了审批流程`
- 验收：GIVEN 用户申请借用贵重设备 WHEN 系统启动审批流程 THEN 系统启动了审批流程

### T5 设备使用次数报表生成功能实现

- 做法：实现用户请求生成包含设备使用次数的报表功能
- 验证：`验证系统是否正确生成了报表`
- 验收：GIVEN 用户请求生成报表 WHEN 系统生成报表 THEN 系统生成了包含设备使用次数的报表

### T6 手机端兼容性测试

- 做法：测试系统在手机端上的正常运行情况
- 验证：`在手机端执行所有功能测试`
- 验收：GIVEN 用户在手机端操作 WHEN 系统正常运行 THEN 系统在手机端正常运行

### T7 实验室电脑端兼容性测试

- 做法：测试系统在实验室电脑端上的正常运行情况
- 验证：`在实验室电脑端执行所有功能测试`
- 验收：GIVEN 用户在实验室电脑上操作 WHEN 系统正常运行 THEN 系统在实验室电脑端正常运行

### T8 前端界面设计实现

- 做法：实现系统界面，遵循固定前端样式契约
- 验证：`验证界面是否符合前端样式契约`
- 验收：GIVEN 用户打开系统界面 WHEN 系统按固定设计呈现界面 THEN 系统界面按固定设计系统 glassmorphism-v1 呈现

### T9 系统整体测试

- 做法：对整个系统进行整体测试，确保所有功能正常运行
- 验证：`执行所有测试用例，确保系统稳定性和功能正确性`
- 验收：GIVEN 系统整体 WHEN 系统所有功能正常运行 THEN 系统所有功能正常运行

### T10 系统交付

- 做法：准备系统交付文档，包括用户手册和安装指南
- 验证：`检查交付文档的完整性和准确性`
- 验收：GIVEN 系统交付 WHEN 提供了完整的交付文档 THEN 提供了完整的交付文档

## 五、里程碑

- M1 设备借用登记功能完成
- M2 设备状态查询功能完成
- M3 设备超期提醒功能完成
- M4 贵重设备审批流程完成
- M5 设备使用次数报表生成功能完成
- M6 手机端兼容性测试完成
- M7 实验室电脑端兼容性测试完成
- M8 前端界面设计实现完成
- M9 系统整体测试完成
- M10 系统交付完成

## 六、整体验收

- 整体验收条目

## 七、前端样式契约（固定，界面必须长成同一副样子）

- 设计系统：`glassmorphism-v1`（玻璃拟态设计系统，版本 1.0.0）
- 契约指纹：`sha256:6204bd30e07ff369`
- 样式资产：`assets/design-system.css`（完整内容见同目录 `frontend-style.css`）
- 契约全文见 `frontend-spec.json` / `frontend-spec.md`；实现方只能引用下面的 token 与组件配方，不得自行发明色值、圆角与阴影。

| token | 浅色 | 深色 |
|---|---|---|
| `--bg` | `#eef1fc` | `#12162c` |
| `--card` | `rgba(255,255,255,.55)` | `rgba(28,34,62,.55)` |
| `--pop` | `rgba(255,255,255,.86)` | `rgba(26,31,58,.90)` |
| `--input` | `rgba(255,255,255,.55)` | `rgba(255,255,255,.07)` |
| `--glass-strong` | `rgba(255,255,255,.70)` | `rgba(26,31,58,.72)` |
| `--fg` | `#232842` | `#eef0fa` |
| `--fg-muted` | `#5b6480` | `#a8b0cc` |
| `--fg-faint` | `#8b93ac` | `#737c9c` |
| `--border` | `rgba(255,255,255,.72)` | `rgba(255,255,255,.13)` |
| `--border-strong` | `rgba(255,255,255,.96)` | `rgba(255,255,255,.24)` |
| `--hairline` | `rgba(80,90,140,.13)` | `rgba(255,255,255,.09)` |
| `--accent` | `#4f46e5` | `#8b8bf5` |
| `--accent-2` | `#7c6cf0` | `#a78bfa` |
| `--accent-3` | `#16a9b8` | `#2dd4bf` |
| `--accent-soft` | `rgba(99,102,241,.12)` | `rgba(139,139,245,.16)` |
| `--accent-fg` | `#ffffff` | `#0f1226` |
| `--ok` | `#2f9e6e` | `#4ade9f` |
| `--ok-soft` | `rgba(47,158,110,.13)` | `rgba(74,222,159,.14)` |
| `--warn` | `#b7791f` | `#f0c05a` |
| `--warn-soft` | `rgba(214,158,46,.16)` | `rgba(240,192,90,.14)` |
| `--high` | `#e05a72` | `#ff8fa3` |
| `--high-soft` | `rgba(244,115,138,.14)` | `rgba(255,143,163,.14)` |
| `--danger` | `#d9455f` | `#ff8fa3` |
| `--sheen` | `inset 0 1px 0 rgba(255,255,255,.6)` | `inset 0 1px 0 rgba(255,255,255,.08)` |
| `--shadow-1` | `0 2px 10px rgba(60,70,130,.06)` | `0 2px 10px rgba(0,0,0,.28)` |
| `--shadow-2` | `0 8px 28px rgba(60,70,130,.10), 0 2px 8px rgba(60,70,130,.05)` | `0 10px 30px rgba(0,0,0,.40)` |
| `--shadow-3` | `0 22px 54px rgba(60,70,130,.18), 0 6px 16px rgba(60,70,130,.09)` | `0 24px 60px rgba(0,0,0,.58), 0 6px 18px rgba(0,0,0,.38)` |
| `--shadow-glow` | `0 10px 28px rgba(99,102,241,.30)` | `0 10px 30px rgba(139,139,245,.28)` |
| `--radius` | `16px` | `16px` |
| `--radius-lg` | `20px` | `20px` |
| `--radius-pill` | `999px` | `999px` |
| `--font` | `-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif` | `-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif` |
| `--font-serif` | `Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif` | `Georgia, "Songti SC", "Source Han Serif SC", "Noto Serif CJK SC", "SimSun", serif` |
| `--mono` | `ui-monospace, SFMono-Regular, Consolas, monospace` | `ui-monospace, SFMono-Regular, Consolas, monospace` |
| `--t-fast` | `.14s ease` | `.14s ease` |
| `--t-med` | `.24s cubic-bezier(.2,.7,.2,1)` | `.24s cubic-bezier(.2,.7,.2,1)` |
| `--sidebar-w` | `236px` | `236px` |
| `--glass-blur` | `18px` | `18px` |

组件配方：
- **应用外壳**（`.app / .sidebar / .main`）：左侧固定导航 + 右侧内容区的两栏骨架
- **顶栏**（`.topbar / .breadcrumbs / .search / .avatar`）：页面标题、面包屑、搜索框与用户头像
- **指标卡**（`.stat / .stat strong / .progress`）：顶部四个关键指标，数字用衬线渐变字
- **看板列**（`.column / .column[data-drop]`）：三列并排的工作区容器
- **玻璃卡片**（`.card / .card-top / .card-desc / .card-meta`）：承载单条记录的主容器
- **状态标签**（`.badge.high / .badge.medium / .badge.low`）：优先级与状态标识
- **按钮**（`.btn / .btn-primary / .btn-danger / .icon-btn`）：主次操作与图标操作
- **表单控件**（`.field / .search / .editor .field input`）：输入框、下拉、文本域
- **列表与表格**（`.list / .row / .row-head`）：玻璃容器里的表格行
- **空状态**（`.empty / .empty-mark`）：没有数据时的占位
- **轻提示**（`.toast`）：操作结果的一行反馈
- **弹层编辑器**（`.backdrop / .editor`）：新建与编辑表单
- **图标**（`.ico`）：内联 SVG 线性图标

硬性规则：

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
