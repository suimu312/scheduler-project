# -*- coding: utf-8 -*-
"""大模型客户端（OpenAI Chat Completions 兼容协议）。

为什么自己写而不是装 SDK：
- 本仓库要求「一条命令从空目录跑到 design-spec.json」，少一个依赖少一处装不上的可能；
- 百炼 / DeepSeek / Kimi / GLM / OpenAI 都是同一套 /chat/completions，用 urllib 就够；
- 需要把「每次调用」完整记账（时间、模型、是否成功、token），SDK 的封装反而挡路。

两种运行模式（总规范 6.2）：
- live   ：真实调模型，产物与事件里 model_called=true / mode=live
- offline：不联网，走规则引擎（见 offline.py），事件里 mode=offline，绝不冒充真实调用
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List


class LlmError(RuntimeError):
    """模型调用失败。带人话提示，演示时不会只剩一个 traceback。"""


def _extract_json(text: str) -> Dict[str, Any]:
    """从模型回复里抠出 JSON：容忍 ```json 围栏、前后废话、尾部多余逗号。"""
    if not text:
        raise LlmError("模型返回空内容")
    raw = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    if not raw.startswith("{"):
        start = raw.find("{")
        if start < 0:
            raise LlmError(f"模型回复里没有 JSON：{text[:200]}")
        raw = raw[start:]
    # 平衡括号截断
    depth = 0
    end = -1
    in_str = False
    escape = False
    for i, ch in enumerate(raw):
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end > 0:
        raw = raw[:end]
    raw = re.sub(r",\s*([}\]])", r"\1", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LlmError(f"模型回复不是合法 JSON（{exc}）：{raw[:300]}") from exc


class LlmClient:
    """只做一件事：发一轮对话，拿到 JSON。所有调用都进账本。"""

    def __init__(self, cfg: Dict[str, Any]):
        llm = dict(cfg.get("llm") or {})
        self.mode = cfg.get("run_mode", "live")
        self.model = llm.get("model", "qwen-max")
        self.base_url = str(llm.get("base_url", "")).rstrip("/")
        self.api_key = llm.get("api_key", "")
        self.timeout_s = float(llm.get("timeout_s", 120))
        self.max_tokens = int(llm.get("max_tokens", 2600))
        self.temperature = float(llm.get("temperature", 0.8))
        self.json_retries = int(llm.get("json_retries", 1))
        self.thinking = llm.get("thinking")

        # 账本
        self.calls = 0
        self.ok = 0
        self.fail = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.seconds = 0.0
        self.last_error = ""

        if self.mode == "live":
            if not self.api_key:
                raise LlmError(
                    "live 模式需要模型密钥，但没有读到 LLM_API_KEY。\n"
                    "做法二选一：\n"
                    "  1) 在 assignment-1/.env 里写 LLM_API_KEY=sk-xxx（参考 .env.example）；\n"
                    "  2) 加 --mode offline 用规则引擎跑通全链路（产物会标记 mode=offline）。"
                )
            if not self.base_url:
                raise LlmError("live 模式缺少 llm.base_url，请在 config.json 或 .env 里补 LLM_BASE_URL")

        # 每次调用完成后回调一次，供事件流记录「调用时间/模型/是否成功」
        self.hook: Any = None

    # ------------------------------------------------------------------ 对外
    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    def chat_json(self, system: str, user: str, tag: str = "") -> Dict[str, Any]:
        """发一轮，返回解析后的 dict；解析失败自动重问一次（json_retries）。"""
        last: Exception | None = None
        temperature: float | None = None
        for attempt in range(self.json_retries + 1):
            try:
                text = self.chat_text(system, user, tag=tag, attempt=attempt,
                                      temperature=temperature)
                return _extract_json(text)
            except LlmError as exc:
                # Transport retries already share one wall-clock deadline.
                # Never treat an expired request as a malformed model response.
                if isinstance(exc.__cause__, (TimeoutError, ConnectionError, urllib.error.URLError)):
                    raise
                last = exc
                if attempt < self.json_retries:
                    if "长度上限" in str(exc):
                        # 输出过长通常是反复展开已有条目；降温度并要求精简重试。
                        temperature = max(0.2, self.temperature * 0.5)
                        user = (
                            user
                            + "\n\n上一轮输出达到长度上限，请精简表述、不要重复展开已有条目，"
                            "直接输出一个完整紧凑的 JSON 对象。"
                        )
                    else:
                        user = (
                            user
                            + "\n\n上一轮你的输出不是合法 JSON，解析错误如下：\n"
                            + str(exc)
                            + "\n请只输出一个 JSON 对象，不要解释、不要 Markdown 围栏。"
                        )
        raise LlmError(f"模型连续 {self.json_retries + 1} 次没有给出合法 JSON：{last}")

    def _notify(self, tag: str, ok: bool, detail: str) -> None:
        if callable(self.hook):
            try:
                self.hook({"tag": tag, "ok": ok, "detail": detail, "model": self.model,
                           "seconds": round(self.seconds, 2)})
            except Exception:  # 记账失败不能影响主流程
                pass

    def _post(self, req: urllib.request.Request, direct: bool = False) -> Dict[str, Any]:
        if direct:
            # 代理失败会调用 req.set_proxy() 改写 req.host；直连必须重建 Request，避免连到代理上
            req = urllib.request.Request(
                req.full_url, data=req.data, headers=dict(req.header_items()), method=req.get_method()
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        else:
            opener = None
        with (opener.open(req, timeout=self.timeout_s) if opener
              else urllib.request.urlopen(req, timeout=self.timeout_s)) as resp:
            if not json.loads(req.data).get("stream"):
                return json.loads(resp.read().decode("utf-8"))
            text, usage, finish = [], {}, None
            for line in resp:
                if not line.startswith(b"data:"):
                    continue
                raw = line[5:].strip()
                if raw == b"[DONE]":
                    break
                part = json.loads(raw)
                usage = part.get("usage") or usage
                for choice in part.get("choices", []):
                    text.append(choice["delta"].get("content") or "")
                    finish = choice.get("finish_reason") or finish
            if not finish:
                raise ConnectionError("模型流提前结束")
            return {"choices": [{"message": {"content": "".join(text)}}],
                    "usage": usage, "finish_reason": finish}

    def _post_with_deadline(self, req: urllib.request.Request, tag: str) -> Dict[str, Any]:
        """把请求放进守护线程里跑，到点就返回，不再被挂住的连接拖住。

        `urlopen(timeout=...)` 只管「单次 socket 操作」：代理隧道不断开、零星回点时，
        一个请求可以挂几小时（实测挂了 2h10m 才报超时）。这里加一道墙钟硬上限：
        到点直接抛 TimeoutError，线程自己在后台烂掉，主流程照常往下走。
        """
        box: Dict[str, Any] = {}

        def work() -> None:
            direct = False
            try:
                for delay in (3, 9, 25, 0):
                    try:
                        box["data"] = self._post(req, direct=direct)
                        break
                    except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
                        if not delay or (isinstance(exc, urllib.error.HTTPError)
                                         and exc.code not in (408, 500, 502, 503, 504)):
                            raise
                        if not isinstance(exc, urllib.error.HTTPError):
                            # 本机代理可能重置到模型服务的 TLS 连接，后续重试绕过代理直连
                            direct = True
                        self._notify(tag, False, f"连接不稳定，{delay} 秒后重试")
                        time.sleep(delay)
            except BaseException as exc:  # noqa: BLE001 - 原样回传给调用线程
                box["error"] = exc

        worker = threading.Thread(target=work, name=f"llm-{tag or 'chat'}", daemon=True)
        worker.start()
        worker.join(self.timeout_s)
        if worker.is_alive():
            raise TimeoutError(f"超过 {self.timeout_s}s 未返回")
        if "error" in box:
            raise box["error"]
        return box["data"]

    def chat_text(self, system: str, user: str, tag: str = "", attempt: int = 0,
                  temperature: float | None = None) -> str:
        if not self.is_live:
            raise LlmError("offline 模式下不调用模型，请走 offline.py 的规则引擎")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if self.thinking in ("enabled", "disabled", "auto"):
            payload["thinking"] = {"type": self.thinking}
        if self.model.startswith("qwen") and "dashscope" in self.base_url:
            payload.update(stream=True, stream_options={"include_usage": True}, enable_thinking=False)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        started = time.time()
        self.calls += 1
        try:
            data = self._post_with_deadline(req, tag)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:400]
            self.fail += 1
            self.seconds += time.time() - started
            self.last_error = f"HTTP {exc.code}: {detail}"
            self._notify(tag, False, f"HTTP {exc.code}")
            raise LlmError(
                f"模型接口返回 HTTP {exc.code}（{tag or 'chat'}）。\n"
                f"常见原因：key 无效 / 模型名不存在 / 该模型未开通 / 余额不足。\n详情：{detail}"
            ) from exc
        except (urllib.error.URLError, ConnectionError) as exc:
            reason = getattr(exc, "reason", str(exc))
            self.fail += 1
            self.seconds += time.time() - started
            self.last_error = f"URLError: {reason}"
            self._notify(tag, False, f"网络错误：{reason}")
            raise LlmError(
                f"连不上模型服务（{self.base_url}）：{reason}。\n"
                "检查网络 / 代理，或改用 --mode offline。"
            ) from exc
        except TimeoutError as exc:
            self.fail += 1
            self.seconds += time.time() - started
            self.last_error = "timeout"
            self._notify(tag, False, "超时")
            raise LlmError(f"模型调用超时（>{self.timeout_s}s，{tag or 'chat'}）") from exc

        self.seconds += time.time() - started
        usage = data.get("usage") or {}
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            self.fail += 1
            self.last_error = f"bad response: {str(data)[:200]}"
            self._notify(tag, False, "返回结构异常")
            raise LlmError(f"模型返回结构异常：{str(data)[:300]}") from exc
        if content is None:
            self.fail += 1
            self._notify(tag, False, "content 为空")
            raise LlmError("模型返回 content 为空")
        finish = data.get("finish_reason")
        if finish and finish != "stop":
            self.fail += 1
            self.last_error = f"模型输出不完整，结束原因 {finish}"
            self._notify(tag, False, f"输出截断 {finish}")
            raise LlmError(f"模型输出达到长度上限，结束原因 {finish}（{tag or 'chat'}）")
        self.ok += 1
        self._notify(tag, True, f"{len(content)} 字")
        return content

    def ledger(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "model": self.model if self.is_live else "offline-rule-engine",
            "calls": self.calls,
            "ok": self.ok,
            "fail": self.fail,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
            "seconds": round(self.seconds, 2),
            "last_error": self.last_error,
        }


SYSTEM_JSON = (
    "你是一个严谨的软件需求工程师，在一个多智能体需求收敛流水线里工作。\n"
    "规矩：\n"
    "1. 只输出一个 JSON 对象，不要 Markdown 围栏，不要任何解释性文字；\n"
    "2. 所有字段名用 snake_case，不要新增未约定的字段；\n"
    "3. 不要编造输入里没有的业务事实；不确定的地方写进 open_questions；\n"
    "4. 面向中文读者，正文用中文，标识符（id / 字段名）用英文。"
)
