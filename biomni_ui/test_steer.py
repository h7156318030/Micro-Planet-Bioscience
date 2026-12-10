import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import native_agent as na
from biomni_ui.agent.runner import Task


def msg(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def texts(items):
    out = []
    for i in items:
        for c in i.get("content") or []:
            out.append(c.get("text", ""))
    return "\n".join(out)


class TaskSteer(unittest.TestCase):
    def test_queue_emit_and_take(self):
        t = Task("q", "c1")
        self.assertTrue(t.steer("  只要 P53 的结果  "))
        self.assertTrue(t.has_steers())
        self.assertEqual(t.events[-1]["type"], "steer")
        self.assertEqual(t.events[-1]["text"], "只要 P53 的结果")
        self.assertEqual(t.take_steers(), ["只要 P53 的结果"])
        self.assertFalse(t.has_steers())
        self.assertEqual(t.take_steers(), [])

    def test_empty_or_finished_is_refused(self):
        t = Task("q", "c2")
        self.assertFalse(t.steer("   "))
        t.emit({"type": "done"})
        self.assertFalse(t.steer("too late"))
        self.assertEqual(t.take_steers(), [])


class ManagerSteer(unittest.TestCase):
    def test_routes_to_the_slot_that_runs_the_task(self):
        from biomni_ui.agent.pool import LocalSlot, ProcSlot
        from biomni_ui.agent.runner import Manager

        m = Manager(lambda: None, None)
        local = LocalSlot(m)
        worker = ProcSlot(1, m, Path(tempfile.gettempdir()))
        worker.alive, worker.ready = True, True
        sent = []
        worker._send = lambda obj: sent.append(obj)
        m._local, m._procs = local, [worker]

        here = Task("local job", "c1")
        there = Task("worker job", "c2")
        m._tasks = {here.id: here, there.id: there}
        local.current, local.busy = here, True
        worker.current, worker.busy = there, True

        self.assertTrue(m.steer(here.id, "用 ENSEMBL 再查一次"))
        self.assertEqual(here.take_steers(), ["用 ENSEMBL 再查一次"])
        self.assertTrue(m.steer(there.id, "只要前十条"))
        self.assertEqual(sent, [{"cmd": "steer", "id": there.id, "text": "只要前十条"}])
        self.assertEqual(there.take_steers(), [])  # the worker keeps the queue, not the server's copy

        self.assertFalse(m.steer("unknown", "x"))
        here.emit({"type": "done"})
        self.assertFalse(m.steer(here.id, "too late"))


class LoopSteer(unittest.TestCase):
    def run_loop(self, call, **kw):
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False,
                         cwd=Path(d), call=call, **kw)
        return out, events

    def test_steer_during_answer_forming_is_not_lost(self):
        queue: list[str] = []

        def call(model, effort, instructions, items, tools, on_text=None):
            call.n += 1
            call.seen.append(list(items))
            if call.n == 1:
                queue.append("只要 P53 的结果")  # the user writes while the first answer is being written
                return [msg("先给一个草稿答案。")], {"seconds": 0.1, "usage": {}}
            return [msg("按 P53 重新回答。")], {"seconds": 0.1, "usage": {}}

        call.n, call.seen = 0, []

        def take():
            out = list(queue)
            queue.clear()
            return out

        (answer, items, steps), events = self.run_loop(call, steers=take, steer_pending=lambda: bool(queue))
        self.assertEqual(answer, "按 P53 重新回答。")
        self.assertEqual(call.n, 2)
        self.assertIn("只要 P53 的结果", texts(call.seen[1]))
        self.assertIn("只要 P53 的结果", texts(items))

    def test_steer_before_a_round_is_taken_in(self):
        queue = ["改用 KEGG 通路"]

        def take():
            out = list(queue)
            queue.clear()
            return out

        def call(model, effort, instructions, items, tools, on_text=None):
            call.seen.append(list(items))
            return [msg("好的，按 KEGG。")], {"seconds": 0.1, "usage": {}}

        call.seen = []
        (answer, items, steps), events = self.run_loop(call, steers=take, steer_pending=lambda: bool(queue))
        self.assertEqual(answer, "好的，按 KEGG。")
        self.assertIn("改用 KEGG 通路", texts(call.seen[0]))
        self.assertEqual(queue, [])


if __name__ == "__main__":
    unittest.main()
