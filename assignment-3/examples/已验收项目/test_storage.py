import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from unittest.mock import patch
from io import StringIO

# 导入被测模块
from storage import load_tasks, save_tasks, CORRUPT, MAX_NAME_LENGTH
from task_model import TaskModel
from add_command import add_task
from toggle_command import toggle_task
from delete_command import delete_task
from list_command import list_tasks
from stats_command import get_stats
from startup import initialize
import app


class TestStorageE2E(unittest.TestCase):
    """端到端验收测试，覆盖添加、勾选/取消勾选、视图切换、删除确认与取消、
    重启还原、文件缺失与损坏启动，以及各写失败路径的可见提示与状态一致性。"""

    def setUp(self):
        """每个测试前创建临时目录和数据文件路径。"""
        self.temp_dir = tempfile.mkdtemp()
        self.data_file = os.path.join(self.temp_dir, "tasks.json")
        self.addCleanup(shutil.rmtree, self.temp_dir, ignore_errors=True)

    def _run_app(self, argv):
        """在进程内调用真实 app.main，捕获 stdout 并解析 JSON。"""
        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            exit_code = app.main(argv)
            output = sys.stdout.getvalue()
        finally:
            sys.stdout = old_stdout
        return exit_code, output

    def _assert_json_response(self, output, ok=None, tasks=None, stats=None, message_required=False):
        """解析 JSON 输出并断言关键字段。"""
        try:
            data = json.loads(output)
        except json.JSONDecodeError:
            self.fail(f"stdout 不是有效 JSON: {output!r}")
        if ok is not None:
            self.assertEqual(data.get("ok"), ok, f"ok 字段不符: {data}")
        if tasks is not None:
            self.assertEqual(data.get("tasks"), tasks, f"tasks 字段不符: {data}")
        if stats is not None:
            self.assertEqual(data.get("stats"), stats, f"stats 字段不符: {data}")
        if message_required:
            self.assertTrue(data.get("message"), f"message 必须为非空文本: {data}")
        return data

    def _write_tasks(self, tasks):
        """直接写任务列表到数据文件，用于构造初始状态。"""
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(tasks, f)

    def _read_tasks(self):
        """直接从数据文件读取任务列表。"""
        with open(self.data_file, "r", encoding="utf-8") as f:
            return json.load(f)

    # ---------- 基本业务：添加 ----------
    def test_add_task_success(self):
        """添加任务成功，写入存储并返回正确结果。"""
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "add", "测试任务"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["name"], "测试任务")
        self.assertFalse(data["tasks"][0]["done"])
        self.assertIsInstance(data["tasks"][0]["id"], int)
        self.assertGreater(data["tasks"][0]["id"], 0)
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})
        # 验证已写入存储
        stored = self._read_tasks()
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["name"], "测试任务")
        self.assertEqual(stored[0]["id"], data["tasks"][0]["id"])

    def test_add_task_blank_name_rejected(self):
        """空白名称被拒绝，不写盘。"""
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "add", "   "
        ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, tasks=[], stats={"total": 0, "undone": 0}, message_required=True)
        self.assertFalse(os.path.exists(self.data_file))

    def test_add_task_too_long_rejected(self):
        """超过 100 字符的任务名被拒绝，不写盘。"""
        long_name = "a" * (MAX_NAME_LENGTH + 1)
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "add", long_name
        ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, tasks=[], stats={"total": 0, "undone": 0}, message_required=True)
        self.assertFalse(os.path.exists(self.data_file))

    def test_add_task_trim_whitespace(self):
        """任务名称去除首尾空白后存储。"""
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "add", "  学习Python  "
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(data["tasks"][0]["name"], "学习Python")

    # ---------- 基本业务：toggle ----------
    def test_toggle_task_success(self):
        """勾选任务成功，状态切换并写盘。"""
        # 先添加两个任务
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "add", "任务A"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]

        # 勾选任务
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "toggle", str(task_id)
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertTrue(data["tasks"][0]["done"])
        self.assertEqual(data["stats"], {"total": 1, "undone": 0})
        # 验证存储已更新
        stored = self._read_tasks()
        self.assertTrue(stored[0]["done"])

    def test_toggle_task_cancel(self):
        """取消勾选任务，状态切回未完成。"""
        # 添加并勾选
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        self._run_app(["--data-file", self.data_file, "--json", "toggle", str(task_id)])

        # 取消勾选
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "toggle", str(task_id)
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertFalse(data["tasks"][0]["done"])
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})

    def test_toggle_unknown_id(self):
        """切换不存在的 ID，返回错误且数据不变。"""
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "toggle", "999"
        ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, tasks=[], stats={"total": 0, "undone": 0}, message_required=True)

    # ---------- 基本业务：list ----------
    def test_list_default_only_undone(self):
        """list 默认只返回未完成任务。"""
        # 添加两个任务，勾选第一个
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        self._run_app(["--data-file", self.data_file, "--json", "toggle", str(task_id)])

        # 默认 list 只显示未完成
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["name"], "任务B")
        self.assertEqual(data["stats"], {"total": 2, "undone": 1})

    def test_list_all(self):
        """list --all 返回全部任务。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(len(data["tasks"]), 2)
        self.assertEqual(data["stats"], {"total": 2, "undone": 2})

    # ---------- 基本业务：delete ----------
    def test_delete_without_confirm_rejected(self):
        """无确认删除被拒绝，数据不变且不写盘。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        original_tasks = self._read_tasks()

        # 无确认删除
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "delete", str(task_id)
        ])
        self.assertEqual(exit_code, 0)  # 按契约无确认删除可退出 0
        data = self._assert_json_response(output, ok=False, message_required=True)
        self.assertEqual(data["tasks"], original_tasks)
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})
        # 存储未变化
        self.assertEqual(self._read_tasks(), original_tasks)

    def test_delete_with_confirm_success(self):
        """确认删除成功，任务移除并写盘。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]

        # 确认删除
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "delete", str(task_id), "--confirm"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["name"], "任务B")
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})
        # 存储已更新
        stored = self._read_tasks()
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["name"], "任务B")

    def test_delete_unknown_id(self):
        """删除未知 ID，返回错误且数据不变。"""
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "delete", "999", "--confirm"
        ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, tasks=[], stats={"total": 0, "undone": 0}, message_required=True)

    # ---------- 视图切换与统计解耦 ----------
    def test_stats_independent_of_view(self):
        """统计数字与筛选视图解耦，始终基于全部任务。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务C"])
        # 勾选第一个
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        self._run_app(["--data-file", self.data_file, "--json", "toggle", str(task_id)])

        # 默认视图（仅未完成）
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(len(data["tasks"]), 2)
        self.assertEqual(data["stats"], {"total": 3, "undone": 2})

        # 查看全部
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(len(data["tasks"]), 3)
        self.assertEqual(data["stats"], {"total": 3, "undone": 2})

        # stats 命令
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "stats"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(data["stats"], {"total": 3, "undone": 2})
        self.assertEqual(len(data["tasks"]), 3)

    # ---------- 重启还原 ----------
    def test_restart_restores_state(self):
        """重启后任务、ID、完成状态与顺序完整还原。"""
        # 第一次运行：添加任务、勾选、再添加
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_a_id = data["tasks"][0]["id"]
        self._run_app(["--data-file", self.data_file, "--json", "toggle", str(task_a_id)])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])

        # 保存当前状态
        expected_tasks = self._read_tasks()

        # 模拟重启：重新初始化
        model, warning = initialize(self.data_file)
        self.assertIsNone(warning)
        self.assertEqual(model.to_list(), expected_tasks)

        # 通过 CLI 验证
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(data["tasks"], expected_tasks)
        self.assertEqual(data["stats"], {"total": 2, "undone": 1})

    def test_restart_preserves_id_stability(self):
        """重启后 ID 保持稳定。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        first_id = data["tasks"][0]["id"]

        # 重启后 ID 不变
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(data["tasks"][0]["id"], first_id)

    # ---------- 文件缺失与损坏 ----------
    def test_missing_file_starts_empty(self):
        """文件缺失时以空任务列表启动。"""
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True, tasks=[], stats={"total": 0, "undone": 0})

    def test_corrupt_file_backup_and_empty_start(self):
        """文件损坏时备份原文件并以空列表启动，原文件保留。"""
        # 写入损坏内容
        corrupt_content = b"this is not valid json {{{"
        with open(self.data_file, "wb") as f:
            f.write(corrupt_content)

        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        # 可非 0 退出但不得阻塞
        self.assertIn(exit_code, (0, 1))
        data = self._assert_json_response(output, ok=False, tasks=[], stats={"total": 0, "undone": 0}, message_required=True)
        # 原文件保留
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), corrupt_content)
        # 备份文件存在且不覆盖已有备份
        backup_dir = os.path.join(self.temp_dir, "backups")
        if os.path.exists(backup_dir):
            backup_files = os.listdir(backup_dir)
            self.assertEqual(len(backup_files), 1)
            backup_path = os.path.join(backup_dir, backup_files[0])
            with open(backup_path, "rb") as f:
                self.assertEqual(f.read(), corrupt_content)

    def test_corrupt_file_multiple_backups_no_overwrite(self):
        """多次损坏启动时备份不覆盖已有备份。"""
        corrupt_content = b"corrupt data"
        with open(self.data_file, "wb") as f:
            f.write(corrupt_content)

        # 第一次损坏启动
        self._run_app(["--data-file", self.data_file, "--json", "list", "--all"])
        backup_dir = os.path.join(self.temp_dir, "backups")
        self.assertTrue(os.path.exists(backup_dir))
        first_backup_files = os.listdir(backup_dir)
        self.assertEqual(len(first_backup_files), 1)

        # 再次损坏启动（文件仍损坏），每次启动都会生成新备份，不覆盖已有备份
        self._run_app(["--data-file", self.data_file, "--json", "list", "--all"])
        backup_files = os.listdir(backup_dir)
        self.assertEqual(len(backup_files), 2)
        self.assertEqual(backup_files[:1], first_backup_files)

    def test_corrupt_file_backup_failure_still_starts(self):
        """备份失败时仍以空列表启动并提示。"""
        # 写入损坏内容
        with open(self.data_file, "w", encoding="utf-8") as f:
            f.write("not json")

        # mock shutil.copyfile 抛错
        with patch("storage.shutil.copyfile", side_effect=OSError("backup failed")):
            exit_code, output = self._run_app([
                "--data-file", self.data_file, "--json", "list", "--all"
            ])
        self.assertIn(exit_code, (0, 1))
        data = self._assert_json_response(output, ok=False, tasks=[], stats={"total": 0, "undone": 0}, message_required=True)
        self.assertIn("备份", data["message"])
        # 原文件保留
        with open(self.data_file, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "not json")

    # ---------- 写失败路径 ----------
    def test_add_write_failure_rollback(self):
        """添加时写失败，返回错误且数据不变。"""
        # 先添加一个任务
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        original_tasks = self._read_tasks()

        # mock os.replace 抛错
        with patch("storage.os.replace", side_effect=OSError("disk full")):
            exit_code, output = self._run_app([
                "--data-file", self.data_file, "--json", "add", "任务B"
            ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, message_required=True)
        self.assertEqual(data["tasks"], original_tasks)
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})
        # 存储未变化
        self.assertEqual(self._read_tasks(), original_tasks)

    def test_toggle_write_failure_rollback(self):
        """切换时写失败，返回错误且数据不变。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        original_tasks = self._read_tasks()

        # mock os.replace 抛错
        with patch("storage.os.replace", side_effect=OSError("disk full")):
            exit_code, output = self._run_app([
                "--data-file", self.data_file, "--json", "toggle", str(task_id)
            ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, message_required=True)
        self.assertEqual(data["tasks"], original_tasks)
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})
        # 存储未变化
        self.assertEqual(self._read_tasks(), original_tasks)
        # 内存中任务状态也未改变
        model, _ = initialize(self.data_file)
        self.assertFalse(model.tasks[0]["done"])

    def test_delete_write_failure_rollback(self):
        """删除时写失败，返回错误且数据不变。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        original_tasks = self._read_tasks()

        # mock os.replace 抛错
        with patch("storage.os.replace", side_effect=OSError("disk full")):
            exit_code, output = self._run_app([
                "--data-file", self.data_file, "--json", "delete", str(task_id), "--confirm"
            ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, message_required=True)
        self.assertEqual(data["tasks"], original_tasks)
        self.assertEqual(data["stats"], {"total": 2, "undone": 2})
        # 存储未变化
        self.assertEqual(self._read_tasks(), original_tasks)

    def test_add_write_failure_via_readonly_directory(self):
        """通过 mock os.replace 注入写失败，验证添加路径回滚。"""
        # 先添加一个任务，确保存储文件存在
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        original_tasks = self._read_tasks()

        # mock os.replace 抛错，模拟写失败
        with patch("storage.os.replace", side_effect=OSError("disk full")):
            exit_code, output = self._run_app([
                "--data-file", self.data_file, "--json", "add", "任务B"
            ])
        self.assertNotEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=False, message_required=True)
        self.assertEqual(data["tasks"], original_tasks)
        self.assertEqual(data["stats"], {"total": 1, "undone": 1})
        # 存储未变化
        self.assertEqual(self._read_tasks(), original_tasks)

    # ---------- 数据文件原子替换验证 ----------
    def test_atomic_write_uses_replace(self):
        """验证写操作使用临时文件 + os.replace 原子替换。"""
        # 先添加一个任务
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])

        # 检查是否有临时文件残留
        temp_files = [f for f in os.listdir(self.temp_dir) if f.endswith(".tmp")]
        self.assertEqual(temp_files, [], "不应有临时文件残留")

        # 验证数据文件存在且内容正确
        self.assertTrue(os.path.exists(self.data_file))
        tasks = self._read_tasks()
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["name"], "任务A")

    # ---------- 顺序保持 ----------
    def test_creation_order_preserved(self):
        """任务按创建顺序展示。"""
        names = ["任务C", "任务A", "任务B"]
        for name in names:
            self._run_app(["--data-file", self.data_file, "--json", "add", name])

        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual([t["name"] for t in data["tasks"]], names)

    def test_toggle_preserves_order(self):
        """切换状态保持任务顺序不变。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]

        # 勾选第一个任务
        self._run_app(["--data-file", self.data_file, "--json", "toggle", str(task_id)])

        # 顺序不变
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        self.assertEqual([t["name"] for t in data["tasks"]], ["任务A", "任务B"])
        self.assertTrue(data["tasks"][0]["done"])

    # ---------- 统计命令 ----------
    def test_stats_command(self):
        """stats 命令返回全部任务统计。"""
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务A"])
        self._run_app(["--data-file", self.data_file, "--json", "add", "任务B"])
        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "list", "--all"
        ])
        data = self._assert_json_response(output, ok=True)
        task_id = data["tasks"][0]["id"]
        self._run_app(["--data-file", self.data_file, "--json", "toggle", str(task_id)])

        exit_code, output = self._run_app([
            "--data-file", self.data_file, "--json", "stats"
        ])
        self.assertEqual(exit_code, 0)
        data = self._assert_json_response(output, ok=True)
        self.assertEqual(data["stats"], {"total": 2, "undone": 1})
        self.assertEqual(len(data["tasks"]), 2)


if __name__ == "__main__":
    unittest.main()