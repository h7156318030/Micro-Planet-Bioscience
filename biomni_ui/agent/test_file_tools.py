"""The agent's file tools, the view budgets and the pacing switch."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import action_rules, file_tools as ft, lane, native_agent as na


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cwd = self.root / "task"
        self.cwd.mkdir()
        p = mock.patch.object(action_rules, "LOG", self.root / "rules.jsonl")
        p.start()
        self.addCleanup(p.stop)
        self.tier = "auto"
        p = mock.patch.object(action_rules, "current_tier", lambda: self.tier)
        p.start()
        self.addCleanup(p.stop)

    def put(self, name: str, text: str, root: Path | None = None) -> Path:
        path = (root or self.cwd) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path


class Read(Folder):
    def test_lines_come_numbered_and_a_long_file_in_parts_that_join_up(self):
        self.put("a.txt", "\n".join(f"line {i}" for i in range(1, 501)))
        first = ft.run("read_file", {"path": "a.txt"}, self.cwd, 600)
        self.assertIn("1\tline 1\n", first)
        self.assertLess(len(first), 800)
        seen, offset = [], 1
        while offset:
            out = ft.run("read_file", {"path": "a.txt", "offset": offset}, self.cwd, 600)
            seen += [row.split("\t", 1)[1] for row in out.splitlines() if "\t" in row]
            offset = int(out.split("offset=")[1].split(".")[0]) if "offset=" in out else 0
        self.assertEqual(seen, [f"line {i}" for i in range(1, 501)])

    def test_arguments_filled_with_zero_count_as_not_given(self):
        self.put("a.txt", "\n".join(f"line {i}" for i in range(1, 101)))
        out = ft.run("read_file", {"path": "a.txt", "offset": 30, "limit": 3, "start_char": 0}, self.cwd)  # as a model sent it
        self.assertEqual([r for r in out.splitlines() if "\t" in r], ["30\tline 30", "31\tline 31", "32\tline 32"])
        self.assertIn("100\tline 100", ft.run("read_file", {"path": "a.txt", "offset": 0, "limit": 0, "start_char": 0}, self.cwd))
        self.assertIn("[100 matches", ft.run("search_files", {"pattern": "line", "path": "", "glob": "", "max_results": 0}, self.cwd))

    def test_a_long_line_further_down_is_reached_by_characters(self):
        self.put("two.txt", "short\n" + "y" * 2000)
        out = ft.run("read_file", {"path": "two.txt", "offset": 2}, self.cwd, 800)
        self.assertIn("[characters 6 to 806", out)
        self.put("one.txt", "z" * 2000)  # the long line is the first one: the page starts at character 0
        self.assertIn("[characters 0 to 800", ft.run("read_file", {"path": "one.txt"}, self.cwd, 800))

    def test_one_very_long_line_is_read_by_characters(self):
        self.put("min.json", "x" * 2000)
        out = ft.run("read_file", {"path": "min.json"}, self.cwd, 800)
        self.assertIn("start_char=800", out)
        self.assertIn("That is the end of the file", ft.run("read_file", {"path": "min.json", "start_char": 1600}, self.cwd, 800))

    def test_chinese_text_in_the_old_encoding_and_a_binary_file(self):
        (self.cwd / "g.csv").write_bytes("基因,值\nBRCA1,2".encode("gbk"))
        self.assertIn("基因", ft.run("read_file", {"path": "g.csv"}, self.cwd))
        (self.cwd / "b.bin").write_bytes(b"\x00\x01\x02")
        self.assertIn("binary", ft.run("read_file", {"path": "b.bin"}, self.cwd))

    def test_a_word_file_is_read_as_text(self):
        from docx import Document

        d = Document()
        d.add_paragraph("临床数据复核")
        d.save(str(self.cwd / "r.docx"))
        self.assertIn("临床数据复核", ft.run("read_file", {"path": "r.docx"}, self.cwd))

    def test_files_outside_the_folder_are_readable_and_private_ones_are_not(self):
        outside = self.put("notes.txt", "hello", self.root / "elsewhere")
        self.assertIn("hello", ft.run("read_file", {"path": str(outside)}, self.cwd))
        for name in ("ui_data/prefs.json", "x/secrets/k.txt", ".env", ".env.local", "providers.json", ".ssh/id_rsa", ".codex/auth.json", "my_chatgpt_auth.json"):
            target = self.put(name, "TOPSECRET", self.root / "elsewhere")
            for path in (str(target), str(target).upper(), str(target) + ".", str(target) + "::$DATA"):
                self.assertNotIn("TOPSECRET", ft.run("read_file", {"path": path}, self.cwd), path)
        self.assertNotIn("TOPSECRET", ft.run("read_file", {"path": "../elsewhere/ui_data/prefs.json"}, self.cwd))
        self.put(".env", "TOPSECRET")  # inside the task folder as well
        self.assertNotIn("TOPSECRET", ft.run("read_file", {"path": ".env"}, self.cwd))

    def test_a_workspace_that_lies_under_a_private_looking_folder_is_still_the_workspace(self):
        cwd = self.root / "ui_data" / "results" / "c1"
        cwd.mkdir(parents=True)
        self.put("a.txt", "mine", cwd)
        self.assertIn("mine", ft.run("read_file", {"path": "a.txt"}, cwd))
        self.put("prefs.json", "TOPSECRET", self.root / "ui_data")
        self.assertNotIn("TOPSECRET", ft.run("read_file", {"path": "../../prefs.json"}, cwd))


class Search(Folder):
    def test_text_is_found_with_file_and_line_and_private_files_are_never_searched(self):
        self.put("src/a.py", "alpha\nneedle here\n")
        self.put("ui_data/prefs.json", "needle secret")
        self.put(".env", "needle secret")
        out = ft.run("search_files", {"pattern": "needle"}, self.cwd)
        self.assertIn("src/a.py:2: needle here", out)
        self.assertNotIn("secret", out)
        self.assertNotIn("secret", ft.run("search_files", {"pattern": "needle", "path": str(self.root)}, self.cwd))
        self.assertIn("Refused", ft.run("search_files", {"pattern": "needle", "path": "ui_data"}, self.cwd))

    def test_names_by_glob_a_bad_pattern_and_a_cap_on_hits(self):
        self.put("results/t.csv", "a\n" * 50)
        self.put("results/n.txt", "a")
        self.assertIn("results/t.csv", ft.run("search_files", {"glob": "*.csv"}, self.cwd))
        self.assertNotIn("n.txt", ft.run("search_files", {"glob": "results/*.csv"}, self.cwd))
        self.assertIn("t.csv", ft.run("search_files", {"glob": "**/*.csv"}, self.cwd))
        self.assertIn("not a valid regular expression", ft.run("search_files", {"pattern": "("}, self.cwd))
        out = ft.run("search_files", {"pattern": "a", "glob": "*.csv", "max_results": 5}, self.cwd)
        self.assertEqual(sum(1 for row in out.splitlines() if "t.csv:" in row), 5)
        self.assertIn("more may exist", out)


class Change(Folder):
    def test_an_exact_piece_is_replaced_and_an_unclear_one_is_not(self):
        path = self.put("a.md", "one\ntwo\ntwo\n")
        self.assertIn("appears 2 times", ft.run("edit_file", {"path": "a.md", "old_text": "two", "new_text": "2"}, self.cwd))
        self.assertEqual(path.read_bytes(), b"one\ntwo\ntwo\n")
        self.assertIn("1 replacement", ft.run("edit_file", {"path": "a.md", "old_text": "one\ntwo", "new_text": "1\n2"}, self.cwd))
        self.assertIn("1 replacement", ft.run("edit_file", {"path": "a.md", "old_text": "two", "new_text": "2"}, self.cwd))
        self.assertEqual(path.read_bytes(), b"1\n2\n2\n")
        self.assertIn("not found", ft.run("edit_file", {"path": "a.md", "old_text": "nine", "new_text": "9"}, self.cwd))
        self.assertIn("2 replacement", ft.run("edit_file", {"path": "a.md", "old_text": "2", "new_text": "3", "replace_all": True}, self.cwd))

    def test_windows_line_ends_the_mark_and_the_old_encoding_are_kept(self):
        path = self.cwd / "w.txt"
        path.write_bytes(b"\xef\xbb\xbfa\r\nb\r\nc\r\n")
        ft.run("edit_file", {"path": "w.txt", "old_text": "a\nb", "new_text": "A\nB"}, self.cwd)
        self.assertEqual(path.read_bytes(), b"\xef\xbb\xbfA\r\nB\r\nc\r\n")
        gbk = self.cwd / "g.txt"
        gbk.write_bytes("基因".encode("gbk"))
        ft.run("edit_file", {"path": "g.txt", "old_text": "基因", "new_text": "蛋白"}, self.cwd)
        self.assertEqual(gbk.read_bytes(), "蛋白".encode("gbk"))

    def test_writing_stays_in_the_task_folder_unless_the_tier_is_full_and_never_touches_private_files(self):
        self.assertIn("Created sub/a.py", ft.run("write_file", {"path": "sub/a.py", "content": "x = 1\n"}, self.cwd))
        self.assertIn("Replaced", ft.run("write_file", {"path": "sub/a.py", "content": ""}, self.cwd))
        outside = self.root / "out.txt"
        for path in (str(outside), "../out.txt"):
            self.assertIn("outside this conversation's folder", ft.run("write_file", {"path": path, "content": "x"}, self.cwd))
        self.assertFalse(outside.exists())
        self.tier = "full"
        self.assertIn("Created", ft.run("write_file", {"path": str(outside), "content": "x"}, self.cwd))
        private = self.put("ui_data/prefs.json", "keep", self.root)
        self.assertIn("Refused", ft.run("write_file", {"path": str(private), "content": "x"}, self.cwd))
        self.assertIn("Refused", ft.run("edit_file", {"path": str(private), "old_text": "keep", "new_text": "x"}, self.cwd))
        self.assertEqual(private.read_text(), "keep")
        self.assertIn("system folder", ft.run("write_file", {"path": "C:/Windows/biomni_test.txt", "content": "x"}, self.cwd))

    def test_office_and_pdf_files_are_not_written_as_text(self):
        self.assertIn("plain text only", ft.run("write_file", {"path": "r.docx", "content": "x"}, self.cwd))
        self.assertFalse((self.cwd / "r.docx").exists())


def say(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def call_of(name, args, call_id):
    return {"type": "function_call", "name": name, "arguments": json.dumps(args, ensure_ascii=False), "call_id": call_id}


class InTheLoop(Folder):
    def loop(self, rounds, **kw):
        seen, events = [], []

        def call(model, effort, instructions, items, tools, on_text=None):
            seen.append((json.loads(json.dumps(items, ensure_ascii=False)), tools))
            return rounds.pop(0), {"seconds": 0, "usage": {}}

        answer, _, steps = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=self.cwd, call=call, **kw)
        return answer, seen, events

    def test_the_file_tools_run_and_a_new_file_counts_as_a_file_of_the_task(self):
        rounds = [[call_of("write_file", {"title": "写", "path": "a.md", "content": "alpha\n"}, "c1")],
                  [call_of("edit_file", {"title": "改", "path": "a.md", "old_text": "alpha", "new_text": "beta"}, "c2")],
                  [call_of("read_file", {"title": "读", "path": "a.md"}, "c3"), call_of("search_files", {"title": "搜", "pattern": "beta"}, "c4")],
                  [say("完成")]]
        answer, seen, events = self.loop(rounds)
        results = {i["call_id"]: i["output"] for i in seen[-1][0] if i.get("type") == "function_call_output"}
        self.assertIn("1\tbeta", results["c3"])
        self.assertIn("a.md:1: beta", results["c4"])
        made = [e for e in events if e.get("type") == "observation" and e.get("files")]
        self.assertTrue(any("a.md" in f for e in made for f in e["files"]))
        names = {t.get("name") for t in seen[0][1]}
        self.assertTrue(set(ft.NAMES) <= names)

    def test_reading_a_file_again_after_it_changed_is_not_taken_for_going_round_in_circles(self):
        read = lambda n: [call_of("read_file", {"title": "读", "path": "a.md"}, f"r{n}")]
        rounds = [[call_of("write_file", {"title": "写", "path": "a.md", "content": "0"}, "w0")]]
        for n in range(1, 7):
            rounds += [read(n), [call_of("write_file", {"title": "写", "path": "a.md", "content": str(n)}, f"w{n}")]]
        rounds.append([say("完成")])
        _, seen, _ = self.loop(rounds)
        self.assertFalse([i for i in seen[-1][0] if "already made this call" in str(i.get("output"))])

    def test_a_long_result_is_seen_whole_in_the_wide_view_and_cut_in_the_narrow_one(self):
        self.put("big.txt", "\n".join("y" * 100 for _ in range(250)))  # about 25,000 characters
        for wide, low, high in ((True, 20_000, 33_000), (False, 1_000, 4_500)):
            rounds = [[call_of("read_file", {"title": "读", "path": "big.txt"}, "c1")], [say("完成")]]
            _, seen, _ = self.loop(rounds, wide=wide)
            out = next(i["output"] for i in seen[-1][0] if i.get("type") == "function_call_output")
            self.assertTrue(low < len(out) < high, (wide, len(out)))
            self.assertNotIn("rest of this result omitted", out)  # a page is sized for the view

    def test_a_request_refused_as_too_long_goes_on_with_the_narrow_view(self):
        self.put("big.txt", "\n".join("y" * 100 for _ in range(250)))
        sizes = []

        def call(model, effort, instructions, items, tools, on_text=None):
            out = [i["output"] for i in items if i.get("type") == "function_call_output"]
            if not out:
                return [call_of("read_file", {"title": "读", "path": "big.txt"}, "c1")], {"seconds": 0, "usage": {}}
            sizes.append(len(out[0]))
            if len(sizes) == 1:
                raise RuntimeError("Your input exceeds the context window of this model.")
            return [say("完成")], {"seconds": 0, "usage": {}}

        events = []
        answer, _, _ = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=self.cwd, call=call, wide=True)
        self.assertEqual(answer, "完成")
        self.assertTrue(sizes[0] > 20_000 > 5_000 > sizes[1], sizes)
        self.assertTrue(any("too long" in str(e.get("text")) for e in events))

    def test_any_other_failure_of_the_model_is_not_swallowed(self):
        def call(*a, **k):
            raise RuntimeError("usage limit reached")

        with self.assertRaises(RuntimeError):
            na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=self.cwd, call=call, wide=True)


class Budgets(unittest.TestCase):
    def history(self, n, size):
        items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "q"}]}]
        for k in range(n):
            items += [{"type": "function_call", "name": "bash", "arguments": "{}", "call_id": f"c{k}"}, {"type": "function_call_output", "call_id": f"c{k}", "output": "z" * size}]
        return items

    def outputs(self, view):
        return [len(i["output"]) for i in view if i.get("type") == "function_call_output"]

    def test_the_wide_view_keeps_results_whole_until_the_task_is_very_large(self):
        wide = na.view_budget(True)
        self.assertEqual(self.outputs(na.shrink_view(self.history(10, 30_000), budget=wide)), [30_000] * 10)
        aged = self.outputs(na.shrink_view(self.history(30, 30_000), budget=wide))
        self.assertTrue(all(n == 30_000 for n in aged[-wide.recent:]))
        self.assertTrue(all(n < wide.old_keep + 300 for n in aged[:-wide.recent - na.AGING_STEP]))

    def test_a_result_shorter_than_what_an_old_one_keeps_is_never_touched(self):
        out = na.shrink_view(self.history(200, 3_000), budget=na.view_budget(True))
        self.assertEqual(self.outputs(out), [3_000] * 200)

    def test_the_switch_gives_every_model_the_narrow_view(self):
        with mock.patch.dict(os.environ, {"BIOMNI_UI_WIDE_VIEW": "0"}):
            self.assertFalse(na.view_budget(True).wide)

    def test_a_small_view_gets_finished_turns_short_and_unfinished_work_whole(self):
        finished = self.history(1, 4_000) + [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "done"}]}]
        self.assertLess(self.outputs(na.short_history(finished))[0], 1_300)
        cut_off = self.history(1, 4_000) + self.history(1, 4_000)
        self.assertEqual([n > 3_000 for n in self.outputs(na.short_history(cut_off))], [False, True])

    def test_a_notice_in_the_middle_of_a_turn_does_not_shorten_what_the_turn_has_read(self):
        items = self.history(2, 3_000) + [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": na.HINT_MARK + " a note"}]}]
        self.assertEqual(self.outputs(na.shrink_view(items)), [3_000, 3_000])


class Pacing(unittest.TestCase):
    def test_the_pacing_rules_are_off_unless_switched_on(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BIOMNI_UI_PACING", None)
            os.environ.pop("BIOMNI_UI_TASK_SECONDS", None)
            self.assertIsNone(lane.task_seconds("standard"))
            self.assertNotIn("4 to 8 tool calls", lane.hint("standard"))
            self.assertNotIn("stop once you have enough", na.system_prompt())
            self.assertIn("done_when", lane.hint("deep"))
        with mock.patch.dict(os.environ, {"BIOMNI_UI_PACING": "1"}):
            os.environ.pop("BIOMNI_UI_TASK_SECONDS", None)
            self.assertEqual(lane.task_seconds("standard"), 420)
            self.assertEqual(lane.hint("standard"), lane.HINTS["standard"])
            self.assertIn("stop once you have enough", na.system_prompt())

    def test_no_second_model_judges_that_it_is_enough_with_the_rules_off(self):
        rounds = [[call_of("todo", {"items": [{"content": "a", "status": "completed"}]}, f"c{k}"), call_of("use_skill", {"name": f"s{k}"}, f"s{k}")] for k in range(4)] + [[say("完成")]]
        judged = []

        def call(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                judged.append(1)
                return [say("ENOUGH")], {"seconds": 0, "usage": {}}
            return rounds.pop(0), {"seconds": 0, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BIOMNI_UI_PACING", None)
            na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=Path(d), call=call)
        self.assertEqual(judged, [])


if __name__ == "__main__":
    unittest.main()
