"""Regression coverage for the dynamic assignment-2 task count policy."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from contracts import TaskEnvelope
from decomposer import task_count_limit, validate_tasks


def spec_with(n):
    return {'requirements': [f'REQ-{i} requirement {i}' for i in range(1, n + 1)]}


def tasks_with(n, refs=None):
    return [TaskEnvelope(f'T{i}', 'dev', f'Implementation {i}',
                         outputs=[f'output_{i}.py'], spec_ref=f'REQ-{i if refs is None else refs}')
            for i in range(1, n + 1)]


class TaskCountPolicyTest(unittest.TestCase):
    def test_large_spec_and_27_tasks(self):
        spec = spec_with(39)
        self.assertEqual(task_count_limit(spec), 78)
        tasks = tasks_with(39)[:27]
        self.assertFalse(any('超出范围' in error for error in validate_tasks(tasks, spec)))
        self.assertEqual(validate_tasks(tasks_with(27), spec_with(27)), [])

    def test_small_spec_still_rejects_over_fragmentation(self):
        self.assertEqual(task_count_limit(spec_with(1)), 15)
        self.assertTrue(any('任务粒度过细' in e for e in validate_tasks(tasks_with(5, 1), spec_with(1))))

    def test_explicit_plan_integration_allowance(self):
        spec = spec_with(1)
        spec['execution_plan'] = [{'task_id': f'T{i}'} for i in range(20)]
        self.assertEqual(task_count_limit(spec), 21)
        self.assertEqual(validate_tasks(tasks_with(21, 1), spec), [])

    def test_dependency_cycle_still_rejected(self):
        tasks = tasks_with(2)
        tasks[0].depends_on = ['T2']
        tasks[1].depends_on = ['T1']
        self.assertTrue(any('成环' in e for e in validate_tasks(tasks, spec_with(2))))

    def test_missing_dependency_still_rejected(self):
        tasks = tasks_with(2)
        tasks[0].depends_on = ['T999']
        self.assertTrue(any('依赖不存在' in e for e in validate_tasks(tasks, spec_with(2))))

    def test_duplicate_outputs_still_rejected(self):
        tasks = tasks_with(2)
        tasks[1].outputs = tasks[0].outputs
        self.assertTrue(any('同一产出' in e for e in validate_tasks(tasks, spec_with(2))))

    def test_uncovered_requirement_still_rejected(self):
        self.assertTrue(any('没有被任何任务覆盖' in e for e in validate_tasks(tasks_with(1), spec_with(2))))


if __name__ == '__main__':
    unittest.main()
