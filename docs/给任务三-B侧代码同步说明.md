# 给任务三：B 侧代码同步说明（作业 1 固定样式契约落地版）

> 用途：说明作业 1 的固定样式契约已落到 `main`，B 侧在线模式确定性套用该契约，既保证每次跑出的网页质感一致，又完整跑通 S01–S11 并产出网页。
> 生效位置：GitHub 默认分支 `main` 的 `assignment-1/assets/design-system.css` 与 `assignment-3/runtime/assignment-2/web-runtime/assignment-2/src/`（下载 ZIP 实际运行的那份）。
> 更新人：B 侧。日期：2026-12-23。

---

## 1. 为什么改

作业 1 的固定样式契约是玻璃拟态设计系统 `assets/design-system.css`（`glassmorphism-v1`，逐字对应 `assignment-2/src/web_render.py::STYLES_CSS`）。此前它只存在于 `assignment-1` 分支、未合入 `main`，而 B 侧解除旧固定模板后只写了「遵循上游样式契约」，实际运行时拿不到契约，导致模型自由发挥成其他配色。同时 B 侧早期还保留锁死样式的验收断言，两边冲突：

- `registry.py::_build_prompt` 强制模型写 `form#task-form`、`data-view="active"`、`--accent`、`--glass-blur` 等固定模板结构；
- `test_web.py` 生成提示与兜底模板断言了玻璃拟态、设计 token、明暗主题、看板三视图、内联图标库；
- `acceptance.py::_web_business_check` 把 `<form>`/`<ul>`/`data-view` 等固定标记作为通过条件。

结果：模型按作业 1 新样式契约生成的界面，与 B 侧固定断言对不上，智能体执行完后卡在 S06 自动化测试，流程中断、产不出网页。

## 2. 现在的口径

**网页视觉样式统一由作业 1 的 `assets/design-system.css` 决定；B 侧确定性套用该契约，验收测试保持通用不锁样式。**

| 文件 | 改动 |
|---|---|
| `assignment-1/assets/design-system.css` | 作业 1 固定样式契约（玻璃拟态、亮暗双主题、token、组件类名），作为唯一事实来源落到 `main` |
| `acceptance.py` | `_web_business_check` 保持通用网页质量验收（HTTP 200、HTML 骨架、样式表有规则、JS 有事件绑定与数据读写、本地资源可访问、自带测试套件通过）；不因样式契约改变而误判 |
| `agents/registry.py` | `styles.css` 确定性输出契约资产（样式不由模型写）；`index.html` 提示与校验要求使用 `.app/.sidebar/.topbar/.content/.card/.btn/.badge/.stat` 等契约类名；`test_web.py` 只断言通用网页质量 + 规格业务文案，不锁具体 CSS 变量、配色、类名、图标库、主题标记 |
| `web_render.py` | `STYLES_CSS` 与契约资产逐字一致；`render_test` 兜底模板为通用网页验收 |

这样既恢复「换规格不改样式」的统一质感，又避免早期固定断言与业务规格冲突导致 S06 卡住。

## 3. 任务三怎么更新

直接从 GitHub 默认分支 `main` 重新下载 ZIP（或 `git pull origin main`）即可，`assignment-3/runtime/assignment-2/` 下已同步最新代码，无需再按旧 tag `b-side-fixed-render-20261222` 拉取固定样式版。

> 旧 tag `b-side-fixed-render-20261222` 与旧版说明已作废，请勿再用。

## 4. 验证方法

在浏览器选择在线模式跑一条网页任务，确认：

1. S01–S11 十一阶段全过，S06 自动化测试通过，不再卡住；
2. `deliverables/` 产出 `index.html` / `styles.css` / `app.js` / `test_web.py` 等完整交付物；
3. `task-results/A3~A5.json` 中网页三件套 `source: llm`、`model_called: true`（live 真调模型，非模板回退）；
4. `styles.css` 与 `assignment-1/assets/design-system.css` 逐字一致，网页呈现蓝紫渐变玻璃拟态质感，业务文案与交互按本轮规格实现。

B 侧自检命令（需配置 `LLM_EXEC_API_KEY` / `LLM_EXEC_BASE_URL` / `LLM_EXEC_MODEL`）：

```bash
python assignment-3/runtime/assignment-2/web-runtime/assignment-2/src/pipeline.py \
  --spec <A1导出的设计规格.json> --mode live --output-dir <输出目录>
```

已用真实旅行手册规格在 Codex 在线模式下验证：S01–S11 全过，`styles.css` 与作业 1 契约逐字一致，`index.html` 使用玻璃拟态类名体系，业务文案与逐需求测试全数通过。

## 5. 一句话口径（答辩用）

> 网页样式契约统一由作业 1 的 `assets/design-system.css` 提供，B 侧在线模式下确定性套用这份玻璃拟态资产；验收测试只查通用网页质量与业务文案，不锁 CSS 断言，因此既能保证每次跑出的网页质感一致，也能按规格完整跑通并产出网页。
