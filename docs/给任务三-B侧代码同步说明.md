# 给任务三：B 侧代码同步说明（网页固定样式版）

> 用途：任务三同学拉取 B 侧**最新版**代码，让后续再跑流水线时，网页视觉件走**固定模板**，不再由模型自由生成样式。
> 同步源：`origin/assignment-2` 分支，同步点 tag：`b-side-fixed-render-20261222`。
> 更新人：B 侧。日期：2026-12-22。

---

## 1. 为什么要更新

我们这边在提交 `b1b7c23` 里修了一个关键问题：

- **旧行为**：live 模式下，模型生成的简化 `index.html / styles.css / app.js` 会覆盖固定渲染器产出，样式每次都不一样，而且过不了严格版 `test_web.py`（缺设计 token、明暗主题、看板三视图、图标库）。
- **新行为**：网页视觉件（含 `test_web.py`）**强制走 `web_render.py` 按规格确定性渲染**，骨架与验收契约固化在渲染器里，模型不许覆盖；只有文档/自由代码件（analysis / architecture / README / DELIVERY 等）仍走真实模型。产物来源如实标注 `called=False`，不假装调了模型。

任务三现在演示包里封存的是**修复前的旧代码**（`web-runtime/assignment-2` 与 `backend/assignment-2` 两份 `registry.py` 都没有这段分流逻辑），所以再跑会出模型生成的精致网页。更新到最新版后，再跑就是统一的固定样式。

---

## 2. 拉取最新版

同步点已打 tag：`b-side-fixed-render-20261222`，指向含固定模板修复 + 本说明的最新提交。

```bash
# 在 scheduler-project 仓库根目录
git fetch origin --tags

# 方式 A：直接切到同步点看代码 / 对比
git checkout b-side-fixed-render-20261222

# 方式 B：把最新版 B 侧代码取到当前分支（推荐，不影响你们自己的分支）
git checkout origin/assignment-2 -- assignment-2/src assignment-2/samples assignment-2/tests
```

> 如果只想确认内容、不想改工作区，用 `git show b-side-fixed-render-20261222:assignment-2/src/agents/registry.py` 直接看文件。

---

## 3. 固定样式靠哪些文件（最小替换清单）

固定模板链路是这三个文件，**缺一不可**，要一起换：

| 文件 | 作用 | 关键标识 |
|---|---|---|
| `assignment-2/src/agents/registry.py` | `_generate_content` 里先查 `acceptance.template_for`，命中确定性件直接返回，不走模型 | `deterministic = acceptance.template_for(...)` |
| `assignment-2/src/acceptance.py` | `template_for()` 按规格调用 `render_web()` | `rendered = render_web(name, spec)` |
| `assignment-2/src/web_render.py` | 渲染器本体：`render_index_html` / `STYLES_CSS` / `render_app_js` / `render_test` | `def render_web(filename, spec)` |

**推荐做法**：直接整目录用 `assignment-2/src` 最新版替换演示包里的 `web-runtime/assignment-2/src`（和 `backend/assignment-2/src`，如果那份也跑网页）。这三个文件 import 了同目录其他模块（如 `page_kit` / `contracts`），混搭旧版容易出现函数签名对不上，整目录替换最稳。

> 注意：演示包那份是封存/裁剪版本，行数与源码仓不同（旧 `registry.py` 981/1374 行 vs 最新 959 行）。不要只单独覆盖一个 `registry.py`，要么整目录换，要么三件套一起换并自测。

---

## 4. 怎么验证更新成功

跑一条网页流水线，然后看三处：

1. **网页样式**：产物 `deliverables/index.html` 的 `<title>` 与品牌是固定模板风格（玻璃拟态、设计 token、明暗主题、看板三视图），而不是模型写的不重样页面。
2. **来源标注**：该 run 的 `task-results/A3/A4/A5.json` 里，网页三件套的 `source` 应为模板/`called=false`（不再是 `source: llm` + `gpt-6.1-sol`）。
3. **测试通过**：`deliverables/test_web.py` 能通过——这正是固定模板要保证的验收契约。

本地自检命令（在有 B 侧环境的机器上）：

```bash
python assignment-2/src/pipeline.py \
  --spec assignment-2/samples/design-specs/todo-web.json \
  --mode live \
  --output-dir assignment-2/outputs/_sync_check \
  --trace-rate 0.2 --trace-seed 42
# 跑完看 outputs/_sync_check/deliverables/index.html 是否为固定样式，
# test_web.py 是否 8/8 通过
```

---

## 5. 一句话口径（答辩用）

> 演示里那条实验室设备借用 run 是修复前封存的历史 run，展示的是模型按规格生成网页的能力；网页固定样式是我们后来的工程化改进，已同步到最新版代码并打了 tag，后续再跑就是统一模板、来源如实标注、严格验收稳定通过。
