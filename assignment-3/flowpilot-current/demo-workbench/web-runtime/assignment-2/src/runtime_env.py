"""Keep model credentials in the scheduler, out of generated tests and apps."""

import os


def program_env():
    allowed = {
        "PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "WINDIR", "SYSTEMDRIVE",
        "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
        "LANG", "LC_ALL", "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONHOME",
    }
    # S6 hashes the workspace. Interpreter caches are not portable deliverables.
    return {**{k: v for k, v in os.environ.items() if k.upper() in allowed}, "PYTHONDONTWRITEBYTECODE": "1"}
