"""大模型接入自检：确认 A / B 两侧的 key、地址、模型名到底能不能调通。

用法（在仓库根目录执行）：

    python assignment-2/tools/check_llm.py              # 两侧都测
    python assignment-2/tools/check_llm.py --side a     # 只测 A 侧（评审/分解，读 LLM_*）
    python assignment-2/tools/check_llm.py --side b     # 只测 B 侧（代码生成，读 LLM_EXEC_*）
    python assignment-2/tools/check_llm.py --json       # 顺带测 JSON 模式（评审/分解要用）

只依赖标准库和 shared/llm，不装任何第三方包。
没有 key 时不报错，只打印「未配置」并给出 .env 模板，方便演示前检查。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for candidate in (str(REPO_ROOT), str(HERE.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import get_client, load_dotenv  # noqa: E402

ENV_TEMPLATE = """\
# 仓库根目录 .env（已被 .gitignore 排除，不会入库）
# A 侧：规格评审 / 任务分解
LLM_API_KEY=sk-你的key
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen-plus

# B 侧：智能体执行 / 代码生成（不配会回退到上面那组）
LLM_EXEC_API_KEY=sk-你的key
LLM_EXEC_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_EXEC_MODEL=qwen-plus
"""

PROMPT = "只回复两个字：收到。不要解释。"


def _config(side: str) -> tuple[bool, str, str, dict[str, str]]:
    """返回 (有没有 key, 实际生效的 base_url, 实际生效的 model, 传给 get_client 的覆盖参数)。

    和 shared/llm 的取值顺序保持一致：显式参数 > 本侧 env > 另一侧 env > 默认值。
    """
    load_dotenv()
    a_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    a_base = os.getenv("LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    a_model = os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"

    if side == "a":
        return bool(a_key), a_base.rstrip("/"), a_model, {}

    exec_key = os.getenv("LLM_EXEC_API_KEY") or ""
    exec_base = os.getenv("LLM_EXEC_BASE_URL") or ""
    exec_model = os.getenv("LLM_EXEC_MODEL") or ""
    overrides: dict[str, str] = {}
    if exec_key:
        overrides["api_key"] = exec_key
    if exec_base:
        overrides["base_url"] = exec_base
    if exec_model:
        overrides["model"] = exec_model
    return (
        bool(exec_key or a_key),
        (exec_base or a_base).rstrip("/"),
        exec_model or a_model,
        overrides,
    )


def _try(side: str, label: str, json_mode: bool = False) -> bool:
    has_key, base, model, overrides = _config(side)
    print(f"\n[{label}]")
    print(f"  base_url = {base}")
    print(f"  model    = {model}")
    if not has_key:
        print("  状态     = 未配置 key（--mode auto 会自动走 offline，不影响演示）")
        return False
    try:
        client = get_client("live", **overrides)
    except Exception as exc:
        print(f"  状态     = 客户端初始化失败：{exc}")
        return False

    started = time.monotonic()
    try:
        response = client.call(PROMPT, system="你是连通性自检助手。", json_mode=json_mode)
    except Exception as exc:
        print(f"  状态     = 调用失败：{exc}")
        print("  排查     = 401 多为 key 错；404 多为模型名错；超时多为网络/地域不对")
        return False
    cost = time.monotonic() - started
    text = (response.text or "").strip().replace("\n", " ")[:60]
    usage = getattr(response, "usage", None) or {}
    print(f"  状态     = 调用成功　耗时 {cost:.2f}s")
    print(f"  返回模型 = {response.model}　called={response.called}　json_mode={json_mode}")
    print(f"  回复     = {text!r}")
    if usage:
        print(f"  用量     = {usage}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2 大模型接入自检")
    parser.add_argument("--side", choices=("a", "b", "all"), default="all")
    parser.add_argument("--json", action="store_true", help="顺带测 JSON 模式")
    args = parser.parse_args(argv)

    print(f"仓库根：{REPO_ROOT}")
    print(f".env  ：{'存在' if (REPO_ROOT / '.env').exists() else '不存在（可复制下面的模板）'}")

    results: dict[str, bool] = {}
    if args.side in ("a", "all"):
        results["A 侧（评审 / 分解，LLM_*）"] = _try("a", "A 侧：规格评审 / 任务分解（LLM_*）", json_mode=args.json)
    if args.side in ("b", "all"):
        results["B 侧（执行 / 代码生成，LLM_EXEC_*）"] = _try("b", "B 侧：智能体执行 / 代码生成（LLM_EXEC_*）")

    ok_sides = [k for k, v in results.items() if v]
    print("\n" + "=" * 60)
    if ok_sides:
        print("结论：可用 —— " + "、".join(ok_sides) + " 调用成功，可以用 --mode live 跑真实模型。")
        miss = [k for k, v in results.items() if not v]
        if miss:
            print("      未连通：" + "、".join(miss) + "；该侧 --mode auto 会自动走 offline，不影响联合演示。")
    else:
        print("结论：当前没有可用配置。没有 key 就用 --mode offline 演示，")
        print("      需要真实调用时按下面模板建 .env（key 只放本地，别提交）：")
        print("-" * 60)
        print(ENV_TEMPLATE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
