"""Configure a teammate's private credentials; never calls the model service."""
from __future__ import annotations

import getpass
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URL = "https://ark.cn-beijing.volces.com/api/v3"
TARGETS = ("assignment-3/runtime/assignment-1/.env", "assignment-3/runtime/assignment-2/.env")


def write_configuration(root: Path, api_key: str, base_url: str) -> None:
    if not api_key.strip() or any(c in api_key for c in "\r\n\x00"):
        raise ValueError("API Key 不能为空，也不能包含换行。")
    base_url = base_url.strip().rstrip("/")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc or any(c.isspace() for c in base_url):
        raise ValueError("接口地址必须是有效的 http:// 或 https:// 地址。")
    settings = json.loads((root / "assignment-3/FlowPilot-统一网站/model-config.json").read_text(encoding="utf-8"))
    model = settings["model"]
    if not isinstance(model, str) or not model or any(c in model for c in "\r\n"):
        raise ValueError("安装包中的模型配置无效。")
    body = (f"LLM_API_KEY={api_key.strip()}\nLLM_BASE_URL={base_url}\nLLM_MODEL={model}\n"
            f"LLM_EXEC_API_KEY={api_key.strip()}\nLLM_EXEC_BASE_URL={base_url}\nLLM_EXEC_MODEL={model}\n")
    for relative in TARGETS:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(".env.new")
        temporary.write_text(body, encoding="utf-8")
        temporary.replace(target)


def main() -> int:
    print("FlowPilot 在线配置（只在本机保存，不会发起模型调用）")
    print("填写自己的 OpenAI 兼容接口和模型 ID。")
    print("账号需要有该模型的调用权限和可用额度。密钥输入时不显示字符。")
    try:
        key = getpass.getpass("请输入 API Key（直接回车取消）：").strip()
        if not key:
            print("已取消配置。下次双击启动时可以重新填写。")
            return 2
        url = input(f"接口地址（直接回车使用 {DEFAULT_URL}）：").strip() or DEFAULT_URL
        model = input("模型 ID（填写服务商控制台的模型名称）：").strip()
        if not model or any(c in model for c in "\r\n\x00"):
            raise ValueError("模型 ID 不能为空或包含控制字符")
        config_path = ROOT / "assignment-3/FlowPilot-统一网站/model-config.json"
        settings = json.loads(config_path.read_text(encoding="utf-8"))
        settings["model"] = model
        settings["provider"] = "ark"
        config_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
        write_configuration(ROOT, key, url)
    except (OSError, ValueError, KeyError) as exc:
        print(f"配置未完成：{exc}", file=sys.stderr)
        return 1
    print("配置已保存到两个作业各自的 .env 文件。请勿公开或转发配置后的 .env。")
    print("配置完成；页面中选择在线模式后再开始运行。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print("\n已取消配置。")
        raise SystemExit(2)

