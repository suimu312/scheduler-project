"""Compatibility entry: all launches use flowpilot-current and its model settings."""
import importlib.util
from pathlib import Path
import sys
TARGET = Path(__file__).resolve().parents[1] / 'flowpilot-current/FlowPilot-统一网站/server.py'
sys.path.insert(0, str(TARGET.parent))
spec = importlib.util.spec_from_file_location('flowpilot_current_gateway', TARGET)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
if __name__ == '__main__':
    if '--project-env' in sys.argv:
        sys.argv.remove('--project-env')
        print('旧 --project-env 入口已统一；使用 flowpilot-current 中保存的实际模型配置。', flush=True)
    raise SystemExit(module.main())
else:
    globals().update({k: v for k, v in vars(module).items() if not k.startswith('__')})
