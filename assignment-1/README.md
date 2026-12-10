# 作业 1：零散需求 → 多轮讨论收敛 → 需求规格 → 设计规格（评审可修正）

> 本目录**自成一体**：不读作业2、作业3 的任何代码，一条命令从零散需求跑到 `design-spec.json`。
> 详细边界见 [../docs/规范文档.md](../docs/规范文档.md) 第 3 节，交接字段见 [../docs/contract.md](../docs/contract.md)。
> Web 接线看 [`docs/interface-a1.md`](docs/interface-a1.md)（函数签名、事件字段、产物取数表都在这）。

## 一、这组做的是什么

把「群里七嘴八舌的一堆想法」变成一份**能直接拿去施工的设计规格**，中间不留人工补写的空档：

```
零散需求 ──► 第1轮 3 个方案 ──► 两两一致性比对
                                   │  ≥0.6 → 收敛
                                   │  <0.6 → 方案+分歧账本 作为下一轮输入（记一轮）
                                   ▼
                          多轮讨论（主持人蒸馏合并稿 + 三视角 review）
                                   ▼
                            需求规格（设计图，EARS + 验收）
                                   ▼
                            设计规格（施工图，任务/DAG/覆盖矩阵）
                                   ▼
                            评审（打分 + blocker）──驳回──► 带着意见重写
                                   │通过
                                   ▼
                            outputs/design-spec.json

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

## 二、本组分工（两人）

| 成员 | 负责模块 | 是否本地接大模型 |
|---|---|---|
| 成员甲（填名字） | **收敛线与规格线**：多方案生成、一致性打分、分歧账本、多轮讨论、主持人蒸馏、需求规格（EARS）、设计规格（任务/依赖/覆盖）、评审与驳回重写 —— `src/llm_planner.py`、`src/consistency.py`、`src/discuss.py`、`src/textsim.py`、`src/requirement.py`、`src/design.py`、`src/review.py`、`src/offline.py`、`src/pipeline.py`、`src/main.py` | 是（本机 `.env` 配 qwen-max） |
| 成员乙（填名字） | **演示线与规则收敛**：Web 界面（填想法/调阈值/看曲线/下载产物）、事件流实时推送、规则收敛的共识核心升级、Markdown 渲染 —— `src/runner.py` 的 Web 入口、`web/`、`src/render.py`、`src/convergence_core.py` | 是（用自己的 key，`.env` 各写各的） |

两人都能单跑各自的测试；合起来是 `tests/` 全绿。**谁不在，另一人用 `--mode offline` 也能把整条链路演示完。**

> 乙的四个部件（Web 界面、事件推送接线、规则收敛核心、md 渲染）来自他独立做的那一版，已迁入本仓库主链，
> 不另开一套产物目录。两个入口（CLI / Web）共用同一个 `src/`，接口见 `docs/interface-a1.md`。

## 三、怎么独立跑

入口有两个，**同一条流水线**：`assignment-1/src/main.py`（命令行）和 `assignment-1/src/runner.py`（给 Web 调）。
在**仓库根目录**执行：

```bash
# 1) 真实模型（先复制 .env.example 为 .env 填 LLM_API_KEY）
python assignment-1/src/main.py \
  --input assignment-1/samples/inputs/lab-equipment.json \
  --out assignment-1/outputs

# 2) 不联网（规则引擎，产物标 mode=offline，不花 token）
python assignment-1/src/main.py --mode offline

# 3) 用第二份样例证明「换输入也能跑」
python assignment-1/src/main.py --mode offline \
  --input assignment-1/samples/inputs/club-signup.json --out runs/club

# 4) 抬阈值，看「多轮也收敛不了」时是怎么如实交人的
python assignment-1/src/main.py --threshold 0.9 --max-rounds 4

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
Web 入口默认写 `runs/web/<run_id>/`，不会覆盖 `outputs/`。

常用参数（都可在 `config.json` 里改，命令行优先级更高）：

| 参数 | 配置项 | 默认 | 说明 |
|---|---|---|---|
| `--threshold` | `consistency_threshold` | 0.6 | 一致性判定阈值 |
| — | `features_floor` | 0.6 | 功能范围这一维的硬下限（见第四节） |
| `--max-rounds` | `max_rounds` | 4 | 讨论轮数上限，到顶不收敛交人 |
| `--candidates` | `candidate_count` | 3 | 每轮候选方案数（=视角数） |
| `--review-score` | `review_pass_score` | 7 | 评审通过分数线 |
| `--mode` | `run_mode` | live | `live` / `offline` |

**独立运行判据**：清空 `outputs/` 后执行第 1 或第 2 条命令，能生成 `design-spec.json` 且字段通过契约自检（程序会当场比对 6 个字段，多一个少一个都报错退出）。

## 四、判定口径（演示时会被问的两个数）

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
  实测原因见第八节：不这么做，一份结构完全正确、覆盖 5/5 的设计会被评审刷成 `needs_human`。

**多轮为什么能收敛**：第二轮起不是「再生成一遍」，而是先由**主持人**把上一轮方案 + 分歧账本蒸馏成一份合并稿并逐条裁决（`adopt/drop/compromise`），三个视角再对合并稿做 review（认可的部分 title 一字不改）。没有这一步，三个视角各写各的，分数会在 0.3-0.4 横盘——这是实测过的（见第八节）。

## 五、产物（`outputs/` 是入库的 live 那份；`runs/` 放试验，不入库）

文件名在命令行和 Web 两个入口下完全一致，字段取法见 `docs/interface-a1.md` 第六、七节。

| 文件 | 给谁看 | 内容 |
|---|---|---|
| `design-spec.json` | **作业2 直接读** | 契约版，字段严格只有 `spec_id / title / goal / requirements / tasks / acceptance`，多一个都不写 |
| `design-spec.trace.json` | 评审 / 作业3 | 完整版：任务带 `module / kind / requirement_refs / verification / effort` |
| `design-spec.md` | 人看 | 施工图：任务表、并行波次、关键路径、mermaid 依赖图、需求覆盖矩阵、逐任务施工说明、里程碑 |
| `requirement-spec.json` / `.md` | 评审 / 人看 | 需求规格（设计图）：EARS 条目 + GIVEN/WHEN/THEN 验收 + 约束 + 非目标 + 未决项；`.md` 末尾附原始需求溯源表 |
| `requirement-spec.trace.json` | 评审 / 作业3 | 每条原始需求落到哪条需求/约束/非目标、得分与依据（`字面`/`相似度`），落不上的记 `null` |
| `discussion-history.json` | 作业3 / 复盘 | 每轮方案全文、两两得分矩阵、分歧账本（D1…，谁支持、缺谁、第几轮提出、第几轮关闭） |
| `review-report.json` | 作业3 / 复盘 | 每轮评审分数（五维）、blocker/major 清单、驳回与修正过程、覆盖矩阵 |
| `run-summary.json` | 演示摘要 | 模式、模型、调用次数、token、耗时、收敛轮数与得分、评审结论 |
| `events.jsonl` | **作业3 的数据源** | 每行一条事件，字段按规范 7.2 |

事件流字段（额外多带 `run_id`、`seq`，方便作业3 分 run 回放）：

```json
{"ts":"2026-12-10T10:36:29+08:00","stage":"convergence","actor":"round-1",
 "action":"一致性比对","result":"均值 0.55（阈值 0.60）…","model_called":false,
 "mode":"offline","run_id":"a1-…","seq":5}
```

> **stage 取值说明**：规范 7.2 的枚举里有 `solution-gen / convergence / review`，本组额外用了 `requirement`、`design` 两个内部阶段。
> 作业3 按前缀过滤即可；只认那三个也不影响它展示主流程，请作业3 组按需登记这两个值。

## 六、模型接入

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

## 七、测试

```bash
cd assignment-1
python -m unittest discover -s tests -p "test_*.py"      # 91 条，约 3 秒，全程离线
```

| 用例文件 | 覆盖 |
|---|---|
| `test_textsim.py` | 相似度复算：同文=1、加词≥0.7、改写≥0.45、不相干≤0.25 |
| `test_consistency.py` | 一致性三条路径：**达标提前收敛（1 轮）/ 多轮收敛（2 轮，分歧被关闭）/ 用完轮数不收敛交人**；阈值与权重可配；功能范围硬下限 |
| `test_design.py` | DAG：环（带环路径报错）、缺依赖、覆盖不足、缺验证、无测试任务；契约字段恰好 6 个 |
| `test_review.py` | 一轮通过 / 驳回后改好（确实重写了一次）/ 改不好标 `needs_human` / 分数够但有 blocker 仍驳回 |
| `test_pipeline_offline.py` | 端到端：两份样例都能跑、产物齐全、事件字段齐全、同一输入两次结果一致、抬阈值必标 unconverged 且**不报假分歧**（未决项里不许出现「只有 Sk 支持」、账本不许混用 D/M 两套编号） |
| `test_requirement.py` | 验收可判定（缺 GIVEN/WHEN/THEN 或缺段→blocker、回指/空话→blocker、中文三段通过）与溯源标注（落点/未落地/md 表格） |
| `test_llm.py` | 超时硬上限（连接挂住 5 秒、防火墙 0.3 秒，调用方 0.3 秒就返回并记账）、成功调用记账与事件回调 |
| `test_offline_picking.py` | 功能点识别：单关键词不算命中、社团样例不掺设备类条目、实验室样例仍走纯目录、明确不做的进非目标、目录只认出一条时仍补齐到下限 |
| `test_render.py` | md 渲染降级（字段缺一半不报错）、产出是表格不是列表 |
| `test_convergence_core.py` | core 强制进每个方案、轮数用尽返回 unconverged、分歧编号接着账本 D 号、三个方案一致时不报单点分歧 |
| `test_web.py` | Web 入口：首页可访问、空输入给 400+人话、跑一遍产物落 `runs/web/` 且四块取数字段齐、缺文件 404 不崩 |
| `test_runner.py` | 内存入口与文件入口产物一致、事件可订阅且与文件逐条相等、订阅方崩溃不影响流水线、Web 产物不写 `outputs/`、失败时落中断事件、overrides 子字典合并不吞 key、规则引擎兜底不丢需求也不掺无关功能 |

## 八、实测记录

**live（qwen-max，百炼 compatible-mode；`outputs/` 里就是这一份，2026-12-10 17:05 跑，commit `aea386f`）**

| 收敛 | 需求 | 设计 | 评审 | 调用 | 耗时 |
|---|---|---|---|---|---|
| 2 轮，0.39 → **0.98**，converged（未决分歧 2 条） | 5 条 / 5 条验收 / 未决项 3 条 / 原始需求 8 条落地 7 条 | 7 任务 / 4 并行波次 / 覆盖 **5-5** / 关键路径 T1→T4→T6→T7（10 点） | `passed_with_warnings` 8.0（2 条 major） | 10 次 / 20,438 tokens | 164s |

> **为什么「收敛了」还有 2 条未决分歧**：收敛判据是「两两一致性均值 ≥ 0.6」，含义是**大方向谈拢了**，不是全票通过。
> 这次留下的是同一条意思在两个方面各记了一笔：D7（`constraints`，S1+S3）说「应考虑未来可能增加的安全性要求，比如多因素认证」，
> D13（`non_goals`，S2）说「现阶段不考虑过多的安全性扩展」。账本按方面分开记，所以是两条，如实列进 `open_items` 交人，
> 不因为「分数过线」就把它们写成已达成共识。规范 3.3 要的是「不静默」，不是「不许有分歧」。

> **原始需求 8 条落地 7 条**：没落地的第 8 条是「实验室那台电脑太老了，别搞太复杂」——需求书里对应的是「老旧计算机硬件」，
> 字面打不通是**同义词缺口**，如实标 `null` 而不是硬塞给某条需求（阈值调低就能凑成 8/8，那是把表做给评委看的，不是真溯源）。

历史两次 live（代码更早的版本，留作对照）：

| 代码版本 | 收敛 | 设计 | 调用 / 耗时 |
|---|---|---|---|
| 加主持人蒸馏合并稿之前 | 2 轮，0.14 → 0.98，未决 2 条 | 9 任务 / 4 波次 | 24,886 tokens / 200s |
| 第一次真跑通（`7f5686c`） | 2 轮，0.38 → 0.93，未决 4 条 | 8 任务 / 3 波次 / 关键路径 7 点 | 23,196 tokens / 204s |

> 中间还有两次没跑完：一次单次调用 9 分钟后代理返回 `502 Bad Gateway`，一次在需求环节连接挂起 2 小时 10 分。
> 两次都正确落下了 `运行中断` 事件、没写出半成品产物——这本身是错误处理的证据。后者也促成了「模型调用加墙钟硬上限」
> （原来 `urlopen(timeout=120)` 只管单次 socket 操作，代理隧道不断开就能一直拖）。

**offline（规则引擎，纯确定性，同一输入两次跑结果完全一致）**

| 样例 / 参数 | 收敛 | 需求 | 设计 | 评审 | 耗时 |
|---|---|---|---|---|---|
| `lab-equipment` | 2 轮，0.57 → 0.89，converged | 5 条 / 10 条验收 | 8 任务 / 5 波次 / 覆盖 5-5 | `passed` 8.8 | 0.13s |
| `club-signup` | 2 轮，0.48 → 0.89，converged | 3 条 / 6 条验收（活动报名·现场签到·名单统计） | 6 任务 / 5 波次 / 覆盖 3-3 | `passed` 8.8 | 0.12s |
| `lab-equipment --threshold 0.99` | 3 轮，0.89 < 0.99，**unconverged** | 5 条，未决项 1 条 | 8 任务 | 照常产出并标注 | 0.1s |
| 自由文本「面馆点单」（主题不在目录内） | 2 轮，converged | 3 条（全部兜底生成）/ 覆盖 3-3 | 6 任务 | `passed` | 0.15s |
| 只填 1 条需求（页面边界） | converged | 1 条 | 4 任务 | `passed` | 0.1s |

> 坑记录（实测踩到的，都已修）：
> ① 第一版 live 4 轮不收敛、得分 0.04-0.40。原因一：相似度用纯二元组 Jaccard，模型把「月报导出」写成「月度借用报表导出」就判成两件事 → 改为单字层 + 二元组层各取 (Jaccard+包含度)/2 再平均；
> ② 原因二：第二轮起仍让三个视角各写一份完整方案，没有共同底稿，永远对不上 → 加主持人蒸馏合并稿，三视角改为 review 合并稿（改完从 4 轮不收敛变成 2 轮 0.9x）；
> ③ 评审模型把「R3 没写清用短信还是邮件」标成 blocker，把一份覆盖 5/5 的设计刷成 `needs_human` → 阻塞理由必须能被程序事实核对，核对不上就降级为 major 并写进 `open_for_human`（本次 live 就复现了一次：R3 被标 blocker，核对后降级，最终 `passed_with_warnings`）；
> ④ 收敛到 0.99 但需求只写 3 条（漏了审批与导出）→ 程序增加「需求条数不得少于收敛方案的功能点数」，并让主持人在合并时逐条对照原始需求自查。
> ⑤ live 复跑时一次模型调用挂了 **2 小时 10 分**才报超时：`urlopen(timeout=120)` 只管单次 socket 操作，代理隧道不断开就一直拖着。改成把请求放进守护线程、按墙钟到点返回（`src/llm.py` 的 `_post_with_deadline`），并加一条「连接挂 5 秒、防火墙 0.3 秒」的回归测试。教训：**「配置了超时」不等于「会按时返回」**。
> ⑥ 社团样例的需求里冒出「超期提醒（设备未归还）」「月度借用报表导出」：`_pick_features` 单关键词命中即采纳，「提前提醒我一下」（场地）撞上「提醒」、「统计人数」撞上「统计」。改为至少两个不同关键词命中，并补一条通用目录条目「名单与人数统计」，社团样例才不用靠背景叙述硬凑功能点。

## 九、和作业2 怎么对接

- 作业1 只负责把 `assignment-1/outputs/design-spec.json` 写对；
- 作业2 读这个文件（或它自带的样例），**两边都不读对方源码**；
- 字段变更流程：先改 `docs/contract.md` → 通知作业2 组 → 再改代码（本组已按此执行，`design-spec.json` 的 6 个字段与契约逐字一致）。

## 十、已知限制（写在明面上）

- **功能点提取依赖关键词**：要求至少两个不同关键词同时命中（单个「提醒」「统计」这种通用词不作数，否则社团报名会掺进「超期提醒」）；原始需求里明说「不用管/先不做」的进非目标、不当功能点。目录（`src/offline.py` 的 `FEATURE_CATALOG`）覆盖登记/查询/提醒/审批/导出/报名/签到/名单统计，完全不同的主题走**通用兜底**（一条原始需求 = 一个功能点，`source` 标「规则引擎兜底」，验收细化写进 `open_items`），能跑通但质量不如目录条目；`live` 模式没有这个限制。
- **一致性靠文本相似度**：同义改写（「借还台账」vs「借用登记」）可能被判成不同条目，表现为分数偏低、多谈一轮；不把打分交给模型就是为了分可复算，宁严不宽。
- **不生成业务代码**：设计规格里的 `verification` 是给作业2 执行智能体用的命令约定，本组不执行。
- **评审是启发式 + rubric**：没有 AST、覆盖率分析，只能判「规格是否可施工」，判不了「代码写得好不好」（那是作业2 的事）。
- **真实模型有方差**：同一份输入两次 live 跑出的分数与任务数不会完全一致（实测首轮 0.04-0.39、收敛 0.93-0.99）。要可复现就用 `--mode offline`；答辩讲结论时以当次 `run-summary.json` 为准，不要背上一次的数字。
- **范围外任务可能漏检**：设计里模型偶尔会加「操作日志」「二次确认」这类需求外任务，程序会以 `E-TASK-ORPHAN`(major) 点名；但「无前置 + 有人依赖」的根任务被当作基础设施放行，个别加戏仍可能漏标——作业2 可按 `requirement_refs` 为空过滤掉。
- **原始需求溯源是标注、不是硬校验**：`requirement-spec.trace.json` 用「分句字面覆盖 + 整段相似度取大」给每条口语需求找落点（实测两份样例 14 条全部落地、无假阳性；纯整段相似度只有 0.11–0.22，区分度不够），落不上的记 `null` 并写进 md；它不影响需求条数判定——漏标一条就让整条流水线失败，代价比漏标本身大。

## 十二、变更记录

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
