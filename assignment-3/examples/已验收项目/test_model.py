import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout
import io

from app import main
from storage import load_tasks, save_tasks, CORRUPT
from task_model import TaskModel
from add_command import add_task
from toggle_command import toggle_task
from delete_command import delete_task
from list_command import list_tasks
from stats_command import get_stats
from startup import initialize


class TestEndToEnd(unittest.TestCase):
    """端到端验收测试：覆盖添加、勾选/取消勾选、视图切换、删除确认与取消、重启还原、文件缺失与损坏启动，以及各写失败路径。"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_file = os.path.join(self.temp_dir.name, "tasks.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def _run_main(self, argv):
        """运行 app.main 并捕获 stdout 返回 JSON 结果。"""
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        output = buf.getvalue().strip()
        if not output:
            return code, {}
        try:
            result = json.loads(output)
        except json.JSONDecodeError:
            self.fail(f"stdout 不是有效 JSON: {output!r}")
        return code, result

    def _assert_common(self, result, ok, total, undone, message_nonempty=False):
        self.assertIn("ok", result)
        self.assertIn("tasks", result)
        self.assertIn("stats", result)
        self.assertIn("message", result)
        self.assertEqual(result["ok"], ok)
        self.assertEqual(result["stats"]["total"], total)
        self.assertEqual(result["stats"]["undone"], undone)
        if message_nonempty:
            self.assertTrue(result["message"], "message 必须是非空文本")
        # tasks 字段必须是列表
        self.assertIsInstance(result["tasks"], list)

    def _add_task(self, name):
        code, result = self._run_main(["--data-file", self.data_file, "--json", "add", name])
        self.assertEqual(code, 0, f"add 应返回 0，实际 {code}，result={result}")
        # 每次添加后 total/undone 基于当前全部任务计算，不能硬编码为 1
        total = result["stats"]["total"]
        undone = result["stats"]["undone"]
        self._assert_common(result, True, total, undone)
        return result["tasks"][-1]

    def test_add_task(self):
        """R1: 添加任务，追加到末尾，立即写入存储，清空输入框（CLI 中表现为命令返回）。"""
        task = self._add_task("  学习 Python  ")
        self.assertEqual(task["name"], "学习 Python")
        self.assertFalse(task["done"])
        self.assertIsInstance(task["id"], int)
        self.assertGreater(task["id"], 0)
        # 验证持久化
        tasks, warning = load_tasks(self.data_file)
        self.assertIsNone(warning)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["name"], "学习 Python")
        self.assertFalse(tasks[0]["done"])

    def test_add_rejects_blank_and_overlong(self):
        """空白名称或超过 100 字符时拒绝且不得写盘。"""
        # 空白
        code, result = self._run_main(["--data-file", self.data_file, "--json", "add", "   "])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 0, 0)
        # 超长
        long_name = "a" * 101
        code, result = self._run_main(["--data-file", self.data_file, "--json", "add", long_name])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 0, 0)
        # 存储文件未创建或为空
        if os.path.exists(self.data_file):
            tasks, warning = load_tasks(self.data_file)
            self.assertEqual(tasks, [])

    def test_toggle(self):
        """R2: 勾选/取消勾选双向切换，保持名称与顺序，立即写盘。"""
        task = self._add_task("任务A")
        task2 = self._add_task("任务B")
        # 勾选任务A
        code, result = self._run_main(["--data-file", self.data_file, "--json", "toggle", str(task["id"])])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 2, 1)
        toggled = [t for t in result["tasks"] if t["id"] == task["id"]][0]
        self.assertTrue(toggled["done"])
        self.assertEqual(toggled["name"], "任务A")
        # 顺序保持不变
        self.assertEqual([t["name"] for t in result["tasks"]], ["任务A", "任务B"])
        # 持久化
        tasks, _ = load_tasks(self.data_file)
        self.assertTrue(tasks[0]["done"])
        self.assertFalse(tasks[1]["done"])
        # 取消勾选
        code, result = self._run_main(["--data-file", self.data_file, "--json", "toggle", str(task["id"])])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 2, 2)
        toggled = [t for t in result["tasks"] if t["id"] == task["id"]][0]
        self.assertFalse(toggled["done"])

    def test_toggle_unknown_id(self):
        """未知 ID 返回 ok=false，数据不变。"""
        code, result = self._run_main(["--data-file", self.data_file, "--json", "toggle", "999"])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 0, 0)

    def test_list_and_view_switch(self):
        """R3: 视图切换（list 默认仅未完成，--all 查看全部），不改变数据与统计。"""
        task1 = self._add_task("任务1")
        task2 = self._add_task("任务2")
        # 完成 task1
        self._run_main(["--data-file", self.data_file, "--json", "toggle", str(task1["id"])])
        # 默认视图（仅未完成）
        code, result = self._run_main(["--data-file", self.data_file, "--json", "list"])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 2, 1)
        self.assertEqual([t["name"] for t in result["tasks"]], ["任务2"])
        # 查看全部
        code, result = self._run_main(["--data-file", self.data_file, "--json", "list", "--all"])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 2, 1)
        self.assertEqual([t["name"] for t in result["tasks"]], ["任务1", "任务2"])
        # 统计不受视图影响
        self.assertEqual(result["stats"]["total"], 2)
        self.assertEqual(result["stats"]["undone"], 1)

    def test_delete_requires_confirm(self):
        """R4: 删除必须确认；无确认时不删除、不写盘、不阻塞。"""
        task = self._add_task("待删除")
        # 无确认
        code, result = self._run_main(["--data-file", self.data_file, "--json", "delete", str(task["id"])])
        self.assertEqual(code, 0)  # 无确认删除可以退出 0
        self._assert_common(result, False, 1, 1)
        self.assertTrue("确认" in result["message"] or "取消" in result["message"], f"message 应提示确认/取消，实际: {result['message']}")
        # 数据未变
        tasks, _ = load_tasks(self.data_file)
        self.assertEqual(len(tasks), 1)
        # 有确认
        code, result = self._run_main(["--data-file", self.data_file, "--json", "delete", str(task["id"]), "--confirm"])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 0, 0)
        tasks, _ = load_tasks(self.data_file)
        self.assertEqual(tasks, [])

    def test_delete_cancel_keeps_data(self):
        """删除确认时取消（无 --confirm 即视为取消），任务保持原状。"""
        task = self._add_task("保留任务")
        code, result = self._run_main(["--data-file", self.data_file, "--json", "delete", str(task["id"])])
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["stats"]["total"], 1)
        self.assertEqual(result["stats"]["undone"], 1)
        # 存储未变
        tasks, _ = load_tasks(self.data_file)
        self.assertEqual(len(tasks), 1)

    def test_delete_unknown_id(self):
        """未知 ID 删除返回 ok=false，数据不变。"""
        task = self._add_task("任务")
        code, result = self._run_main(["--data-file", self.data_file, "--json", "delete", "12345", "--confirm"])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        tasks, _ = load_tasks(self.data_file)
        self.assertEqual(len(tasks), 1)

    def test_stats(self):
        """R5: 统计数字与筛选视图解耦，基于内存全部任务。"""
        t1 = self._add_task("任务1")
        t2 = self._add_task("任务2")
        t3 = self._add_task("任务3")
        # 完成两个
        self._run_main(["--data-file", self.data_file, "--json", "toggle", str(t1["id"])])
        self._run_main(["--data-file", self.data_file, "--json", "toggle", str(t2["id"])])
        code, result = self._run_main(["--data-file", self.data_file, "--json", "stats"])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 3, 1)
        self.assertEqual(result["stats"]["total"], 3)
        self.assertEqual(result["stats"]["undone"], 1)
        # stats 的 tasks 返回全部
        self.assertEqual(len(result["tasks"]), 3)

    def test_restart_restore(self):
        """R6: 重启后任务、ID、完成状态与顺序完整还原。"""
        t1 = self._add_task("任务甲")
        t2 = self._add_task("任务乙")
        t3 = self._add_task("任务丙")
        # 完成 t1 和 t3
        self._run_main(["--data-file", self.data_file, "--json", "toggle", str(t1["id"])])
        self._run_main(["--data-file", self.data_file, "--json", "toggle", str(t3["id"])])
        # 模拟重启：重新加载
        model, warning = initialize(self.data_file)
        self.assertIsNone(warning)
        self.assertEqual(model.stats(), {"total": 3, "undone": 1})
        tasks = model.list_all()
        self.assertEqual([t["name"] for t in tasks], ["任务甲", "任务乙", "任务丙"])
        self.assertEqual([t["done"] for t in tasks], [True, False, True])
        self.assertEqual([t["id"] for t in tasks], [t1["id"], t2["id"], t3["id"]])
        # 通过 CLI 再次验证
        code, result = self._run_main(["--data-file", self.data_file, "--json", "list", "--all"])
        self.assertEqual(code, 0)
        self.assertEqual(len(result["tasks"]), 3)
        self.assertEqual([t["name"] for t in result["tasks"]], ["任务甲", "任务乙", "任务丙"])
        self.assertEqual([t["done"] for t in result["tasks"]], [True, False, True])

    def test_missing_file_starts_empty(self):
        """R7: 文件缺失时以空任务列表启动，不报错。"""
        code, result = self._run_main(["--data-file", self.data_file, "--json", "list", "--all"])
        self.assertEqual(code, 0)
        self._assert_common(result, True, 0, 0)
        self.assertEqual(result["tasks"], [])

    def test_corrupt_file_backup_and_preserve(self):
        """R7: 内容损坏时提示用户、保留原文件、备份且不覆盖已有备份，仍可正常启动。"""
        # 写入损坏内容
        with open(self.data_file, "w", encoding="utf-8") as f:
            f.write("{invalid json!!!")
        # 备份目录：数据文件同目录下的 backups 子目录
        backup_dir = os.path.join(os.path.dirname(self.data_file), "backups")
        # 记录备份文件数量
        before_backups = set(os.listdir(backup_dir)) if os.path.isdir(backup_dir) else set()
        code, result = self._run_main(["--data-file", self.data_file, "--json", "list", "--all"])
        # 损坏时 list 仍返回 JSON，ok=false、message 非空、tasks=[]、stats=0
        self._assert_common(result, False, 0, 0, message_nonempty=True)
        self.assertEqual(result["tasks"], [])
        self.assertNotEqual(code, 0)
        # 原文件保留（字节未变）
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), b"{invalid json!!!")
        # 备份文件存在且不覆盖已有备份
        self.assertTrue(os.path.isdir(backup_dir), "备份目录应被创建")
        after_backups = set(os.listdir(backup_dir))
        new_files = after_backups - before_backups
        self.assertTrue(new_files, "应有备份文件生成")
        backup_file = os.path.join(backup_dir, list(new_files)[0])
        self.assertTrue(os.path.isfile(backup_file), "备份路径应为文件")
        with open(backup_file, "rb") as f:
            self.assertEqual(f.read(), b"{invalid json!!!")
        # 再次损坏启动：不覆盖已有备份
        with open(self.data_file, "w", encoding="utf-8") as f:
            f.write("{another corrupt")
        before_backups2 = set(os.listdir(backup_dir))
        code2, result2 = self._run_main(["--data-file", self.data_file, "--json", "list", "--all"])
        self.assertFalse(result2["ok"])
        after_backups2 = set(os.listdir(backup_dir))
        new_files2 = after_backups2 - before_backups2
        self.assertTrue(new_files2, "第二次损坏也应生成新的备份")
        # 原文件保留
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), b"{another corrupt")

    def test_write_failure_add_rollback(self):
        """写失败路径（添加）：注入 os.replace 抛错，ok=false、非 0 退出、状态与文件不变。"""
        # 先创建正常数据
        self._add_task("原始任务")
        original_content = open(self.data_file, "rb").read()
        original_tasks, _ = load_tasks(self.data_file)
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            code, result = self._run_main(["--data-file", self.data_file, "--json", "add", "新任务"])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["name"], "原始任务")
        # 文件未变
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)
        # 模型状态未变（通过重启验证）
        model, _ = initialize(self.data_file)
        self.assertEqual(model.stats(), {"total": 1, "undone": 1})

    def test_write_failure_toggle_rollback(self):
        """写失败路径（切换）：注入 os.replace 抛错，ok=false、状态与文件不变。"""
        task = self._add_task("任务")
        original_content = open(self.data_file, "rb").read()
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            code, result = self._run_main(["--data-file", self.data_file, "--json", "toggle", str(task["id"])])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        self.assertEqual(result["tasks"][0]["done"], False)
        # 文件未变
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)
        # 模型状态未变
        model, _ = initialize(self.data_file)
        self.assertEqual(model.list_all()[0]["done"], False)

    def test_write_failure_delete_rollback(self):
        """写失败路径（删除）：注入 os.replace 抛错，ok=false、任务保留、文件不变。"""
        task = self._add_task("任务")
        original_content = open(self.data_file, "rb").read()
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            code, result = self._run_main(["--data-file", self.data_file, "--json", "delete", str(task["id"]), "--confirm"])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        self.assertEqual(len(result["tasks"]), 1)
        # 文件未变
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)
        # 模型状态未变
        model, _ = initialize(self.data_file)
        self.assertEqual(model.stats(), {"total": 1, "undone": 1})

    def test_write_failure_add_via_save_tasks(self):
        """写失败路径（添加）：mock 存储层 save_tasks 抛错，验证回滚与提示。"""
        # 先创建正常数据
        self._add_task("原始任务")
        original_content = open(self.data_file, "rb").read()
        # add_command 通过 from storage import save_tasks 绑定引用，需 patch 其内部引用
        with mock.patch("add_command.save_tasks", side_effect=OSError("write denied")):
            code, result = self._run_main(["--data-file", self.data_file, "--json", "add", "新任务"])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["name"], "原始任务")
        self.assertIn("写入存储失败", result["message"])
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)

    def test_write_failure_toggle_via_save_tasks(self):
        """写失败路径（切换）：mock 存储层 save_tasks 抛错，验证回滚与提示。"""
        task = self._add_task("任务")
        original_content = open(self.data_file, "rb").read()
        # toggle_command 接收 storage 模块参数，app.py 传入 storage_module，patch storage.save_tasks 可生效
        with mock.patch("storage.save_tasks", side_effect=OSError("write denied")):
            code, result = self._run_main(["--data-file", self.data_file, "--json", "toggle", str(task["id"])])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        self.assertFalse(result["tasks"][0]["done"])
        self.assertTrue(result["message"])
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)

    def test_write_failure_delete_via_save_tasks(self):
        """写失败路径（删除）：mock 存储层 save_tasks 抛错，验证回滚与提示。"""
        task = self._add_task("任务")
        original_content = open(self.data_file, "rb").read()
        # delete_command 通过 from storage import save_tasks 绑定引用，需 patch 其内部引用
        with mock.patch("delete_command.save_tasks", side_effect=OSError("write denied")):
            code, result = self._run_main(["--data-file", self.data_file, "--json", "delete", str(task["id"]), "--confirm"])
        self.assertNotEqual(code, 0)
        self._assert_common(result, False, 1, 1)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["id"], task["id"])
        self.assertEqual(result["tasks"][0]["done"], False)
        self.assertIn("删除失败", result["message"])
        with open(self.data_file, "rb") as f:
            self.assertEqual(f.read(), original_content)


if __name__ == "__main__":
    unittest.main()