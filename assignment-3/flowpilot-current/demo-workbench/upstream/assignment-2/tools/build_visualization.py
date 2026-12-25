"""同步可视化工作台到看板文件名（保持两个入口内容一致）。

主交付文件是 `作业2-可视化执行.html`：单文件、零依赖、双击即开，
在浏览器内真实执行八阶段流程（规格可编辑切换、评审 / 分解 / DAG 编排 /
多智能体并行执行 / 测试可改可重跑 / 集成 / 交付），
节点与智能体卡片均可点击展开查看真实产物，支持单步与「上一步」回退。

历史上 `可视化看板.html` 是另一份把跑完结果贴上去的静态看板，已废弃；
现有入口统一为同一份可执行版本，避免两个文件内容不一致。

用法（仓库根目录）：
    python assignment-2/tools/build_visualization.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "作业2-可视化执行.html"
DST = BASE / "可视化看板.html"


def main() -> int:
    if not SRC.exists():
        print(f"未找到主文件：{SRC}")
        return 1
    shutil.copyfile(SRC, DST)
    size = DST.stat().st_size
    print(f"已同步 {SRC.name} -> {DST.name}（{size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
