"""Model selection catalog, validation, status and connection test for the unified site.

Credentials stay in process memory / private .env files and are never returned to the UI.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
DEFAULT_ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")

# Built-in suggestions; the UI also accepts a custom model ID.
MODEL_CATALOG = {
    "codex": [
        {"id": "gpt-6.1-sol", "label": "gpt-6.1-sol（本机 Codex 登录）"},
    ],
    "ark": [
        {"id": "deepseek-flash", "label": "deepseek-flash（Ark / OpenAI 兼容接口）"},
    ],
}
PLACEHOLDER_MODELS = {'your_model_id', 'your-model-id', 'your_model', 'replace_me', 'model_id'}


def model_configured(model):
    value = str(model or '').strip()
    return bool(MODEL_ID.fullmatch(value)) and value.lower() not in PLACEHOLDER_MODELS


PROVIDER_LABELS = {"codex": "本机 Codex（ChatGPT 登录）", "ark": "Ark / OpenAI 兼容 API"}


def read_private_env() -> dict[str, str]:
    """Read model variables from private .env files without exposing them."""
    values: dict[str, str] = {}
    for path in (WORKSPACE / "assignment-1-check" / "assignment-1" / ".env", WORKSPACE / "demo-workbench" / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            if key.startswith(("LLM_", "ARK_", "OPENAI_")):
                values.setdefault(key, value.strip().strip('"').strip("'"))
    return values


def ark_credentials() -> tuple[str, str]:
    """Return (api_key, base_url) for the Ark/OpenAI-compatible provider."""
    private = read_private_env()
    key = (os.getenv("LLM_EXEC_API_KEY") or private.get("LLM_EXEC_API_KEY")
           or os.getenv("ARK_API_KEY") or private.get("ARK_API_KEY")
           or os.getenv("LLM_API_KEY") or private.get("LLM_API_KEY")
           or os.getenv("OPENAI_API_KEY") or private.get("OPENAI_API_KEY") or "")
    base = (os.getenv("LLM_EXEC_BASE_URL") or private.get("LLM_EXEC_BASE_URL")
            or os.getenv("ARK_BASE_URL") or private.get("ARK_BASE_URL")
            or os.getenv("LLM_BASE_URL") or private.get("LLM_BASE_URL")
            or DEFAULT_ARK_BASE_URL)
    return key.strip(), base.strip() or DEFAULT_ARK_BASE_URL


def validate_selection(payload: dict) -> dict:
    """Validate and normalize a model selection request."""
    if not isinstance(payload, dict):
        raise ValueError("模型设置必须是 JSON 对象")
    provider = str(payload.get("provider") or "").strip()
    model = str(payload.get("model") or "").strip()
    if provider not in PROVIDER_LABELS:
        raise ValueError("provider 仅支持 codex 或 ark")
    if model.lower() in PLACEHOLDER_MODELS:
        raise ValueError("请填写自己的真实模型 ID，不能使用 YOUR_MODEL_ID 占位符")
    if not MODEL_ID.fullmatch(model):
        raise ValueError("模型名称只允许字母、数字、点、下划线、冒号、连字符和斜杠，最长 80 字符")
    settings: dict = {"provider": provider, "model": model}
    timeout = payload.get("timeout_s")
    if timeout is not None:
        if isinstance(timeout, bool) or not isinstance(timeout, int) or not 30 <= timeout <= 1800:
            raise ValueError("timeout_s 必须是 30–1800 之间的整数")
        settings["timeout_s"] = timeout
    elif provider == "codex":
        settings["timeout_s"] = 300
    for key in ("temperature", "thinking", "max_tokens"):
        if key in payload:
            settings[key] = payload[key]
    return settings


def provider_status(settings: dict, bridge=None) -> dict:
    """Return non-secret availability status for both providers and the current choice."""
    key, _ = ark_credentials()
    codex_ok = bool(bridge and bridge.executable)
    if bridge is None:
        from codex_bridge import find_codex
        codex_ok = bool(find_codex())
    codex = {
        "label": PROVIDER_LABELS["codex"],
        "available": codex_ok,
        "status": "可用" if codex_ok else "未找到 CLI",
        "note": "使用本机 Codex 的 ChatGPT 登录态，不消耗 API Key" if codex_ok
                else "未检测到 Codex CLI，请安装后从桌面双击启动统一网站",
    }
    ark = {
        "label": PROVIDER_LABELS["ark"],
        "available": bool(key),
        "status": "可用" if key else "未配置密钥",
        "note": "密钥读取自本机环境变量或 assignment-2/.env" if key
                else "请在本机 .env 配置 LLM_EXEC_API_KEY（或 ARK_API_KEY / LLM_API_KEY）",
    }
    providers = {"codex": codex, "ark": ark}
    selected = settings.get("provider", "codex")
    if not model_configured(settings.get('model')):
        providers[selected] = {**providers[selected], 'available': False, 'status': '未配置模型',
                               'note': '请运行配置自己的模型.bat，或在模型设置中填写真实模型 ID 后保存；不会使用占位符调用接口。'}
    current = providers[selected]
    return {
        "provider": settings.get("provider", "codex"),
        "model": settings.get("model", ""),
        "timeout_s": settings.get("timeout_s"),
        "options": MODEL_CATALOG,
        "providers": providers,
        "current": current,
    }


def test_connection(settings: dict, bridge=None) -> dict:
    """Send a minimal live probe. Returns a JSON-safe result with no credentials."""
    provider = settings.get("provider")
    model = settings.get("model", "")
    if not model_configured(model):
        return {'ok': False, 'status': '未配置模型', 'message': '请先填写并保存真实模型 ID，不能使用 YOUR_MODEL_ID 占位符。'}
    start = time.monotonic()
    if provider == "codex":
        if not bridge:
            return {"ok": False, "status": "未启动", "message": "Codex 桥接未启动，请重启统一网站。"}
        if bridge.model != model:
            return {"ok": False, "status": "模型不一致",
                    "message": "当前 Codex 桥接绑定的是其他模型，请先保存设置并重启网站。"}
        try:
            result = bridge.complete({"model": model, "messages": [{"role": "user", "content": "ping"}]})
        except Exception as exc:  # noqa: BLE001 - surface a clean message to the UI
            return {"ok": False, "status": "不可用", "message": str(exc)}
        return {"ok": True, "status": "可用", "provider": provider, "model": result.get("model", model),
                "latency_ms": int((time.monotonic() - start) * 1000),
                "message": f"本机 Codex · {model} 连接正常"}
    key, base = ark_credentials()
    if not key:
        return {"ok": False, "status": "未配置密钥",
                "message": "未找到 API Key，请在本机 .env 配置 LLM_EXEC_API_KEY 后重启网站。"}
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": "ping"}],
                       "max_tokens": 8}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        base.rstrip("/") + "/chat/completions", data=body,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return {"ok": True, "status": "可用", "provider": provider,
                "model": payload.get("model", model),
                "latency_ms": int((time.monotonic() - start) * 1000),
                "message": f"{model} 连接正常"}
    except urllib.error.HTTPError as exc:
        detail = {"401": "API Key 无效或已过期", "403": "账号无权限使用该模型",
                  "404": "模型名称或接口地址不正确", "429": "额度用尽或请求受限"}.get(
                      str(exc.code), f"接口返回 HTTP {exc.code}")
        return {"ok": False, "status": "不可用", "message": detail}
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return {"ok": False, "status": "不可用", "message": f"连接失败：{reason}"}
