# -*- coding: utf-8 -*-
"""检查某次运行的 discussion_minutes 是否满足 rounds[] 契约（B 用这个自测）。

用法：
    python tests/contracts/check_rounds.py                    # 扫 examples/results/*
    python tests/contracts/check_rounds.py runs/OPIN-E        # 查单个 run 目录
    python tests/contracts/check_rounds.py path/to/discussion_minutes.json

退出码：0 = 全部合规；1 = 至少一个 run 缺 rounds[] 或有字段错误。
输出刻意分成「红 / 绿 / 怎么改」三段，B 不用来问 D 也能自己改完。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from conflict_review import convergence as cv  # noqa: E402

_COLOR = sys.stdout.isatty()
RED = "\033[31m" if _COLOR else ""
GREEN = "\033[32m" if _COLOR else ""
YELLOW = "\033[33m" if _COLOR else ""
DIM = "\033[2m" if _COLOR else ""
RESET = "\033[0m" if _COLOR else ""


def _resolve(target: str | None) -> list[Path]:
    if target:
        path = Path(target)
        if path.is_dir():
            path = path / "artifacts" / "discussion_minutes.json"
        return [path]
    return sorted((ROOT / "examples" / "results").glob("*/artifacts/discussion_minutes.json"))


def check(path: Path) -> bool:
    rel = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    if not path.exists():
        print(f"{RED}✗ {rel}{RESET} 文件不存在")
        return False

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"{RED}✗ {rel}{RESET} 不是合法 JSON：{exc}")
        return False

    data = payload.get("data", payload)
    rounds = data.get("rounds")
    errors = cv.validate_rounds(rounds)

    if errors:
        print(f"{RED}✗ {rel}{RESET} —— 缺 rounds[] 或字段不合契约，闸门只能走 legacy")
        for err in errors[:6]:
            print(f"    {DIM}- {err}{RESET}")
        if len(errors) > 6:
            print(f"    {DIM}… 另有 {len(errors) - 6} 条{RESET}")
        return False

    result = cv.evaluate(rounds)
    verdict = result["decision"]
    curve = " → ".join(
        f"R{p['round']}:{'-' if p['agreement'] is None else p['agreement']}"
        f"{'✓' if p['converged'] else ''}" for p in result["curve"]
    )
    mark = GREEN + "✓" if verdict["decision"] == cv.CONVERGE else YELLOW + "•"
    print(f"{mark} {rel}{RESET} —— {verdict['decision']} @ 第 {verdict['round_index']} 轮")
    print(f"    {DIM}一致率 {curve}{RESET}")
    print(f"    {DIM}{verdict['reason']}{RESET}")
    if verdict["decision"] == cv.ESCALATE:
        report = result.get("report", {})
        print(f"    {YELLOW}未收敛报告：卡住 {report.get('stuck_issues')}，分歧 {report.get('split')}{RESET}")
    return True


def main(argv: list[str]) -> int:
    target = argv[1] if len(argv) > 1 else None
    paths = _resolve(target)
    if not paths:
        print("没有找到任何 discussion_minutes.json")
        return 1

    print(f"{DIM}检查 {len(paths)} 份 discussion_minutes{RESET}\n")
    results = [check(p) for p in paths]
    ok = sum(results)
    print()
    if ok == len(results):
        print(f"{GREEN}全部合规：{ok}/{len(results)}{RESET}")
        return 0

    print(f"{RED}{len(results) - ok}/{len(results)} 份缺 rounds[] 或字段不合契约。{RESET}\n")
    print("照着这个形状补（字段说明见 src/conflict_review/convergence.py:ROUNDS_CONTRACT）：\n")
    print(cv.ROUNDS_CONTRACT)
    print("\n样例文件：tests/fixtures/discussion_minutes_rounds.json")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
