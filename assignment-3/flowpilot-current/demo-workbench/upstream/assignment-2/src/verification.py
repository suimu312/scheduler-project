"""成员 B · P0：节点验证回执（把「可验证」变成节点的一等数据）。

背景：阶段状态里原来只有 status/summary/artifacts，验证结论被压成一句人类可读的话，
机器无法复验。本模块给每个阶段一个可核对的回执：

    receipt = {
        status: verified | unverified,
        checker: 确定性检查器名,
        inputs:  {相对路径: SHA256 或 None},
        outputs: {相对路径: SHA256 或 None},
        passed:  True | False | None(None = N/A，不误判),
        evidence: [证据文件],
        detail: 人类可读说明,
        model_calls: 本阶段模型调用次数,
        verified_at: 时间,
    }

三条原则（与证据包一致）：
1. 模型不能自证：passed 由确定性检查或真实落盘文件得出，不由模型自报；
2. 缺文件记 None，不静默当成功；
3. 回执引用真实哈希，产物事后被改可复验出不一致。

诊断层（S9/S10）的 passed 表示「验证动作正常产出」，闸门结论写进 detail；
S11 的 passed 才是真正的门禁结论。诊断结论一律不改机械退出码。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.observability import now_iso  # noqa: E402

CHECKER_VERSION = "a2-v1"


def sha256_file(path: str | Path) -> str | None:
    """文件 SHA256；不存在或不可读时返回 None（不静默当成功）。"""
    target = Path(path)
    if not target.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with target.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _hash_one(root: Path, name: str) -> str | None:
    candidate = root / name
    if not candidate.exists():
        candidate = Path(name)  # 绝对路径或相对 cwd 的产物
    if candidate.is_dir():
        files = sorted(p for p in candidate.rglob("*") if p.is_file())
        if not files:
            return None
        digest = hashlib.sha256()
        for item in files:
            digest.update(str(item.relative_to(candidate)).encode("utf-8"))
            digest.update((sha256_file(item) or "missing").encode("ascii"))
        return digest.hexdigest()
    return sha256_file(candidate)


def hash_outputs(output_dir: str | Path, paths: Iterable[str]) -> dict[str, str | None]:
    """按相对路径计算一组产物的哈希；缺失记 None。"""
    root = Path(output_dir)
    return {str(name): _hash_one(root, str(name)) for name in paths}


def make_receipt(
    checker: str,
    output_dir: str | Path,
    *,
    inputs: Iterable[str] = (),
    outputs: Iterable[str] = (),
    passed: bool | None = None,
    evidence: Iterable[str] = (),
    detail: str = "",
    model_calls: int = 0,
) -> dict[str, Any]:
    """阶段在创建产物后调用，生成指向真实文件的回执。

    passed=None 表示 N/A（该检查器在此场景不适用），汇总时不算失败。
    """
    return {
        "status": "verified",
        "checker": checker,
        "version": CHECKER_VERSION,
        "inputs": hash_outputs(output_dir, inputs),
        "outputs": hash_outputs(output_dir, outputs),
        "passed": passed,
        "evidence": list(evidence),
        "detail": detail,
        "model_calls": int(model_calls or 0),
        "verified_at": now_iso(),
    }


def unverified_receipt(reason: str = "阶段未提交验证回执") -> dict[str, Any]:
    """无回执时的占位：明确写出没验过，而不是留空或默认为成功。"""
    return {
        "status": "unverified",
        "reason": reason,
        "checker": None,
        "version": CHECKER_VERSION,
        "inputs": {},
        "outputs": {},
        "passed": None,
        "evidence": [],
        "detail": reason,
        "model_calls": 0,
        "verified_at": now_iso(),
    }


def finalize_receipts(stages: list[dict[str, Any]], output_dir: str | Path) -> None:
    """流水线收尾时把回执哈希刷新到「最终态」（原地修改 stages）。

    原因：evidence/ 会在 S8 之后被 S9/S10/S11 重新导出，events.jsonl 会持续追加，
    阶段当刻记的哈希到交付时已过时。收尾统一重算，回执即代表「交付瞬间的真实产物」，
    之后任何人再改产物，recheck 都能查出不一致。

    只刷新哈希，不碰 passed / checker / detail，判定结论保持阶段当时的事实。
    """
    for stage in stages:
        receipt = stage.get("verification")
        if not isinstance(receipt, dict) or receipt.get("status") != "verified":
            continue
        for section in ("inputs", "outputs"):
            names = list((receipt.get(section) or {}).keys())
            if names:
                receipt[section] = hash_outputs(output_dir, names)
        receipt["hash_scope"] = "final"


def build_verification_report(stages: list[dict[str, Any]]) -> dict[str, Any]:
    """把各阶段的 verification 汇总成一份可审计的报告。

    - unverified 计入 unverified_count，且在 unverified_stages 点名；
    - passed=False 计入 failed_count 并点名；
    - passed=None（N/A）只计入 na_count，不当失败；
    - all_passed 要求所有活动阶段（非 skipped/rejected）都 verified 且没有 failed；
      这是诊断信号，不改机械退出码。
    """
    rows: list[dict[str, Any]] = []
    for stage in stages:
        receipt = stage.get("verification") or unverified_receipt()
        rows.append({
            "index": stage.get("index"),
            "key": stage.get("key"),
            "name": stage.get("name"),
            "side": stage.get("side"),
            "stage_status": stage.get("status"),
            "verification_status": receipt.get("status"),
            "checker": receipt.get("checker"),
            "passed": receipt.get("passed"),
            "hash_scope": receipt.get("hash_scope", "stage-time"),
            "inputs": receipt.get("inputs", {}),
            "outputs": receipt.get("outputs", {}),
            "evidence": receipt.get("evidence", []),
            "detail": receipt.get("detail", ""),
            "reason": receipt.get("reason", ""),
            "model_calls": receipt.get("model_calls", 0),
            "verified_at": receipt.get("verified_at", ""),
        })

    active = [row for row in rows if row["stage_status"] not in ("skipped", "rejected")]
    verified = [row for row in rows if row["verification_status"] == "verified"]
    unverified = [row for row in rows if row["verification_status"] != "verified"]
    passed = [row for row in active if row["verification_status"] == "verified" and row["passed"] is True]
    failed = [row for row in active if row["passed"] is False]
    na = [row for row in active if row["verification_status"] == "verified" and row["passed"] is None]

    return {
        "generated_at": now_iso(),
        "stage_count": len(rows),
        "verified_count": len(verified),
        "unverified_count": len(unverified),
        "passed_count": len(passed),
        "failed_count": len(failed),
        "na_count": len(na),
        "all_passed": bool(active) and not unverified and not failed,
        "unverified_stages": [row["key"] for row in unverified],
        "failed_stages": [row["key"] for row in failed],
        "stages": rows,
        "summary": (
            f"{len(rows)} 个阶段：{len(verified)} 有回执 / {len(unverified)} 无回执；"
            f"{len(passed)} 通过 / {len(failed)} 未通过 / {len(na)} 不适用"
        ),
    }


def write_verification_report(report: dict[str, Any], output_dir: str | Path) -> Path:
    """落盘 verification-report.json，返回路径。"""
    target = Path(output_dir) / "verification-report.json"
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return target


def recheck(report: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    """复验回执里的哈希：产物事后被改会点名，防止回执永远自证清白。"""
    mismatches: list[dict[str, Any]] = []
    for row in report.get("stages", []):
        for section in ("inputs", "outputs"):
            for name, expected in (row.get(section) or {}).items():
                current = _hash_one(Path(output_dir), str(name))
                if expected != current:
                    mismatches.append({
                        "stage": row.get("key"),
                        "section": section,
                        "path": name,
                        "expected": expected,
                        "current": current,
                    })
    return {
        "checked_at": now_iso(),
        "match": not mismatches,
        "mismatches": mismatches,
        "summary": "回执与产物哈希一致" if not mismatches else
                   f"{len(mismatches)} 处产物与回执不一致：" +
                   ", ".join(f"{m['stage']}:{m['path']}" for m in mismatches[:6]),
    }
