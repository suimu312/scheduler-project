import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from io import StringIO

# 导入真实业务模块
from app import main as app_main
from add_command import add_task
from delete_command import delete_task
from toggle_command import toggle_task
from list_command import list_tasks
from stats_command import get_stats
from startup import initialize
from storage import load_tasks, save_tasks, MAX_NAME_LENGTH, CORRUPT
from task_model import TaskModel


def run_cli(data_file, command_args):
    """运行真实 CLI 入口并返回 (退出码, 解析后的 JSON 输出)。"""
    argv = ["--data-file", data_file, "--json"] + command_args
    old_stdout = sys.stdout
    sys.stdout = StringIO()
    try:
        exit_code = app_main(argv)
        output = sys.stdout.getvalue()
    finally:
        sys.stdout = old_stdout
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        parsed = None
    return exit_code, parsed


class TestEndToEnd(unittest.TestCase):
    """端到端验收测试：覆盖添加、toggle、delete、list、stats、重启还原、文件缺失与损坏启动、写失败路径。"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.data_file = os.path.join(self.temp_dir.name, "tasks.json")

    def test_add_toggle_delete_list_stats_restart_restore(self):
        """完整流程：添加任务、toggle、删除确认、list/stats、重启还原。"""
        # 添加任务
        exit_code, result = run_cli(self.data_file, ["add", "学习 Python"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["name"], "学习 Python")
        self.assertFalse(result["tasks"][0]["done"])
        self.assertEqual(result["stats"], {"total": 1, "undone": 1})

        # 再添加一个
        exit_code, result = run_cli(self.data_file, ["add", "学习 unittest"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["tasks"]), 2)
        self.assertEqual(result["stats"], {"total": 2, "undone": 2})

        # 默认 list 只显示未完成
        exit_code, result = run_cli(self.data_file, ["list"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["tasks"]), 2)
        self.assertEqual(result["stats"], {"total": 2, "undone": 2})

        # list --all 显示全部
        exit_code, result = run_cli(self.data_file, ["list", "--all"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(result["tasks"]), 2)

        # toggle 第一个任务为完成
        first_id = result["tasks"][0]["id"]
        exit_code, result = run_cli(self.data_file, ["toggle", str(first_id)])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertTrue(result["tasks"][0]["done"])
        self.assertEqual(result["stats"], {"total": 2, "undone": 1})

        # 默认 list 只显示未完成，已完成的不在列表中
        exit_code, result = run_cli(self.data_file, ["list"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["name"], "学习 unittest")

        # list --all 能看到已完成任务
        exit_code, result = run_cli(self.data_file, ["list", "--all"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(result["tasks"]), 2)
        self.assertTrue(result["tasks"][0]["done"])

        # stats 与视图无关，始终按全部任务计算
        exit_code, result = run_cli(self.data_file, ["stats"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(result["stats"], {"total": 2, "undone": 1})

        # toggle 回未完成
        exit_code, result = run_cli(self.data_file, ["toggle", str(first_id)])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertFalse(result["tasks"][0]["done"])
        self.assertEqual(result["stats"], {"total": 2, "undone": 2})

        # 无确认删除：不删除、不写盘、不阻塞
        exit_code, result = run_cli(self.data_file, ["delete", str(first_id)])
        self.assertEqual(exit_code, 0)
        self.assertFalse(result["ok"])
        self.assertIn("确认", result["message"])
        self.assertEqual(len(result["tasks"]), 2)
        self.assertEqual(result["stats"], {"total": 2, "undone": 2})

        # 确认删除
        exit_code, result = run_cli(self.data_file, ["delete", str(first_id), "--confirm"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["stats"], {"total": 1, "undone": 1})

        # 重启还原：重新初始化模型，任务、ID、完成状态与顺序完整还原
        model, warning = initialize(self.data_file)
        self.assertIsNone(warning)
        self.assertEqual(len(model.tasks), 1)
        self.assertEqual(model.tasks[0]["name"], "学习 unittest")
        self.assertEqual(model.tasks[0]["id"], result["tasks"][0]["id"])
        self.assertFalse(model.tasks[0]["done"])

    def test_delete_unknown_id_no_change(self):
        """未知 ID 删除：返回 ok=false、明确错误、数据不变。"""
        # 先添加一个任务
        exit_code, result = run_cli(self.data_file, ["add", "任务A"])
        self.assertEqual(exit_code, 0)
        task_id = result["tasks"][0]["id"]

        exit_code, result = run_cli(self.data_file, ["delete", "99999", "--confirm"])
        self.assertNotEqual(exit_code, 0)
        self.assertFalse(result["ok"])
        self.assertIn("不存在", result["message"])
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["id"], task_id)
        self.assertEqual(result["stats"], {"total": 1, "undone": 1})

        # 数据文件未被修改
        model, warning = initialize(self.data_file)
        self.assertEqual(len(model.tasks), 1)
        self.assertEqual(model.tasks[0]["id"], task_id)

    def test_toggle_unknown_id_no_change(self):
        """未知 ID toggle：返回 ok=false、明确错误、数据不变。"""
        exit_code, result = run_cli(self.data_file, ["add", "任务B"])
        self.assertEqual(exit_code, 0)
        task_id = result["tasks"][0]["id"]

        exit_code, result = run_cli(self.data_file, ["toggle", "99999"])
        self.assertNotEqual(exit_code, 0)
        self.assertFalse(result["ok"])
        self.assertIn("不存在", result["message"])
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["id"], task_id)
        self.assertEqual(result["stats"], {"total": 1, "undone": 1})

    def test_add_blank_and_too_long_name_rejected(self):
        """空白名称与超长名称被拒绝，且不写盘。"""
        # 空白名称
        exit_code, result = run_cli(self.data_file, ["add", "   "])
        self.assertNotEqual(exit_code, 0)
        self.assertFalse(result["ok"])
        self.assertIn("不能为空", result["message"])
        self.assertEqual(result["tasks"], [])
        self.assertEqual(result["stats"], {"total": 0, "undone": 0})

        # 超长名称（101 字符）
        long_name = "a" * (MAX_NAME_LENGTH + 1)
        exit_code, result = run_cli(self.data_file, ["add", long_name])
        self.assertNotEqual(exit_code, 0)
        self.assertFalse(result["ok"])
        self.assertIn("100", result["message"])
        self.assertEqual(result["tasks"], [])
        self.assertEqual(result["stats"], {"total": 0, "undone": 0})

        # 数据文件未被创建
        self.assertFalse(os.path.exists(self.data_file))

    def test_file_missing_starts_empty(self):
        """文件缺失时以空集合启动，list 返回空任务。"""
        exit_code, result = run_cli(self.data_file, ["list"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(result["tasks"], [])
        self.assertEqual(result["stats"], {"total": 0, "undone": 0})

        # 文件缺失时 initialize 返回空模型且无警告
        model, warning = initialize(self.data_file)
        self.assertIsNone(warning)
        self.assertEqual(model.tasks, [])

    def test_corrupt_file_backup_and_start_empty(self):
        """内容损坏时：备份原文件、提示、以空列表启动、保留原文件字节。"""
        # 写入损坏内容
        original_content = b"\xff\xfe corrupted data \x00\x01"
        with open(self.data_file, "wb") as f:
            f.write(original_content)

        exit_code, result = run_cli(self.data_file, ["list"])
        # 损坏时 list 仍返回 JSON，ok=false，message 非空，tasks=[]，stats 为 0
        self.assertFalse(result["ok"])
        self.assertIn("损坏", result["message"])
        self.assertEqual(result["tasks"], [])
        self.assertEqual(result["stats"], {"total": 0, "undone": 0})

        # 原文件字节保留
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)

        # 备份文件存在且内容一致
        backup_dir = os.path.join(self.temp_dir.name, "backups")
        backup_files = [f for f in os.listdir(backup_dir) if f.startswith("tasks.corrupt.")]
        self.assertTrue(backup_files)
        backup_path = os.path.join(backup_dir, backup_files[0])
        with open(backup_path, "rb") as f:
            self.assertEqual(f.read(), original_content)

        # 重启后模型为空但有损坏警告
        model, warning = initialize(self.data_file)
        self.assertIsNotNone(warning)
        self.assertIn("损坏", warning)
        self.assertEqual(model.tasks, [])

    def test_corrupt_file_backup_failure_still_starts(self):
        """备份失败时仍以空列表启动并提示，不写入原路径。"""
        original_content = b"corrupt-bytes-\x01\x02"
        with open(self.data_file, "wb") as f:
            f.write(original_content)

        # 模拟 shutil.copyfile 失败
        with mock.patch("storage.shutil.copyfile", side_effect=OSError("backup failed")):
            model, warning = initialize(self.data_file)
            self.assertIsNotNone(warning)
            self.assertIn("备份原文件失败", warning)
            self.assertEqual(model.tasks, [])

        # 原文件字节保留
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)

    def test_write_failure_add_rollback_and_message(self):
        """添加写失败：ok=false、非 0 退出、tasks/stats 保持原样、原文件不变。"""
        # 先正常添加一个任务
        exit_code, result = run_cli(self.data_file, ["add", "已有任务"])
        self.assertEqual(exit_code, 0)
        original_tasks = result["tasks"]
        original_stats = result["stats"]
        with open(self.data_file, "rb") as f:
            original_bytes = f.read()

        # 模拟 os.replace 失败
        with mock.patch("storage.os.replace", side_effect=OSError("disk full")):
            exit_code, result = run_cli(self.data_file, ["add", "新任务"])
            self.assertNotEqual(exit_code, 0)
            self.assertFalse(result["ok"])
            self.assertIn("写", result["message"])
            self.assertEqual(result["tasks"], original_tasks)
            self.assertEqual(result["stats"], original_stats)

        # 原文件未被修改
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_bytes)

        # 重启后没有新任务
        model, warning = initialize(self.data_file)
        self.assertEqual(len(model.tasks), 1)
        self.assertEqual(model.tasks[0]["name"], "已有任务")

    def test_write_failure_toggle_rollback_and_message(self):
        """切换写失败：ok=false、非 0 退出、tasks/stats 保持原样、原文件不变。"""
        # 先正常添加一个任务
        exit_code, result = run_cli(self.data_file, ["add", "任务C"])
        self.assertEqual(exit_code, 0)
        task_id = result["tasks"][0]["id"]
        original_tasks = result["tasks"]
        original_stats = result["stats"]
        with open(self.data_file, "rb") as f:
            original_bytes = f.read()

        # 模拟 os.replace 失败
        with mock.patch("storage.os.replace", side_effect=OSError("permission denied")):
            exit_code, result = run_cli(self.data_file, ["toggle", str(task_id)])
            self.assertNotEqual(exit_code, 0)
            self.assertFalse(result["ok"])
            self.assertIn("写", result["message"])
            self.assertEqual(result["tasks"], original_tasks)
            self.assertEqual(result["stats"], original_stats)

        # 原文件未被修改
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_bytes)

        # 重启后状态未变
        model, warning = initialize(self.data_file)
        self.assertEqual(len(model.tasks), 1)
        self.assertFalse(model.tasks[0]["done"])

    def test_write_failure_delete_rollback_and_message(self):
        """删除写失败：ok=false、非 0 退出、tasks/stats 保持原样、原文件不变。"""
        # 先正常添加两个任务
        run_cli(self.data_file, ["add", "任务D"])
        exit_code, result = run_cli(self.data_file, ["add", "任务E"])
        self.assertEqual(exit_code, 0)
        task_id = result["tasks"][1]["id"]
        original_tasks = result["tasks"]
        original_stats = result["stats"]
        with open(self.data_file, "rb") as f:
            original_bytes = f.read()

        # 模拟 os.replace 失败
        with mock.patch("storage.os.replace", side_effect=OSError("read-only filesystem")):
            exit_code, result = run_cli(self.data_file, ["delete", str(task_id), "--confirm"])
            self.assertNotEqual(exit_code, 0)
            self.assertFalse(result["ok"])
            self.assertIn("写", result["message"])
            self.assertEqual(result["tasks"], original_tasks)
            self.assertEqual(result["stats"], original_stats)

        # 原文件未被修改
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_bytes)

        # 重启后两个任务都在
        model, warning = initialize(self.data_file)
        self.assertEqual(len(model.tasks), 2)

    def test_id_stable_and_positive_integer(self):
        """ID 必须为唯一正整数并持久化，重启后稳定。"""
        run_cli(self.data_file, ["add", "任务1"])
        exit_code, result = run_cli(self.data_file, ["add", "任务2"])
        self.assertEqual(exit_code, 0)
        ids = [t["id"] for t in result["tasks"]]
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(set(ids)), 2)
        self.assertTrue(all(isinstance(i, int) and i > 0 for i in ids))

        # 重启后 ID 稳定
        model, warning = initialize(self.data_file)
        model_ids = [t["id"] for t in model.tasks]
        self.assertEqual(model_ids, ids)

    def test_add_trims_whitespace(self):
        """添加任务时去除首尾空白。"""
        exit_code, result = run_cli(self.data_file, ["add", "  学习 pytest  "])
        self.assertEqual(exit_code, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(result["tasks"][0]["name"], "学习 pytest")

    def test_stdout_only_json_no_extra_output(self):
        """--json 模式 stdout 必须且只能输出一个 JSON 对象。"""
        argv = ["--data-file", self.data_file, "--json", "list"]
        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            exit_code = app_main(argv)
            output = sys.stdout.getvalue()
        finally:
            sys.stdout = old_stdout
        self.assertEqual(exit_code, 0)
        # 输出必须是合法 JSON 且没有额外内容
        parsed = json.loads(output)
        self.assertIn("ok", parsed)
        self.assertIn("tasks", parsed)
        self.assertIn("stats", parsed)
        self.assertIn("message", parsed)

    def test_help_no_wait(self):
        """--help 不等待输入，直接返回。"""
        argv = ["--help"]
        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            with self.assertRaises(SystemExit) as cm:
                app_main(argv)
            exit_code = cm.exception.code
            output = sys.stdout.getvalue()
        finally:
            sys.stdout = old_stdout
        self.assertEqual(exit_code, 0)
        self.assertIn("usage", output.lower())


if __name__ == "__main__":
    unittest.main()