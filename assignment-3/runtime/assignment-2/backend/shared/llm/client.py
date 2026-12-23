"""统一大模型客户端封装。

- live：读 .env 里的 key，走 OpenAI 兼容 /chat/completions；
- offline：不联网，返回确定性 mock 响应，保证没有 key 也能独立跑通演示；
- auto：有 key 走 live，否则 offline。

各组接的模型可以不同，但调用入口只有 get_client().call(...)。
密钥只从环境变量或 .env 读取，不写进产物。
"""

from __future__ import annotations

import json
import math
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


class LLMAPIError(RuntimeError):
    """Provider failure with retry policy separate from the displayed message."""

    def __init__(
        self, message: str, *, status_code: int | None = None,
        provider_code: str = "", detail: str = "", fatal: bool | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.status_code = status_code
        self.provider_code = str(provider_code or "")
        if not self.provider_code and re.search(r"\bAccountOverdueError\b", str(message)):
            self.provider_code = "AccountOverdueError"
        self.detail = detail
        classified_fatal = self.provider_code == "AccountOverdueError" or status_code in {401, 403}
        self.fatal = classified_fatal or bool(fatal)
        self.retryable = False if self.fatal else (
            bool(retryable) if retryable is not None else
            status_code is None or status_code == 429 or 500 <= status_code <= 599
        )
        text = str(message)
        if status_code is not None and not re.search(rf"模型调用失败\s+HTTP\s+{status_code}\b", text, re.I):
            text = f"模型调用失败 HTTP {status_code}: {text}"
        if self.provider_code and self.provider_code not in text:
            text += f" [{self.provider_code}]"
        if self.provider_code == "AccountOverdueError":
            text = "模型服务账户欠费或计费额度已停用，请先处理账户计费后重试。" + text
        elif status_code in {401, 403}:
            text = "模型服务鉴权或访问被拒绝，请检查密钥和账户访问权限后重试。" + text
        elif self.fatal:
            text = "模型服务不可重试错误：" + text
        super().__init__(text)

    def to_dict(self) -> dict[str, Any]:
        return {"message": str(self), "status_code": self.status_code,
                "provider_code": self.provider_code, "detail": self.detail,
                "fatal": self.fatal, "retryable": self.retryable}


def is_fatal_llm_error(error: BaseException | str) -> bool:
    """Recognize typed failures and exact legacy provider diagnostics."""
    if isinstance(error, LLMAPIError):
        return error.fatal
    text = str(error)
    return bool("模型服务不可重试错误：" in text or re.search(r"\bAccountOverdueError\b", text) or re.search(
        r"模型调用失败\s+HTTP\s+(?:401|403)\b", text, re.I,
    ))


def _http_error(error: urllib.error.HTTPError, context: str = "") -> LLMAPIError:
    # Parse the full body first; provider codes may occur beyond the displayed
    # excerpt. Preserve that body as detail while keeping messages readable.
    detail = error.read().decode("utf-8", errors="replace")
    provider_code = ""
    provider_message = detail
    try:
        data = json.loads(detail)
        provider = data.get("error", data) if isinstance(data, dict) else {}
        if isinstance(provider, dict):
            provider_code = str(provider.get("code") or provider.get("type") or "")
            provider_message = str(provider.get("message") or detail)
    except (json.JSONDecodeError, TypeError):
        pass
    return LLMAPIError(
        f"模型调用失败 HTTP {error.code}{context}: {provider_message[:1000]}",
        status_code=error.code, provider_code=provider_code, detail=detail,
    )


def load_dotenv(path: Optional[str] = None) -> None:
    """极简 .env 加载器，避免引入第三方依赖。已存在的环境变量不被覆盖。"""
    if path is None:
        # 从本文件往上找仓库根的 .env
        cursor = Path(__file__).resolve()
        for parent in cursor.parents:
            candidate = parent / ".env"
            if candidate.exists():
                path = str(candidate)
                break
    if not path or not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


@dataclass
class LLMResponse:
    text: str
    model: Optional[str] = None
    mode: str = "offline"
    called: bool = False
    usage: dict[str, Any] = None  # type: ignore[assignment]

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "model": self.model,
            "mode": self.mode,
            "called": self.called,
            "usage": self.usage or {},
        }


class LLMClient:
    """OpenAI 兼容协议的最小封装，标准库实现，无第三方依赖。"""

    def __init__(
        self,
        mode: str = "auto",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 60,
    ) -> None:
        load_dotenv()
        self.api_key = api_key or os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
        self.base_url = (
            base_url
            or os.getenv("LLM_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or "https://api.openai.com/v1"
        ).rstrip("/")
        self.model = model or os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
        self.timeout = timeout
        if os.getenv("FLOWPILOT_PROVIDER") in ("codex","api"):
            self.timeout = float(os.getenv("LLM_TIMEOUT_S") or timeout)
        timeout_override = os.getenv("LLM_TIMEOUT_S", "").strip()
        if timeout_override:
            configured_timeout = float(timeout_override)
            if not math.isfinite(configured_timeout) or configured_timeout <= 0:
                raise ValueError("LLM_TIMEOUT_S 必须是大于 0 的有限秒数")
            self.timeout = configured_timeout

        if mode == "auto":
            mode = "live" if self.api_key else "offline"
        if mode not in ("live", "offline"):
            raise ValueError(f"mode 只能是 live / offline / auto，收到：{mode}")
        if mode == "live" and not self.api_key:
            raise ValueError("live 模式需要 LLM_API_KEY（或 OPENAI_API_KEY），请配置 .env")
        self.mode = mode

    def call(
        self,
        prompt: str,
        system: str = "",
        json_mode: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        """调用模型。offline 模式返回确定性响应，called=False。"""
        if self.mode == "offline":
            return LLMResponse(
                text=json.dumps({"offline": True, "echo": prompt[:160]}, ensure_ascii=False),
                model="offline-mock",
                mode="offline",
                called=False,
                usage={},
            )

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        # Some compatible providers require a fixed temperature; keep the
        # existing defaults unless the deployment explicitly configures these.
        temperature_override = os.getenv("LLM_TEMPERATURE", "").strip()
        if temperature_override:
            configured_temperature = float(temperature_override)
            if not math.isfinite(configured_temperature) or not 0 <= configured_temperature <= 2:
                raise ValueError("LLM_TEMPERATURE 必须是 0 到 2 之间的有限数值")
            payload["temperature"] = configured_temperature
        max_tokens_override = os.getenv("LLM_MAX_TOKENS", "").strip()
        if max_tokens_override:
            configured_max_tokens = int(max_tokens_override)
            if configured_max_tokens <= 0:
                raise ValueError("LLM_MAX_TOKENS 必须是正整数")
            payload["max_tokens"] = configured_max_tokens
        thinking_override = os.getenv("LLM_THINKING", "").strip().lower()
        if thinking_override:
            if thinking_override not in {"enabled", "disabled", "auto"}:
                raise ValueError("LLM_THINKING 必须是 enabled / disabled / auto")
            payload["thinking"] = {"type": thinking_override}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        request_headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        def post(body: dict[str, Any]) -> dict[str, Any]:
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=request_headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))

        try:
            body = post(payload)
        except urllib.error.HTTPError as exc:
            api_error = _http_error(exc)
            # 有些 OpenAI 兼容服务（含部分千问版本）不认 response_format，
            # 直接 400；这时去掉 JSON 模式再试一次，别让整个流程因为一个可选参数挂掉。
            if json_mode and exc.code in (400, 404, 422) and not api_error.fatal:
                payload.pop("response_format", None)
                try:
                    body = post(payload)
                except urllib.error.HTTPError as retry_exc:
                    raise _http_error(retry_exc, "（去掉 JSON 模式后仍失败）") from retry_exc
                except urllib.error.URLError as retry_exc:
                    raise RuntimeError(f"模型调用失败（网络）：{retry_exc.reason}") from retry_exc
            else:
                raise api_error from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"模型调用失败（网络）：{exc.reason}") from exc

        text = body["choices"][0]["message"]["content"]
        return LLMResponse(
            text=text,
            model=body.get("model", self.model),
            mode="live",
            called=True,
            usage=body.get("usage", {}),
        )


def get_client(mode: str = "auto", **kwargs: Any) -> LLMClient:
    """统一入口。用法：client = get_client(); resp = client.call(prompt)。"""
    return LLMClient(mode=mode, **kwargs)
