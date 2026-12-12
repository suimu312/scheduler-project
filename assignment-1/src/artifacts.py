# -*- coding: utf-8 -*-
"""工件版本化：`artifacts/<kind>.vN.md` + YAML front-matter。

参考 am-workflow 的落盘约定：每份工件带 front-matter（`id / kind / status / version /
inputs / created`），每写一次版本号 +1，旧版本自动置 `superseded`，`<kind>.md`
始终是「当前版本」的副本。区别有两点，都是为了不破坏已有契约：

1. **不动根目录的 10 个文件**。`design-spec.json` 六字段是作业2 的冻结点，
   `requirement-spec.json` / `events.jsonl` 是作业3 的取数源，一律原样；
   `artifacts/` 只是同一次运行的人读视图 + 版本链，多一层不多一份真相。
2. **不给 md 之外的格式版本化**。json 是机器契约，翻版本只会让下游多一种情况要处理。

`inputs` 记的是「这份工件用了谁」，作业3 可以直接拿它画工件依赖链。
"""

from __future__ import annotations

import datetime as _dt
import json
import pathlib
import re
from typing import Any, Dict, Iterable, List, Optional

KINDS: tuple = ("proposal", "discussion", "requirement", "design", "review")

# 与 am-workflow 的枚举一致：draft -> reviewed -> approved；被新版本取代置 superseded
STATUSES = ("draft", "reviewed", "approved", "superseded")

_FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)
_STATUS_RE = re.compile(r"^status: .*$", re.M)


def _now() -> str:
    return _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def front_matter(meta: Dict[str, Any]) -> str:
    """只写我们真有的字段，值里不带换行（换行会把 YAML 冲坏）。"""
    lines = ["---"]
    for key in ("id", "kind", "status", "version", "inputs", "created"):
        if key not in meta:
            continue
        value = meta[key]
        if isinstance(value, (list, tuple)):
            inner = ", ".join(str(v).replace("\n", " ") for v in value)
            lines.append(f"{key}: [{inner}]")
        else:
            lines.append(f"{key}: {str(value).replace(chr(10), ' ')}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def parse_front_matter(text: str) -> Dict[str, Any]:
    """读回 front-matter（只用于自检与测试，不做完整 YAML 解析）。"""
    match = _FM_RE.match(text)
    if not match:
        return {}
    out: Dict[str, Any] = {}
    for line in match.group(1).splitlines():
        if ": " not in line:
            continue
        key, _, value = line.partition(": ")
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            body = value[1:-1].strip()
            out[key] = [x.strip() for x in body.split(",")] if body else []
        else:
            out[key] = value
    return out


class ArtifactStore:
    """一次运行的工件仓库。目录在 `<out>/artifacts/`，index.json 记版本链。"""

    def __init__(self, out_dir: str | pathlib.Path, run_id: str = ""):
        self.root = pathlib.Path(out_dir) / "artifacts"
        self.root.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.index_path = self.root / "index.json"
        self.index: Dict[str, Any] = self._load()

    # ---- 内部
    def _load(self) -> Dict[str, Any]:
        if self.index_path.exists():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("kinds"), dict):
                    return data
            except json.JSONDecodeError:
                pass
        return {"run_id": self.run_id, "kinds": {}}

    def _versions(self, kind: str) -> List[int]:
        out: List[int] = []
        for path in self.root.glob(f"{kind}.v*.md"):
            match = re.match(rf"^{re.escape(kind)}\.v(\d+)\.md$", path.name)
            if match:
                out.append(int(match.group(1)))
        return sorted(out)

    def _supersede(self, path: pathlib.Path) -> None:
        """把旧版本的 front-matter status 改成 superseded，正文一个字不动。"""
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return
        match = _FM_RE.match(text)
        if not match:
            return
        head = match.group(1)
        new_head = _STATUS_RE.sub("status: superseded", head, count=1)
        if new_head == head:
            return
        path.write_text(text.replace(head, new_head, 1), encoding="utf-8")

    # ---- 对外
    def write(self, kind: str, body: str, inputs: Iterable[str] = (),
              status: str = "draft", extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """写一个版本，并刷新 `<kind>.md`（当前版本副本）与 index.json。"""
        if kind not in KINDS:
            raise ValueError(f"未知工件类型：{kind}（允许 {KINDS}）")
        if status not in STATUSES:
            raise ValueError(f"未知工件状态：{status}（允许 {STATUSES}）")

        previous = self._versions(kind)
        version = (previous[-1] + 1) if previous else 1
        # 上一版没被取代过的，全部置 superseded
        for old in previous:
            self._supersede(self.root / f"{kind}.v{old}.md")

        meta: Dict[str, Any] = {
            "id": f"{self.run_id or 'run'}/{kind}",
            "kind": kind,
            "status": status,
            "version": version,
            "inputs": list(inputs),
            "created": _now(),
        }
        if extra:
            for key, value in extra.items():
                meta.setdefault(key, value)
        text = front_matter(meta) + "\n" + body
        if not text.endswith("\n"):
            text += "\n"

        versioned = self.root / f"{kind}.v{version}.md"
        versioned.write_text(text, encoding="utf-8")
        (self.root / f"{kind}.md").write_text(text, encoding="utf-8")

        entry = self.index["kinds"].get(kind) or {}
        # 旧版本在文件里已置 superseded，index 里也要跟着改，否则两处对不上
        versions = [{**v, "status": "superseded"}
                    for v in (entry.get("versions") or [])
                    if isinstance(v, dict) and v.get("version") != version]
        versions.append({"version": version, "file": versioned.name,
                         "status": status, "created": meta["created"]})
        self.index["run_id"] = self.run_id or self.index.get("run_id", "")
        self.index["kinds"][kind] = {
            "current": versioned.name,
            "version": version,
            "status": status,
            "inputs": meta["inputs"],
            "versions": versions,
        }
        self.index_path.write_text(
            json.dumps(self.index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"kind": kind, "version": version, "file": versioned.name,
                "status": status, "inputs": meta["inputs"]}

    def chain(self) -> Dict[str, List[str]]:
        """工件依赖链：{kind: inputs}，作业3 可直接画箭头。"""
        return {kind: list((meta or {}).get("inputs") or [])
                for kind, meta in (self.index.get("kinds") or {}).items()}


def ref(kind: str, version: int) -> str:
    """inputs 里的引用写法，和 am-workflow 的 `<kind>.vN` 一致。"""
    return f"{kind}.v{version}"
