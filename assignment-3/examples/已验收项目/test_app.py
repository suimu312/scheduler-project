import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from io import StringIO

# 引入真实业务模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app
import add_command
import toggle_command
import delete_command
import list_command
import stats_command
import startup
import storage
from task_model import TaskModel


class TestEndToEnd(unittest.TestCase):
    """端到端验收测试：覆盖添加、toggle、delete、list、stats、重启还原、文件缺失与损坏启动，以及写失败路径。"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_file = os.path.join(self.temp_dir.name, 'tasks.json')

    def tearDown(self):
        self.temp_dir.cleanup()

    def _run_cli(self, *args):
        """运行真实 app.main，捕获 stdout 并解析 JSON。"""
        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            exit_code = app.main(list(args))
            output = sys.stdout.getvalue()
        finally:
            sys.stdout = old_stdout
        return exit_code, json.loads(output)

    def _run_cli_subprocess(self, *args):
        """通过 subprocess 运行 app.py，验证真实进程行为。"""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        cmd = [sys.executable, os.path.join(base_dir, 'app.py')] + list(args)
        result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=base_dir)
        return result.returncode, json.loads(result.stdout)

    def test_add_task_and_list(self):
        """R1: 添加任务后列表可见，统计正确。"""
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'add', '学习Python')
        self.assertEqual(code, 0)
        self.assertTrue(resp['ok'])
        self.assertEqual(resp['stats']['total'], 1)
        self.assertEqual(resp['stats']['undone'], 1)
        self.assertEqual(resp['tasks'][0]['name'], '学习Python')
        self.assertFalse(resp['tasks'][0]['done'])

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list')
        self.assertEqual(code, 0)
        self.assertEqual(len(resp['tasks']), 1)

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        self.assertEqual(code, 0)
        self.assertEqual(len(resp['tasks']), 1)
        self.assertEqual(resp['stats']['total'], 1)
        self.assertEqual(resp['stats']['undone'], 1)

    def test_add_blank_name_rejected(self):
        """空白名称拒绝且不写盘。"""
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'add', '   ')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        self.assertEqual(len(resp['tasks']), 0)

    def test_add_name_too_long_rejected(self):
        """超过100字符的名称拒绝且不写盘。"""
        long_name = 'x' * 101
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'add', long_name)
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        self.assertEqual(len(resp['tasks']), 0)

    def test_toggle_task(self):
        """R2: 勾选/取消勾选双向切换。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'add', '任务B')
        task_id = resp['tasks'][0]['id']

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'toggle', str(task_id))
        self.assertEqual(code, 0)
        self.assertTrue(resp['ok'])
        toggled = [t for t in resp['tasks'] if t['id'] == task_id][0]
        self.assertTrue(toggled['done'])
        self.assertEqual(resp['stats']['undone'], 1)

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'toggle', str(task_id))
        self.assertTrue(resp['ok'])
        toggled = [t for t in resp['tasks'] if t['id'] == task_id][0]
        self.assertFalse(toggled['done'])
        self.assertEqual(resp['stats']['undone'], 2)

    def test_toggle_unknown_id(self):
        """未知 id 切换失败，数据不变。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'toggle', '999')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(resp['stats']['total'], 1)

    def test_delete_without_confirm_no_delete(self):
        """R4: 无确认删除不删除、不写盘。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'delete', '1')
        self.assertEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(len(resp['tasks']), 1)

        # 确认文件未被修改
        with open(self.data_file, 'r') as f:
            data = json.load(f)
        self.assertEqual(len(data), 1)

    def test_delete_with_confirm(self):
        """确认删除后任务消失。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'delete', '1', '--confirm')
        self.assertEqual(code, 0)
        self.assertTrue(resp['ok'])
        self.assertEqual(len(resp['tasks']), 0)
        self.assertEqual(resp['stats']['total'], 0)

    def test_delete_unknown_id(self):
        """未知 id 删除失败。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'delete', '999', '--confirm')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(len(resp['tasks']), 1)

    def test_stats_always_all_tasks(self):
        """R5: 统计与视图解耦。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务B')
        self._run_cli('--data-file', self.data_file, '--json', 'toggle', '1')

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list')
        self.assertEqual(len(resp['tasks']), 1)  # 仅未完成
        self.assertEqual(resp['stats']['total'], 2)  # 统计仍是全部
        self.assertEqual(resp['stats']['undone'], 1)

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'stats')
        self.assertEqual(len(resp['tasks']), 2)
        self.assertEqual(resp['stats']['total'], 2)
        self.assertEqual(resp['stats']['undone'], 1)

    def test_restart_reload(self):
        """R6: 重启后任务、ID、状态、顺序完整还原。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务B')
        self._run_cli('--data-file', self.data_file, '--json', 'toggle', '1')

        # 重新启动（新进程）
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        self.assertEqual(code, 0)
        self.assertEqual(len(resp['tasks']), 2)
        self.assertEqual(resp['tasks'][0]['id'], 1)
        self.assertEqual(resp['tasks'][1]['id'], 2)
        self.assertTrue(resp['tasks'][0]['done'])
        self.assertFalse(resp['tasks'][1]['done'])
        self.assertEqual(resp['stats']['total'], 2)
        self.assertEqual(resp['stats']['undone'], 1)

    def test_missing_file_starts_empty(self):
        """R7: 文件缺失时以空列表启动。"""
        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        self.assertEqual(code, 0)
        self.assertTrue(resp['ok'])
        self.assertEqual(resp['tasks'], [])
        self.assertEqual(resp['stats']['total'], 0)
        self.assertEqual(resp['stats']['undone'], 0)

    def test_corrupt_file_backup_and_warning(self):
        """R7: 内容损坏时提示、备份原文件、以空列表启动。"""
        with open(self.data_file, 'w') as f:
            f.write('{invalid json')

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(resp['tasks'], [])
        self.assertEqual(resp['stats']['total'], 0)
        self.assertEqual(resp['stats']['undone'], 0)

        # 原文件保留
        with open(self.data_file, 'r') as f:
            content = f.read()
        self.assertEqual(content, '{invalid json')

        # 备份文件存在（storage 备份到 backups 子目录，命名不固定，递归检查真实备份文件）
        backup_dir = os.path.join(os.path.dirname(self.data_file), 'backups')
        self.assertTrue(os.path.isdir(backup_dir))
        backup_files = []
        for root, dirs, files in os.walk(backup_dir):
            for f in files:
                backup_files.append(os.path.join(root, f))
        self.assertGreaterEqual(len(backup_files), 1)
        # 验证备份文件字节与原文件一致
        with open(self.data_file, 'rb') as f:
            original_bytes = f.read()
        for backup_path in backup_files:
            with open(backup_path, 'rb') as f:
                self.assertEqual(f.read(), original_bytes, f"备份文件 {backup_path} 内容与原文件不一致")

    def test_write_failure_add_rollback(self):
        """写失败路径：添加失败时回滚并提示。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        with open(self.data_file, 'r') as f:
            original = f.read()

        with mock.patch('storage.os.replace', side_effect=OSError('disk full')):
            code, resp = self._run_cli('--data-file', self.data_file, '--json', 'add', '任务B')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(resp['stats']['total'], 1)

        # 文件未被修改
        with open(self.data_file, 'r') as f:
            self.assertEqual(f.read(), original)

    def test_write_failure_toggle_rollback(self):
        """写失败路径：切换失败时回滚并提示。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        with open(self.data_file, 'r') as f:
            original = f.read()

        with mock.patch('storage.os.replace', side_effect=OSError('disk full')):
            code, resp = self._run_cli('--data-file', self.data_file, '--json', 'toggle', '1')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(resp['stats']['total'], 1)
        self.assertEqual(resp['stats']['undone'], 1)

        # 文件未被修改
        with open(self.data_file, 'r') as f:
            self.assertEqual(f.read(), original)

    def test_write_failure_delete_rollback(self):
        """写失败路径：删除失败时回滚并提示。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        with open(self.data_file, 'r') as f:
            original = f.read()

        with mock.patch('storage.os.replace', side_effect=OSError('disk full')):
            code, resp = self._run_cli('--data-file', self.data_file, '--json', 'delete', '1', '--confirm')
        self.assertNotEqual(code, 0)
        self.assertFalse(resp['ok'])
        self.assertNotEqual(resp['message'], '')
        self.assertEqual(resp['stats']['total'], 1)

        # 文件未被修改
        with open(self.data_file, 'r') as f:
            self.assertEqual(f.read(), original)

    def test_subprocess_real_execution(self):
        """通过 subprocess 验证真实进程执行。"""
        code, resp = self._run_cli_subprocess('--data-file', self.data_file, '--json', 'add', '子进程任务')
        self.assertEqual(code, 0)
        self.assertTrue(resp['ok'])
        self.assertEqual(resp['stats']['total'], 1)

        code, resp = self._run_cli_subprocess('--data-file', self.data_file, '--json', 'list')
        self.assertEqual(code, 0)
        self.assertEqual(len(resp['tasks']), 1)
        self.assertEqual(resp['tasks'][0]['name'], '子进程任务')

    def test_id_stable_and_incremental(self):
        """ID 为正整数且持久化稳定。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务B')

        with open(self.data_file, 'r') as f:
            data = json.load(f)
        ids = [t['id'] for t in data]
        self.assertEqual(ids, [1, 2])
        self.assertTrue(all(isinstance(i, int) and i > 0 for i in ids))

    def test_order_preserved(self):
        """创建顺序保持。"""
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务A')
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务B')
        self._run_cli('--data-file', self.data_file, '--json', 'add', '任务C')

        code, resp = self._run_cli('--data-file', self.data_file, '--json', 'list', '--all')
        names = [t['name'] for t in resp['tasks']]
        self.assertEqual(names, ['任务A', '任务B', '任务C'])


if __name__ == '__main__':
    unittest.main()