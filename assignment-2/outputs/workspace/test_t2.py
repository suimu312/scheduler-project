import unittest
import os
import json
import tempfile
from unittest.mock import patch, mock_open
import todo

class TestTodoT2(unittest.TestCase):
    def setUp(self):
        # Create a temporary directory and file for todos.json
        self.test_dir = tempfile.mkdtemp()
        self.todos_file = os.path.join(self.test_dir, "todos.json")
        
        # Patch the todos.json path in todo module
        self.patcher = patch('todo.TODOS_FILE', self.todos_file)
        self.patcher.start()
        
        # Ensure clean state before each test
        if os.path.exists(self.todos_file):
            os.remove(self.todos_file)

    def tearDown(self):
        self.patcher.stop()
        if os.path.exists(self.todos_file):
            os.remove(self.todos_file)
        # Clean up temp dir if needed (though tempfile handles it)

    def test_full_workflow(self):
        # Step 1: Add two items
        item1 = todo.add("Buy milk", "high")
        item2 = todo.add("Walk dog", "normal")
        
        # Verify added items have expected structure
        self.assertIsInstance(item1, dict)
        self.assertEqual(item1["title"], "Buy milk")
        self.assertEqual(item1["priority"], "high")
        self.assertFalse(item1["done"])
        self.assertIn("id", item1)
        
        self.assertIsInstance(item2, dict)
        self.assertEqual(item2["title"], "Walk dog")
        self.assertEqual(item2["priority"], "normal")
        self.assertFalse(item2["done"])
        self.assertIn("id", item2)
        self.assertNotEqual(item1["id"], item2["id"])

        # Step 2: List all items
        items = todo.list_all()
        self.assertEqual(len(items), 2)
        titles = [item["title"] for item in items]
        self.assertIn("Buy milk", titles)
        self.assertIn("Walk dog", titles)

        # Step 3: Mark first item as done
        done_item = todo.mark_done(item1["id"])
        self.assertIsNotNone(done_item)
        self.assertTrue(done_item["done"])
        self.assertEqual(done_item["id"], item1["id"])

        # Verify list reflects the change
        items_after_done = todo.list_all()
        done_items = [item for item in items_after_done if item["done"]]
        self.assertEqual(len(done_items), 1)
        self.assertEqual(done_items[0]["id"], item1["id"])

        # Step 4: Delete second item
        deleted = todo.delete(item2["id"])
        self.assertTrue(deleted)

        # Verify only one item remains, and it's the done one
        final_items = todo.list_all()
        self.assertEqual(len(final_items), 1)
        self.assertEqual(final_items[0]["id"], item1["id"])
        self.assertTrue(final_items[0]["done"])

if __name__ == '__main__':
    unittest.main()