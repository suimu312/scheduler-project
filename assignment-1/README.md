# 作业 1：零散需求 → 多轮讨论收敛 → 需求规格 → 设计规格（评审可修正）

> 本目录**自成一体**：不读作业2、作业3 的任何代码，一条命令从零散需求跑到 `design-spec.json`。
> 详细边界见 [../docs/规范文档.md](../docs/规范文档.md) 第 3 节，交接字段见 [../docs/contract.md](../docs/contract.md)。
> Web 接线看 [`docs/interface-a1.md`](docs/interface-a1.md)（函数签名、事件字段、产物取数表都在这）。
> 答辩演示照着 [`docs/demo.md`](docs/demo.md) 走：每个场景敲哪条命令、说什么、被问什么、断网怎么救。

## 一、这组做的是什么

把「群里七嘴八舌的一堆想法」变成一份**能直接拿去施工的设计规格**，中间不留人工补写的空档：

```
零散需求 ──► 提示词结构化（意图/角色/能力项/约束/歧义/待确认问题）
                                   │
                                   ▼
                         第1轮 3 个方案 ──► 两两一致性比对
                                   │  ≥0.6 → 收敛
                                   │  <0.6 → 方案+分歧账本 作为下一轮输入（记一轮）
                                   ▼
                          多轮讨论（主持人蒸馏合并稿 + 三视角 review）
                                   ▼
                            需求规格（设计图，EARS + 验收）
                                   ▼
                            设计规格（施工图，任务/DAG/覆盖矩阵）
                                   │   ↑ 附「前端样式契约」：token/组件/规则
                                   ▼
                            评审（打分 + blocker）──驳回──► 带着意见重写
                                   │通过
                                   ▼
                            outputs/design-spec.json
```

入口两个、流水线一条：
  main.py   （命令行）──┐
                        ├──► pipeline._execute ──► 同一套产物、同一套校验
  runner.py （Web 调）──┘
```

和上一版的区别（这次专门修的三点）：

| 上一版的问题 | 这一版怎么改的 |
|---|---|
| 作业1 和作业2 做的是同一件事，作业2 的编排器没落地 | 作业1 止于设计规格：**不写业务代码、不排执行顺序、不做智能体分工**，产物只有需求规格 + 设计规格 + 评审记录 |
| 分工互相依赖，谁不在就跑不了 | 两个人各自负责一条线（收敛线 / 规格线），对外只有一个入口；两人都用 `--mode offline` 也能跑通全链路，有 key 的人用 live 跑真结果 |
| 没有真实模型产出 | `.env` 接 OpenAI 兼容接口（默认阿里百炼 qwen-max），每次调用进事件流，产物标 `live`/`offline` |

这一轮补的三件事（2026-12-22）：

| 上一版的问题 | 这一版怎么改的 |
|---|---|
| 设计规格里没有任何前端的描述，成果每次都不一样 | 新增**前端样式契约** `frontend_spec.py`：设计系统 token、组件配方、布局、硬性规则全部写死，写进 `frontend-spec.json` / `design-spec.md` / `design-spec.trace.json`；需求规格里多一条「固定前端样式」，设计里多一个 `ui` 任务。样式资产是入库的 `assets/design-system.css`，契约指纹可逐字比对。**作业1 自己的 Web 界面也直接加载这一份资产**（路由 `/design-system.css`），并提供浅色/深色主题切换——界面与下游拿到的契约是同一套 token |
| 想法直接进讨论，三个视角各读各的 | 新增**提示词结构化**这一步（第零步）：想法先整理成结构化简报（意图/角色/场景/能力项/约束/明确不做/歧义/待确认问题），再由程序拼成固定格式的「结构化提示词」喂给讨论。产物 `prompt-spec.json` / `prompt-spec.md` |
| 需求规格画错了只能重跑 | 需求规格**可编辑**：页面上能改条目、能追加新需求；保存后重新校验结构并按新需求重新生成设计规格与评审，结果落成新修订版本（`/api/requirements`，见 `docs/interface-a1.md` §十二） |

## 二、怎么独立跑

界面和命令行共用同一个 `src/`，不另开一套产物目录（接口见 `docs/interface-a1.md`）。

入口有两个，**同一条流水线**：`assignment-1/src/main.py`（命令行）和 `assignment-1/src/runner.py`（给 Web 调）。
在**仓库根目录**执行：

```bash
# 1) 真实模型（先复制 .env.example 为 .env 填 LLM_API_KEY）
python assignment-1/src/main.py \
  --input assignment-1/samples/inputs/lab-equipment.json \
  --out assignment-1/outputs

# 2) 不联网（规则引擎，产物标 mode=offline，不花 token）
python assignment-1/src/main.py --mode offline --out assignment-1/runs/offline

# 3) 用第二份样例证明「换输入也能跑」
python assignment-1/src/main.py --mode offline \
  --input assignment-1/samples/inputs/club-signup.json --out runs/club

# 4) 抬阈值，看「多轮也收敛不了」时是怎么如实交人的
python assignment-1/src/main.py --threshold 0.9 --max-rounds 4 --out assignment-1/runs/strict

# 5) 内存入口（等于 Web 点「开始运行」，产物默认写 runs/web/<run_id>/）
python -c "
import sys; sys.path.insert(0,'assignment-1/src'); import runner
print(runner.run_from_dict({'title':'点单','raw_requirements':['扫码点单','后厨看单']},
                           overrides={'run_mode':'offline'})['review'])
"

# 6) 可视化界面（端口被占用自动顺延；--no-open 不弹浏览器）
python assignment-1/run_web.py --no-open
```

**产物目录的规矩**：`outputs/` 只放入库的 live 运行（评的时候看这个），`runs/` 放演示与试验（已在 `.gitignore`）。
Web 入口默认写 `runs/web/<run_id>/`；命令行不给 `--out` 且用 `offline` 时自动写 `runs/offline-<时间>/`——
两者都不会覆盖 `outputs/`。这条是硬约束：一份 20 秒的 offline 产物把唯一一次 live 证据冲掉，是不可逆的。

常用参数（都可在 `config.json` 里改，命令行优先级更高）：

| 参数 | 配置项 | 默认 | 说明 |
|---|---|---|---|
| `--threshold` | `consistency_threshold` | 0.6 | 一致性判定阈值 |
| — | `features_floor` | 0.6 | 功能范围这一维的硬下限（见第三节） |
| `--max-rounds` | `max_rounds` | 4 | 讨论轮数上限，到顶不收敛交人 |
| `--candidates` | `candidate_count` | 3 | 每轮候选方案数（=视角数） |
| `--review-score` | `review_pass_score` | 7 | 评审通过分数线 |
| `--mode` | `run_mode` | live | `live` / `offline` |
| `--stop-at` | — | 不启用 | 跑到指定人工门就挂起等人确认：`gate_proposal` / `gate_requirement` / `gate_design` / `gate_review` |

**独立运行判据**：清空 `outputs/` 后执行第 1 或第 2 条命令，能生成 `design-spec.json` 且字段通过契约自检（程序会当场比对 6 个字段，多一个少一个都报错退出）。

## 三、判定口径（演示时会被问的两个数）

**一致性得分怎么算**（`src/consistency.py`，纯确定性，可当面复算）：

1. 每个维度单独算相似度：目标（句子相似度）、功能范围 / 约束 / 验收点 / 非目标（条目列表 Dice，逐条贪心匹配，低于 `match_threshold=0.45` 算没对上）；
2. 单对方案得分 = 各维度按 `facet_weights` 加权（功能范围 0.35、约束 0.2、验收 0.2、目标 0.15、非目标 0.1）；
3. 本轮得分 = 所有两两得分的算术平均，同时报「最低的一对」供人复核。

**为什么要「双条件」**：约束、非目标、验收很容易写成一模一样的套话。三个方案功能范围完全不同、但都写着「优先最小可用版本」，加权分照样能到 0.65 —— 那不是谈拢，是套话对上了。所以判定是：

> 总分 ≥ `consistency_threshold` **且** 功能范围这一维 ≥ `features_floor`

功能范围谈不拢就不算收敛，这一条不能被平均分掩盖。两个数都写进 `run-summary.json` 与事件流，答辩时可以直接指着说。

**没收敛怎么办**（规范 3.3 硬要求）：不静默成功。到 `max_rounds` 仍不达标时，输出一致性最高的那版方案、状态标 `unconverged`、把没关掉的分歧点写进需求规格的 `open_items`（若分歧已谈完只是分数不够，则写一条「未收敛：N 轮后仍为 X < 阈值」），交人工介入。

**评审怎么才算「不过」**（`src/review.py`，这条也常被问）：两道闸，但**事实由程序判，意见由模型提**。

- 程序闸（确定性，一票否决）：任务编号重复、依赖不存在、成环、需求无任务承接、任务无验收/无验证方式、无测试任务 —— 这些错了就是不能施工。
- 模型闸：五维打分（完整性/可执行性/可测试性/一致性/风险控制），低于 `review_pass_score` 驳回。
- 模型说「blocker」时**要核对事实**：它必须给出 `blocking_reason`，且只认两种能被程序核对的理由 ——
  `uncovered_requirement`（它点到的需求编号确实没任务覆盖）、`untestable_acceptance`（它点到的任务确实没验收）。
  核对不上的（「R3 没写清用短信还是邮件」这类）**降级为 major 并写进 `open_for_human`**，不拦施工、留档交人。
  实测原因见第七节：不这么做，一份结构完全正确、覆盖 5/5 的设计会被评审刷成 `needs_human`。

**多轮为什么能收敛**：第二轮起不是「再生成一遍」，而是先由**主持人**把上一轮方案 + 分歧账本蒸馏成一份合并稿并逐条裁决（`adopt/drop/compromise`），三个视角再对合并稿做 review（认可的部分 title 一字不改）。没有这一步，三个视角各写各的，分数会在 0.3-0.4 横盘——这是实测过的（见第七节）。

## 四、产物（`outputs/` 是入库的 live 那份；`runs/` 放试验，不入库）

文件名在命令行和 Web 两个入口下完全一致，字段取法见 `docs/interface-a1.md` 第六、七节。

| 文件 | 给谁看 | 内容 |
|---|---|---|
| `design-spec.json` | **作业2 直接读** | 契约版，字段严格只有 `spec_id / title / goal / requirements / tasks / acceptance`，多一个都不写；`requirements` 为对象数组 `{id, text, priority, acceptance}`，按作业2 S1 模板口径 |
| `design-spec.trace.json` | 评审 / 作业3 | 完整版：任务带 `module / kind / requirement_refs / verification / effort`，另带 `frontend`（前端样式契约） |
| `design-spec.md` | 人看 | 施工图：任务表、并行波次、关键路径、mermaid 依赖图、需求覆盖矩阵、逐任务施工说明、里程碑、前端样式契约 |
| `requirement-spec.json` / `.md` | 评审 / 人看 | 需求规格（设计图）：EARS 条目 + GIVEN/WHEN/THEN 验收 + 约束 + 非目标 + 未决项；`.md` 末尾附原始需求溯源表。`origin="design-system"` 的那条是程序写入的「固定前端样式」 |
| `requirement-spec.trace.json` | 评审 / 作业3 | 每条原始需求落到哪条需求/约束/非目标、得分与依据（`字面`/`相似度`），落不上的记 `null` |
| `prompt-spec.json` / `.md` | 讨论复盘 / 作业3 | 提示词结构化简报：意图、角色、场景、能力项、约束、明确不做、口径不明、待确认问题，以及拼好的「结构化提示词」全文 |
| `frontend-spec.json` / `.md` | **作业3 的前端输入** | 前端样式契约：token（浅色/深色成对）、组件配方、布局、硬性规则、无障碍要求、`fingerprint`（契约指纹） |
| `frontend-style.css` | **作业3 直接引用** | 入库资产 `assets/design-system.css` 的内容，**逐字节相同**（`asset_sha256` 就是它的 sha256），贴进实现即可，不改一个字 |
| `discussion-history.json` | 作业3 / 复盘 | 每轮方案全文、两两得分矩阵、分歧账本（D1…，谁支持、缺谁、第几轮提出、第几轮关闭） |
| `review-report.json` | 作业3 / 复盘 | 每轮评审分数（五维）、blocker/major 清单、驳回与修正过程、覆盖矩阵 |
| `run-summary.json` | 演示摘要 | 模式、模型、调用次数、token、耗时、收敛轮数与得分、评审结论 |
| `gates.json` / `.md` | 演示 / 作业3 | 四道人工门的判定记录：`status`（`approved`/`open`/`rejected`）、`decided_by`、以及**能核对的程序事实**（分数、条数、覆盖数） |
| `events.jsonl` | **作业3 的数据源** | 每行一条事件，字段按规范 7.2 |
| `artifacts/` | 人看 / 作业3 | 工件版本链：`<kind>.vN.md` 带 YAML front-matter（`id/kind/status/version/inputs/created`），旧版置 `superseded`，`<kind>.md` 恒为当前版；`index.json` 记版本与依赖 |

> **`outputs/` 里现在这一份是 2026-12-22 的 live 运行**（`run_id a1-20261222-121838-e7ef1a`，12:18 跑），
> 需求 8 条、任务 10 个，**三个新增产物 `prompt-spec.json` / `frontend-spec.json` / `frontend-style.css` 都已齐**。
> `run-summary.json` 里多了 `prompt`（7 个能力项 / 3 处口径不明 / 3 个待确认问题）与
> `design.frontend`（设计系统 `glassmorphism-v1`、指纹 `sha256:6204bd30e07ff369`）两段。
>
> **重新跑一次的命令**（只有真跑出来的才配入库，`offline` 产物不要往 `outputs/` 里放）：
>
> ```bash
> python assignment-1/src/main.py \
>   --input assignment-1/samples/inputs/lab-equipment.json \
>   --out assignment-1/outputs
> ```
>
> 需求数与任务数会随模型有方差（实测 5–8 条需求、8–10 个任务），**别背上一次的数字**，
> 现场以当次 `run-summary.json` 为准。

### 作业3 怎么接（已备好接口，不用改作业1 的代码）

作业3 侧已经有现成的读取入口 `assignment-3/FlowPilot-统一网站/handoff.py`：

```python
import handoff
workspace = Path("..").resolve()

handoff.list_specs(workspace)              # 列出可导入的设计规格
handoff.load_spec(workspace, spec_id)      # 取六字段契约，原样返回不改写
handoff.load_frontend(workspace)           # 取前端契约 + 样式表原文
```

`load_frontend()` 返回的 `css` 与 `assets/design-system.css` **逐字节相同**，
作业3 贴进实现即可；`spec["fingerprint"]` 是契约指纹（`sha256:6204bd30e07ff369`），
两边对一下就知道是不是同一套样式。

> **一条踩过的坑**：作业1 的 `requirements` 从字符串数组改成了对象数组（作业2 S1 模板口径），
> 而作业3 的 `handoff.py` 一度还按旧格式校验——**结果是所有新产物被静默丢弃，导入列表永远是空的还不报错**。
> 现在两边都收两种格式，并且 `assignment-3/tests/test_handoff_contract.py`
> 直接拿仓库里真实入库的产物做断言，这种「校验口径漂移」以后当场就能发现。

### 人工门（`gates.json`）

四道门，位置与判据都固定；**默认由程序判定并记档，不打断一条命令跑通**：

| 门 | 位置 | 通过条件 | 不通过 |
|---|---|---|---|
| `gate_proposal` 方案确认 | 收敛之后 | 一致性 ≥ 阈值 | 分数没到 → `open`（交人决定接受与否，不判「方案不行」） |
| `gate_requirement` 需求确认 | 需求规格之后 | 无阻塞问题且原始需求全部落地 | 有阻塞 → `rejected`；有漏项 → `open` |
| `gate_design` 设计审查 | 设计规格之后 | 无范围外任务且需求覆盖 100% | 有孤儿任务 → `rejected`；覆盖不全 → `open` |
| `gate_review` 评审裁决 | 评审之后 | `passed` / `passed_with_warnings` | 未过线 → `open` |

每条记录都带 `facts`（分数、条数、覆盖数），`note` 里的话必须能对上 `facts` —— 和评审 blocker 的事实核对同一条规矩。
想让它真拦住人：`--stop-at gate_design` 跑到该门即停，产物与门记录落盘后退出，确认后重跑继续。

### 工件版本化（`artifacts/`）

同一输出目录重跑一次就是一次修订：`<kind>.v1.md` → `v2`，旧版 front-matter 自动置 `superseded`，`<kind>.md` 始终是当前版。
`inputs` 记「这份工件用了谁」，构成工件链：

```
proposal.v1 → discussion.v1 → requirement.v1 → design.v1 → review.v1
```

评审砍过活（驳回后重写）才留初稿 `design.v1` + 终稿 `design.v2`，否则只有一版——版本号凭空涨没有意义。
**根目录那些文件是各组的冻结点**：`design-spec.json` 交给作业2、`events.jsonl` 与 `frontend-style.css` 交给作业3，
`artifacts/` 只是同一次运行的人读视图，不多一份真相。`design-spec.json` 的 6 个顶层字段始终没动；
2026-12-18 按作业2 S1 模板要求，`requirements` 元素从字符串改为对象数组 `{id, text, priority, acceptance}`，
内容逐条从 `requirement-spec.json` 原样搬运，一字未改——只换装法，不换内容。

事件流字段（额外多带 `run_id`、`seq`，方便作业3 分 run 回放）：

```json
{"ts":"2026-12-10T10:36:29+08:00","stage":"discussion","actor":"round-1",
 "action":"一致性比对","result":"均值 0.55（阈值 0.60）…","model_called":false,
 "mode":"offline","run_id":"a1-…","seq":5}
```

**stage 取值**：`idea / proposal / discussion / requirement / design / tasks / review`，共七个。

这七个取的是参考实现 am-workflow 的 SDLC 模板（`templates/sdlc_workflow.json`）的 phase key，
只差 `execution` / `delivery` —— 那两段是作业2 的活，本组交到设计规格为止。所以两边的事件流可以按同一套阶段名对齐，
作业3 拿去画流程图不用再做映射。与总规范 7.2 枚举的对应：`proposal` / `discussion` / `review` 是对应项，
其余四个是本作业的内部阶段（`idea` 读输入，`requirement` 出设计图，`design`+`tasks` 出施工图）。

> 改名对照（2026-12-10 之前叫法 → 现在）：`solution-gen` → `proposal`、`convergence` → `discussion`。
> `requirement` / `design` / `review` 没动。

## 五、模型接入

- 统一走 OpenAI 兼容的 `/chat/completions`（`src/llm.py`，纯标准库，无需装 SDK）。
- `.env`（**不入库**，`.gitignore` 已排除）：
  ```ini
  LLM_API_KEY=sk-xxx
  LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
  LLM_MODEL=qwen-max
  ```
  换 DeepSeek 只改后两行：`https://api.deepseek.com/v1` / `deepseek-chat`。
- `live` 模式下每次调用都进事件流（时间、模型、成功与否、字数），并汇总 token 用量到 `run-summary.json`。
- **两人各写各的 `.env`**：`.env` 已 gitignore，谁的机器用谁的 key，互不影响；Web 入口与命令行读的是同一份配置。
- key 缺失或网络不通时**直接报清楚**（哪个 URL、什么原因、怎么改），不会静默产出空结果：
  ```
  [错误] live 模式需要模型密钥，但没有读到 LLM_API_KEY。
  做法二选一：1) 在 assignment-1/.env 里写 LLM_API_KEY=...；2) 加 --mode offline ...
  ```
- `offline` 模式是**规则引擎**（`src/offline.py`），不是假装调模型：产物 `mode=offline`、`model=offline-rule-engine`、事件 `model_called=false`，一眼能看出没花 token。
- **欠费 / key 失效 / 模型名错这类错误会被如实报出来**，不会假装跑完：`Arrearage`、`HTTP 400/401/404` 都带原始返回体，
  同时 `events.jsonl` 里落一条 `action="运行中断"`，Web 页面据此标红。
  演示前各自先跑一次确认自己的 key 可用——开发中就遇到过一次账户欠费，报错原文直接写着 `Arrearage`。

## 六、测试

```bash
cd assignment-1
python -m unittest discover -s tests -p "test_*.py"      # 190 条通过 / 2 条跳过，全程离线，约 10 秒
# 等价写法（pytest 会额外统计 skip）：
python -m pytest tests/ -q
```

| 用例文件 | 覆盖 |
|---|---|---|
| `test_textsim.py` | 相似度复算：同文=1、加词≥0.7、改写≥0.45、不相干≤0.25 |
| `test_consistency.py` | 一致性三条路径：**达标提前收敛（1 轮）/ 多轮收敛（2 轮，分歧被关闭）/ 用完轮数不收敛交人**；阈值与权重可配；功能范围硬下限 |
| `test_design.py` | DAG：环（带环路径报错）、缺依赖、覆盖不足、缺验证、无测试任务；契约字段恰好 6 个 |
| `test_review.py` | 一轮通过 / 驳回后改好（确实重写了一次）/ 改不好标 `needs_human` / 分数够但有 blocker 仍驳回 |
| `test_pipeline_offline.py` | 端到端：两份样例都能跑、产物齐全、事件字段齐全、同一输入两次结果一致、抬阈值必标 unconverged 且**不报假分歧**（未决项里不许出现「只有 Sk 支持」、账本不许混用 D/M 两套编号）；门与工件齐齐落地、`--stop-at gate_design` 停在评审前（有 design 无 review）、同目录重跑升到 v2 |
| `test_requirement.py` | 验收可判定（缺 GIVEN/WHEN/THEN 或缺段→blocker、回指/空话→blocker、中文三段通过）与溯源标注（落点/未落地/md 表格） |
| `test_llm.py` | 超时硬上限（连接挂住 5 秒、防火墙 0.3 秒，调用方 0.3 秒就返回并记账）、成功调用记账与事件回调 |
| `test_offline_picking.py` | 功能点识别：单关键词不算命中、社团样例不掺设备类条目、实验室样例仍走纯目录、明确不做的进非目标、目录只认出一条时仍补齐到下限 |
| `test_render.py` | md 渲染降级（字段缺一半不报错）、产出是表格不是列表 |
| `test_convergence_core.py` | core 强制进每个方案、轮数用尽返回 unconverged、分歧编号接着账本 D 号、三个方案一致时不报单点分歧 |
| `test_web.py` | Web 入口：首页可访问、空输入给 400+人话、跑一遍产物落 `runs/web/` 且四块取数字段齐、缺文件 404 不崩 |
| `test_gates.py` | 四道门的判定：收敛→通过、未收敛→`open`（不是驳回）、有阻塞→驳回、覆盖不全→`open`；理由必须带程序事实；ctx 缺键不抛异常 |
| `test_artifacts.py` | 版本链：首次 v1、重写 superseded 且正文不变、`<kind>.md` 等于当前版、index 与文件状态一致、换实例（进程重启）接着编码、index 坏掉能降级 |
| `test_main.py` | 默认产物目录：不给 `--out` 时 live 写 `outputs/`、offline 写 `runs/offline-<时间>/`（不许覆盖 live 证据）；显式给 `--out` 一律照办 |
| `test_runner.py` | 内存入口与文件入口产物一致、事件可订阅且与文件逐条相等、订阅方崩溃不影响流水线、Web 产物不写 `outputs/`、失败时落中断事件、overrides 子字典合并不吞 key、规则引擎兜底不丢需求也不掺无关功能 |
| `test_frontend_spec.py` | 前端契约：token 从资产解析、浅色/深色成对、**指纹两次调用相同**、CSS 资产是唯一真相、md 含 token/组件/规则三节；前端需求由程序写入且不重排编号；`ui` 任务缺 token 报 major |
| `test_prompt_structuring.py` | 提示词结构化：段落顺序固定、无内容也写「（无）」、能力项能落回原始需求、原文不被改写、`structured_prompt` 拼装稳定 |
| `test_requirement_service.py` | 需求编辑：改条目、追加入口、乐观锁冲突 409、结构校验不过 400、追加需求写「需人工细化」、保存后重新生成设计规格、**原件不动** |
| `test_confirmation_service.py` / `test_human_confirmation.py` | 人工确认：逐条接受/驳回/改口径、版本冲突、留痕 |
| `test_web_progress_history.py` | Web 进度与历史：运行中状态、历史列表、按 history_id 取回产物 |

## 七、实测记录

**live（`outputs/` 里就是这一份，run_id `a1-20261222-121838-e7ef1a`，2026-12-22 12:18 跑；模型 glm-4-flash，OpenAI 兼容接口）**

| 收敛 | 需求 | 设计 | 评审 | 调用 | 耗时 |
|---|---|---|---|---|---|
| 2 轮，0.60 → **0.80**，converged（未决分歧 11 条） | 8 条 / 10 条验收 / 未决项 3 条 / 原始需求 8 条**全部落地** | 10 任务 / 5 并行波次 / 覆盖 **8-8** / 关键路径 T1→T2→T6→T9→T10（12 点） | `passed_with_warnings` 8.0（1 major + 2 minor，无 blocker） | 12 次 / 33,320 tokens | 243s |

**这一份的门记录**（`gates.json`，四道门**全部通过**）：

| 门 | 状态 | 依据（程序事实） |
|---|---|---|
| 方案确认 | 通过 | 一致性 0.7968 ≥ 阈值 0.6，2 轮收敛 |
| 需求确认 | 通过 | 8 条需求 / 10 条验收，原始需求全部落地 |
| 设计审查 | 通过 | 10 个任务 / 5 个并行波次 / 覆盖 8-8 |
| 评审裁决 | 通过 | 评审 `passed_with_warnings`（8.0 ≥ 分数线 7.0） |

> **四道门全通过，是因为这次原始需求 8 条全部落地了**——包括「最好手机上也能用」这句，
> 模型这次把它写成了 R6「手机端应用」而不是上一版的非目标。同一份输入两次 live 差这么多，
> 不是程序变了，是模型有方差：**需求条数 5→8、设计任务 8→10、评审 8.0 分都变了，只有程序判据不变**。
> 答辩讲结论以当次 `run-summary.json` 为准。

> **为什么「收敛了」还有 11 条未决分歧**：收敛判据是「两两一致性均值 ≥ 阈值」，含义是**大方向谈拢了**，不是全票通过。
> 分数 0.80 只比阈值 0.6 高一截，三个视角里多数派坚持的点就都留在 `open_items` 里交人，
> 不因为「分数过线」就把它们写成已达成共识。规范 3.3 要的是「不静默」，不是「不许有分歧」。

> **需求 8 条 / 10 条验收**：比 offline 的 6 条 / 13 条验收多两条需求、少三条验收——**验收条数不是硬指标**，
> 门判的是「每条需求都带可判定的验收」和「原始需求全部落地」，不是「验收越多越好」。

**更早一次 live（2026-12-10，代码更早的版本，`qwen-max` / 百炼；留作对照）**：

| 收敛 | 需求 | 设计 | 评审 | 调用 | 耗时 |
|---|---|---|---|---|---|
| 2 轮，0.31 → **0.93**，converged（未决分歧 4 条） | 5 条 / 5 条验收 / 未决项 8 条 / 原始需求 8 条落地 7 条 | 8 任务 / 5 并行波次 / 覆盖 **5-5** / 关键路径 T1→T2→T4→T7→T8（10 点） | `passed_with_warnings` 8.0（1 major + 1 minor，无 blocker） | 10 次 / 21,437 tokens | 203s |

| 门 | 状态 | 依据（程序事实） |
|---|---|---|
| 方案确认 | 通过 | 一致性 0.9285 ≥ 阈值 0.6，2 轮收敛 |
| 需求确认 | **待人确认** | 1 条原始需求没有落地（「最好手机上也能用，大家都不带电脑」） |
| 设计审查 | 通过 | 8 个任务 / 5 个并行波次 / 覆盖 5-5 |
| 评审裁决 | 通过 | 评审 `passed_with_warnings`（8.0 ≥ 分数线 7.0） |

> **第二道门为什么是「待人确认」而不是「驳回」**：需求规格本身没毛病（5 条需求 5 条验收，验收全部可判定），
> 但有 1 条口语需求没被任何条目字面接住。「要不要为这句话补一条需求」是人的判断，程序不替人拍板——
> 所以门停在 `open`，把事实写清楚交出去。这是门设计上的一个刻意选择：**分数没到、有漏项，都不判「不行」**。

> **原始需求 8 条落地 7 条**：没落地的是「最好手机上也能用」——需求书里对应的是非目标「不开发移动端 App」，
> 一个是「想用」一个是「不做」，字面打不通是**同义词缺口**，如实标 `null` 而不是硬塞（阈值调低就能凑成 8/8，
> 那是把表做给评委看的，不是真溯源）。

历史几次 live（代码更早的版本，留作对照）：

| 代码版本 | 收敛 | 设计 | 调用 / 耗时 |
|---|---|---|---|
| 加主持人蒸馏合并稿之前 | 2 轮，0.14 → 0.98，未决 2 条 | 9 任务 / 4 波次 | 24,886 tokens / 200s |
| 第一次真跑通（`7f5686c`） | 2 轮，0.38 → 0.93，未决 4 条 | 8 任务 / 3 波次 / 关键路径 7 点 | 23,196 tokens / 204s |
| 验收校验上线后（`72bdae5`） | 2 轮，0.39 → 0.98，未决 2 条 | 7 任务 / 4 波次 / 覆盖 5-5 | 20,438 tokens / 164s |

> 中间还有两次没跑完：一次单次调用 9 分钟后代理返回 `502 Bad Gateway`，一次在需求环节连接挂起 2 小时 10 分。
> 两次都正确落下了 `运行中断` 事件、没写出半成品产物——这本身是错误处理的证据。后者也促成了「模型调用加墙钟硬上限」
> （原来 `urlopen(timeout=120)` 只管单次 socket 操作，代理隧道不断开就能一直拖）。

**offline（规则引擎，纯确定性，同一输入两次跑结果完全一致）**

| 样例 / 参数 | 收敛 | 需求 | 设计 | 评审 | 耗时 |
|---|---|---|---|---|---|
| `lab-equipment`（2026-12-22，前端契约加入后） | 2 轮，0.57 → 0.89，converged | 6 条 / 13 条验收（5 业务 + 1「固定前端样式」） | 9 任务（含 T7 前端界面与设计系统落地）/ 5 波次 / 关键路径 T1→T2→T4→T8→T9（9 点）/ 覆盖 **6-6** | `passed` 8.8 | 0.13s |
| `lab-equipment`（2026-12-10，前端契约加入前） | 2 轮，0.57 → 0.89，converged | 5 条 / 10 条验收 | 8 任务 / 5 波次 / 覆盖 5-5 | `passed` 8.8 | 0.13s |
| `club-signup` | 2 轮，0.48 → 0.89，converged | 3 条 / 6 条验收（活动报名·现场签到·名单统计） | 6 任务 / 5 波次 / 覆盖 3-3 | `passed` 8.8 | 0.12s |
| `lab-equipment --threshold 0.99` | 3 轮，0.89 < 0.99，**unconverged** | 5 条，未决项 1 条 | 8 任务 | 照常产出并标注 | 0.1s |
| 自由文本「面馆点单」（主题不在目录内） | 2 轮，converged | 3 条（全部兜底生成）/ 覆盖 3-3 | 6 任务 | `passed` | 0.15s |
| 只填 1 条需求（页面边界） | converged | 1 条 | 4 任务 | `passed` | 0.1s |

> 2026-12-22 起，每条流水线都会**多出一条需求与一个前端任务**：需求规格里追加一条
> `origin="design-system"` 的「固定前端样式」（3 条验收，由程序写死），设计里多一个 `module="ui"` 的
> 「前端界面与设计系统落地」任务。所以同一份输入现在的需求数、任务数、覆盖数都比上表多 1，
> 收敛轮数与一致性分数**不受影响**（前端需求是收敛之后才追加的）。

**需求规格编辑（2026-12-22，真实 HTTP 端到端实测）**

| 步骤 | 结果 |
|---|---|
| `POST /api/run`（offline） | 200；`design-spec.json` 仍是 6 个顶层字段，产物齐（含 `prompt-spec.*` / `frontend-spec.*` / `frontend-style.css`） |
| `GET /api/requirements` | 200；6 条需求，其中「固定前端样式」那条 `editable=false`；`counts={total:6, editable:5, acceptance:13}` |
| `POST /api/requirements`（改 R1 + 追加 R7「设备使用时长统计」） | 200；新修订 `a1-req-20261222-115329-d7e775b3` 写进 `runs/web/`，**原件不动** |
| 追加需求的验收 | 程序补成草稿，并在 `open_items` 标「需人工细化：R7」，不假装可验收 |
| 保存后重跑设计与评审 | `design_regenerated=true`；需求变 7 条，设计 10 任务且新需求有任务承接，评审 `passed` |
| 契约自检 | `design-spec.json` 仍严格 6 字段，作业2 / 作业3 的校验不受影响 |


> 坑记录（实测踩到的，都已修）：
> ① 第一版 live 4 轮不收敛、得分 0.04-0.40。原因一：相似度用纯二元组 Jaccard，模型把「月报导出」写成「月度借用报表导出」就判成两件事 → 改为单字层 + 二元组层各取 (Jaccard+包含度)/2 再平均；
> ② 原因二：第二轮起仍让三个视角各写一份完整方案，没有共同底稿，永远对不上 → 加主持人蒸馏合并稿，三视角改为 review 合并稿（改完从 4 轮不收敛变成 2 轮 0.9x）；
> ③ 评审模型把「R3 没写清用短信还是邮件」标成 blocker，把一份覆盖 5/5 的设计刷成 `needs_human` → 阻塞理由必须能被程序事实核对，核对不上就降级为 major 并写进 `open_for_human`（`7f5686c` 那次 live 就复现过：R3 被标 blocker，核对后降级为 major 并进了 `open_for_human`；当前这一份没有 blocker）；
> ④ 收敛到 0.99 但需求只写 3 条（漏了审批与导出）→ 程序增加「需求条数不得少于收敛方案的功能点数」，并让主持人在合并时逐条对照原始需求自查。
> ⑤ live 复跑时一次模型调用挂了 **2 小时 10 分**才报超时：`urlopen(timeout=120)` 只管单次 socket 操作，代理隧道不断开就一直拖着。改成把请求放进守护线程、按墙钟到点返回（`src/llm.py` 的 `_post_with_deadline`），并加一条「连接挂 5 秒、防火墙 0.3 秒」的回归测试。教训：**「配置了超时」不等于「会按时返回」**。
> ⑥ 社团样例的需求里冒出「超期提醒（设备未归还）」「月度借用报表导出」：`_pick_features` 单关键词命中即采纳，「提前提醒我一下」（场地）撞上「提醒」、「统计人数」撞上「统计」。改为至少两个不同关键词命中，并补一条通用目录条目「名单与人数统计」，社团样例才不用靠背景叙述硬凑功能点。

## 八、和作业2 怎么对接

- 作业1 只负责把 `assignment-1/outputs/design-spec.json` 写对；
- 作业2 读这个文件（或它自带的样例），**两边都不读对方源码**；
- 6 个顶层字段 `spec_id / title / goal / requirements / tasks / acceptance` 自始至终没动。2026-12-18 按 A 侧 S1 模板要求，`requirements` 元素由字符串改为对象数组 `{id, text, priority, acceptance}`：`text` 取 `requirement-spec.json` 的 `ears` 原文，`acceptance` 取同条验收断言，内容一字不改。A 侧验证：`S1 spec-validation.json.passed=true` 且无 `legacy_requirement_format` warning。
- 字段变更流程：先通知对方组 → 再改代码与产物 → 最后更新对接说明（`docs/contract.md` 在本仓不存在，契约以本文件和 `outputs/` 产物为准）。

## 九、已知限制（写在明面上）

- **功能点提取依赖关键词**：要求至少两个不同关键词同时命中（单个「提醒」「统计」这种通用词不作数，否则社团报名会掺进「超期提醒」）；原始需求里明说「不用管/先不做」的进非目标、不当功能点。目录（`src/offline.py` 的 `FEATURE_CATALOG`）覆盖登记/查询/提醒/审批/导出/报名/签到/名单统计，完全不同的主题走**通用兜底**（一条原始需求 = 一个功能点，`source` 标「规则引擎兜底」，验收细化写进 `open_items`），能跑通但质量不如目录条目；`live` 模式没有这个限制。
- **一致性靠文本相似度**：同义改写（「借还台账」vs「借用登记」）可能被判成不同条目，表现为分数偏低、多谈一轮；不把打分交给模型就是为了分可复算，宁严不宽。
- **不生成业务代码**：设计规格里的 `verification` 是给作业2 执行智能体用的命令约定，本组不执行。
- **评审是启发式 + rubric**：没有 AST、覆盖率分析，只能判「规格是否可施工」，判不了「代码写得好不好」（那是作业2 的事）。
- **真实模型有方差**：同一份输入两次 live 跑出的分数与任务数不会完全一致（实测首轮 0.04-0.60、收敛 0.80-0.99，需求 5-8 条、任务 8-10 个）。要可复现就用 `--mode offline`；答辩讲结论时以当次 `run-summary.json` 为准，不要背上一次的数字。
- **范围外任务可能漏检**：设计里模型偶尔会加「操作日志」「二次确认」这类需求外任务，程序会以 `E-TASK-ORPHAN`(major) 点名；但「无前置 + 有人依赖」的根任务被当作基础设施放行，个别加戏仍可能漏标——作业2 可按 `requirement_refs` 为空过滤掉。
- **门是记录，不是关卡**：默认四道门都由程序判定并记档（`decided_by=program`），只有 `--stop-at <gate>` 才真的停下等人。
  参考实现 am-workflow 的人工门是「挂起不占资源、进程重启后原样保留、驳回级联重置下游」——我们做不到，因为没有运行状态库，
  挂起后的「继续」是重跑一遍。这一条写在已知限制里，比假装有成体系的审批流诚实。
- **工件版本化只覆盖 md 层**：`artifacts/` 里是版本链，根目录那 10 个 json 仍是覆盖写。json 是机器契约，
  翻版本会让作业2、作业3 多一种情况要处理，收益不抵成本。
- - **原始需求溯源是标注、不是硬校验**：`requirement-spec.trace.json` 用「分句字面覆盖 + 整段相似度取大」给每条口语需求找落点（实测两份样例 14 条全部落地、无假阳性；纯整段相似度只有 0.11–0.22，区分度不够），落不上的记 `null` 并写进 md；它不影响需求条数判定——漏标一条就让整条流水线失败，代价比漏标本身大。

## 十、变更记录

- 2026-12-10：按 v1.0 规范重建 `assignment-1/`。实现六步流程、双条件收敛判据、主持人蒸馏、设计规格结构校验与评审驳回重写；补齐 43 条离线测试与两份样例。
- 2026-12-10（合并）：新增 `src/runner.py` 内存入口（Web 用，含事件订阅）与 `docs/interface-a1.md` 接口冻结页；
  `pipeline` 拆出 `_execute` 让文件入口与内存入口共用一条流水线；`events` 支持订阅回调（SSE 用，订阅方出错不影响流水线）；
  `config` 的 overrides 对子字典改为合并（原来传 `{"llm": {...}}` 会把 `api_key` 冲掉）；Web 入口失败时也落中断事件；
  规则引擎补通用兜底（主题不在目录内也能跑，不丢需求、不掺无关功能），需求条数下限随输入条数自适应。测试 43 → 65 条。
- 2026-12-10（验收与溯源）：需求验收加程序校验（必须含 GIVEN/WHEN/THEN 三段、不许「该需求/上述行为/已实现」这类回指空话，blocker 触发一次返工），
  提示词同步写明规则，规则引擎兜底验收改成可判定的两条；新增 `requirement-spec.trace.json`（每条原始需求落到哪条需求/约束/非目标，
  md 末尾附溯源表，`run-summary.requirement.uncovered` 计数）。测试 65 → 73 条。
- 2026-12-10（健壮性与识别）：模型调用加墙钟硬上限（守护线程 + `join(timeout)`，实测从 2h10m 降到按配置返回）；
  规则引擎功能点识别要求 ≥2 个关键词命中、明确「不做」的进非目标、目录只认出一部分时补齐而不是整块退回兜底；
  新增通用目录条目「名单与人数统计」；社团样例从「4 条含 2 条设备类噪声」变为「3 条全相关」。测试 73 → 81 条。
- 2026-12-10（合并乙的部件）：`src/render.py`（md 渲染独立成模块，需求书保留溯源表并多一列「依据」）、
  `src/convergence_core.py`（只吃 dict，不依赖 models.py）、`src/web.py` + `web/` + `run_web.py`（界面只调 `runner.run_from_dict`，
  产物落 `runs/web/<run_id>/`，不碰 `outputs/`）。离线产物与合并前**逐字节一致**（design-spec / requirement-spec /
  review-report / 两份 md）。测试 81 → 87 条。
- 2026-12-10（未收敛判定修正）：末轮的单点分歧改为**只看本轮**。旧版把历轮方案摊平再算，会把上一轮三个视角已一致放弃的
  提议重新标成「未决」——抬阈值到 0.99 时实测报出 5 条假分歧（「一键部署脚本」「手机端入口」等），而那一轮三个方案完全相同；
  现在只报「阈值没到」一条，账本编号也改成接着已有 D 号往下发（原来新增条目另发 M 号，同一张账本两套编号）。
  「轮数用尽」的判定改由 `convergence_core.converge` 负责（core 取本轮全体共有的功能点，对方案是无操作的，只借它的判定）。
  新增 `test_web.py`（4 条）与两条假分歧回归用例，测试 87 → 91 条。
- 2026-12-10（对齐参考实现的形态）：stage 改名为 am-workflow SDLC 模板的 phase key
  （`solution-gen → proposal`、`convergence → discussion`，其余不变，新增 `tasks`），
  七个阶段是它九个 phase 的子集，只差 `execution` / `delivery`（作业2 的活）。
  新增 `src/gates.py`（四道人工门：判定理由必须带可核对的程序事实，`--stop-at` 可挂起）
  与 `src/artifacts.py`（工件版本链 `<kind>.vN.md` + front-matter + `superseded`，`inputs` 构成工件链），
  配套三个渲染（方案 / 讨论记录 / 评审报告，此前这三份只有 json 没人读得懂的视图）。
  **判据没动**：收敛仍是「五维加权 ≥ 阈值 且 功能范围 ≥ 0.6」的可复算打分 ——
  am-workflow 用的是会议闭合规则（`no_objection` / `unanimous`），它没有这个数，而这正是作业规范要的那个数。
  测试 95 → 120 条。
- 2026-12-22（前端契约 + 提示词结构化 + 需求可编辑，三件事一起做完）：
  - **前端样式固定**（`src/frontend_spec.py` + `assets/design-system.css`）：样式不再是「实现方自由发挥」，
    而是一份写死的数据契约——token（浅色/深色成对）、13 个组件配方、布局、12 条硬性规则、无障碍要求；
    需求规格里由程序追加一条 `origin="design-system"` 的「固定前端样式」（3 条验收），
    设计里必有一个 `module="ui"` 的前端任务（缺了就报 major）。
    产物：`frontend-spec.json` / `frontend-spec.md` / `frontend-style.css`，契约指纹可逐字比对。
    **6 字段契约没动**——前端契约走 `design-spec.trace.json` 与独立产物，不进 `design-spec.json`。
  - **提示词结构化**（`src/prompt_structuring.py`）：想法进讨论之前先整理成结构化简报
    （意图/角色/场景/能力项/约束/明确不做/口径不明/待确认问题），由程序拼成固定格式的「结构化提示词」喂给三个视角，
    产物 `prompt-spec.json` / `prompt-spec.md`；live 模式的讨论、合并、需求合成三个提示词都注入了这份结构化简报。
    事件流用 `stage="idea"` + `action="提示词结构化"`，**没有新增 stage 取值**，作业3 的解析规则不用改。
  - **需求规格可编辑**（`src/requirement_service.py` + `GET/POST /api/requirements`）：能改条目、能追加新需求；
    乐观锁防覆盖，结构校验不过返回 400，追加需求的验收一律标「需人工细化」，
    保存后按新需求重跑设计与评审（生成不了就标 `needs_revalidation`），
    结果写进 `runs/web/a1-req-<时间戳>-<随机>/`，**原件只读**。
  - 顺带修掉 `web_history.run_id()` 在 macOS 上 `/var` 与 `/private/var` 符号链接不一致导致历史记录 id 失配的问题。
  - 测试 120 → 190 条（新增 `test_frontend_spec.py` / `test_prompt_structuring.py` / `test_requirement_service.py`）。
