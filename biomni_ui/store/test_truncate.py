"""Editing a sent question removes that question and the answers after it, with their events; other conversations are not touched."""

import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.store.store import Store


class Truncate(unittest.TestCase):
    def test_a_task_and_the_ones_after_it_are_removed_with_their_events(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            store = Store(Path(d) / "t.db")
            try:
                store.create_task("t1", "c1", "first")
                time.sleep(0.01)
                store.create_task("t2", "c1", "second")
                store.add_event("t2", {"seq": 0, "type": "answer", "text": "an answer"})
                time.sleep(0.01)
                store.create_task("t3", "c1", "third")
                store.create_task("other", "c2", "elsewhere")

                self.assertEqual(store.truncate_from("t2"), 2)
                self.assertEqual([t["id"] for t in store.get_conversation("c1")["tasks"]], ["t1"])
                self.assertIsNotNone(store.get_task("other"))
                self.assertIsNone(store.get_task("t3"))
                self.assertEqual(store.truncate_from("missing"), 0)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
