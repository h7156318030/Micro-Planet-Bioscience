"""Unit tests for v0.2.1 execution speed, zero answer-rollback, direct lane & parallel reads."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.agent import figure_critic, lane as lanes, native_agent as na, plan_contract
from biomni_ui.agent.runner import Manager


def _said(text: str) -> dict:
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def _fc(tool: str, cid: str, **args) -> dict:
    return {"type": "function_call", "name": tool, "call_id": cid, "arguments": json.dumps({"title": "t", **args})}


class TestExecutionSpeedAndNoRollback(unittest.TestCase):
    def test_plan_contract_limits_prevent_12x_rollback(self) -> None:
        self.assertLessEqual(plan_contract.FINISH_SENDBACKS, 2)
        self.assertLessEqual(plan_contract.REVIEW_ROUNDS, 2)
        self.assertEqual(figure_critic.MAX_REPAIR_ROUNDS, 2)

    def test_substantive_answer_is_not_rolled_back_by_unchecked_todo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            calls_seen = 0

            def fake_call(model, effort, instructions, items, tools, on_text=None):
                nonlocal calls_seen
                calls_seen += 1
                if calls_seen == 1:
                    return [_fc("todo", "c1", steps=[{"text": "Step 1", "status": "todo"}, {"text": "Step 2", "status": "todo"}])], {}
                return [_said("Here is a comprehensive, substantive answer explaining the mechanism in full detail with clear biological reasoning and citations so the user has everything requested.")], {}

            events: list[dict] = []
            with mock.patch.dict(os.environ, {"BIOMNI_UI_STRICT_PLAN": "0"}):
                ans, _, _ = na.run(
                    model="m", effort="medium", question="Explain CAR-T", history=[], instructions="i",
                    emit=events.append, cancel=lambda: False, cwd=Path(tmp), call=fake_call,
                    finish_by_plan=True,
                )
            self.assertEqual(calls_seen, 2)  # 1 todo call + 1 final answer; ZERO rollback send-backs
            self.assertIn("comprehensive", ans)

    def test_plan_check_non_blocking_mode_never_reruns_round(self) -> None:
        plan = [{"type": "plan", "steps": [{"text": f"Step {i}", "status": "done"} for i in range(1, 4)]}]
        task = SimpleNamespace(events=list(plan), prompt="Compare FDA and EMA", cancel_requested=False, emit=lambda e: None)
        sent: list[str] = []

        def call(model, effort, instructions, items, tools, on_text=None):
            return [_said(json.dumps({"steps": [{"n": 1, "status": "met", "note": ""}, {"n": 2, "status": "missing", "note": "x"}, {"n": 3, "status": "met", "note": ""}], "extra": []}))], {}

        def run_round(q, items):
            sent.append(q)
            return "rewritten", items, 1

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            ans, _, _, report = Manager._plan_check(
                SimpleNamespace(), task, run_round, "Original answer", [], 0, "deep", call, "m", "low", Path(d), allow_resend=False
            )
        self.assertEqual(sent, [])
        self.assertEqual(ans, "Original answer")
        self.assertTrue(plan_contract.unmet(report))

    def test_parallel_file_reads_execute_in_same_round(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("alpha-data", encoding="utf-8")
            (root / "b.txt").write_text("beta-data", encoding="utf-8")
            turns = [
                [_fc("read_file", "r1", path="a.txt"), _fc("read_file", "r2", path="b.txt")],
                [_said("Read both alpha-data and beta-data.")],
            ]

            def fake_call(model, effort, instructions, items, tools, on_text=None):
                return turns.pop(0), {}

            events: list[dict] = []
            ans, _, steps = na.run(
                model="m", effort="medium", question="Read a.txt and b.txt", history=[], instructions="i",
                emit=events.append, cancel=lambda: False, cwd=root, call=fake_call,
            )
            self.assertEqual(steps, 2)
            self.assertIn("alpha-data", ans)
            obs_texts = [e.get("text", "") for e in events if e.get("type") == "observation"]
            self.assertTrue(any("alpha-data" in t for t in obs_texts))
            self.assertTrue(any("beta-data" in t for t in obs_texts))

    def test_direct_lane_picks_short_explanation_not_factual_lookup(self) -> None:
        self.assertEqual(lanes.pick("Explain CAR-T in one sentence", False), "direct")
        self.assertFalse(bool(lanes._FACTUAL.search("Explain CAR-T in one sentence")))
        self.assertEqual(lanes.pick("Find TP53 clinical trials NCT01234567", False), "standard")
        self.assertTrue(lanes.needs_lookup("Find TP53 clinical trials NCT01234567", False))

    def test_local_pool_runs_two_different_conversations_concurrently(self) -> None:
        import threading
        import time

        started = threading.Barrier(2, timeout=3.0)
        both_ran_together = {"ok": False}

        def factory():
            return SimpleNamespace(llm=None)

        mgr = Manager(factory)
        mgr.start_local_pool(4)

        def fake_drive(agent, task):
            started.wait()
            both_ran_together["ok"] = True
            task.emit({"type": "answer", "text": f"done {task.conversation_id}"})
            task.emit({"type": "done"})

        mgr._drive = fake_drive  # type: ignore[method-assign]
        t1 = mgr.start("q1", conversation_id="conv-a")
        t2 = mgr.start("q2", conversation_id="conv-b")
        deadline = time.time() + 4.0
        while not (t1.finished and t2.finished) and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(both_ran_together["ok"], "Expected 2 different conversations to execute concurrently")
        self.assertTrue(t1.finished and t2.finished)

    def test_agent_shell_replaces_legacy_a1_cleanly(self) -> None:
        import biomni_ui.server as srv

        shell = srv.AgentShell(llm=None)
        self.assertIsNone(shell.tool_registry)
        self.assertIsNone(shell.know_how_loader)
        self.assertIsInstance(shell.data_lake_dict, dict)
        self.assertIsInstance(shell.library_content_dict, dict)
        self.assertGreater(len(shell.data_lake_dict), 0)
        self.assertGreater(len(shell.library_content_dict), 0)
        self.assertEqual(srv.skills.sync_agent(shell), 0)
        from biomni_ui.routes import conversations as conv_routes

        self.assertGreater(len(conv_routes._agent_tools(shell)), 100)


if __name__ == "__main__":
    unittest.main()
