# 作业1 接口冻结页（v1，2026-12-10）

这份文件是给 Web 界面接线用的**契约**。凡这里写到的函数签名、字段名、产物路径，改动前要先说一声；
没写到的都是内部实现，随便改。

一句话结论：**两个入口，同一条流水线，同一套产物。** CLI 和 Web 不是两套代码，Web 只是换成从内存拿输入。

---

## 一、Web 只需要认识三个函数

```python
import sys, pathlib
sys.path.insert(0, str(pathlib.Path("assignment-1/src").resolve()))
import runner
```

### 1. 跑一次（唯一必用的函数）

```python
summary = runner.run_from_dict(
    raw_input,          # dict，见下 §2
    out_dir=None,       # 不给就写 assignment-1/runs/web/<run_id>/，绝不碰 outputs/
    overrides=None,     # 覆盖配置，见 §3
    config_path=None,   # 默认用 assignment-1/config.json
    on_event=None,      # 事件回调，见 §4（SSE 用）
    quiet=True,         # True=不打 stdout，界面自己渲染
    input_name="<界面输入>",   # 只影响产物里「输入来源」那一行
    stop_at="",         # 一般不用给。给了就在该人工门处挂起（返回的 status 是 waiting_human）
)
```

**返回值** = `run-summary.json` 的完整内容 + 一个 `out_dir` 字段（绝对路径）。
页面要的数字全在里面，不用再读文件。

### 2. 界面上点「开始运行」前先预校验（建议用）

```python
info = runner.check_input(raw_input)
# {'title': '社团活动报名', 'count': 4, 'raw_requirements': [...]}
```
`raw_input` 不合法时抛 `runner.RunnerError`，`str(e)` 直接显示给用户。

### 3. 跑完把产物读回来渲染

```python
art = runner.load_artifacts(summary["out_dir"])
# {'json': {'design-spec.json': {...}, ...}, 'text': {'design-spec.md': '...'}, 'files': [...]}
```
目录不存在也不抛异常，返回空 dict —— 演示时不该整页白屏。

---

## 二、`raw_input` 结构

```json
{
  "title": "社团活动报名",
  "raw_requirements": ["社团能发布活动", "学生能报名", "名额满了自动候补"],
  "notes": "可选，补充说明"
}
```

- `raw_requirements` 必填、非空、每项按字符串处理（前后空白自动清）。
- `title` 可缺，缺了用「未命名项目」。
- **只有 1 条也能跑**：需求条数下限会跟着输入条数自适应，不会硬要 3 条。

---

## 三、`overrides` 认哪些键

| 键 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `run_mode` | `"live"` / `"offline"` | `live` | 页面上就是「真实模型 / 不联网」开关 |
| `consistency_threshold` | float | 0.6 | 一致性阈值，页面上做成滑杆最直观 |
| `max_rounds` | int | 4 | 最大讨论轮数 |
| `candidate_count` | int | 3 | 每轮候选方案数 |
| `review_pass_score` | float | 7.0 | 评审通过分数线 |

`run_mode="live"` 但没有 key 时，`run_from_dict` 抛 `RunnerError`，消息里已写明该改哪个文件。

---

## 四、`on_event` 事件结构（SSE 直接转发）

每写一条事件同步回调一次，参数是一个 dict：

```json
{
  "ts": "2026-12-10T11:52:31+08:00",
  "stage": "discussion",
  "actor": "round-2",
  "action": "一致性比对",
  "result": "均值 0.89（阈值 0.60），最低一对 0.88，未决分歧 0 条",
  "model_called": false,
  "mode": "offline",
  "run_id": "a1-20261210-115231-a1b2c3",
  "seq": 12
}
```

- `stage` 七个值：`idea` / `proposal` / `discussion` / `requirement` / `design` / `tasks` / `review`。
  取的是参考实现 am-workflow SDLC 模板的 phase key，只差 `execution` / `delivery`（作业2 的活），
  作业3 画流程图不用再做映射。
  **改名对照**（2026-12-10 之前）：`solution-gen` → `proposal`、`convergence` → `discussion`，其余没动。
- `stage="idea"` 里有两条固定动作：`action="读入零散需求"` 与 `action="提示词结构化"`
  （后者是讨论之前的必经一步，见 §七 `prompt-spec.json`）。事件流里没有新增 stage 取值，
  作业3 的解析规则不用改。
- `actor` 为 `gate` 时，`action` 是「方案确认：通过」这种，`result` 是判定理由（含分数/条数/覆盖数），可直接显示。
- `seq` 从 1 连续递增，**前端按 seq 排序，不要按 ts**（同一秒内有多条）。
- 文件 `events.jsonl` 与回调内容逐条相等（测试里钉住了）。
- 回调抛异常不会中断流水线（已经 try/except 包住），SSE 断了不必停任务。

**推给前端最省事的做法**：`on_event` 里把 dict 塞进 `queue.Queue`，SSE 端点从队列取。不要直接写 socket。

---

## 五、产物目录：这条是硬规矩

| 目录 | 谁写 | 入不入库 | 用途 |
|---|---|---|---|
| `assignment-1/outputs/` | **只有 CLI** 手动跑 live | **入库** | 交付证据，评的时候看这个 |
| `assignment-1/runs/` | Web 每次运行 | 不入库（.gitignore） | 演示、试验、调阈值 |

`run_from_dict` 不传 `out_dir` 时自动写 `runs/web/<run_id>/`。
**不要把它改成 `outputs/`** —— 演示会覆盖掉入库的 live 产物，那是评审要看的东西。

---

## 六、`run-summary.json` 字段对照表（页面取数用）

| 页面要展示 | 取这个字段 |
|---|---|
| 跑了多少轮、有没有收敛 | `convergence.status`（`converged` / `unconverged`）、`convergence.rounds_used` |
| 最终一致性分数 | `convergence.final_score` / `convergence.threshold` |
| 还剩几条分歧 | `convergence.open_disputes` |
| 想法整理成了几个能力项 | `prompt.brief_id` / `prompt.capabilities` / `prompt.ambiguities` / `prompt.questions` |
| 需求条数 / 验收条数 / 未决项 | `requirement.count` / `requirement.acceptance_count` / `requirement.open_items` |
| 原始需求漏了几条 | `requirement.uncovered`（溯源表里落不上的条数） |
| 任务数 / 并行波次 | `design.tasks` / `design.waves` |
| 关键路径 | `design.critical_path`（任务号数组）、`design.critical_path_points` |
| 需求覆盖率 | `design.coverage` / `design.coverage_total` |
| 前端样式固定在哪一套 | `design.frontend`（设计系统 id）、`design.frontend_fingerprint`（契约指纹） |
| 评审结论 | `review.verdict` / `review.score` / `review.rounds` |
| 用了什么模型、花了多少 | `mode` / `model` / `llm.calls` / `llm.total_tokens` / `llm.seconds` |
| 耗时 | `duration_s` |
| 生成了哪些文件 | `artifacts`（文件名数组） |
| 这次是跑完还是停在门上 | `status`（`finished` / `waiting_human`）、`stopped_at`（门 id，跑完为 `null`） |
| 四道门过了几道 | `gates.total` / `gates.approved` / `gates.open` / `gates.rejected` |
| 工件链（谁用了谁） | `artifact_chain`（`{kind: [上游 kind.vN]}`） |
| 产物绝对路径 | `out_dir` |

**字段名和你原来那套不同，改名对应关系：**

| 你原来的 | 现在 |
|---|---|
| `consistency` | `convergence` |
| `final_verdict` | `review.verdict` |
| `final_score` | `review.score` |
| `llm_used`（布尔） | `mode`（`live`/`offline`）+ `llm.calls`（次数） |
| `artifact_path` | `out_dir` |

注意 `llm_used` 别再用了：一次 live 运行里可能部分环节回退到规则，布尔值表达不了。

---

## 七、产物文件清单

| 文件 | 给谁看 | 关键内容 |
|---|---|---|
| `design-spec.json` | **作业2 的输入**，6 个顶层字段锁死不能改 | `spec_id` `title` `goal` `requirements[{id,text,priority,acceptance}]` `tasks[{task_id,name,depends_on,description}]` `acceptance`；2026-12-18 起 `requirements` 元素由字符串改为对象数组（A 侧 S1 模板口径），内容不变 |
| `design-spec.trace.json` | 评审、页面详情 | 完整版：含 `module` `kind` `requirement_refs` `verification` `effort`，以及 `frontend`（前端样式契约，见下） |
| `design-spec.md` | 人读 | 施工图；末尾有「前端样式契约」一节（token 表 + 组件配方 + 硬性规则） |
| `requirement-spec.json` | 页面左栏 | `requirements[{id,title,ears,priority,source,acceptance}]` `constraints` `non_goals` `open_items` `status` `frontend`；其中 `origin="design-system"` 的那条是程序写入的「固定前端样式」，人工改不了 |
| `requirement-spec.trace.json` | 页面左栏（溯源小表） | `traceability[{line,landed_on,score,by}]` `uncovered[]`；`landed_on` 为 `null` = 这条原始需求没落地 |
| `requirement-spec.md` | 人读 | 需求规格 |
| `prompt-spec.json` | **讨论之前的结构化简报** | `brief_id` `intent` `actors` `scenarios` `capabilities[{id,name,intent,source}]` `constraints` `out_of_scope` `ambiguities` `questions` `keywords` `structured_prompt` |
| `prompt-spec.md` | 人读 | 简报 + 「结构化提示词」全文 + 原始需求原文对照 |
| `frontend-spec.json` | **作业3 的输入**（前端样式契约） | `id` `name` `version` `asset` `asset_sha256` `fingerprint` `principles` `tokens{light,dark}` `components[]` `layout` `rules[]` `a11y[]` |
| `frontend-spec.md` | 人读 | 契约全文（token 表 + 组件配方 + 布局 + 硬性规则 + 可直接使用的 CSS） |
| `frontend-style.css` | **作业3 直接引用** | 入库资产 `assets/design-system.css` 的内容，贴进实现即可，不改一个字 |
| `discussion-history.json` | 页面中间的「讨论过程」 | `rounds[{round, consistency{mean,min,pairs,matrix,facet_means}, solutions, open_disputes, closed_this_round, decision}]` `ledger` `final_solution` |
| `review-report.json` | 页面右栏 | `verdict` `verdict_label` `final_score` `pass_score` `rounds[{round, score, passed, blockers, majors, minors}]` `coverage` `open_for_human` |
| `run-summary.json` | 顶部数字条 | 见 §6 |
| `gates.json` / `gates.md` | 页面「门记录」条 | `gates[{id,name,after,status,decided_by,note,facts}]`；`status` 为 `approved`/`open`/`rejected` |
| `artifacts/` | 页面「工件版本」 | `<kind>.vN.md` 带 front-matter；`index.json` 的 `kinds[kind].{current,version,status,inputs,versions}` |
| `events.jsonl` | 时间轴 / 作业3 | 见 §4 |

**前端样式契约是「固定」的**：`frontend-spec.json` 的 `fingerprint` 是这份契约的指纹，
同一份设计系统永远是同一个指纹；两次跑出来的产物可以逐字比对。
下游实现方只允许引用里面的 token 与组件配方，不许自己发明色值、圆角与阴影——
这就是「不同电脑、不同实现者、多次运行，界面还是同一副样子」的实现方式。

**Web 界面用的是同一份资产**：`GET /design-system.css` 直接返回 `assets/design-system.css`
（不复制、不改写），`web/styles.css` 只负责本界面的布局，颜色一律取自那套 token；
顶栏的月亮/太阳按钮切换 `data-theme`，即该资产里的浅色/深色两套变量，选择记在 `localStorage`。
所以「界面长什么样」和「下游拿到的契约」永远一致，不会走样。

**页面渲染建议**：
- 一致性曲线 = `discussion-history.json` 的 `rounds[].consistency.mean`（阈值画一条横线）
- 分歧账本 = 同文件的 `ledger`，每条有 `id` `topic` `holders` `status`（`open`/`closed`）
- 任务 DAG = `design-spec.trace.json` 的 `tasks[].depends_on`
- 评审轮次 = `review-report.json` 的 `rounds`
- 原始需求溯源 = `requirement-spec.trace.json` 的 `traceability`（三列：原文 / `landed_on` / 得分，`null` 标红即可，别拦流程）
- 门记录 = `gates.json` 的 `gates`（四行小表：门名 / 状态 / 判定方 / 依据）。`status=open` 的标黄，
  它表示「程序判不了，该由人决定」，不是错误
- 工件版本 = `artifacts/index.json`，`versions` 长度 > 1 说明这一版被改过，可以并列显示

---

## 八、错误处理：界面显示什么

| 异常 | 什么情况 | 界面怎么说 |
|---|---|---|
| `runner.RunnerError` | 输入非法、配置读不了、live 但没 key | 原样显示 `str(e)`，里面已经写明怎么改 |
| `llm.LlmError` | live 下调模型失败（key 无效 / 网络 / 余额） | 显示 `str(e)`，并给一个「改用离线模式重跑」的按钮 |
| 其他异常 | 代码 bug | 显示「运行失败」+ traceback 折叠区，别吞掉 |

`run_mode="live"` 且失败时，`events.jsonl` 里已有一条 `action="运行中断"`，页面可以据此标红。

**超时是硬上限，不会无限等**：单次调用最多 `llm.timeout_s`（默认 120 秒，可在 `overrides` 或 `config.json` 里改），
到点抛 `LlmError`（消息里带「超时」和环节名）。所以页面最长等 `调用次数 × timeout_s`，不会出现挂几小时的情况；
真要更快，把 `timeout_s` 调到 60 之类，或在演示时用 `run_mode="offline"`。

---

## 九、自证「只有一条流水线」的命令

两条入口跑同一份输入，除 `spec_id`（带运行序号）外，两份 `design-spec.json` 必须逐字相等：

```bash
cd repo
# 文件入口
python assignment-1/src/main.py --mode offline --out runs/a \
    --input assignment-1/samples/inputs/lab-equipment.json
# 内存入口（等价于 Web 点「开始运行」）
python -c "
import sys, json; sys.path.insert(0,'assignment-1/src'); import runner
runner.run_from_dict(json.load(open('assignment-1/samples/inputs/lab-equipment.json')),
                     out_dir='runs/b', overrides={'run_mode':'offline'})
"
python - <<'EOF'
import json
a = json.load(open('runs/a/design-spec.json', encoding='utf-8'))
b = json.load(open('runs/b/design-spec.json', encoding='utf-8'))
a.pop('spec_id'); b.pop('spec_id')
print('一致' if a == b else '不一致')
EOF
```

答辩时跑这条，比解释十句都管用。

**第三条入口是浏览器**，它调的就是上面的内存入口，不另算一条流水线：

```bash
python assignment-1/run_web.py --no-open      # 端口 8765 起，被占用自动顺延
```

`POST /api/run` 的响应体是 `{"summary": ..., "artifacts": {...}, "out_dir": ...}`，
`summary` 就是 `run-summary.json` 的内容；`artifacts` 分三层：`json`（各 JSON 产物按文件名取）、
`text`（各 md 全文）、`files`（产物文件名清单）。产物目录固定 `runs/web/<run_id>/`，
所以「页面跑一次把入库的 `outputs/` 覆盖了」这种事故不会发生。

---

## 十、三条不要做

1. **不要改 `design-spec.json` 的 6 个顶层字段**。那是跨组契约，改了要通知作业2 组重跑对接。2026-12-18 按 A 侧 S1 模板要求，`requirements` 元素已从字符串改为对象数组 `{id,text,priority,acceptance}`；如果页面曾按字符串渲染这个字段，需要同步改（详见工作区根的「给作业3-接口变更通知-第三次.md」）。
2. **不要把 Web 的产物目录指向 `outputs/`**。演示会覆盖入库证据。
3. **不要在 Web 里复制一段流水线逻辑**（比如自己判收敛）。要加东西就改 `src/`，两个入口同时生效——否则答辩时两个入口给出不同结论，比只有 CLI 更糟。

---

## 十一、规则引擎（offline）的能力边界

页面上「不联网」模式用的是确定性规则引擎，行为写死、可复算：

- **认得的主题**：实验室设备借用（登记/空闲查询/超期提醒/审批/月报导出）、社团活动（报名/签到）。
  命中这些关键词时走标准条目，EARS 与验收是逐条写好的。
- **不认得的主题**：按「一条原始需求 = 一个功能点」兜底生成，需求 `source` 会标
  `原始需求（规则引擎兜底）`，并把「验收标准需人工细化」写进 `open_items`。
- **两轮收敛**：第 1 轮三个视角故意不一致（有的漏提醒、有的加审计），第 2 轮拿着分歧账本对齐。
  这套行为不随机——同一输入两次跑分数完全一样，方便复核。
- **演示建议**：主题不在上面两个里时，页面上就切 live（用你自己的 key），否则产物会带兜底痕迹，
  虽然不假、但不好看。

---

## 十二、需求规格编辑：改条目与追加新需求

需求规格是设计图，画错了得能改。这条通路有两个接口（页面上的「需求规格」页签就是它们）。

### 1. 取可编辑清单

```http
GET /api/requirements?run=<history_id>
```

返回：

```json
{
  "version": "9f2c…",              // 乐观锁：保存时要原样带回
  "run": "<history_id>",
  "items": [{
    "id": "R1", "title": "借用登记",
    "ears": "WHEN …, THE SYSTEM SHALL …",
    "priority": "must",
    "acceptance": ["GIVEN … WHEN … THEN …"],
    "source": "原始需求关键词：登记",
    "origin": "model",
    "editable": true
  }],
  "counts": {"total": 6, "editable": 5, "acceptance": 13},
  "frontend": {"id": "glassmorphism-v1", "fingerprint": "sha256:6204bd30e07ff369"},
  "design": {"tasks": 9, "stale": false}
}
```

`origin="design-system"` 的那条（固定前端样式）`editable=false`，由程序维护，人工改不了。

### 2. 保存改动

```http
POST /api/requirements
{"run": "<history_id>", "version": "9f2c…",
 "edits":    [{"id": "R1", "ears": "WHEN …, THE SYSTEM SHALL …"}],
 "additions": [{"title": "设备使用时长统计",
                "ears": "WHEN 管理员查看上月设备使用时长, THE SYSTEM SHALL 输出每台设备的借用次数与累计时长"}]}
```

- `edits` 只改 `title` / `ears` / `priority` / `acceptance` 四个字段。
- `additions` 可以只给一句话：程序按原话补 EARS 句式与两条验收草稿，
  并把「草稿需人工细化」写进 `open_items`——不假装那就是能直接验收的口径。
- 保存前会跑一遍原有的结构校验（`requirement.validate_requirement`），
  有阻塞问题就返回 `400` 并把问题原样报回来，不让存。
- `version` 对不上（别人刚改过）返回 `409`。
- 保存成功后**按新需求重新生成设计规格与评审**；重新生成不了（live 缺 key）时，
  设计规格标成待重新生成，`warning` 里写明原因。
- **原件不动**：结果写进 `runs/web/a1-req-<时间戳>-<随机>/`，是一个新的修订版本。

返回：

```json
{"snapshot": {"run_id": "a1-req-…", "out_dir": "…", "artifacts": {…}},
 "spec": {…}, "design_regenerated": true, "warning": "", "revision_id": "a1-req-…"}
```

页面刷新时用 `GET /api/status` 重新取产物即可。
