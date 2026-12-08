"""B → D 的 rounds[] 摘要适配；不替代 D 的收敛判定。"""
from __future__ import annotations

from .clause_sources import spec_clause_materials


def build_round(minutes, register, artifacts):
    materials = list(artifacts.get("material_catalog", {}).get("data", {}).get("items", []))
    materials += spec_clause_materials(artifacts.get("design_spec", {}).get("data", {}))
    sources = {m["source_ref"]: m.get("source_refs", []) for m in materials}

    def clauses(refs):
        result = set()
        for ref in refs:
            for source in sources.get(ref, [ref]):
                if source.startswith(("design_spec:FEA-", "design_spec:CON-")):
                    result.add(source.split(":", 1)[1])
        return sorted(result)

    statements = []
    for statement in minutes.get("statements", []):
        position = statement["position"]
        if position not in ("FOR", "AGAINST"):
            raise ValueError("NEUTRAL 无法无损映射为 accept/revise/reject，需 D 确认扩展契约")
        supported = clauses(statement.get("source_refs", []))
        selected = statement.get("clause_refs")
        if selected is not None:
            if (not isinstance(selected, list) or any(not isinstance(ref, str)
                    or not ref.startswith("design_spec:") or ref.split(":", 1)[1] not in supported for ref in selected)):
                raise ValueError("clause_refs 缺少实际引用材料的逐条支持")
            supported = sorted({ref.split(":", 1)[1] for ref in selected})
        statements.append({"agent_id": statement["agent_id"],
                           "stance": statement.get("stance", "accept" if position == "FOR" else "reject"),
                           "clauses": supported})
    return {"round_index": minutes["round"], "statements": statements,
            "conflicts": [c["conflict_id"] for c in register.get("conflicts", [])
                          if c.get("status") != "resolved"]}


def validate_rounds(rounds):
    """只校验截图的结构契约，不检查是否收敛。"""
    import math
    errors, previous = [], 0
    if not isinstance(rounds, list) or not rounds:
        return ["rounds: 必须为非空数组"]
    for i, row in enumerate(rounds):
        path = f"rounds[{i}]"
        if not isinstance(row, dict):
            errors.append(path + ": 必须为对象")
            continue
        number = row.get("round_index")
        if type(number) is not int or number <= previous or (i == 0 and number != 1):
            errors.append(path + ".round_index: 必须从1开始且递增")
        else:
            previous = number
        for key in ("conflicts",):
            if not isinstance(row.get(key), list):
                errors.append(path + "." + key + ": 必须为列表")
        rows = row.get("statements")
        if not isinstance(rows, list) or not rows:
            errors.append(path + ".statements: 必须为非空数组")
            continue
        seen = set()
        for j, statement in enumerate(rows):
            at = f"{path}.statements[{j}]"
            if not isinstance(statement, dict):
                errors.append(at + ": 必须为对象")
                continue
            aid = statement.get("agent_id")
            if not isinstance(aid, str) or aid not in ("A1", "A2", "A3", "A4") or aid in seen:
                errors.append(at + ".agent_id: 非法或同轮重复")
            if isinstance(aid, str):
                seen.add(aid)
            if statement.get("stance") not in ("accept", "revise", "reject", "接受", "修改后接受", "反对"):
                errors.append(at + ": stance 认不出来")
            if not isinstance(statement.get("clauses"), list):
                errors.append(at + ".clauses: 必须为列表")
        if "similarity" in row:
            value = row["similarity"]
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
                errors.append(path + ".similarity: 必须为0~1的数字")
    return errors


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description="按收到的截图契约校验 B rounds[]，不执行 D 的收敛裁决")
    parser.add_argument("minutes", help="discussion_minutes.json 文件路径")
    args = parser.parse_args()
    payload = json.loads(Path(args.minutes).read_text(encoding="utf-8-sig"))
    errors = validate_rounds(payload.get("data", {}).get("rounds"))
    print(json.dumps({"valid": not errors, "errors": errors}, ensure_ascii=False))
    raise SystemExit(1 if errors else 0)
