import unittest
import os
import json
import todo

TEST_DATA_FILE = "todos.json"

class TestTodoApp(unittest.TestCase):
    def setUp(self):
        # Ensure clean state before each test
        if os.path.exists(TEST_DATA_FILE):
            os.remove(TEST_DATA_FILE)
        # Initialize with empty list to avoid file not found issues
        with open(TEST_DATA_FILE, "w") as f:
            json.dump([], f)

    def tearDown(self):
        # Clean up test data file after each test
        if os.path.exists(TEST_DATA_FILE):
            os.remove(TEST_DATA_FILE)

    def test_add_then_list(self):
        # Add an item
        item = todo.add("Test task", "high")
        self.assertIsInstance(item, dict)
        self.assertEqual(item["title"], "Test task")
        self.assertEqual(item["priority"], "high")
        self.assertFalse(item["done"])
        self.assertIn("id", item)

        # List all items
        items = todo.list_all()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Test task")
        self.assertEqual(items[0]["priority"], "high")
        self.assertFalse(items[0]["done"])

    def test_add_multiple_then_list(self):
        todo.add("First task", "low")
        todo.add("Second task", "normal")
        todo.add("Third task", "high")
        items = todo.list_all()
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["title"], "First task")
        self.assertEqual(items[1]["title"], "Second task")
        self.assertEqual(items[2]["title"], "Third task")

    def test_mark_done(self):
        item = todo.add("Task to complete")
        item_id = item["id"]
        result = todo.mark_done(item_id)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["id"], item_id)
        self.assertTrue(result["done"])

        # Verify persistence in list
        items = todo.list_all()
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["done"])

    def test_mark_done_nonexistent(self):
        result = todo.mark_done(9999)
        self.assertIsNone(result)

    def test_delete(self):
        item = todo.add("Task to delete")
        item_id = item["id"]
        success = todo.delete(item_id)
        self.assertTrue(success)

        # Verify it's gone
        items = todo.list_all()
        self.assertEqual(len(items), 0)

    def test_delete_nonexistent(self):
        success = todo.delete(9999)
        self.assertFalse(success)

    def test_full_workflow(self):
        # Add
        item1 = todo.add("Buy milk", "high")
        item2 = todo.add("Call mom", "normal")
        self.assertEqual(len(todo.list_all()), 2)

        # Mark done
        todo.mark_done(item1["id"])
        items = todo.list_all()
        self.assertTrue(any(i["id"] == item1["id"] and i["done"] for i in items))
        self.assertFalse(any(i["id"] == item2["id"] and i["done"] for i in items))

        # Delete
        todo.delete(item2["id"])
        items = todo.list_all()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], item1["id"])

if __name__ == "__main__":
    unittest.main()