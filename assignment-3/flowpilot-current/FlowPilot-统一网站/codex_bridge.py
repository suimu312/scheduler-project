"""Run FlowPilot model requests with the signed-in local Codex CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import urllib.request


def cli_environment() -> dict[str, str]:
    # Use Codex's saved login. Do not inherit API keys, model overrides or
    # pipes to a parent desktop session. Keep a custom Codex home if set.
    env = {k: v for k, v in os.environ.items()
           if k == "CODEX_HOME" or not k.startswith(("CODEX_", "LLM_", "OPENAI_", "ARK_"))}
    if os.name == "nt":
        # A double-clicked launcher may have only the Windows Internet settings.
        for protocol, url in urllib.request.getproxies().items():
            if protocol in ("http", "https", "all"):
                env.setdefault(protocol.upper() + "_PROXY", url)
    return env


def find_codex() -> str | None:
    """Explorer does not inherit the Codex desktop app's private PATH."""
    explicit = os.environ.get("FLOWPILOT_CODEX_EXE") or os.environ.get("CODEX_APP_RUNTIME_CLI_PATH")
    if explicit and Path(explicit).is_file():
        return explicit
    executable = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if executable or os.name != "nt":
        return executable
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
             "(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation"],
            capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    location = result.stdout.decode("utf-8-sig", "replace").strip()
    binary = Path(location) / "app/resources/codex.exe"
    return str(binary) if location and binary.is_file() else None


class CodexError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        self.status = status
        super().__init__(message)


def parse_result(result: subprocess.CompletedProcess) -> tuple[str, dict]:
    # Consume the CLI event stream, never echo raw diagnostics or prompts to the site.
    answer = ""
    usage = None
    errors = []
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "item.completed" and isinstance(event.get("item"), dict):
            item = event["item"]
            if (item.get("type") == "agent_message" and item.get("phase") in (None, "final_answer")
                    and isinstance(item.get("text"), str)):
                answer = item["text"]
        elif kind == "turn.completed":
            usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
        elif kind in ("error", "turn.failed"):
            errors.append(str(event.get("message") or event.get("error")))
    if result.returncode or usage is None or not answer.strip():
        # Ignore unrelated CLI warnings (e.g. unsupported shell snapshots on
        # Windows) and avoid matching HTTP codes inside timestamps or IDs.
        diagnostic = (" ".join(errors) or result.stderr.decode("utf-8", "replace")).lower()
        if re.search(r"usage limit|rate limit|quota|\b429\b", diagnostic):
            raise CodexError("Codex 额度用尽或请求受限，请检查账号用量后重试。", 429)
        if re.search(r"unauthorized|login|sign in|\b401\b", diagnostic):
            raise CodexError("Codex 登录失效，请在本机用 ChatGPT 重新登录。", 401)
        if re.search(r"model.*(?:not supported|not available)|\b403\b|model_not_found", diagnostic):
            raise CodexError("当前 Codex 账号无法使用所选模型，请检查模型权限和 CLI 版本。", 403)
        raise CodexError("Codex 未返回完整回复，请检查网络、代理、登录状态和 CLI 版本。")
    prompt = usage.get("input_tokens", 0)
    completion = usage.get("output_tokens", 0)
    return answer, {"prompt_tokens": prompt, "completion_tokens": completion,
                    "total_tokens": prompt + completion,
                    "prompt_tokens_details": {"cached_tokens": usage.get("cached_input_tokens", 0)}}


class CodexBridge:
    """Private, non-streaming Chat Completions adapter for the site's own workers."""
    route = "/internal/codex/v1/chat/completions"

    def __init__(self, port: int, model: str, timeout: int):
        self.base_url = f"http://127.0.0.1:{port}/internal/codex/v1"
        self.token = secrets.token_urlsafe(32)
        self.model = model
        self.timeout = timeout
        self.executable = find_codex()
        self.slots = threading.BoundedSemaphore(4)

    def authorized(self, headers) -> bool:
        supplied = headers.get("Authorization", "").encode("utf-8")
        return "Origin" not in headers and secrets.compare_digest(
            supplied, f"Bearer {self.token}".encode("ascii"))

    def complete(self, body: dict) -> dict:
        if not isinstance(body, dict) or body.get("model") != self.model or body.get("stream"):
            raise ValueError("仅支持已配置的模型和非流式请求。")
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages or not all(
            isinstance(m, dict) and m.get("role") in ("system", "user")
            and isinstance(m.get("content"), str) for m in messages
        ):
            raise ValueError("模型消息格式无效。")
        prompt = ("你是 FlowPilot 的文本生成组件。只根据下列消息生成最终回复，遵守 system 规定的输出格式。"
                  "不要调用工具、访问文件或执行命令。需要生成代码时，直接返回所要求的内容。\n")
        if body.get("response_format") == {"type": "json_object"}:
            prompt += "只输出一个合法的 JSON 对象，不要 Markdown 围栏或解释。\n"
        prompt += json.dumps(messages, ensure_ascii=False)
        if not self.slots.acquire(timeout=5):
            raise CodexError("本机 Codex 正在处理其他任务，请稍后重试。", 429)
        try:
            text, usage = self._execute(prompt)
        finally:
            self.slots.release()
        return {"model": self.model, "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": text}}], "usage": usage}

    def _execute(self, prompt: str) -> tuple[str, dict]:
        # A desktop update can replace the versioned WindowsApps directory
        # while this server is still running. Resolve again before submission.
        executable = self.executable
        if not executable or (os.path.isabs(executable) and not Path(executable).is_file()):
            executable = self.executable = find_codex()
        if not executable:
            raise CodexError("找不到 Codex CLI，请安装 Codex 或设置 FLOWPILOT_CODEX_EXE 后重启网站。", 403)
        args = [executable, "exec", "--json", "--model", self.model, "--ephemeral",
                "--ignore-user-config", "--skip-git-repo-check", "--sandbox", "read-only",
                "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins",
                "--disable", "multi_agent", "-c", 'web_search="disabled"',
                "-c", 'model_reasoning_effort="low"', "-"]
        with tempfile.TemporaryDirectory(prefix="flowpilot-codex-") as folder:
            options = dict(cwd=folder, env=cli_environment(), capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                try:
                    status = subprocess.run([executable, "login", "status"], timeout=10, **options)
                except OSError:
                    # Only retry the local login check. Never submit a prompt twice.
                    replacement = find_codex()
                    if not replacement or replacement == executable:
                        raise
                    args[0] = self.executable = replacement
                    status = subprocess.run([replacement, "login", "status"], timeout=10, **options)
                if status.returncode or b"logged in using chatgpt" not in (status.stdout + status.stderr).lower():
                    raise CodexError("启动工作台的环境未检测到 Codex 的 ChatGPT 登录。若已登录，请从 Windows 桌面双击「启动统一网站.bat」，在新窗口中重试。", 401)
                result = subprocess.run(args, input=prompt.encode("utf-8"), timeout=self.timeout, **options)
            except subprocess.TimeoutExpired as exc:
                raise CodexError(f"本机 Codex 单次调用超过 {self.timeout} 秒限制。复杂任务可减少单次生成量，或延长模型超时后重试；这不表示账号未登录。", 504) from exc
            except OSError as exc:
                raise CodexError("无法启动本机 Codex，请检查安装路径后重启网站。", 403) from exc
        return parse_result(result)
