"""Two model backends for the local Windows workbench.

Only the parent server knows the upstream key. Each run receives a private,
non-persistent local bearer tied to a fixed provider/model until server exit.
"""
from __future__ import annotations

import ctypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from codex_bridge import CodexBridge, CodexError


class ApiError(CodexError):
    """A sanitized response from the direct API provider."""


class SettingsError(ValueError):
    """Safe to display. Never include arbitrary upstream data in an error."""


def _protect(data: bytes, *, decrypt=False) -> bytes:
    """Use current-user DPAPI. Never fall back to plaintext."""
    if os.name != "nt":
        raise SettingsError("无法使用 Windows 账户加密，未保存密钥。")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(data)
    source, dest = Blob(len(data), ctypes.addressof(buf)), Blob()
    crypto = ctypes.windll.crypt32
    fn = crypto.CryptUnprotectData if decrypt else crypto.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise SettingsError("Windows 无法处理此配置，请用当前账户重新填写。")
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.memset(dest.data, 0, dest.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def default_path():
    # A different installation must not implicitly inherit this installation's key.
    install = os.path.normcase(str(Path(__file__).resolve().parent))
    name = hashlib.sha256(install.encode()).hexdigest()[:20] + ".bin"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()/"AppData/Local")/"FlowPilot"/"profiles"/name


def write_profile(path, state):
    blob = _protect(json.dumps(state, ensure_ascii=False).encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(blob)
    try:
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def normalize_base(value):
    invalid = "请填写有效的 API 地址，不能含账号、参数、片段或密钥。"
    if not isinstance(value, str):
        raise SettingsError(invalid)
    value = value.strip().rstrip("/")
    if not re.fullmatch(r"[!-~]{1,1024}", value) or any(x in value for x in "\\?#@"):
        raise SettingsError(invalid)
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError:
        raise SettingsError(invalid) from None
    if not host or not re.fullmatch(r"[A-Za-z0-9._-]+|::1", host) or port == 0 or url.netloc.endswith(":"):
        raise SettingsError(invalid)
    local = host in ("localhost", "127.0.0.1", "::1")
    if url.scheme != "https" and not (local and url.scheme == "http"):
        raise SettingsError("远程 API 请使用 HTTPS，本机回环地址可使用 HTTP。")
    if not re.fullmatch(r"[/A-Za-z0-9._~-]*", url.path) or ".." in url.path.split("/"):
        raise SettingsError(invalid)
    path = url.path.removesuffix("/chat/completions").rstrip("/")
    return f"{url.scheme}://{url.netloc.lower()}{path}"


def api_config(fields, saved):
    base = normalize_base(fields.get("base_url"))
    model = fields.get("model", "")
    key = fields.get("api_key", "")
    if not isinstance(model, str) or not re.fullmatch(r"[^\s\x00-\x1f\x7f]{1,200}", model.strip()):
        raise SettingsError("请填写服务商提供的模型名称或接入点 ID。")
    if not isinstance(key, str):
        raise SettingsError("请填写 API Key。")
    key = key.strip()
    if not key and saved:
        if base != saved["base_url"]:
            raise SettingsError("API 地址已变更，请为新地址重新输入 API Key。")
        key = saved["api_key"]
    if not re.fullmatch(r"[!-~]{1,4096}", key):
        raise SettingsError("请填写有效的 API Key，无需添加 Bearer 前缀。")
    if key == model.strip() or (len(key) >= 8 and (key in model or key in base)):
        raise SettingsError("密钥只能填写在 API Key 一栏。")
    return {"base_url": base, "model": model.strip(), "api_key": key}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api_chat(config, body, timeout):
    """Use the common non-streaming Chat Completions text interface."""
    messages = body.get("messages")
    if (body.get("model") != config["model"] or body.get("stream") or
            not isinstance(messages, list) or not messages or
            not all(isinstance(m,dict) and m.get("role") in ("system","user","assistant")
                    and isinstance(m.get("content"),str) for m in messages)):
        raise SettingsError("模型名称或消息格式不符。")
    messages = [{"role": m["role"], "content": m["content"]} for m in messages]
    # Some compatible providers reject temperature, max_tokens or response_format.
    # Use the same minimum request shape for the probe and real generation.
    if body.get("response_format") == {"type":"json_object"}:
        messages[-1]["content"] += "\n只返回一个合法的 JSON 对象，无需解释和 Markdown。"
    payload = {"model": config["model"], "messages": messages, "stream": False}
    key = config["api_key"]
    req = urllib.request.Request(config["base_url"]+"/chat/completions",
        data=json.dumps(payload,ensure_ascii=False).encode(),
        headers={"Content-Type":"application/json", "Authorization":"Bearer "+key})
    handlers = [NoRedirect()]
    if urlsplit(config["base_url"]).hostname in ("127.0.0.1","localhost","::1"):
        handlers.append(urllib.request.ProxyHandler({}))
    try:
        with urllib.request.build_opener(*handlers).open(req,timeout=timeout) as response:
            raw = response.read(8_000_001)
    except urllib.error.HTTPError as exc:
        exc.close()
        reason = {
            400:"请求不兼容，请核对模型名称及 Chat Completions 支持情况。",
            401:"鉴权失败，请检查 API Key 和服务地址。", 402:"请检查服务账户余额。",
            403:"没有调用权限，请检查密钥、区域和模型授权。",
            404:"找不到接口或模型，请检查 Base URL 和模型名称。",
            422:"服务不支持当前请求格式，请检查兼容接口。",
            429:"请求受限，请检查配额或稍后重试。",
        }.get(exc.code,"服务要求重定向，请直接填写最终地址。" if 300<=exc.code<400 else "模型服务暂时不可用。")
        raise ApiError(f"API HTTP {exc.code}，{reason}",exc.code if 400<=exc.code<600 else 502) from None
    except (OSError, http.client.HTTPException, ValueError) as exc:
        cause = getattr(exc, "reason", exc)
        if isinstance(cause, TimeoutError):
            raise ApiError("API 请求超时，请检查网络或稍后再试。",504) from None
        if isinstance(cause, ssl.SSLError):
            raise ApiError("API 的 HTTPS 证书校验失败，请检查地址和证书。") from None
        raise ApiError("无法连接 API，请检查地址、代理和网络。") from None
    if len(raw)>8_000_000:
        raise ApiError("API 响应过大，请检查接口。")
    try:
        data = json.loads(raw)
        choice = data["choices"][0]
        answer = choice["message"]["content"]
        if not isinstance(answer,str) or not answer.strip():
            raise ValueError
        if choice.get("finish_reason") == "length":
            raise ApiError("模型输出达到长度上限，请调整模型或缩短需求。")
        if len(key)>=8 and key in answer:
            raise ApiError("模型响应异常，已阻止返回敏感信息。")
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        raise ApiError("接口未返回有效的 Chat Completions 文本，请检查 API 地址和模型。") from None
    usage = data.get("usage")
    usage = usage if isinstance(usage,dict) else {}
    counts = {k:v for k,v in usage.items() if k in ("total_tokens","prompt_tokens","completion_tokens")
              and type(v) is int and v>=0}
    for k, field in (("prompt_tokens_details","cached_tokens"),("completion_tokens_details","reasoning_tokens")):
        n = usage[k].get(field) if isinstance(usage.get(k),dict) else None
        if type(n) is int and n>=0:
            counts[k] = {field:n}
    return {"model": config["model"],"choices":[{"index":0,"finish_reason":"stop",
            "message":{"role":"assistant","content":answer}}],"usage":counts}


class ModelGateway:
    route = "/internal/model/v1/chat/completions"

    def __init__(self, port, defaults, path=None):
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}/internal/model/v1"
        self.control = secrets.token_urlsafe(32)
        self.timeout = defaults.get("timeout_s",300)
        self.codex_model = defaults["model"]
        self.codex = None  # do not even look for a CLI in API mode
        self.lock = threading.RLock()
        self.path = path if path is not None else default_path()
        self.warning = ""
        self.sessions = {}
        state = {"provider":"codex", "api":None}
        if self.path.exists():
            try:
                saved = json.loads(_protect(self.path.read_bytes(),decrypt=True))
                api = api_config(saved["api"],None) if saved["api"] else None
                if saved["provider"] not in ("api","codex") or (saved["provider"]=="api" and not api):
                    raise ValueError
                state = {"provider":saved["provider"],"api":api}
            except (OSError,KeyError,TypeError,ValueError,AttributeError):
                self.warning = "无法读取原有配置，请在系统设置中重新保存后再使用在线模型。"
        self._activate(state)

    def _activate(self,state):
        self.state = state
        self.revision = secrets.token_hex(12)
        self.token = secrets.token_urlsafe(32)
        self.sessions[self.token] = state["api"] if state["provider"]=="api" else None
        self.model = state["api"]["model"] if state["provider"]=="api" else self.codex_model

    def public(self):
        with self.lock:
            api = self.state["api"] or {}
            return dict(provider=self.state["provider"],codex_model=self.codex_model,
                        model=api.get("model",""),base_url=api.get("base_url",""),
                        has_key=bool(api),revision=self.revision,warning=self.warning)

    def snapshot(self):
        with self.lock:
            if self.warning:
                raise SettingsError(self.warning)
            return dict(provider=self.state["provider"],model=self.model,token=self.token,
                        base_url=self.base_url,timeout_s=self.timeout+30)

    def _provider(self,fields):
        if fields.get("revision") != self.revision:
            raise SettingsError("配置已在其他窗口更新，请重新打开系统设置。")
        provider = fields.get("provider")
        if provider not in ("api","codex"):
            raise SettingsError("请选择本机 Codex 或直连 API。")
        return provider

    def save(self,fields):
        with self.lock:
            provider = self._provider(fields)
            api = self.state["api"]
            forget = fields.get("forget") is True
            if provider=="api":
                if forget:
                    raise SettingsError("请先切换到本机 Codex 再清除 API 配置。")
                api = api_config(fields,api)
            elif forget:
                api = None
            new = dict(provider=provider,api=api)
            if new != self.state or self.warning or forget:
                write_profile(self.path,new)
                if forget:
                    self.sessions = {k:v for k,v in self.sessions.items() if v is None}
                self._activate(new)
                self.warning = ""
            return self.public()

    def _call_codex(self,body):
        with self.lock:
            if self.codex is None:
                self.codex = CodexBridge(self.port,self.codex_model,self.timeout)
        return self.codex.complete(body)

    def test(self,fields):
        with self.lock:
            provider = self._provider(fields)
            api = api_config(fields,self.state["api"]) if provider=="api" else None
        model = api["model"] if api else self.codex_model
        body = dict(model=model,messages=[dict(role="user",content="Reply with OK only.")])
        start = time.monotonic()
        if api:
            api_chat(api,body,min(45,self.timeout))
        else:
            self._call_codex(body)
        return {"ok":True,"model":model,"elapsed_ms":round(1000*(time.monotonic()-start))}

    def complete(self,token,body):
        with self.lock:
            if token not in self.sessions or self.warning:
                raise ApiError("本次模型连接已失效，请检查设置并重新运行。",403)
            config = self.sessions[token]
        return api_chat(config,body,self.timeout) if config else self._call_codex(body)
