"""判据层（O3）：signals.yaml 的可执行副本。

分工边界：
- `src/scheduler/obs.py` 负责「写」——开/关 span、落 spans.jsonl（A 的埋点）；
- 本模块负责「判」——读事件流与产物，判出信号级别（D 的判据）。

三条铁律（与 docs/observability-signals.md §二 一致）：
1. 只读。不写文件、不改运行状态、不调模型、不计预算；同一份输入永远同一个结论。
2. 能反算就不拍阈值。阈值一律从 signals.yaml 抄，不在这里另起一套。
3. 算不出来就说算不出来。缺字段返回 None，不补 0、不假装判过。

已实现五条：OBS-01 预算余量、OBS-02 阶段停留超时、OBS-03 单卡重试、
OBS-06 发言趋同、OBS-07 角色沉默。
OBS-04 / OBS-08 的判定式在 req_builder 里（find_cycle / compute_coverage），本层只做归一。

阈值与 signals.yaml 同源——改一处必须同步另一处，冲突时以 signals.yaml 为准。
处置动作（提示文案、钻取到哪个视图）留给呈现层，本模块只回答「命中没命中、什么级别」。
"""

from __future__ import annotations

import datetime
import math
from typing import Any, Iterable

# ---- 阈值（逐条对应 signals.yaml，勿在此另立口径） ----
BUDGET_WARN_HEADROOM = 0.20  # OBS-01 thresholds[0]：headroom < 0.20 且 stage != P7
RETRY_LIMIT = 3  # OBS-03：retry > 3 才 block
SIMILARITY_THRESHOLD = 0.85  # OBS-06：similarity > 0.85 判该次发言无效
SILENCE_ROUNDS = 2  # OBS-07：连续 2 轮没发言算沉默
DWELL_FACTOR = 2  # OBS-02：超时 = dwell > 2 × p95(stage)
FALLBACK_DWELL_CEILING_MS = 600_000  # OBS-02：无可用基线时按 10 分钟兜底（yaml evidence.note）
MIN_BASELINE_SAMPLES = 5  # OBS-02：样本不足 5 个的基线不当基线用

# ---- 级别口径（signals.yaml meta.level_convention） ----
LEVEL_INFO = "info"  # 仅提示
LEVEL_WARN = "warn"  # 需人注意
LEVEL_BLOCK = "block"  # 必须干预（进等待人态）


def _dicts(rows: Iterable[Any]) -> list[dict[str, Any]]:
    """只留字典，脏数据直接跳过——判据层不该因为一条脏事件整轮崩掉。"""
    return [row for row in rows if isinstance(row, dict)]


# ---------------------------------------------------------------- OBS-01 预算余量

def budget_headroom(events: list[dict[str, Any]], ledger: dict[str, Any]) -> dict[str, Any] | None:
    """OBS-01：headroom = 1 - budget_used / global_limit。

    budget_used 取事件流里最后一条 budget.charged（事件流是主证据），
    取不到才退回 state.ledger.global_used。
    返回 None 表示未命中；命中时 level 为 warn 或 block。
    """
    charged = [e for e in _dicts(events) if e.get("event_type") == "budget.charged"]
    if not charged:
        return None  # 没有预算事件，这条信号判不了——不补 0

    ledger = ledger or {}
    limit = int(ledger.get("global_limit") or 0)
    last = charged[-1]
    used = last.get("budget_used")
    used = int(used if used is not None else (ledger.get("global_used") or 0))
    stage = str(last.get("stage") or "")

    if limit <= 0:
        headroom = 0.0
    else:
        headroom = 1 - used / limit

    if headroom <= 0:
        level = LEVEL_BLOCK
    elif headroom < BUDGET_WARN_HEADROOM and stage != "P7":
        # P7 是收尾阶段，余量低是常态，不报 warn（signals.yaml 里写死的例外）
        level = LEVEL_WARN
    else:
        return None

    return {
        "signal": "OBS-01",
        "code": "budget_headroom",
        "level": level,
        "stage": stage,
        "used": used,
        "limit": limit,
        "headroom": round(headroom, 4),
        "detail": f"{stage} 末轮预算 {used}/{limit}，余量 {headroom:.1%}",
    }


# ---------------------------------------------------------------- OBS-02 阶段停留超时

def _ts_ms(value: Any) -> float | None:
    """ISO 8601 → 毫秒时间戳。解析不了的返回 None——不拿 0 顶上。

    现网 ts 由 context.now_iso() 生成，`replace(microsecond=0)` 把亚秒截掉了，
    所以事件流的真实精度只有 1 秒。这不是本层能修的（属 A 的埋点），
    只能在这里如实标出来：`quantized=True`，并在取样时把精度带进结论。
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.datetime.fromisoformat(value.strip()).timestamp() * 1000
    except ValueError:
        return None


def stage_durations(events: list[dict[str, Any]]) -> dict[str, Any]:
    """把 stage.enter / stage.exit 按阶段配对，算每次停留的时长（毫秒）。

    同一个阶段可能出现多次（P6 校验不过退回 P5、再回 P6），所以按 FIFO 配对：
    先入先出，一对一条；配不上的单独计数，不摊到别的阶段头上。

    返回 {"durations": {stage: [ms...]}, "orphan_exits": n, "unclosed": n}——
    orphan_exits 是有 exit 没 enter，unclosed 是到事件流结束还没 exit。
    两个数不为 0 说明埋点本身有缺口，比停留时长更值得先查。
    """
    pending: dict[str, list[float]] = {}
    durations: dict[str, list[float]] = {}
    orphan_exits = 0
    unclosed = 0

    for event in _dicts(events):
        stage = str(event.get("stage") or "")
        if not stage:
            continue
        kind = event.get("event_type")
        if kind == "stage.enter":
            at = _ts_ms(event.get("ts"))
            if at is not None:
                pending.setdefault(stage, []).append(at)
        elif kind == "stage.exit":
            queue = pending.get(stage) or []
            if not queue:
                orphan_exits += 1  # 有 exit 没 enter：埋点缺了入点，不猜
                continue
            started = queue.pop(0)
            ended = _ts_ms(event.get("ts"))
            if ended is None:
                orphan_exits += 1
                continue
            durations.setdefault(stage, []).append(ended - started)

    unclosed = sum(len(q) for q in pending.values())
    return {"durations": durations, "orphan_exits": orphan_exits, "unclosed": unclosed}


def percentile(values: Iterable[float], q: float) -> float | None:
    """最近秩法（nearest-rank）取分位数，不插值。

    样本少的时候插值会造出一个谁都没测到过的数，汇报时说不清出处；
    最近秩法的结果必定是某个真实样本，能被指着说"这是第几次运行"。
    """
    ordered = sorted(float(v) for v in values)
    if not ordered:
        return None
    rank = max(1, min(len(ordered), math.ceil(len(ordered) * q)))
    return ordered[rank - 1]


def _usable_baseline(value: Any) -> float | None:
    """基线能不能拿来判：必须是正数，且样本数够。0 或 None 一律当没有。

    也认 signals.yaml 里显式标的 `status: unusable`——取样器判过"分位数没分辨力"的阶段，
    判定层不再自己重新判一遍，否则同一件事会有两套结论。
    """
    if isinstance(value, dict):
        if str(value.get("status") or "").lower() == "unusable":
            return None
        samples = int(value.get("samples") or 0)
        p95 = value.get("p95_ms")
        if samples < MIN_BASELINE_SAMPLES:
            return None
    else:
        p95 = value
    try:
        p95 = float(p95)
    except (TypeError, ValueError):
        return None
    return p95 if p95 > 0 else None  # p95 = 0 意味着"所有样本都在同一毫秒"，乘以 2 还是 0


def stage_dwell(
    events: list[dict[str, Any]],
    baselines: dict[str, Any] | None = None,
    ceiling_ms: float = FALLBACK_DWELL_CEILING_MS,
    factor: float = DWELL_FACTOR,
) -> dict[str, Any] | None:
    """OBS-02：dwell(stage) = ts(exit) - ts(enter)；超时 = dwell > factor × p95(stage)。

    baselines 形如 {"P3": 1200.0} 或 {"P3": {"p95_ms": 1200.0, "samples": 14}}。
    某个阶段没有可用基线时，按 ceiling_ms（默认 10 分钟）兜底，并在结论里标
    `basis: "fallback_ceiling"`——兜底阈值不是基线，汇报时不能说成"按历史 P95 判的"。

    基线不可用（样本 < 5 或 p95 <= 0）时不硬判：这两种情况下乘系数得到的是
    一个没有出处的数，判出来的"超时"无法复算。宁可这一轮不判，也不假装判过。

    返回 None = 没有阶段超时；命中时 level 恒为 warn（yaml 只定义了 warn 一档）。
    """
    stats = stage_durations(events)
    durations: dict[str, list[float]] = stats["durations"]
    if not durations:
        return None  # 没有成对的进出点，这条信号判不了

    baselines = baselines or {}
    hits: list[dict[str, Any]] = []
    modes: dict[str, int] = {"baseline_p95": 0, "fallback_ceiling": 0}

    for stage, samples in sorted(durations.items()):
        p95 = _usable_baseline(baselines.get(stage))
        if p95 is None:
            limit = float(ceiling_ms)
            mode = "fallback_ceiling"
        else:
            limit = p95 * factor
            mode = "baseline_p95"
        modes[mode] += 1

        for dwell in samples:
            if dwell > limit:
                hits.append(
                    {
                        "stage": stage,
                        "dwell_ms": round(dwell, 1),
                        "limit_ms": round(limit, 1),
                        "ratio": round(dwell / limit, 2) if limit else None,
                        "mode": mode,
                        "samples": len(samples),
                    }
                )

    if not hits:
        return None

    worst = max(hits, key=lambda h: (h["ratio"] or 0, h["dwell_ms"]))
    shown = "、".join(f"{h['stage']} {h['dwell_ms']:.0f}ms（上限 {h['limit_ms']:.0f}ms）" for h in hits)
    basis = "fallback_ceiling" if modes["fallback_ceiling"] >= modes["baseline_p95"] else "baseline_p95"
    return {
        "signal": "OBS-02",
        "code": "stage_dwell",
        "level": LEVEL_WARN,
        "basis": basis,
        "factor": factor,
        "hits": hits,
        "worst": worst,
        # 事件流 ts 精度只有秒：1s 的下限说明"测得出 1 秒的差，测不出 0.3 秒的差"
        "ts_resolution": "second",
        "detail": f"{len(hits)} 次阶段停留超时：{shown}",
    }


# ---------------------------------------------------------------- OBS-03 单卡重试

def task_retry(events: list[dict[str, Any]], limit: int = RETRY_LIMIT) -> list[dict[str, Any]]:
    """OBS-03：retry(task) = 该卡在 dispatched 与 completed 之间的 model.call 次数 - 1。

    只认带 task_id 的事件；没 task_id 的 model.call 归不到卡上，跳过而不是平摊。
    到事件流结束还没 completed 的卡，按「未完成」结算——校验器恒失败时正是这个样子。
    返回空列表 = 全都没超限。
    """
    opened: dict[str, int] = {}
    hits: list[dict[str, Any]] = []

    def close(task_id: str, state: str) -> None:
        calls = opened.pop(task_id, None)
        if calls is None:
            return
        retry = calls - 1
        if retry > limit:
            hits.append(
                {"task_id": task_id, "model_calls": calls, "retry": retry, "state": state}
            )

    for event in _dicts(events):
        kind = event.get("event_type")
        task_id = str(event.get("task_id") or "")
        if not task_id:
            continue
        if kind == "task.dispatched":
            opened.setdefault(task_id, 0)
        elif kind == "model.call" and task_id in opened:
            opened[task_id] += 1
        elif kind in ("task.completed", "task.failed"):
            close(task_id, kind)

    for task_id in list(opened):
        close(task_id, "unfinished")  # 收尾时仍未完成，按未完成结算

    return sorted(hits, key=lambda h: (-h["retry"], h["task_id"]))


# ---------------------------------------------------------------- OBS-06 发言趋同

def statement_similarity(
    statements: list[dict[str, Any]], threshold: float = SIMILARITY_THRESHOLD
) -> dict[str, Any] | None:
    """OBS-06：同一轮内两两比发言，相似度超阈值的判该次发言无效。

    相似度复用 `src/agents/core.py:estimate_similarity`——那是设计定稿里已有的实现，
    口径不能新拍一套。它返回 semantic_score（有 embedding 时）与 lexical_score
    （字符 bigram Jaccard，无 embedding 时的降级口径），取两者较大值与本阈值比。
    返回 None = 没有无效发言。
    """
    from agents.core import estimate_similarity  # 延迟导入：判据层不该在 import 期拉重依赖

    items = [s for s in _dicts(statements) if str(s.get("quote") or "").strip()]
    if len(items) < 2:
        return None  # 一条发言谈不上「趋同」

    pairs: list[dict[str, Any]] = []
    invalid: set[str] = set()

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            left, right = items[i], items[j]
            report = estimate_similarity(str(left["quote"]), str(right["quote"]))
            scores = [
                s for s in (report.get("semantic_score"), report.get("lexical_score")) if s is not None
            ]
            best = max(scores) if scores else 0.0
            if best >= threshold:
                pair = [str(left.get("agent_id") or ""), str(right.get("agent_id") or "")]
                pairs.append(
                    {
                        "pair": pair,
                        "score": round(float(best), 3),
                        "degraded": bool(report.get("degraded")),
                    }
                )
                invalid.update(pair)

    if not invalid:
        return None

    # yaml 的口径是「单轮内无效发言 >= 2」，而无效是按发言条数算的：
    # 只要有一对雷同，两条发言就都记无效，所以 info 分支实际上不可达。
    # 保留它是为了以后改成「按对数计数」时不用重写这段判定。
    level = LEVEL_WARN if len(invalid) >= 2 else LEVEL_INFO
    shown = "、".join(f"{p['pair'][0]}↔{p['pair'][1]} {p['score']:.2f}" for p in pairs)
    degraded = any(p["degraded"] for p in pairs)
    return {
        "signal": "OBS-06",
        "code": "statement_similarity",
        "level": level,
        "invalid_count": len(invalid),
        "invalid_agents": sorted(invalid),
        "pairs": pairs,
        "threshold": threshold,
        "similarity_mode": "lexical_degraded" if degraded else "embedding_and_lexical",
        "detail": f"{len(invalid)} 条发言判无效：{shown}（阈值 {threshold}）",
    }


# ---------------------------------------------------------------- OBS-07 角色沉默

def agent_silence(
    statements: list[dict[str, Any]],
    rounds: int | None = None,
    threshold: int = SILENCE_ROUNDS,
) -> dict[str, Any] | None:
    """OBS-07：某角色连续几轮没有发言，连续 ≥ 2 轮算沉默。

    只认带 agent_id 的发言；轮次取 statement["round"]，没有就按 1 轮处理
    （现网每轮一个 run，只有 round_index，没有逐条 round）。
    `rounds` 给出总轮数；不给就用发言里出现的最大轮次。

    注意：一条发言都没有的角色，按「全程沉默」算，直接记满总轮数——
    这不是误报，恰恰是设计里最想抓的那种「风险视角被忘在门外」。
    """
    by_round: dict[int, set[str]] = {}
    agents: set[str] = set()

    for row in _dicts(statements):
        agent_id = str(row.get("agent_id") or "")
        if not agent_id:
            continue
        agents.add(agent_id)
        try:
            round_no = int(row.get("round") or 1)
        except (TypeError, ValueError):
            round_no = 1
        by_round.setdefault(round_no, set()).add(agent_id)

    if not agents:
        return None

    total = int(rounds or max(by_round) or 1)
    if total < threshold:
        return None  # 轮数本来就不够，谈不上"连续 2 轮沉默"——不硬判

    silent: dict[str, int] = {}
    for agent_id in agents:
        run = 0
        for round_no in range(total, 0, -1):
            if agent_id in by_round.get(round_no, set()):
                break
            run += 1
        if run >= threshold:
            silent[agent_id] = run

    if not silent:
        return None

    shown = "、".join(f"{a}（{n}/{total} 轮）" for a, n in sorted(silent.items()))
    return {
        "signal": "OBS-07",
        "code": "agent_silence",
        "level": LEVEL_WARN,
        "rounds": total,
        "threshold": threshold,
        "silent": silent,
        "detail": f"连续 {threshold} 轮以上未发言：{shown}",
    }


# ---------------------------------------------------------------- 统一入口

def snapshot(
    events: list[dict[str, Any]],
    ledger: dict[str, Any] | None,
    statements: list[dict[str, Any]] | None,
    rounds: int | None = None,
    baselines: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把五条判据一次判完，返回 {信号 id: 结论}，未命中的信号不出现。

    故障注入靠它做误报检查：注入 A 故障时，除 A 自己的信号外不该多出别的键。
    `baselines` 只有 OBS-02 用（阶段 P95 基线），不给就按 10 分钟兜底。
    """
    out: dict[str, Any] = {}
    budget = budget_headroom(events, ledger or {})
    if budget:
        out["OBS-01"] = budget
    dwell = stage_dwell(events, baselines)
    if dwell:
        out["OBS-02"] = dwell
    retries = task_retry(events)
    if retries:
        out["OBS-03"] = {
            "signal": "OBS-03",
            "code": "task_retry",
            "level": LEVEL_BLOCK,
            "tasks": retries,
            "detail": "超限任务 " + "、".join(f"{h['task_id']}(retry={h['retry']})" for h in retries),
        }
    similarity = statement_similarity(statements or [])
    if similarity:
        out["OBS-06"] = similarity
    silence = agent_silence(statements or [], rounds=rounds)
    if silence:
        out["OBS-07"] = silence
    return out
