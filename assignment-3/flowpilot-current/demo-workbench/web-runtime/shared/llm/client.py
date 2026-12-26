"""统一大模型客户端封装。

- live：读 .env 里的 key，走 OpenAI 兼容 /chat/completions；
- offline：不联网，返回确定性 mock 响应，保证没有 key 也能独立跑通演示；
- auto：有 key 走 live，否则 offline。

各组接的模型可以不同，但调用入口只有 get_client().call(...)。
密钥只从环境变量或 .env 读取，不写进产物。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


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


# ---------------------------------------------------------------- 用量采集钩子
# 默认关闭：不设置 collector 时行为与原来完全一致，A/B 两侧互不干扰。
# 流水线在开跑前 set_usage_collector()，收尾时读取汇总；所有调用都汇聚到
# LLMClient.call() 这一个入口，因此无需改动 decomposer/review/registry/evaluators。
_USAGE_COLLECTOR: Optional[Any] = None


def set_usage_collector(collector: Optional[Any]) -> None:
    """设置/清除全局用量采集器（可调用对象，接收一条 usage 记录字典）。

    传 None 清除。采集器内部的异常会被吞掉，绝不影响模型调用本身。
    """
    global _USAGE_COLLECTOR
    _USAGE_COLLECTOR = collector


def _emit_usage(record: dict[str, Any]) -> None:
    collector = _USAGE_COLLECTOR
    if collector is None:
        return
    try:
        collector(record)
    except Exception:  # noqa: BLE001 - 记账失败不能影响主流程
        pass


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
        timeout: int = 60,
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
        if os.getenv("FLOWPILOT_PROVIDER") == "codex":
            self.timeout = float(os.getenv("LLM_TIMEOUT_S") or timeout)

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
            response = LLMResponse(
                text=json.dumps({"offline": True, "echo": prompt[:160]}, ensure_ascii=False),
                model="offline-mock",
                mode="offline",
                called=False,
                usage={},
            )
            _emit_usage({
                "model": response.model, "mode": response.mode,
                "called": response.called, "usage": {},
                "prompt_chars": len(prompt),
            })
            return response

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        request_headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        def post(body: dict[str, Any]) -> dict[str, Any]:
            direct = False
            for delay in (3, 9, 25, 0):
                try:
                    return request_once(body, direct=direct)
                except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
                    if not delay or (isinstance(exc, urllib.error.HTTPError)
                                     and exc.code not in (408, 500, 502, 503, 504)):
                        raise
                    if not isinstance(exc, urllib.error.HTTPError):
                        # 本机代理可能重置到模型服务的 TLS 连接，后续重试绕过代理直连
                        direct = True
                    time.sleep(delay)

        def request_once(body: dict[str, Any], direct: bool = False) -> dict[str, Any]:
            streaming = self.model.startswith("qwen") and "dashscope" in self.base_url
            if streaming:
                body = dict(body, stream=True, stream_options={"include_usage": True}, enable_thinking=False)
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=request_headers,
                method="POST",
            )
            # Streaming socket timeout measures silence, not the total generation time.
            idle_timeout = min(self.timeout, 90) if streaming else self.timeout
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if direct else None
            with (opener.open(req, timeout=idle_timeout) if opener
                  else urllib.request.urlopen(req, timeout=idle_timeout)) as resp:
                if not streaming:
                    return json.loads(resp.read().decode("utf-8"))
                chunks, usage, finish = [], {}, None
                for line in resp:
                    if not line.startswith(b"data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == b"[DONE]":
                        break
                    part = json.loads(raw)
                    usage = part.get("usage") or usage
                    for choice in part.get("choices", []):
                        chunks.append(choice["delta"].get("content") or "")
                        finish = choice.get("finish_reason") or finish
                if not finish:
                    raise ConnectionError("模型流提前结束")
                if finish != "stop":
                    raise ValueError(f"模型输出不完整，结束原因 {finish}")
                return {"model": self.model, "usage": usage,
                        "choices": [{"message": {"content": "".join(chunks)}}]}

        try:
            body = post(payload)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            # 有些 OpenAI 兼容服务（含部分千问版本）不认 response_format，
            # 直接 400；这时去掉 JSON 模式再试一次，别让整个流程因为一个可选参数挂掉。
            if json_mode and exc.code in (400, 404, 422):
                payload.pop("response_format", None)
                try:
                    body = post(payload)
                except urllib.error.HTTPError as retry_exc:
                    retry_detail = retry_exc.read().decode("utf-8", errors="replace")[:300]
                    raise RuntimeError(
                        f"模型调用失败 HTTP {retry_exc.code}（去掉 JSON 模式后仍失败）：{retry_detail}"
                    ) from retry_exc
                except urllib.error.URLError as retry_exc:
                    raise RuntimeError(f"模型调用失败（网络）：{retry_exc.reason}") from retry_exc
            else:
                raise RuntimeError(f"模型调用失败 HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"模型调用失败（网络）：{exc.reason}") from exc

        text = body["choices"][0]["message"]["content"]
        usage = body.get("usage", {}) or {}
        response = LLMResponse(
            text=text,
            model=body.get("model", self.model),
            mode="live",
            called=True,
            usage=usage,
        )
        _emit_usage({
            "model": response.model, "mode": response.mode,
            "called": response.called, "usage": usage,
            "prompt_chars": len(prompt),
        })
        return response


def get_client(mode: str = "auto", **kwargs: Any) -> LLMClient:
    """统一入口。用法：client = get_client(); resp = client.call(prompt)。"""
    return LLMClient(mode=mode, **kwargs)
