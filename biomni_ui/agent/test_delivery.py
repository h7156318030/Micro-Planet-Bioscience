"""The result of a task is what it hands over: the files the user asked for, in the task folder, no archive nobody asked for; a task that wrote files and did not say is asked once."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import native_agent as na


def fc(tool, call_id, **args):
    return {"type": "function_call", "name": tool, "call_id": call_id, "arguments": json.dumps({"title": "t", **args})}


def said(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


class WhatIsHandedOver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.cwd = Path(self.tmp.name)
        for name in ("deck.pptx", "pack.zip"):
            (self.cwd / name).write_bytes(b"x")

    def test_only_existing_files_of_the_task_folder(self):
        files, told = na.delivery(["deck.pptx", "gone.pdf", "../outside.txt"], "做 PPT", self.cwd)
        self.assertEqual([Path(f).name for f in files], ["deck.pptx"])
        self.assertIn("gone.pdf: no such file", told)

    def test_an_archive_only_when_asked(self):
        files, told = na.delivery(["deck.pptx", "pack.zip"], "做 PPT", self.cwd)
        self.assertEqual([Path(f).name for f in files], ["deck.pptx"])
        self.assertIn("did not ask for an archive", told)
        self.assertEqual(len(na.delivery(["pack.zip"], "请打包给我", self.cwd)[0]), 1)

    def run_loop(self, turns, **kw):
        events, asked = [], []

        def model(m, e, i, items, tools, on_text=None):
            if not tools:
                return [said("CONTINUE")], {}
            asked.append(([t.get("name") for t in tools], json.dumps(items, ensure_ascii=False)))
            turn = turns.pop(0)
            return (turn() if callable(turn) else turn), {}

        _, items, _ = na.run(model="m", effort="medium", question="做一个表", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=self.cwd, call=model,
                             tools_fn=lambda: [{"type": "function", "name": "python", "parameters": {"type": "object", "properties": {}, "required": []}}], **kw)
        return events, asked, items

    def test_a_task_that_wrote_a_file_is_asked_once_which_files_are_the_result(self):
        def write():
            return [fc("python", "c1", code="open('table.csv','w').write('a')")]

        turns = [write, [said("done")], [fc("deliver_files", "c2", files=["table.csv"])], [said("here it is")]]
        with mock.patch.dict(os.environ, {"BIOMNI_UI_DELIVER_NUDGE": "1"}):  # the reminder is opt-in now: the runner hands over the files the answer names
            events, asked, items = self.run_loop(turns, offer_delivery=True)
        self.assertIn("deliver_files", asked[0][0])
        self.assertIn("call deliver_files", asked[2][1])
        handed = [e for e in events if e["type"] == "deliver"]
        self.assertEqual([Path(f).name for f in handed[0]["files"]], ["table.csv"])
        self.assertNotIn("call deliver_files", json.dumps(items, ensure_ascii=False))  # the reminder is not kept in the conversation

    def test_by_default_a_finished_answer_is_never_sent_back_to_ask_for_the_files(self):
        def write():
            return [fc("python", "c1", code="open('table.csv','w').write('a')")]

        events, asked, _ = self.run_loop([write, [said("done: table.csv")]], offer_delivery=True)
        self.assertEqual(len(asked), 2)  # one round of work, one answer: no third round for a reminder
        self.assertEqual([e for e in events if e["type"] == "deliver"], [])

    def test_without_the_offer_nothing_changes_and_sub_agents_never_get_it(self):
        events, asked, _ = self.run_loop([[said("done")]])
        self.assertNotIn("deliver_files", asked[0][0])
        self.assertEqual(na.sub_tools([{"name": "deliver_files"}, {"name": "bash"}]), [{"name": "bash"}])


if __name__ == "__main__":
    unittest.main()
