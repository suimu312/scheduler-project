"""Independent, black-box acceptance for the supported local task-list CLI.

The candidate application's code is run in fresh subprocesses and a disposable
copy. Generated unit tests never determine these business acceptance results.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any


_RUNNER = r'''
import contextlib, os, pathlib, runpy, socket, sys, traceback
from unittest.mock import patch
entry, fault, *arguments = sys.argv[1:]
sys.path.insert(0, str(pathlib.Path(entry).parent))
sys.argv = [entry] + arguments
attempts = []
injected = []
def no_network(*args, **kwargs):
    attempts.append(True)
    raise RuntimeError("Acceptance forbids network access")
def inject_failure(*args, **kwargs):
    injected.append(True)
    raise OSError('acceptance: ' + fault + ' failed')
real_replace = os.replace
def observe_write(source, destination, *args, **kwargs):
    project = pathlib.Path(entry).parent.resolve()
    frames = [frame for frame in traceback.extract_stack()[:-1]
              if pathlib.Path(frame.filename).resolve().is_relative_to(project)]
    print('[observed os.replace] source=' + repr(source) + ' destination=' + repr(destination),
          file=sys.stderr)
    # This is an observed successful side effect, not an exception traceback:
    # repair routing must not mistake the storage call for a failing frame.
    for frame in frames:
        print('WRITE-CALL ' + frame.filename + ':' + str(frame.lineno) + ' in ' + frame.name,
              file=sys.stderr)
        if frame.line:
            print('    ' + frame.line, file=sys.stderr)
    return real_replace(source, destination, *args, **kwargs)
code = 0
with contextlib.ExitStack() as stack:
    stack.enter_context(patch('socket.socket', no_network))
    stack.enter_context(patch('socket.create_connection', no_network))
    if fault == 'write':
        stack.enter_context(patch('os.replace', side_effect=inject_failure))
    if fault == 'observe-write':
        stack.enter_context(patch('os.replace', new=observe_write))
    if fault == 'backup':
        stack.enter_context(patch('shutil.copyfile', side_effect=inject_failure))
        # On Windows, copy2 may call CopyFile2 directly and bypass copyfile.
        stack.enter_context(patch('shutil.copy2', side_effect=inject_failure))
    try:
        runpy.run_path(entry, run_name='__main__')
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (1 if exc.code else 0)
    except BaseException:
        traceback.print_exc()
        code = 1
if attempts:
    print('Unexpected network attempt during local execution', file=sys.stderr)
    code = 97
if fault in ('write', 'backup') and not injected:
    print('Expected fault injection did not reach the real ' + fault + ' operation', file=sys.stderr)
    code = 98
raise SystemExit(code)
'''


def check_local_task_list(project_dir: Path) -> dict[str, Any]:
    """Exercise storage, actual commands, corruption and injected write failures."""
    checks: list[dict[str, Any]] = []
    step = "entry-contract"
    last: dict[str, Any] = {}

    def need(condition: bool, message: str) -> None:
        if not condition:
            raise AssertionError(message)

    def passed(message: str) -> None:
        checks.append({"name": step, "passed": True, "exit_code": 0, "evidence": message})

    try:
        with tempfile.TemporaryDirectory(prefix="a2-tasklist-accept-") as temporary:
            root = Path(temporary)
            work = root / "project"
            shutil.copytree(project_dir, work, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", ".env", ".git", "tasks.json", "todos.json",
            ))
            entry = work / "app.py"
            need(entry.is_file(), "本地任务清单缺少约定的真实集成入口 app.py")
            data = root / "data" / "tasks.json"
            data.parent.mkdir()

            def invoke(arguments: list[str], *, path: Path = data, fault: str = "", ok: bool = True,
                       allow_zero: bool = False) -> dict[str, Any]:
                nonlocal last
                cmd = [sys.executable, "-c", _RUNNER, str(entry), fault,
                       "--data-file", str(path), "--json", *arguments]
                before = path.read_bytes() if fault == "observe-write" and path.is_file() else None
                result = subprocess.run(cmd, cwd=work, capture_output=True, text=True,
                                        encoding="utf-8", errors="replace", timeout=25,
                                        env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                last = {"cmd": f"python app.py --data-file <isolated> --json {' '.join(arguments)}",
                        "exit_code": result.returncode, "stdout": result.stdout[-2000:],
                        "stderr": result.stderr[-2000:]}
                if fault == "observe-write":
                    after = path.read_bytes() if path.is_file() else None
                    if before != after:
                        def brief(content: bytes | None) -> str:
                            return "文件不存在" if content is None else f"{len(content)} 字节：{content[:240]!r}"

                        last["write_observation"] = (
                            "损坏文件写盘观测（实际执行，未拦截写入）：\n"
                            f"写前原文件 {brief(before)}\n写后原文件 {brief(after)}\n"
                            "实际 os.replace 生产代码调用栈：\n" +
                            (result.stderr[-6000:] or "未观察到 os.replace 调用；原文件仍发生了变化。")
                        )
                need(result.returncode != 97, "本地程序尝试发起网络请求")
                need(result.returncode != 98, "故障注入未触达真实操作：" + result.stderr[-500:])
                try:
                    payload = json.loads(result.stdout.strip())
                except (ValueError, TypeError):
                    raise AssertionError("入口必须输出可解析的单个 JSON 结果：" + (result.stderr or result.stdout)[-1200:])
                need(isinstance(payload, dict), "CLI JSON 必须是对象")
                need(payload.get("ok") is ok, f"期望 ok={ok}，实际 {payload}")
                if ok:
                    need(result.returncode == 0, "成功结果必须以退出码 0 结束")
                else:
                    if not allow_zero:
                        need(result.returncode != 0, "业务变更失败必须以非 0 退出码结束")
                    need(isinstance(payload.get("message"), str) and bool(payload["message"].strip()),
                         "失败或取消必须包含非空用户提示 message")
                tasks = payload.get("tasks")
                need(isinstance(tasks, list), "JSON 缺少真实 tasks 列表")
                need(all(isinstance(t, dict) and type(t.get("id")) is int and t["id"] > 0
                         and isinstance(t.get("name"), str) and type(t.get("done")) is bool for t in tasks),
                     "任务必须包含稳定正整数 id、name 和布尔 done")
                need(len({t["id"] for t in tasks}) == len(tasks), "任务 ID 必须唯一")
                stats = payload.get("stats")
                need(isinstance(stats, dict) and type(stats.get("total")) is int
                     and type(stats.get("undone")) is int, "JSON 缺少全量 stats.total/undone 整数统计")
                return payload

            step = "missing-file-startup"
            empty = invoke(["list"])
            need(empty["tasks"] == [] and empty["stats"] == {"total": 0, "undone": 0}, "缺失文件应以空列表启动")
            passed("缺失文件正常启动；全部命令运行时禁止网络访问")

            step = "add-and-restart"
            first = invoke(["add", "验收任务甲"])
            need(len(first["tasks"]) == 1 and first["tasks"][0]["name"] == "验收任务甲"
                 and first["tasks"][0]["done"] is False, "仅凭名称添加任务失败")
            first_id = str(first["tasks"][0]["id"])
            second = invoke(["add", "验收任务乙"])
            baseline = second["tasks"]
            need([t["name"] for t in baseline] == ["验收任务甲", "验收任务乙"], "添加必须保持创建顺序")
            need(second["stats"] == {"total": 2, "undone": 2} and data.is_file(), "添加后必须立即写盘并更新统计")
            restored = invoke(["list", "--all"])
            need(restored["tasks"] == baseline, "新进程启动后任务或稳定 ID 未还原")
            passed("添加两条任务后新进程完整恢复名称、顺序和 ID")

            step = "name-validation"
            before = data.read_bytes()
            for invalid in ("   ", "名" * 101):
                rejected = invoke(["add", invalid], ok=False)
                need(rejected["tasks"] == baseline and data.read_bytes() == before, "非法名称不得改变任务或存储")
            passed("拒绝空白名称和超过 100 字符的名称，磁盘与内存保持不变")

            step = "toggle-filter-and-stats"
            changed = invoke(["toggle", first_id])
            need(changed["tasks"][0]["done"] is True and [t["name"] for t in changed["tasks"]]
                 == ["验收任务甲", "验收任务乙"], "勾选必须双向可变且保留名称和顺序")
            filtered = invoke(["list"])
            need([t["name"] for t in filtered["tasks"]] == ["验收任务乙"]
                 and filtered["stats"] == {"total": 2, "undone": 1}, "默认只看未完成，统计必须与筛选解耦")
            all_tasks = invoke(["list", "--all"])
            need(all_tasks["tasks"] == changed["tasks"], "切换全部视图或重启丢失完成状态")
            stats = invoke(["stats"])
            need(stats["stats"] == {"total": 2, "undone": 1}, "常驻全量统计不正确")
            toggled_back = invoke(["toggle", first_id])
            need(toggled_back["tasks"] == baseline, "取消勾选未恢复未完成状态")
            passed("双向勾选、视图切换、新进程恢复以及全量统计均符合规格")

            step = "delete-confirmation"
            before = data.read_bytes()
            cancelled = invoke(["delete", first_id], ok=False, allow_zero=True)
            need(cancelled["tasks"] == baseline and data.read_bytes() == before, "未确认删除不得改变任务")
            confirmed = invoke(["delete", first_id, "--confirm"])
            need([t["name"] for t in confirmed["tasks"]] == ["验收任务乙"]
                 and confirmed["stats"] == {"total": 1, "undone": 1}, "确认删除未生效或计数不一致")
            need(invoke(["list", "--all"])["tasks"] == confirmed["tasks"], "删除结果重启后未保留")
            passed("删除取消保护原状态，显式确认后删除并持久化")

            step = "atomic-write-rollback"
            stable = invoke(["list", "--all"])
            stable_id = str(stable["tasks"][0]["id"])
            before = data.read_bytes()
            for command in (["add", "应回滚的新增"], ["toggle", stable_id], ["delete", stable_id, "--confirm"]):
                failed = invoke(command, fault="write", ok=False)
                need(failed["tasks"] == stable["tasks"] and failed["stats"] == stable["stats"],
                     "写失败后返回的内存任务或统计未回滚")
                need(data.read_bytes() == before, "原子替换失败不应改变磁盘文件")
                need(invoke(["list", "--all"])["tasks"] == stable["tasks"], "写失败后重启状态不一致")
            passed("真实注入 os.replace 写失败，添加、勾选、删除三条路径全部回滚并提示")

            step = "corruption-preservation"
            damaged = root / "corrupt" / "tasks.json"
            damaged.parent.mkdir()
            raw = b'{"tasks": broken data'
            damaged.write_bytes(raw)
            previous_backup = damaged.with_name("tasks.json.corrupt.bak")
            previous_backup.write_bytes(b"previous backup must survive")

            def backup_files() -> dict[Path, bytes]:
                # Backup location and naming belong to the implementation;
                # nested directories are equally valid. Preserve every file
                # already present, rather than assuming one backup suffix.
                return {p.relative_to(damaged.parent): p.read_bytes()
                        for p in damaged.parent.rglob("*") if p.is_file() and p != damaged}

            def need_preserved(previous: dict[Path, bytes], current: dict[Path, bytes]) -> None:
                need(all(name in current and current[name] == content
                         for name, content in previous.items()), "不得覆盖或删除已有备份")

            existing_backups = backup_files()
            corrupt = invoke(["list"], path=damaged, ok=False, allow_zero=True)
            need(corrupt["tasks"] == [] and corrupt["stats"] == {"total": 0, "undone": 0}
                 and damaged.read_bytes() == raw, "损坏时必须降级为空、清零统计且保留原文件")
            backups = backup_files()
            need_preserved(existing_backups, backups)
            need(raw in backups.values(), "必须将损坏原内容复制到独立备份路径（允许子目录）")

            # A repeated read may reuse an identical existing backup. A newly
            # damaged file with different bytes must retain the earlier backup
            # and preserve the new original in a separate path as well.
            raw_second = b'{"tasks": a different broken file'
            damaged.write_bytes(raw_second)
            second = invoke(["list"], path=damaged, ok=False, allow_zero=True)
            need(second["tasks"] == [] and second["stats"] == {"total": 0, "undone": 0}
                 and damaged.read_bytes() == raw_second, "再次损坏时必须保留新的原文件并以空状态提示")
            updated_backups = backup_files()
            need_preserved(backups, updated_backups)
            need(any(name not in backups and content == raw_second
                     for name, content in updated_backups.items()),
                 "不同损坏内容必须保留到独立备份，不能覆盖旧备份")
            invoke(["add", "禁止覆盖损坏原文件"], path=damaged, fault="observe-write", ok=False)
            need(damaged.read_bytes() == raw_second, "损坏降级后不得将空集合或新增数据覆盖原文件")
            need_preserved(updated_backups, backup_files())
            passed("损坏原文保留，递归核实独立备份与旧备份字节不变，不同损坏内容不会覆盖旧备份")

            step = "backup-failure-startup"
            backup_failed = root / "backup-fails" / "tasks.json"
            backup_failed.parent.mkdir()
            backup_failed.write_bytes(raw)
            fallback = invoke(["list"], path=backup_failed, fault="backup", ok=False, allow_zero=True)
            need(fallback["tasks"] == [] and fallback["stats"] == {"total": 0, "undone": 0}
                 and backup_failed.read_bytes() == raw,
                 "备份失败仍应以空列表响应并保留损坏原文件")
            passed("注入备份复制失败仍返回可用空状态和错误提示，原文件保留")
    except (AssertionError, OSError, subprocess.TimeoutExpired, KeyError, IndexError, TypeError) as exc:
        failure_evidence = str(exc)
        if last.get("write_observation"):
            failure_evidence += "\n" + last["write_observation"]
        checks.append({"name": step, "passed": False, "exit_code": 1,
                       "evidence": failure_evidence, **{key: value for key, value in last.items() if key != "exit_code"}})

    ok = len(checks) == 8 and all(check["passed"] for check in checks)
    evidence = ("独立子进程实测添加、名称边界、双向勾选、视图与统计、删除确认、重启、损坏备份及三类写失败回滚；执行期间禁止网络"
                if ok else "；".join(f"{check['name']}：{check['evidence']}" for check in checks if not check["passed"]))
    return {"name": "business-acceptance", "passed": ok, "kind": "local-task-list",
            "status": "功能已完成" if ok else "功能未完成", "exit_code": 0 if ok else 1,
            "evidence": evidence, "checks": checks, "contract": "local-task-list-cli-v1"}
