"""Configure only this checkout; credentials are entered privately and never printed."""
import getpass
import json
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def main():
    choice = input('模型接入：1=OpenAI 兼容 API（默认），2=本机 Codex：').strip()
    provider = 'codex' if choice == '2' else 'ark'
    model = input('请输入你的模型 ID（Codex 也请填写账号实际可用的模型）：').strip()
    from importlib.util import spec_from_file_location, module_from_spec
    location = spec_from_file_location('selection', ROOT / 'FlowPilot-统一网站/model_selection.py')
    selection = module_from_spec(location)
    location.loader.exec_module(selection)
    settings = selection.validate_selection({'provider': provider, 'model': model, 'timeout_s': 900})
    if provider == 'ark':
        base = input('API Base URL（例如 https://api.example.com/v1，不含 /chat/completions）：').strip().rstrip('/')
        parsed = urlsplit(base)
        if parsed.scheme not in ('https', 'http') or not parsed.netloc or any(c.isspace() for c in base):
            raise ValueError('接口地址无效')
        key = getpass.getpass('API Key（不显示输入）：').strip()
        if not key or any(c in key for c in '\r\n\x00') or any(c in base for c in '\r\n\x00'):
            raise ValueError('密钥或接口地址无效')
        # 千问等返回结构化 JSON 的模型默认 2600 token 容易截断，按接口能力提高上限。
        max_tokens = '32768' if (model.startswith('qwen') and 'dashscope' in base) else '8192'
        body = (f'LLM_API_KEY={key}\nLLM_BASE_URL={base}\nLLM_MODEL={model}\n'
                f'LLM_EXEC_API_KEY={key}\nLLM_EXEC_BASE_URL={base}\nLLM_EXEC_MODEL={model}\n'
                f'LLM_MAX_TOKENS={max_tokens}\nLLM_TIMEOUT_S=930\n')
        for target in (ROOT / 'assignment-1-check/assignment-1/.env', ROOT / 'demo-workbench/.env'):
            target.write_text(body, encoding='utf-8')
    (ROOT / 'FlowPilot-统一网站/model-config.json').write_text(
        json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    print('配置已保存到此副本。请重新启动工作台；本操作未调用模型。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, EOFError, KeyboardInterrupt) as exc:
        print('配置未完成：' + str(exc))
        raise SystemExit(1)
