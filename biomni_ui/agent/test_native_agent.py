import sys
import tempfile
import unittest
from pathlib import Path

from unittest import mock

from biomni_ui.agent import native_agent as na


def fc(_tool, **args):
    import json

    return {"type": "function_call", "name": _tool, "call_id": f"c{len(args)}{_tool}", "arguments": json.dumps(args, ensure_ascii=False)}


def msg(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def scripted(*outputs):
    it = iter(outputs)

    def call(model, effort, instructions, items, tools, on_text=None):
        call.efforts.append(effort)
        call.seen.append(list(items))
        return next(it), {"seconds": 0.1, "usage": {}}

    call.efforts, call.seen = [], []
    return call


@mock.patch.object(na, "AGE_AT_CHARS", 0)  # these tests are about the ageing of a large task: they run as if the task were large
class Loop(unittest.TestCase):
    def run_loop(self, call, **kw):
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call, **kw)
        return out, events

    @unittest.skipUnless(na.bash_path() is not None, "bash.exe (Git for Windows) is not installed on this host")
    def test_a_shell_step_then_an_answer(self):
        call = scripted([msg("先看看。"), fc("bash", title="打印", command="echo hello")], [msg("输出是 hello")])
        (answer, items, steps), events = self.run_loop(call)
        self.assertEqual(answer, "输出是 hello")
        self.assertEqual(steps, 1)
        types = [e["type"] for e in events]
        self.assertEqual(types, ["llm", "reasoning", "code", "observation", "tools", "llm"])  # after each batch of steps the loop reports what it has used
        code = next(e for e in events if e["type"] == "code")
        self.assertTrue(code["code"].startswith("# 打印\n"))
        obs = next(e for e in events if e["type"] == "observation")
        self.assertIn("hello", obs["text"])
        # the tool's output goes back to the model next to its call
        self.assertEqual(call.seen[1][-1]["type"], "function_call_output")

    def test_native_search_cards_count_as_steps(self):
        search = {"type": "web_search_call", "action": {"type": "search", "queries": ["JS001"], "sources": [{"url": "https://www.junshipharma.com/"}]}}
        (answer, _, steps), events = self.run_loop(scripted([search, msg("是特瑞普利单抗")]))
        self.assertEqual(steps, 1)
        self.assertEqual(next(e for e in events if e["type"] == "tool")["results"][0]["domain"], "www.junshipharma.com")

    def test_ask_user_ends_the_turn_with_the_options_and_runs_nothing_else(self):
        ask = fc("ask_user", title="选择对象", question="“示例生物”指哪一家？", options=["上海示例生物", "杭州本导生物"])
        shell = fc("bash", title="x", command="echo should-not-run")
        (answer, items, steps), events = self.run_loop(scripted([msg("有两个候选。"), ask, shell]))
        self.assertIn("示例生物”指哪一家", answer)
        self.assertTrue(answer.startswith("有两个候选。"))
        ev = next(e for e in events if e["type"] == "ask")
        self.assertEqual(ev["options"], ["上海示例生物", "杭州本导生物"])
        self.assertFalse(any(e["type"] == "code" for e in events))  # the shell call in the same turn did not run
        outputs = [i for i in items if i.get("type") == "function_call_output"]
        self.assertEqual(len(outputs), 2)  # every call of the turn gets an output, so the history stays valid

    def test_ask_user_is_offered_by_default(self):
        names = [t.get("name") for t in na.active_tools()]
        self.assertIn("ask_user", names)
        self.assertIn("ask_user", [t.get("name") for t in na.chat_tools_list()])

    def test_the_model_sees_recent_results_in_full_and_old_ones_cut_short(self):
        old_turn = [{"type": "reasoning", "encrypted_content": "x" * 5000},
                    {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "前一个问题"}]}]
        turn = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "现在的问题"}]}, {"type": "reasoning", "encrypted_content": "y" * 50}]
        outs = [{"type": "function_call_output", "call_id": str(n), "output": str(n) * 3000} for n in range(9)]
        view = na.shrink_view(old_turn + turn + outs)
        self.assertFalse(any(i.get("type") == "reasoning" and i["encrypted_content"].startswith("x") for i in view))  # an earlier turn's reasoning is not sent again
        self.assertTrue(any(i.get("type") == "reasoning" and i["encrypted_content"].startswith("y") for i in view))  # this turn's reasoning stays
        kept = [i for i in view if i.get("type") == "function_call_output"]
        self.assertEqual(len(kept[-1]["output"]), 3000)  # the latest result is whole
        self.assertLess(len(kept[0]["output"]), 1200)  # the oldest is cut short
        self.assertIn("earlier results omitted", kept[0]["output"])
        self.assertEqual(len(outs[0]["output"]), 3000)  # the stored item itself is untouched

    def test_a_long_result_is_cut_before_it_is_kept_in_the_history(self):
        conv = na.Conversations()
        big = {"type": "function_call_output", "call_id": "1", "output": "z" * 9000}
        conv.put("c", [big, {"type": "message", "role": "user", "content": []}])
        kept = conv.get("c")
        self.assertLess(len(kept[0]["output"]), na.STORED_KEEP + 200)
        self.assertIn(f"offset={na.STORED_KEEP}", kept[0]["output"])
        self.assertLess(len(na.short_history(kept)[0]["output"]), 1200)  # a model with a narrow view gets less of it

    def test_giving_up_early_is_sent_back_once_at_the_full_effort(self):
        call = scripted([msg("没有查到。")], [fc("bash", title="再试", command="echo https://a.org/1 https://a.org/2")], [msg("找到了 https://a.org/1 和 https://a.org/2")])
        calls = []

        def nudge(answer, steps):
            calls.append((answer, steps))
            return ("请继续", "智能体只试了 0 种办法") if "没有查到" in answer else None

        (answer, _, _), events = self.run_loop(call, nudge=nudge, escalate_to="high")
        self.assertIn("找到了", answer)
        self.assertEqual(call.efforts, ["low", "high", "high"])
        self.assertEqual([e["type"] for e in events].count("notice"), 1)

    def test_unknown_tool_and_empty_answer(self):
        (answer, _, _), _ = self.run_loop(scripted([fc("nope", title="x")], [msg("好")]))
        self.assertEqual(answer, "好")
        (answer, _, _), _ = self.run_loop(scripted([]))
        self.assertEqual(answer, "")

    def test_cancel_stops_before_the_next_call(self):
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: True, cwd=Path(d), call=scripted())
        self.assertEqual(out[0], "")


class Bash(unittest.TestCase):
    def test_runs_and_reports_exit_codes(self):
        if na.bash_path() is None:
            self.skipTest("no bash")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            self.assertIn("a b", na.run_bash("echo a b", Path(d)))
            self.assertIn("exit code 3", na.run_bash("exit 3", Path(d)))
            self.assertIn(sys.version.split()[0], na.run_bash("python --version", Path(d)))

    def test_timeout_and_blocked_commands(self):
        if na.bash_path() is None:
            self.skipTest("no bash")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            self.assertIn("stopped", na.run_bash("sleep 5", Path(d), timeout=1))
            self.assertIn("Refused:", na.run_bash("rm -rf /", Path(d)))

    def test_long_output_is_cut_in_the_middle(self):
        self.assertEqual(na.truncate("x" * 20000), "x" * 20000)
        text = na.truncate("a" * 40000 + "END")
        self.assertLess(len(text), na.OUTPUT_HEAD + na.OUTPUT_TAIL + 100)
        self.assertIn("characters omitted", text)
        self.assertTrue(text.endswith("END"))  # the end of a long output, where the error is, stays


class Memory(unittest.TestCase):
    def test_a_conversation_keeps_a_bounded_history(self):
        c = na.Conversations()
        c.put("a", [{"type": "message", "role": "user", "content": []} if n % 3 == 0 else {"i": n} for n in range(200)])
        kept = c.get("a")
        self.assertTrue(0 < len(kept) <= na.HISTORY_ITEMS)  # bounded, and it starts at a question (never in the middle of a tool exchange)
        self.assertEqual(kept[0].get("role"), "user")
        self.assertEqual(c.get("b"), [])


class WorkerDrafts(unittest.TestCase):
    def test_a_worker_sends_drafts_already_marked_as_the_answer(self):
        from biomni_ui.agent.runner import Task

        t = Task("q", "c1")
        t.draft_as_answer = True
        self.assertTrue(t.shown_draft("正在写的答案").startswith("<solution>"))
        self.assertEqual(t.shown_draft("<execute>x"), "<execute>x")
        # the worker's task class must route its drafts through the same function
        import inspect

        import biomni_ui.agent.worker as w

        self.assertIn("shown_draft", inspect.getsource(w))


class Preamble(unittest.TestCase):
    def test_the_leading_announcement_is_dropped_but_never_the_whole_answer(self):
        self.assertEqual(na.strip_preamble("我先查询上海今天的实时天气预报，再用中文简要汇报。\n上海今天多云，约 15°C，查询日期 2026-10-29。"), "上海今天多云，约 15°C，查询日期 2026-10-29。")
        self.assertEqual(na.strip_preamble("我会先说结论：A 是对的，理由如下。\n"), "我会先说结论：A 是对的，理由如下。\n")
        self.assertEqual(na.strip_preamble("TP53 位于 17 号染色体。"), "TP53 位于 17 号染色体。")


class PreambleSplit(unittest.TestCase):
    def test_the_announcement_is_split_off_even_without_a_line_break(self):
        pre, rest = na.split_preamble("我先核对“君赛生物”对应的公司主体，再查它的业务与公开登记信息，避免同名误认。**“君赛生物”指上海君赛生物股份有限公司**，是一家专注细胞疗法的公司。")
        self.assertTrue(pre.startswith("我先核对") and pre.endswith("误认。"))
        self.assertTrue(rest.startswith("**“君赛生物”指"))
        self.assertEqual(na.split_preamble("TP53 位于 17 号染色体。"), ("", "TP53 位于 17 号染色体。"))
        self.assertEqual(na.split_preamble("我会先说结论：A 是对的。"), ("", "我会先说结论：A 是对的。"))  # nothing left after it

    def test_run_shows_it_as_a_step(self):
        events = []
        call = scripted([msg("我先查一下 JS001 是什么药，再给出来源。**JS001 是特瑞普利单抗**，君实生物研发的 PD-1 抗体。")])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            answer, _, _ = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call)
        self.assertTrue(answer.startswith("**JS001"))
        self.assertTrue(any(e["type"] == "reasoning" and e["text"].startswith("我先查一下") for e in events))


class CleanAnswer(unittest.TestCase):
    def test_pictures_that_point_at_nothing_and_citation_markers_are_removed(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            (Path(d) / "chart.png").write_bytes(b"x")
            text = ("好。![上海天气原图](turn0forecast0)\n![图](chart.png)\n![网](https://a.org/x.png)\n![无](missing.png)\n"
                    "事实。\ue200cite\ue202turn0search0\ue201")
            out = na.clean_answer(text, Path(d))
        self.assertNotIn("turn0forecast0", out)
        self.assertNotIn("missing.png", out)
        self.assertIn(f"![图]({(Path(d) / 'chart.png').resolve().as_posix()})", out)  # a relative name becomes the full path: one name, one file
        self.assertIn("https://a.org/x.png", out)
        self.assertNotIn("\ue200", out)
        self.assertIn("事实。", out)

    def test_the_search_tools_tracking_tail_is_removed_from_links(self):
        out = na.clean_answer("见([a.cn](https://a.cn/x.html?utm_source=openai))和 https://b.cn/y?id=1&utm_source=openai&z=2 与 https://c.cn/?utm_source=openai&k=1")
        self.assertNotIn("utm_source", out)
        self.assertIn("https://a.cn/x.html)", out)
        self.assertIn("https://b.cn/y?id=1&z=2", out)
        self.assertIn("https://c.cn/?k=1", out)

    def test_the_shell_can_write_chinese_in_charts(self):
        if na.bash_path() is None:
            self.skipTest("no bash")
        code = "python -c \"import matplotlib.pyplot as plt; plt.title('上海气温'); plt.savefig('zz_font_check.png'); print('done')\""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run_bash(code, Path(d))
        self.assertIn("done", out)
        self.assertNotIn("missing from font", out)


class WiredIn(unittest.TestCase):
    def test_a_model_without_chat_tools_gets_an_error_event(self):
        from types import SimpleNamespace

        from biomni_ui.agent.runner import Manager, Task

        t = Task("x", "c1")
        Manager(lambda: None, None)._drive(SimpleNamespace(llm=SimpleNamespace()), t)  # not a model on a chat-completions endpoint: the native loop cannot run it
        self.assertEqual(t.events[-1]["type"], "error")
        self.assertIn("function calls", t.events[-1]["message"])


class Styles(unittest.TestCase):
    def test_both_styles_fill_the_placeholder(self):
        for style in ("curl", "python"):
            text = na.system_prompt(style)
            self.assertNotIn("{STYLE}", text)
        self.assertIn("curl -s", na.system_prompt("curl"))
        self.assertIn("heredoc", na.system_prompt("python"))


class SkillsInTheLoop(unittest.TestCase):
    def test_use_skill_returns_the_manual_and_the_catalog_is_in_the_prompt(self):
        events = []
        call = scripted([fc("use_skill", name="api-variant-databases")], [msg("好的")])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            answer, _, steps = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False,
                                      cwd=Path(d), load_skill=lambda sid: f"手册:{sid}", call=call)
        self.assertEqual(answer, "好的")
        out = next(e for e in events if e["type"] == "observation")
        self.assertEqual(out["text"], "手册:api-variant-databases")
        text = na.system_prompt("curl", "- a：说明")
        self.assertIn("Skill catalogue", text)
        self.assertIn("- a：说明", text)

    def test_the_real_store_gives_a_catalog_with_the_new_recipes(self):
        from types import SimpleNamespace

        from biomni_ui.skills import skills
        from biomni_ui.agent.runner import Manager

        import tempfile as tf

        with tf.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            store = skills.SkillStore(Path(d) / "mine", Path(d) / "state.json")
            m = Manager(lambda: None, None)
            m.skill_store = store
            catalog, load = m._skill_catalog()
        self.assertIn("api-variant-databases", catalog)
        self.assertIn("17-43057062-T-TG", load("api-variant-databases"))
        self.assertEqual(load("no-such-skill"), "")


class LaneOrder(unittest.TestCase):
    def test_the_tuned_lanes_see_a_question_before_the_general_loop(self):
        from types import SimpleNamespace

        from biomni_ui.agent.runner import Manager, Task

        m = Manager(lambda: None, None)
        seen = []
        for name in ("_clinical_lane", "_research_lane", "_native_lane"):
            setattr(m, name, (lambda n: lambda agent, task: seen.append(n) or n == "_native_lane")(name))
        task = Task("查王小明论文", "c1")
        m._drive(SimpleNamespace(), task)
        self.assertEqual(seen, ["_native_lane"])  # one path: every question goes to the general loop


class DraftAsAnswer(unittest.TestCase):
    def test_plain_prose_drafts_are_shown_as_the_answer_only_when_asked(self):
        from biomni_ui.agent.runner import Task

        t = Task("q", "c1")
        t.emit_draft("先查一下。")
        self.assertEqual(t.draft, "先查一下。")
        t.draft_as_answer = True
        long = "这是一段正在撰写的答案，" * 12
        t.emit_draft(long)
        self.assertTrue(t.draft.startswith("<solution>"))
        t.emit_draft('{"kind": "company", "aliases": []}' + " " * 90)
        self.assertFalse(t.draft.startswith("<solution>"))  # JSON of a helper call is not the answer
        t.emit_draft("<execute>" + long)
        self.assertFalse(t.draft.startswith("<solution>"))


class DraftWindow(unittest.TestCase):
    def test_a_long_answer_keeps_its_marker_in_the_stream(self):
        import threading

        from biomni_ui.agent.runner import Task

        t = Task("q", "c1")
        t.draft_as_answer = True
        gen = t.stream()
        threading.Timer(0.2, lambda: t.emit_draft("答案" * 4000)).start()  # 8000 characters, written while someone watches
        first = next(gen)
        self.assertEqual(first["type"], "draft")
        self.assertTrue(first["text"].startswith("<solution>"))
        t.emit({"type": "done"})


class SandboxLinks(unittest.TestCase):
    def test_a_sandbox_link_becomes_the_file_path_and_a_deck_is_listed_as_a_result(self):
        from biomni_ui.agent.events import extract_files

        out = na.clean_answer("[下载](sandbox:/C:/Workspace/deck_2026.pptx)")
        self.assertEqual(out, "[下载](C:/Workspace/deck_2026.pptx)")
        self.assertEqual(extract_files(r"Saved: C:\Workspace\deck_2026.pptx | size: 3"), [r"C:\Workspace\deck_2026.pptx"])


if __name__ == "__main__":
    unittest.main()


def flaky(stalls_at, *outputs):
    """A model call that stalls on the calls whose number (from 1) is in `stalls_at` and otherwise gives the next scripted output."""
    it = iter(outputs)

    def call(model, effort, instructions, items, tools, on_text=None):
        call.n += 1
        call.tools.append([t.get("name") for t in tools])
        call.views.append(list(items))
        if call.n in stalls_at:
            raise na.ModelOverran("The model had not finished this step after 420 seconds")
        return next(it), {"seconds": 0.1, "usage": {}}

    call.n, call.tools, call.views = 0, [], []
    return call


@mock.patch.object(na, "AGE_AT_CHARS", 0)  # these tests are about the ageing of a large task: they run as if the task were large
class Stalls(unittest.TestCase):
    run_loop = Loop.run_loop

    def test_one_stall_goes_on_with_a_shorter_context_and_the_task_finishes(self):
        call = flaky({2}, [msg("先看看。"), fc("bash", title="打印", command="echo hello")], [msg("输出是 hello")])
        (answer, _, _), events = self.run_loop(call)
        self.assertEqual(answer, "输出是 hello")
        notices = [e["text"] for e in events if e["type"] == "notice"]
        self.assertEqual(len(notices), 1)
        self.assertIn("shorter context", notices[0])

    def test_a_second_stall_in_a_row_answers_from_what_was_found_without_tools(self):
        call = flaky({2, 3}, [msg("先看看。"), fc("bash", title="打印", command="echo hello")], [msg("目前只有 hello。")])
        (answer, _, _), events = self.run_loop(call)
        self.assertIn("hello", answer)
        self.assertTrue(call.tools[0])  # the first call had tools
        self.assertEqual(call.tools[-1], [])  # the last one had none
        self.assertEqual(len([e for e in events if e["type"] == "notice"]), 2)

    def test_three_stalls_in_a_row_still_fail(self):
        call = flaky({2, 3, 4}, [msg("先看看。"), fc("bash", title="打印", command="echo hello")])
        with self.assertRaises(na.ModelStalled):
            self.run_loop(call)

    def test_a_stall_at_the_very_first_step_is_not_hidden(self):
        call = flaky({1, 2}, [msg("不会用到")])
        with self.assertRaises(na.ModelStalled):
            self.run_loop(call)

    def test_a_long_turn_sends_only_the_latest_rounds_reasoning(self):
        turn = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "问题"}]}]
        for n in range(12):
            turn += [{"type": "reasoning", "encrypted_content": f"r{n}"}, {"type": "function_call", "name": "bash", "call_id": str(n), "arguments": "{}"},
                     {"type": "function_call_output", "call_id": str(n), "output": "ok"}]
        kept = [i["encrypted_content"] for i in na.shrink_view(turn) if i.get("type") == "reasoning"]
        self.assertEqual(kept, [f"r{n}" for n in range(4, 12)])
        tight = [i["encrypted_content"] for i in na.shrink_view(turn, tight=True) if i.get("type") == "reasoning"]
        self.assertEqual(tight, ["r10", "r11"])
        self.assertEqual(len([i for i in na.shrink_view(turn, tight=True) if i.get("type") == "function_call"]), 12)  # the calls themselves all stay


class PlanGate(unittest.TestCase):
    def run_deep(self, call, **kw):
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="做一份调研", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call, require_plan=True, **kw)
            plan_file = (Path(d) / "plan.md").read_text(encoding="utf-8") if (Path(d) / "plan.md").exists() else ""
        return out, events, plan_file

    def test_work_is_held_back_until_the_plan_exists_and_the_plan_is_written_to_a_file(self):
        plan = fc("todo", items=[{"content": "查资料", "status": "in_progress"}, {"content": "写结论", "status": "pending"}])
        call = scripted([fc("bash", title="直接开始", command="echo no")], [plan, fc("bash", title="做", command="echo done")], [msg("好了")])
        (answer, items, _), events, plan_file = self.run_deep(call)
        self.assertEqual(answer, "好了")
        codes = [e for e in events if e["type"] == "code"]
        self.assertEqual(len(codes), 1)  # the first command was held back, the one after the plan ran
        self.assertIn("echo done", codes[0]["code"])
        self.assertTrue(any(e["type"] == "notice" and "Plan first" in e["text"] for e in events))
        refusal = next(i for i in items if i.get("type") == "function_call_output" and "Plan first" in str(i.get("output")))
        self.assertTrue(refusal["call_id"])
        self.assertIn("- [ ] 查资料", plan_file)

    def test_a_model_that_never_plans_is_asked_twice_and_then_left_to_work(self):
        call = scripted([fc("bash", title="a", command="echo 1")], [fc("bash", title="b", command="echo 2")], [fc("bash", title="c", command="echo 3")], [msg("完")])
        (answer, _, _), events, plan_file = self.run_deep(call)
        self.assertEqual(answer, "完")
        self.assertEqual(len([e for e in events if e["type"] == "notice" and "Plan first" in e["text"]]), 2)
        self.assertEqual(len([e for e in events if e["type"] == "code"]), 1)
        self.assertEqual(plan_file, "")

    def test_searching_before_the_plan_is_not_held_back_and_a_task_without_the_gate_is_unchanged(self):
        call = scripted([fc("bash", title="a", command="echo 1")], [msg("好")])
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call)
        self.assertEqual(out[0], "好")
        self.assertFalse(any(e["type"] == "notice" for e in events))


class FirstQuestionStays(unittest.TestCase):
    def test_a_long_task_does_not_push_the_original_question_out_of_the_history(self):
        conv = na.Conversations()
        items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "最初的问题"}]}]
        for n in range(80):
            items += [{"type": "function_call", "name": "bash", "call_id": str(n), "arguments": "{}"}, {"type": "function_call_output", "call_id": str(n), "output": "ok"}]
        items.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "后来的问题"}]})
        conv.put("c", items)
        kept = conv.get("c")
        self.assertEqual(kept[0]["content"][0]["text"], "最初的问题")
        self.assertEqual(kept[-1]["content"][0]["text"], "后来的问题")
        self.assertLessEqual(len(kept), na.HISTORY_ITEMS + 1)


class SoftRounds(unittest.TestCase):
    def test_a_standard_task_is_reminded_once_to_answer_after_its_rounds_and_is_not_stopped(self):
        call = scripted([fc("bash", title="a", command="echo 1")], [msg("答案")])
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            answer, _, _ = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call, soft_rounds=1)
        self.assertEqual(answer, "答案")
        reminders = [e for e in events if e["type"] == "notice" and "reminded to answer" in e["text"]]
        self.assertEqual(len(reminders), 1)
        texts = ["".join(p.get("text", "") for p in i.get("content", [])) for i in call.seen[1] if i.get("type") == "message"]
        self.assertTrue(any(na.HINT_MARK in t for t in texts))  # the second call saw the reminder
        self.assertEqual(len([e for e in events if e["type"] == "code"]), 1)  # a reminder, not a stop: the work before it stands

    def test_without_a_limit_there_is_no_reminder(self):
        call = scripted([fc("bash", title="a", command="echo 1")], [msg("答案")])
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call)
        self.assertFalse(any(e["type"] == "notice" for e in events))
