# 给任务三：B 侧代码同步说明（解除网页固定样式版）

> 用途：说明 B 侧网页样式锁定已解除，后续在线模式直接按作业 1 的设计规格/样式契约生成网页，保证完整跑通 S01–S11 并产出网页。
> 生效位置：GitHub 默认分支 `main` 的 `assignment-3/runtime/assignment-2/web-runtime/assignment-2/src/`（下载 ZIP 实际运行的那份）。
> 更新人：B 侧。日期：2026-12-23。

---

## 1. 为什么改

作业 1 已把前端样式契约固化到 A 侧（`assignment-1/assets/design-system.css`、`frontend-spec.json`）。B 侧此前还保留一份自己的固定模板与锁死样式的验收断言，两边冲突：

- `registry.py::_build_prompt` 强制模型写 `form#task-form`、`data-view="active"`、`--accent`、`--glass-blur` 等固定模板结构；
- `test_web.py` 生成提示与兜底模板断言了玻璃拟态、设计 token、明暗主题、看板三视图、内联图标库；
- `acceptance.py::_web_business_check` 把 `<form>`/`<ul>`/`data-view` 等固定标记作为通过条件。

结果：模型按作业 1 新样式契约生成的界面，与 B 侧固定断言对不上，智能体执行完后卡在 S06 自动化测试，流程中断、产不出网页。

## 2. 现在的口径

**B 侧不再锁死网页视觉样式，样式由上游设计规格决定。**

| 文件 | 改动 |
|---|---|
| `acceptance.py` | `_web_business_check` 改为通用网页质量验收（HTTP 200、HTML 骨架、样式表有规则、JS 有事件绑定与数据读写、本地资源可访问、自带测试套件通过）；固定模板的视觉签名仅作诊断记录，不参与判定 |
| `agents/registry.py` | `_build_prompt` 不再强制固定 DOM/CSS；`test_web.py` 只断言通用网页质量 + 规格业务文案，不锁具体 CSS 变量、配色、类名、图标库、主题标记；错误回喂同步改成网页口径 |
| `web_render.py` | `render_test` 兜底模板改为通用网页验收 |

`web_render.py` 的确定性模板**仅作 offline 模式与失败兜底**，不再强制覆盖 live 产出。

## 3. 任务三怎么更新

直接从 GitHub 默认分支 `main` 重新下载 ZIP（或 `git pull origin main`）即可，`assignment-3/runtime/assignment-2/` 下已同步最新代码，无需再按旧 tag `b-side-fixed-render-20261222` 拉取固定样式版。

> 旧 tag `b-side-fixed-render-20261222` 与旧版说明已作废，请勿再用。

## 4. 验证方法

在浏览器选择在线模式跑一条网页任务，确认：

1. S01–S11 十一阶段全过，S06 自动化测试通过，不再卡住；
2. `deliverables/` 产出 `index.html` / `styles.css` / `app.js` / `test_web.py` 等完整交付物；
3. `task-results/A3~A5.json` 中网页三件套 `source: llm`、`model_called: true`（live 真调模型，非模板回退）；
4. 网页样式遵循作业 1 的样式契约，而不是 B 侧旧玻璃拟态模板。

B 侧自检命令（需配置 `LLM_EXEC_API_KEY` / `LLM_EXEC_BASE_URL` / `LLM_EXEC_MODEL`）：

```bash
python assignment-3/runtime/assignment-2/web-runtime/assignment-2/src/pipeline.py \
  --spec <A1导出的设计规格.json> --mode live --output-dir <输出目录>
```

已用一套完全不同于固定模板的"纸感编辑风"网页模拟模型输出，live 模式 S01–S11 全部通过、8 个文件全部 `source: llm`、无模板回退。

## 5. 一句话口径（答辩用）

> 网页样式契约统一由作业 1 提供。B 侧早期为过严格验收加过一份固定模板，与作业 1 新样式冲突导致自动化测试卡住；现已解除 B 侧样式锁定，验收改为通用网页质量检查，确定性模板只留作离线兜底，在线模式能按规格完整跑通并产出网页。
