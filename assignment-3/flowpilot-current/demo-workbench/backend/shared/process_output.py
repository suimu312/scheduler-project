"""Bound captured output while retaining both ends of failure evidence."""
from __future__ import annotations


def bounded_text(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    if limit <= 0:
        return ""
    marker = f"\n...[输出已截断：原始 {len(value)} 字符，保留开头和结尾]...\n"
    if limit <= len(marker):
        return marker[:limit]
    available = limit - len(marker)
    head = available // 2
    tail = available - head
    return value[:head] + marker + value[-tail:]


def captured_output(stdout: str, stderr: str, *, failed: bool) -> tuple[str, str]:
    """Keep successful logs short; share a 24k-character failure budget."""
    if not failed:
        return stdout[-2000:], stderr[-2000:]
    budget = 24000
    stdout_limit = min(len(stdout), budget // 2)
    stderr_limit = min(len(stderr), budget - stdout_limit)
    stdout_limit += min(len(stdout) - stdout_limit, budget - stdout_limit - stderr_limit)
    return bounded_text(stdout, stdout_limit), bounded_text(stderr, stderr_limit)
