# 作业1 答辩 demo 脚本

> 用法：照着念、照着敲。所有数字都来自 `assignment-1/outputs/`（入库的那次 live 运行，
> `run-summary.json` 的 run_id 是 `a1-20261210-170503-873a00`）。重跑过 live 就先执行下面这段刷新，**别背旧数字**。

```bash
cd <仓库根目录>
python assignment-1/src/main.py --mode offline --out assignment-1/runs/refresh >/dev/null 2>&1  # 只为确认代码能跑
python -c "
import json; s=json.load(open('assignment-1/outputs/run-summary.json')); r=json.load(open('assignment-1/outputs/review-report.json'))
print(s['convergence'], s['requirement'], s['design'], r['verdict'], r['final_score'], s['llm']['calls'], s['duration_s'])
"
```

---

## 0. 演示前 10 分钟（做一次，之后不用管）

| # | 动作 | 检查点 |
|---|---|---|
| 1 | 终端 A 停在**仓库根目录**，`git status` 干净、`git log -1` 是当前提交 | 被问「现场改过吗」可直接给看 |
| 2 | `rm -rf assignment-1/runs && mkdir -p assignment-1/runs` | 演示产物干净，`outputs/` **别动** |
| 3 | `python assignment-1/src/main.py --mode offline --out assignment-1/runs/warmup` | 0.2 秒出结论 = 代码没坏 |
| 4 | 浏览器预开 `http://127.0.0.1:8765`（`python assignment-1/run_web.py --no-open` 起在终端 B） | 页面能打开、示例能恢复 |
| 5 | 编辑器打开 `assignment-1/outputs/` 与 `requirement-spec.md` | 断网/投影故障时的兜底材料 |
| 6 | 记住三个数：**0.31 → 0.93**、**5 需求 / 8 任务 / 覆盖 5-5**、**10 次调用 203 秒** | 被问细节时不用翻文件 |

**`outputs/` 是不能碰的**：它是入库的那一次真实 live 运行，答辩「数据是不是编的」就靠它。
现在不带 `--out` 跑 offline 会自动写 `runs/offline-<时间>/`，不会覆盖；但演示时**仍然显式给 `--out`**，习惯成自然。

---

## 1. 开场（30 秒，照念）

> 「我们做的是作业1的完整链路：**零散的、口语化的需求**进去，出来四样东西——候选方案与收敛过程、需求规格、
> 设计规格、评审报告。每一步都有程序化的判据，不是模型说行就行。
>
> 今天演示三个场景：**①一条命令跑通 ②界面里换输入也能跑 ③谈不拢的时候我们怎么交人**。」

屏幕上此时只有一个干净的终端，不要先放页面——先让人看到「这东西是能命令行的」。

---

## 2. 场景一：一条命令跑通（1 分钟）

```bash
python assignment-1/src/main.py --mode offline --out assignment-1/runs/demo
```

**屏幕会显示**（照着念关键行）：

```
[输入] 实验室设备借用登记：8 条零散需求 ← lab-equipment.json
[讨论] 2 轮 → converged，最终一致性 0.89（阈值 0.6），选用 S3
        第 1 轮：0.57（最低对 0.52），未决分歧 12 条 → continue
        第 2 轮：0.89（最低对 0.88），未决分歧 0 条 → converged
[门] 方案确认：通过 —— 一致性 0.8884 ≥ 阈值 0.6，2 轮收敛
[需求] 5 条需求，10 条验收，未决项 0 条
[门] 需求确认：通过 —— 5 条需求 / 10 条验收，原始需求全部落地
[设计] 8 个任务，5 个并行波次，关键路径 T1→T2→T4→T7→T8（9 点）
[门] 设计审查：通过 —— 8 个任务 / 5 个并行波次 / 覆盖 5-5
[评审] passed，得分 8.80（分数线 7.0），共 1 轮
[门] 评审裁决：通过 —— 评审 passed（8.8 ≥ 分数线 7.0），可交作业2
        工件链：proposal.v1 → discussion.v1 → requirement.v1 → design.v1 → review.v1
[耗时] 0.24s　[模型] 0 次调用，0 tokens，mode=offline
```

**说这三句**：

1. 「输入是 8 条大白话，比如『现在借设备全靠群里喊一声，谁借走了根本查不到』。」
2. 「输出 12 个文件加一个 `artifacts/` 目录：两份 md 给人看，`design-spec.json` / `requirement-spec.json` / trace 版给作业2 和作业3，`gates.json` 是四道人工门的判定记录，其余是账本、评审、事件流、运行摘要。」
3. 「这是不联网的规则引擎跑的，0.24 秒、0 token——**同一套校验、同一套产物格式**，只是不调模型。」
4. 「中间那四行 `[门]` 是**程序判的，理由全是能核对的数**——不是『看起来没问题』。」

> 为什么先跑 offline：① 快，② 万一现场网络不行，观众已经看过「能跑」，
> 不至于把「网络问题」误认为「系统没做出来」。

---

## 3. 场景二：界面（3–4 分钟，主线）

### 3.1 填输入（30 秒）

页面左栏：把示例的 8 条需求粘进文本框，或点「**恢复示例**」。
**说**：「这一栏就是需求来源——可以是他给的零散句、也可以是会上记的便签，不要求格式。」

**记得把「运行模式」切到「真实模型」**：默认是「不联网（规则引擎）」，不切就是 offline 演出 live 的效果，
被问到 `mode` 字段会露。

下边四个参数，只讲两个：

- 一致性阈值 `0.6`（滑块）
- 最多讨论轮次 `4`

**说**：「这两个数不是写在代码里的，是配置；现场可以改，改完结果会跟着变——**这是等会儿第三个场景要用的**。」

### 3.2 点「开始运行」→ 讲进度（30 秒）

点下去后**不要沉默**，指着进度条说：

> 「live 模式一次约 3 分钟、10 次模型调用。这里会实时显示『正在调用模型（第 n 次）』，
> 下面的事件流是从 `events.jsonl` 边跑边读的，不是假进度条。」

> 答辩最怕「点了没反应」，这段就是解释为什么慢、慢在哪。

### 3.3 五个页签，每个一句（2 分钟）

| 页签 | 指着说 |
|---|---|
| **收敛过程** | 「三个视角各出一份方案，第 1 轮 0.31 差得远；主持人不重写，而是把三份**蒸馏成合并稿逐条裁决**，第 2 轮 0.93。左边这条线是可复算的，不是模型自己报的分。」（这里报的是入库那次 live 的数；你现场这一次同量级，模型有随机性会差几个点，**别硬说一模一样**） |
| **需求规格** | 「5 条 EARS 需求，每条带 GIVEN/WHEN/THEN 验收——这是程序卡的，缺一段会被打回返工。最下面是**原始需求溯源表**：8 条零散句逐条对到哪条需求。」 |
| **设计规格** | 「7 个任务、4 个并行波次、关键路径 T1→T4→T6→T7 共 10 点。这张图是 DAG，作业2 直接按波次并行排。」 |
| **评审报告** | 「五个维度打分 8.0，过线 7。1 条 major、1 条 minor，都指到具体任务（T3 邮件失败没写处理、T4 审批流程没写细）。」 |
| **产物文件** | 「12 个文件加一个 `artifacts/` 目录，都能单独打开，右上角『下载全部产物』打 ZIP——作业2 拿这个包就能开工。」 |

### 3.4 收尾一句

> 「注意一个细节：这条运行写到了 `runs/web/<run_id>/`，**没有覆盖 `outputs/`**。
> 入库的那份是唯一的 live 证据，界面不允许动它。」

---

## 4. 场景三：谈不拢怎么办（1 分钟，**这段最加分**）

```bash
python assignment-1/src/main.py --mode offline --threshold 0.9 --max-rounds 4 \
  --out assignment-1/runs/strict
```

**屏幕**：4 轮 0.57 → 0.89 → 0.89 → 0.89，`收敛=unconverged`，但**仍然出了需求规格和设计规格**。

打开 `runs/strict/requirement-spec.json`，指着 `open_items` 第一条：

> 「阈值抬到 0.9，4 轮谈不到，程序**不假装成功**：状态写 `unconverged`，
> 未决项第一条直接写『未收敛：4 轮后一致性 0.8884 仍未达到配置阈值 0.9，需人工确认是否接受当前口径』。
> 设计规格照出，但**标明它是待人工确认的**——作业2 可以先用，但知道有风险。」

**再指一下门记录**（`runs/strict/gates.md` 第一行）：

> 「注意这道门没有变成『驳回』，而是『**待人确认**』。分数没到不等于方案不行——
> 该不该接受这个口径是人的判断，程序不替人拍板。这是刻意的：**能自动的自动，不能自动的明确交出去**。」

再补一句（这句是提前堵问题）：

> 「这里我们踩过一个坑：早期版本会把**前几轮已经一致否决**的提议重新报成『未决』。
> live 抬到 0.99 时一次报出 5 条假分歧（一键部署脚本、手机端入口…），而那一轮三个方案其实完全相同。
> 现在只看最后一轮，报 1 条实话。」

---

## 4.1 顺带演示：这门也能真的站住人（30 秒，时间够才演）

```bash
python assignment-1/src/main.py --mode offline --out assignment-1/runs/stop --stop-at gate_design
ls assignment-1/runs/stop
```

**说**：「加一个参数，它就停在设计审查前面等人：有 `design-spec.json`，**没有 `review-report.json`**——
因为评审还没跑。门记成 `open`，理由照写。确认完重跑就是继续。」

**再演示版本链**（同一条命令再跑一次同一目录）：

```bash
python assignment-1/src/main.py --mode offline --out assignment-1/runs/stop
head -6 assignment-1/runs/stop/artifacts/design.v1.md   # status: superseded
head -6 assignment-1/runs/stop/artifacts/design.v2.md   # status: approved
```

> 「同一个目录重跑就是一次修订：旧版自动标 `superseded`，新版 `v2`，`index.json` 记着每版的状态和它用了谁。
> 这样『改过什么』有据可查，而不是一个文件被反复覆盖。」

如果时间紧，**只演 `--stop-at` 那一段**，版本链口头带过。

---

## 5. 场景四：换个主题也能跑（40 秒）

```bash
python assignment-1/src/main.py --mode offline \
  --input assignment-1/samples/inputs/club-signup.json --out assignment-1/runs/club
```

**说**：「换成『社团活动报名』，规则引擎的功能目录只认出 3 条（活动报名 / 现场签到 / 名单人数统计），
全部对题；6 个任务、覆盖 3/3。**换个主题不用改代码**。」

> 补一句（诚实且显专业）：「这条也修过一个 bug——早期版本只要撞上一个关键词就算命中，
> 『提前**提醒**我一下』（说的是场地）被认成『超期提醒』，需求书里冒出借还设备的条目。
> 现在要求**至少两个不同关键词**命中，并且原始需求里明说『不用管/先不做』的进非目标，不当功能点。」

---

## 6. 场景五：给作业2 / 作业3 的接口（1 分钟）

```bash
# 契约：design-spec.json 只有这六个字段，多一个少一个程序当场报错退出
python -c "
import json; d=json.load(open('assignment-1/outputs/design-spec.json'))
print(list(d)); print(len(d['tasks']), '任务'); print(d['tasks'][0])
"
```

**说**：「作业2 只要 `tasks[].task_id / name / depends_on` 和 `acceptance`，其余字段他们不用管。」

```bash
# 一条命令证明「界面」和「命令行」是同一个东西（答辩现场跑这条最有说服力）
python assignment-1/src/main.py --mode offline --out assignment-1/runs/a
python -c "
import sys; sys.path.insert(0,'assignment-1/src'); import runner
runner.run_from_dict({'title':'实验室设备借用登记','raw_requirements':
  __import__('json').load(open('assignment-1/samples/inputs/lab-equipment.json'))['raw_requirements']},
  out_dir='assignment-1/runs/b', overrides={'run_mode':'offline'})
"
diff <(python -c "import json;d=json.load(open('assignment-1/runs/a/design-spec.json'));d.pop('spec_id');print(json.dumps(d,sort_keys=True,ensure_ascii=False))") \
     <(python -c "import json;d=json.load(open('assignment-1/runs/b/design-spec.json'));d.pop('spec_id');print(json.dumps(d,sort_keys=True,ensure_ascii=False))") \
  && echo "两条入口产物一致"
```

```bash
# 作业3 只用事件流，不用读我们的代码
tail -3 assignment-1/outputs/events.jsonl
```

**说**：「一行一个 JSON：`ts / stage / actor / action / result / model_called / run_id / seq`。
作业3 拿去就能画时序，`seq` 保证顺序，`run_id` 是这次运行的唯一号。」

---

## 7. 收尾（20 秒）

> 「一句话总结：**输入是模糊的，中间每一步都可复算、可拦截、可交人，输出是作业2 能直接开工的契约**。
> 两条入口一条流水线，两个人各管一条线、谁不在都能跑。」

---

## 8. 十有八九会被问的 12 个问题

| # | 问题 | 怎么答（短版） |
|---|---|---|
| 1 | 0.6 这个阈值哪来的？ | 「规范里给的 0.6。但我们加了一条硬下限：功能范围单独算，也必须 ≥ 0.6——否则三个方案功能完全不同、却都写『优先最小可用版本』，套话也能凑到 0.65。」 |
| 2 | 都 0.93 了怎么还有 4 条未决分歧？ | 「收敛是『大方向谈拢』，不是全票通过。这四条是三个视角里少数派坚持的点（D3 功能范围、D11/D17 约束、D18 非目标）。账本按方面分开记，如实列进未决项，**不因为分数过线就写成已达成共识**。」 |
| 3 | 8 条原始需求为什么只落地 7 条？ | 「没落地那条是『实验室那台电脑太老了，别搞太复杂』，需求书里对应的是『老旧计算机硬件』——字面打不通，是同义词缺口。**把阈值调低就能凑成 8/8，但那是把表做给评委看的**，不是真溯源。」 |
| 4 | 一致性为什么不让大模型打分？ | 「模型打分不可复算，同一个输入两次能差 0.2。我们用的是确定性的五维加权，**现场给两份方案就能算出同一个数**；模型只负责『写方案』和『评审建议』。」 |
| 5 | 两个人做一个任务，会不会其实一个人做的？ | 「分工是两条线：收敛线（候选方案、讨论、账本）和规格线（需求、设计、评审），对外只有一个入口。**两个人各自都能 `--mode offline` 跑通全链路**，谁不在都能演示；界面、渲染、收敛核心是另一人做的，合并记录在 git 里。」 |
| 6 | 为什么选 qwen-max？ | 「要求至少一人本地接大模型；选它是因为中文多视角讨论和 JSON 结构输出稳。实测 10 次调用 2.1 万 token、203 秒跑完，成本可接受。换模型只改 `.env`，不改代码。」 |
| 7 | 这些数据是不是编的？ | 「`outputs/` 是入库的那次运行，`run-summary.json` 里记着 run_id、时间戳、10 次调用的 prompt/completion token 数、每次调用的耗时；`events.jsonl` 62 条事件带秒级时间戳。**现在就可以重跑一次给你看，数字会变（模型有随机性），但结构一模一样。**」 |
| 8 | 和 `am-workflow` 的作业一比呢？ | 见下面那段，三句话说完 |
| 9 | 模型胡写、跑飞了怎么办？ | 「三道程序闸门：验收必须三段式且不许写『该需求描述的行为』这种空话（触发返工）；设计必须过结构校验（环、缺依赖、无测试、范围外任务）；评审的 blocker 必须能被程序事实核对，核对不上就降级成建议。**模型只能建议，不能放行。**」 |
| 10 | 评审 7 分线、8.0 分是不是自己定的？ | 「7 分线是可配的，规范没给具体数，我们选 7 是因为 5 个维度里允许一个维度 7 分、别的不低于 8。8.0 是模型给的分——但**每条建议都指到具体任务**，不是一句『整体良好』。」 |
| 11 | 搞个 offline 模式是不是为了躲开模型？ | 「不是躲，是保底 + 对照。规则引擎和 live 走**同一套校验、同一套产物格式**，作用是：演示不怕断网、答辩能证明『换模型不影响流程』。产物里 `mode` 字段如实标 offline，不冒充 live。」 |
| 12 | 作业2 拿到你们的东西能直接开工吗？ | 「能。`design-spec.json` 冻结六个字段：`spec_id / title / goal / requirements / tasks / acceptance`；作业2 真正用的只有 `tasks[].task_id / name / depends_on / acceptance`，里程碑和波次在 trace 版。**多一个少一个字段程序当场报错退出**，所以他们不会拿到脏数据。」 |

### 第 8 题展开（被追问时才用，45 秒）

`am-workflow` 是同一门课的另一组，做的是**整套 SDLC 平台**（FastAPI + SQLite 27 表 + React），
模板九阶段十八节点，一口气做到交付。我们只做到「设计规格」，后面交作业2。

**三句话说清关系：**

1. **判据不同，而且我们这条是规范要的。** 它判「谈没谈拢」靠会议闭合规则（有没有人反对，连续 2 轮不改立场就算停滞），
   **不产出 0.6 这个数**。规范要的是「多方案一致性比对 ≥ 0.6」，所以这一段是我们做、它没有的。
2. **形态我们照着对齐了。** 阶段名直接用它模板的 phase key（`idea/proposal/discussion/requirement/design/tasks/review`，
   只差 `execution`/`delivery`——那是作业2 的活）；工件落盘照它的规矩（`<kind>.vN.md` + front-matter + `superseded` + `inputs` 链）；
   人工门也照它的状态机（`open → approved/rejected`）。
3. **它比我们强的地方我们写在已知限制里。** 它的人工门是「挂起不占资源、进程重启后原样保留、驳回级联重置下游」，
   我们没有运行状态库，挂起后的『继续』是重跑一遍。这一点不装。

**如果追问「那为什么不干脆用它的」**：
「因为作业1 要的是一个可复算的一致性数和一个冻死的 JSON 契约，它给的是平台。
我们的定位是**零件**：输入一堆没人整理的便签，输出作业2 能直接排波次的六字段 JSON。」



---

## 9. 翻车预案（症状 → 30 秒内怎么救）

| 症状 | 原因 | 救法 |
|---|---|---|
| 点了运行，报 `Arrearage`/`502`/超时 | 欠费、代理断 | 点页面上的「**离线重跑**」按钮，或终端 `--mode offline --out runs/fallback`。**说**：「模型侧不可用，同一套校验的规则引擎顶上，产物结构一致、`mode` 标 offline。」 |
| 页面白等超过 4 分钟 | 单次调用卡住 | 看 `tail -1 runs/web/<run_id>/events.jsonl`，指出卡在哪个 stage（有硬上限 120 秒，不会无限等） |
| 端口被占 | 8765 起 | 不用管，终端会打印顺延后的地址；`--no-open` 时自己点开那个地址 |
| 有人让你 `rm -rf outputs` 重跑 | — | **不要**。说：「这份是入库证据，重跑写 `runs/` 对照，没必要销毁原证据。」 |
| 不小心把 `outputs/` 覆盖了 | 手动给了 `--out assignment-1/outputs` | `git checkout -- assignment-1/outputs` 一条命令复原 |
| 要现场看测试 | — | `python -m unittest discover -s tests -p "test_*.py"`，**120 条、7 秒、全程离线** |
| 投影/浏览器崩了 | — | 直接讲 `outputs/` 里的 `requirement-spec.md`、`design-spec.md`（表格与图都在 md 里） |

---

## 10. 两种时长的分配

**5 分钟版**（只演示能跑 + 不收敛）

| 时长 | 内容 |
|---|---|
| 0:00–0:30 | 开场 |
| 0:30–1:30 | 场景一：一条命令（offline，0.2 秒） |
| 1:30–3:30 | 场景二：界面，只点「收敛过程」「需求规格」两个页签 |
| 3:30–4:30 | 场景三：抬阈值不收敛 |
| 4:30–5:00 | 收尾 |

**10 分钟版**：上面全部 + 场景四（换主题）+ 场景五（契约与两条入口一致 diff）+ 留 2 分钟问答。

---

## 11. 演示时**不要**做的五件事

1. **不要**在 live 演示中途再点一次「开始运行」（会被告知已有任务在跑，画面尴尬）。
2. **不要**现场 `pip install`、`git pull`、切分支——所有准备在 0 节做完。
3. **不要**拿旧数字讲（`0.98 / 7 任务 / 2 条未决` 和 `0.39 / 7 任务` 都是更早几份产物的，现在是 `0.93 / 8 任务 / 4 条未决`）。
4. **不要**说「我们的模型很聪明」——说「我们的**闸门**很硬」，前者不可证，后者能现场跑。
5. **不要**让观众自己翻 `outputs/` 找文件；每份文件打开前先报一句「这份是给谁的」。
