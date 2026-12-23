"""The black-box adapter must reject broken delivery behavior, not trust tests."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/assignment-2/src"))
from tasklist_acceptance import check_local_task_list
from rework import _PYTHON_FRAME


CLI = r'''
import argparse, json, os, pathlib, shutil, tempfile, uuid

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-file', required=True)
    parser.add_argument('--json', action='store_true')
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('stats')
    listing = subs.add_parser('list'); listing.add_argument('--all', action='store_true')
    add = subs.add_parser('add'); add.add_argument('name')
    toggle = subs.add_parser('toggle'); toggle.add_argument('id', type=int)
    delete = subs.add_parser('delete'); delete.add_argument('id', type=int); delete.add_argument('--confirm', action='store_true')
    args = parser.parse_args()
    path = pathlib.Path(args.data_file)
    tasks, message, healthy = [], '', True
    if path.exists():
        try:
            tasks = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(tasks, list): raise ValueError('bad data')
        except Exception as exc:
            healthy = False; tasks = []; message = '损坏文件已保留: ' + str(exc)
            try:
                backup = path.with_name(path.name + '.' + uuid.uuid4().hex + '.bak')
                shutil.copyfile(path, backup)
            except OSError as backup_error:
                message += '；备份失败: ' + str(backup_error)
    baseline = [dict(t) for t in tasks]
    ok = healthy
    changed = False
    if healthy:
        try:
            if args.command == 'add':
                name = args.name.strip()
                if not name or len(name) > 100: raise ValueError('任务名称为空或超过100字符')
                tasks.append({'id': max([t['id'] for t in tasks] or [0])+1, 'name': name, 'done': False})
                changed = True
            elif args.command == 'toggle':
                task = next(t for t in tasks if t['id'] == args.id)
                task['done'] = not task['done']; changed = True
            elif args.command == 'delete':
                if not args.confirm: raise ValueError('取消：需要确认')
                tasks = [t for t in tasks if t['id'] != args.id]; changed = True
            if changed:
                path.parent.mkdir(parents=True, exist_ok=True)
                descriptor, temp = tempfile.mkstemp(dir=path.parent)
                try:
                    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                        json.dump(tasks, stream, ensure_ascii=False)
                    os.replace(temp, path)
                finally:
                    if os.path.exists(temp): os.unlink(temp)
        except Exception as exc:
            tasks = baseline; ok = False; message = str(exc)
    stats = {'total': len(tasks), 'undone': sum(not t['done'] for t in tasks)}
    visible = tasks
    if args.command == 'list' and not args.all:
        visible = [t for t in tasks if not t['done']]
    print(json.dumps({'ok': ok, 'tasks': visible, 'stats': stats, 'message': message}, ensure_ascii=False))
    return 0 if ok else 1

if __name__ == '__main__':
    raise SystemExit(main())
'''


class TaskListAcceptanceTest(unittest.TestCase):
    def check(self, source):
        with tempfile.TemporaryDirectory(prefix="tasklist-adapter-regression-") as temporary:
            project = Path(temporary)
            (project / "app.py").write_text(source, encoding="utf-8")
            return check_local_task_list(project)

    def test_actual_cli_passes_all_independent_scenarios(self):
        report = self.check(CLI)
        self.assertTrue(report["passed"], report)
        self.assertEqual(len(report["checks"]), 8)

    def test_copy2_backup_is_exercised_on_windows(self):
        report = self.check(CLI.replace("shutil.copyfile(path, backup)", "shutil.copy2(path, backup)"))
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["checks"][-1]["name"], "backup-failure-startup")

    def test_backup_in_nested_directory_is_valid(self):
        source = CLI.replace(
            "backup = path.with_name(path.name + '.' + uuid.uuid4().hex + '.bak')",
            "backup_dir = path.parent / 'archives' / 'retained'\n"
            "                backup_dir.mkdir(parents=True, exist_ok=True)\n"
            "                backup = backup_dir / (path.name + '.' + uuid.uuid4().hex + '.bak')",
        )
        report = self.check(source)
        self.assertTrue(report["passed"], report)

    def test_new_corruption_cannot_overwrite_existing_backup(self):
        source = CLI.replace(
            "path.with_name(path.name + '.' + uuid.uuid4().hex + '.bak')",
            "path.with_name(path.name + '.fixed.bak')",
        )
        report = self.check(source)
        self.assertFalse(report["passed"], report)
        self.assertEqual(report["checks"][-1]["name"], "corruption-preservation")
        self.assertIn("已有备份", report["evidence"])

    def test_corrupt_add_reports_actual_write_stack_and_disk_bytes(self):
        # This application claims failure and an empty in-memory result only
        # after running its mutation: JSON output cannot hide the disk write.
        source = CLI.replace("    if healthy:\n", "    if healthy or args.command == 'add':\n")
        source = source.replace(
            "    stats = {'total': len(tasks)",
            "    if not healthy: tasks = []\n    stats = {'total': len(tasks)",
        )
        report = self.check(source)
        self.assertFalse(report["passed"], report)
        self.assertEqual(report["checks"][-1]["name"], "corruption-preservation")
        evidence = report["evidence"]
        for text in ("不得将空集合或新增数据覆盖原文件", "写前原文件", "写后原文件",
                     'a different broken file', '[observed os.replace]', 'WRITE-CALL', 'app.py',
                     'in main', 'os.replace(temp, path)'):
            self.assertIn(text, evidence, evidence)
        self.assertIn('"tasks": []', report["checks"][-1]["stdout"])
        self.assertIn("实际执行，未拦截写入", evidence)
        self.assertFalse(_PYTHON_FRAME.search(evidence),
                         "a successful observed write must not masquerade as an exception frame")

    def test_broken_toggle_is_rejected(self):
        report = self.check(CLI.replace("task['done'] = not task['done']", "task['done'] = task['done']"))
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"][-1]["name"], "toggle-filter-and-stats")

    def test_wrong_name_limit_is_rejected(self):
        report = self.check(CLI.replace("len(name) > 100", "len(name) > 200"))
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"][-1]["name"], "name-validation")

    def test_delete_without_confirmation_is_rejected(self):
        report = self.check(CLI.replace("if not args.confirm:", "if False:"))
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"][-1]["name"], "delete-confirmation")

    def test_failure_must_return_nonzero_exit_code(self):
        report = self.check(CLI.replace("return 0 if ok else 1", "return 0"))
        self.assertFalse(report["passed"])
        self.assertIn("非 0", report["evidence"])

    def test_corruption_cannot_report_invented_statistics(self):
        report = self.check(CLI.replace("stats = {'total': len(tasks)", "stats = {'total': len(tasks) if healthy else 8"))
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"][-1]["name"], "corruption-preservation")

    def test_successful_unit_tests_cannot_replace_missing_entry(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            (project / "test_fake.py").write_text("# unrelated tests", encoding="utf-8")
            report = check_local_task_list(project)
        self.assertFalse(report["passed"])
        self.assertIn("app.py", report["evidence"])


if __name__ == "__main__":
    unittest.main()
