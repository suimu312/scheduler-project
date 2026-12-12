# -*- coding: utf-8 -*-
"""作业1 配置加载。

规则（对应总规范 3.3）：一致性阈值、最大轮数、候选方案数、评审分数线
一律是配置项，逻辑代码里不出现这些数字。

优先级：命令行覆盖 > 环境变量 > assignment-1/.env > 仓库根 .env > config.json > 内置默认值。
密钥只从 .env / 环境变量读，config.json 里不放 key。
"""

from __future__ import annotations

import json
import os
import pathlib
from typing import Any, Dict

ASSIGNMENT_DIR = pathlib.Path(__file__).resolve().parent.parent
REPO_ROOT = ASSIGNMENT_DIR.parent
DEFAULT_CONFIG_PATH = ASSIGNMENT_DIR / "config.json"

# 内置默认值：config.json 缺字段时的兜底，保证换一份 config 也能跑
DEFAULTS: Dict[str, Any] = {
    "consistency_threshold": 0.6,
    "features_floor": 0.6,
    "candidate_count": 3,
    "max_rounds": 4,
    "max_review_rounds": 2,
    "review_pass_score": 7.0,
    "min_requirements": 3,
    "min_tasks": 4,
    "max_tasks": 12,
    "max_design_repair": 2,
    "facet_weights": {
        "goal": 0.15,
        "features": 0.35,
        "constraints": 0.2,
        "acceptance": 0.2,
        "non_goals": 0.1,
    },
    "match_threshold": 0.45,
    "llm": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-max",
        "timeout_s": 120,
        "max_tokens": 2600,
        "temperature": 0.8,
        "json_retries": 1,
    },
}

# .env 里认的变量名 -> 配置内路径
ENV_MAP = {
    "LLM_API_KEY": ("llm", "api_key"),
    "LLM_BASE_URL": ("llm", "base_url"),
    "LLM_MODEL": ("llm", "model"),
    "LLM_TEMPERATURE": ("llm", "temperature"),
    "LLM_MAX_TOKENS": ("llm", "max_tokens"),
    "LLM_TIMEOUT_S": ("llm", "timeout_s"),
    "LLM_THINKING": ("llm", "thinking"),
    "RUN_MODE": ("run_mode",),
    "A1_CONSISTENCY_THRESHOLD": ("consistency_threshold",),
    "A1_MAX_ROUNDS": ("max_rounds",),
    "A1_CANDIDATE_COUNT": ("candidate_count",),
    "A1_REVIEW_PASS_SCORE": ("review_pass_score",),
}


def _parse_env_file(path: pathlib.Path) -> Dict[str, str]:
    """极简 .env 解析：KEY=VALUE，忽略注释与空行，容忍引号。"""
    out: Dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            out[key] = value
    return out


def _deep_merge(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(base)
    for key, value in extra.items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _cast(key: str, value: Any) -> Any:
    """环境变量都是字符串，按目标字段的类型转一下。"""
    if key in ("consistency_threshold", "review_pass_score"):
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    if key in ("max_rounds", "candidate_count", "min_requirements", "min_tasks",
               "max_tasks", "max_design_repair", "max_review_rounds"):
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    return value


def load_config(path: str | pathlib.Path | None = None,
                overrides: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """返回一个扁平可用的配置字典（llm 仍是子字典）。"""
    cfg = json.loads(json.dumps(DEFAULTS))  # 深拷贝

    config_path = pathlib.Path(path) if path else DEFAULT_CONFIG_PATH
    if config_path.exists():
        cfg = _deep_merge(cfg, json.loads(config_path.read_text(encoding="utf-8")))

    env: Dict[str, str] = {}
    env.update(_parse_env_file(REPO_ROOT / ".env"))
    env.update(_parse_env_file(ASSIGNMENT_DIR / ".env"))
    for key in list(env):
        if os.environ.get(key):
            env[key] = os.environ[key]
    for key in os.environ:
        if key in ENV_MAP and key not in env:
            env[key] = os.environ[key]

    for env_key, target in ENV_MAP.items():
        if env_key not in env or env[env_key] == "":
            continue
        if len(target) == 1:
            cfg[target[0]] = _cast(target[0], env[env_key])
        else:
            cfg.setdefault(target[0], {})[target[1]] = _cast(target[1], env[env_key])

    for key, value in (overrides or {}).items():
        if value is None:
            continue
        # 子字典要合并而不是整体替换：否则 overrides={"llm": {"model": "x"}}
        # 会把 llm.api_key 一起冲掉，表现为「明明配了 key 却说没有 key」
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = _deep_merge(cfg[key], value)
        else:
            cfg[key] = value

    cfg["run_mode"] = str(cfg.get("run_mode") or "live").lower()
    cfg["config_path"] = str(config_path)
    cfg["has_api_key"] = bool(cfg.get("llm", {}).get("api_key"))
    return cfg


def describe(cfg: Dict[str, Any]) -> str:
    """一行摘要，启动时打印，方便演示时说明用了什么参数。"""
    llm = cfg.get("llm", {})
    mode = cfg.get("run_mode", "live")
    model = llm.get("model", "?") if mode == "live" else "offline-rule-engine"
    return (
        f"mode={mode} model={model} threshold={cfg['consistency_threshold']} "
        f"features_floor={cfg.get('features_floor')} "
        f"candidates={cfg['candidate_count']} max_rounds={cfg['max_rounds']} "
        f"review_pass={cfg['review_pass_score']}"
    )
