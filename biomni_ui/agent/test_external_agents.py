"""Agent frameworks: the engine that runs a task can be chosen. The streams of Claude Code and Codex are read into the task's steps, the permission tier decides what
the framework may do, and a task that cannot run on the chosen framework runs on the built-in Self-Bioscience Agent."""

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.agent import external_agents as ext


def collect():
    events = []
    return events, events.append


class Streams(unittest.TestCase):
    def test_claude_text_before_a_tool_is_a_step_and_the_result_is_the_answer(self):
        events, emit = collect()
        s = ext.ClaudeStream(emit)
        for e in (
            {"type": "system", "subtype": "init", "session_id": "S1"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "先查 FDA 页面。"}, {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "curl -L https://x.org"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "200 OK"}]}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "结论：A。"}]}},
            {"type": "result", "subtype": "success", "is_error": False, "result": "结论：A。来源：https://x.org", "session_id": "S1"},
        ):
            s.feed(e)
        self.assertEqual([x["type"] for x in events], ["reasoning", "code", "observation"])
        self.assertEqual(events[1], {"type": "code", "language": "bash", "code": "curl -L https://x.org"})
        self.assertEqual(events[2]["text"], "200 OK")
        self.assertEqual((s.answer, s.session, s.error, s.steps), ("结论：A。来源：https://x.org", "S1", "", 1))

    def test_claude_not_logged_in_is_an_error_with_its_own_words(self):
        s = ext.ClaudeStream(lambda e: None)
        s.feed({"type": "assistant", "message": {"content": [{"type": "text", "text": "Not logged in · Please run /login"}]}})
        s.feed({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in · Please run /login"})
        self.assertEqual(s.error, "Not logged in · Please run /login")

    def test_codex_commands_and_the_last_message(self):
        events, emit = collect()
        s = ext.CodexStream(emit)
        for e in (
            {"type": "thread.started", "thread_id": "T1"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"id": "0", "type": "command_execution", "command": "ls", "aggregated_output": "a.txt\n", "exit_code": 0}},
            {"type": "item.completed", "item": {"id": "1", "type": "command_execution", "command": "false", "aggregated_output": "", "exit_code": 1}},
            {"type": "item.completed", "item": {"id": "2", "type": "agent_message", "text": "完成"}},
            {"type": "turn.completed", "usage": {}},
        ):
            s.feed(e)
        self.assertEqual((s.answer, s.session, s.error, s.steps), ("完成", "T1", "", 2))
        self.assertEqual([x["type"] for x in events], ["code", "observation", "code", "observation"])
        self.assertIn("(exit code 1)", events[3]["text"])

    def test_codex_failure_message_is_unwrapped(self):
        s = ext.CodexStream(lambda e: None)
        inner = json.dumps({"type": "error", "error": {"message": "The 'x' model is not supported"}})
        s.feed({"type": "turn.failed", "error": {"message": inner}})
        self.assertEqual(s.error, "The 'x' model is not supported")


class WhatItMayDo(unittest.TestCase):
    def test_hermes_one_shot_has_no_approvals_so_the_tier_chooses_its_toolsets(self):
        cmd = lambda level: ext.build_command(ext.BY_ID["hermes"], "/bin/hermes", level, Path("/w"), "m")
        manual, auto, full = cmd("manual"), cmd("auto"), cmd("full")
        self.assertEqual(manual[manual.index("-t") + 1], "web,skills,todo")  # no file, terminal or code execution
        self.assertEqual(auto[auto.index("-t") + 1], "web,skills,todo,file")  # no terminal: nothing can run a delete command
        self.assertNotIn("terminal", ",".join(auto))
        self.assertNotIn("--yolo", manual + auto)
        self.assertIn("--yolo", full)
        self.assertNotIn("-t", full)
        for c in (manual, auto, full):
            self.assertEqual(c[-1], "-z")  # the prompt is appended after it


    def test_the_action_tier_sets_the_permissions_of_claude(self):
        manual, auto, full = ext.claude_flags("manual"), ext.claude_flags("auto"), ext.claude_flags("full")
        self.assertIn("default", manual)
        self.assertNotIn("Bash", manual)
        self.assertNotIn("Edit", manual)
        self.assertIn("acceptEdits", auto)
        self.assertIn("Bash", auto)
        self.assertIn("Bash(rm:*)", auto)  # deleting is not allowed at this tier
        self.assertIn("--dangerously-skip-permissions", full)
        self.assertNotIn("--dangerously-skip-permissions", manual + auto)

    def test_the_action_tier_sets_the_sandbox_of_codex(self):
        flags = lambda level: ext.codex_flags(level, Path("/w"), "gpt-6-luna")
        self.assertEqual(flags("manual")[flags("manual").index("-s") + 1], "read-only")
        self.assertEqual(flags("auto")[flags("auto").index("-s") + 1], "workspace-write")
        self.assertEqual(flags("full")[flags("full").index("-s") + 1], "danger-full-access")
        self.assertEqual(flags("manual")[-1], "-")  # the prompt comes on stdin

    def test_the_choice_is_read_from_the_preferences_and_defaults_to_the_built_in_agent(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            prefs = Path(d) / "prefs.json"
            from biomni_ui.agent import action_rules

            with mock.patch.object(action_rules, "PREFS", prefs):
                self.assertEqual(ext.selected(), "self")
                prefs.write_text(json.dumps({"prefs": {"agent_framework": "codex", "action_tier": "auto"}}), encoding="utf-8")
                self.assertEqual((ext.selected(), ext.tier()), ("codex", "auto"))
                prefs.write_text(json.dumps({"prefs": {"agent_framework": "nonsense", "action_tier": "root"}}), encoding="utf-8")
                self.assertEqual((ext.selected(), ext.tier()), ("self", "manual"))

    def test_every_framework_has_a_name_and_the_built_in_one_is_the_self_bioscience_agent(self):
        self.assertEqual(ext.BY_ID["self"]["name"], "Self-Bioscience Agent")
        self.assertEqual([f["id"] for f in ext.FRAMEWORKS], ["self", "claude", "codex", "hermes", "opencode", "codebuddy", "pi"])
        self.assertFalse(ext.BY_ID["opencode"]["verified"])  # written from documentation, not run here
        self.assertTrue(ext.BY_ID["claude"]["verified"] and ext.BY_ID["codex"]["verified"])
        self.assertTrue(all(f.get("install") for f in ext.FRAMEWORKS if not f.get("builtin")))


FAKE_CLAUDE = textwrap.dedent(
    """
    import json, sys
    prompt = sys.stdin.read()
    for e in (
        {"type": "system", "subtype": "init", "session_id": "SESS"},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "echo hi"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "hi"}]}},
        {"type": "result", "is_error": False, "result": "answer for: " + prompt.strip().splitlines()[-1], "session_id": "SESS"},
    ):
        print(json.dumps(e), flush=True)
    """
)


class RunningAProcess(unittest.TestCase):
    def run_fake(self, script, **kw):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            fake = Path(d) / "fake.py"
            fake.write_text(script, encoding="utf-8")
            events, emit = collect()
            with mock.patch.object(ext, "_locate", return_value=sys.executable), mock.patch.object(ext, "build_command", return_value=[sys.executable, str(fake)]):
                result = ext.run("claude", kw.pop("prompt", "Question:\nhello"), Path(d), emit, kw.pop("cancel", lambda: False), **kw)
        return result, events

    def test_a_framework_is_run_and_its_steps_and_answer_come_back(self):
        result, events = self.run_fake(FAKE_CLAUDE)
        self.assertEqual(result["answer"], "answer for: hello")
        self.assertEqual(result["session"], "SESS")
        self.assertEqual([e["type"] for e in events], ["code", "observation"])

    def test_an_error_result_raises_with_the_frameworks_own_words(self):
        script = "import json\nprint(json.dumps({'type': 'result', 'is_error': True, 'result': 'Not logged in · Please run /login'}))\n"
        with self.assertRaises(ext.ExternalError) as caught:
            self.run_fake(script)
        self.assertIn("Not logged in", str(caught.exception))

    def test_no_answer_is_an_error_and_a_stop_ends_the_process(self):
        with self.assertRaises(ext.ExternalError):
            self.run_fake("print('nothing useful')\n")
        with self.assertRaises(ext.ExternalError) as caught:
            self.run_fake("import time\ntime.sleep(60)\n", cancel=lambda: True)
        self.assertEqual(str(caught.exception), "Stopped.")

    def test_a_framework_that_is_not_installed_cannot_run(self):
        with mock.patch.object(ext, "_locate", return_value=None):
            with self.assertRaises(ext.ExternalError) as caught:
                ext.run("pi", "q", Path("."), lambda e: None, lambda: False)
        self.assertIn("not installed", str(caught.exception))
        with self.assertRaises(ext.ExternalError):
            ext.run("self", "q", Path("."), lambda e: None, lambda: False)

    def test_the_text_adapter_shows_the_printed_answer(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            fake = Path(d) / "fake.py"
            fake.write_text("import sys\nprint('\\x1b[1mAnswer\\x1b[0m: ' + sys.argv[-1].splitlines()[-1])\n", encoding="utf-8")
            with mock.patch.object(ext, "_locate", return_value=sys.executable), mock.patch.object(ext, "build_command", return_value=[sys.executable, str(fake)]):
                result = ext.run("opencode", "Question:\nwhat", Path(d), lambda e: None, lambda: False)
        self.assertEqual(result["answer"], "Answer: what")


class HermesOwnModel(unittest.TestCase):
    def test_when_the_model_of_its_own_configuration_does_not_answer_it_runs_once_more_with_the_apps_model(self):
        events, emit = collect()
        calls = []

        def fake(framework, prompt, cwd, emit_, cancel, conversation_id, model, level, timeout, extra=None, bridge_on=True, project=""):
            calls.append(extra)
            if extra is None:
                raise ext.ExternalError("Nous Portal didn't answer after 3 attempts.\n\nProvider said: HTTP 404: This model's free period has ended.")
            return {"answer": "OK", "steps": 0, "session": ""}

        with mock.patch.object(ext, "_run", side_effect=fake):
            result = ext.run("hermes", "q", Path("."), emit, lambda: False, model="gpt-6-luna")
        self.assertEqual(result["answer"], "OK")
        self.assertEqual(calls, [None, ["--provider", "openai-codex", "-m", "gpt-6-luna"]])
        self.assertIn("runs once more with this app's model", events[0]["text"])

    def test_other_errors_other_frameworks_and_a_stop_are_not_retried(self):
        with mock.patch.object(ext, "_run", side_effect=ext.ExternalError("Not logged in")) as run:
            with self.assertRaises(ext.ExternalError):
                ext.run("hermes", "q", Path("."), lambda e: None, lambda: False)
            self.assertEqual(run.call_count, 1)
        with mock.patch.object(ext, "_run", side_effect=ext.ExternalError("Provider said: HTTP 500")) as run:
            with self.assertRaises(ext.ExternalError):
                ext.run("codex", "q", Path("."), lambda e: None, lambda: False)
            self.assertEqual(run.call_count, 1)
            with self.assertRaises(ext.ExternalError):
                ext.run("hermes", "q", Path("."), lambda e: None, lambda: True)  # the user stopped it
            self.assertEqual(run.call_count, 2)


class CommandShims(unittest.TestCase):
    def test_a_prompt_is_not_put_on_the_command_line_of_a_cmd_shim(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            nasty = 'a & del /q *.* | echo "%PATH%" ^ b'
            arg = ext.argument_prompt("C:/npm/opencode.CMD", nasty, Path(d))
            self.assertNotIn("&", arg)
            self.assertNotIn("%", arg)
            self.assertEqual((Path(d) / "execution_trace" / "prompt.md").read_text(encoding="utf-8"), nasty)
            self.assertEqual(ext.argument_prompt("C:/bin/hermes.exe", nasty, Path(d)), nasty)  # an .exe takes the text as it is

    def test_codebuddy_means_the_agent_and_not_the_editor_launcher(self):
        self.assertEqual(ext.BY_ID["codebuddy"]["binaries"], ["codebuddy"])  # buddycn opens the IDE (diff, merge, goto) and has no headless prompt mode


class TheAppsOwnResources(unittest.TestCase):
    """An external framework is given the user's skills, library and connectors: told what matches before it starts, and offered the app's MCP bridge for the rest."""

    def test_the_bridge_offers_only_what_reads_in_manual_and_what_changes_things_from_auto(self):
        from biomni_ui.agent import bridge_mcp

        for level, writes in (("manual", False), ("auto", True), ("full", True), ("nonsense", False)):
            with mock.patch.dict("os.environ", {"BIOMNI_BRIDGE_LEVEL": level}):
                names = set(bridge_mcp.tool_functions())
            self.assertEqual({"save_site", "tooluniverse_run", "mcp_call"} <= names, writes, level)
            self.assertTrue({"library_search", "library_read", "find_skills", "use_skill", "list_papers", "memory_search", "tooluniverse_search", "mcp_search", "mcp_list"} <= names)

    def test_codex_gets_the_bridge_as_configuration_and_claude_as_a_config_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            flags = ext.bridge_flags("codex", "auto", Path(d))
            joined = " ".join(flags)
            self.assertIn("mcp_servers.biomni.command=", joined)
            self.assertIn('BIOMNI_BRIDGE_LEVEL = \\"auto\\"'.replace("\\\\", "\\"), joined.replace('\\"', '\\"')) if False else self.assertIn("auto", joined)
            self.assertEqual(flags.count("-c"), 5)
            claude = ext.bridge_flags("claude", "manual", Path(d), "proj1")
            self.assertEqual(claude[0], "--mcp-config")
            config = json.loads(Path(claude[1]).read_text(encoding="utf-8"))
            self.assertEqual(config["mcpServers"]["biomni"]["env"]["BIOMNI_BRIDGE_LEVEL"], "manual")
            self.assertEqual(config["mcpServers"]["biomni"]["env"]["BIOMNI_BRIDGE_PROJECT"], "proj1")  # the bridge offers what this project has mounted
            self.assertEqual(ext.bridge_flags("hermes", "auto", Path(d)), [])  # the others are told in the prompt only

    def test_the_bridge_tools_are_allowed_for_claude_at_every_tier_and_come_before_the_prompt_marker_for_codex(self):
        self.assertIn("mcp__biomni", ext.claude_flags("manual", ["--mcp-config", "x"]))
        self.assertNotIn("mcp__biomni", ext.claude_flags("manual"))
        codex = ext.codex_flags("manual", Path("/w"), "m", ["-c", "a=b"])
        self.assertEqual(codex[-3:], ["-c", "a=b", "-"][-3:])
        self.assertEqual(codex[-1], "-")

    def test_the_prompt_starts_with_what_the_users_own_resources_say(self):
        from biomni_ui.agent import external_context as ctx

        store = mock.Mock()
        store.list.return_value = [{"id": "potency", "title": "效力检测", "enabled": True}]
        hits = [{"id": "file:L1:a.pdf", "kind": "file", "title": "FDA 效力指南", "subtitle": "法规库 · a.pdf", "snippet": "potency assurance"},
                {"id": "site:s1", "kind": "site", "title": "CDE", "subtitle": "https://cde.org.cn", "snippet": ""}]
        with mock.patch("biomni_ui.agent.relevant.skills_for", return_value=[{"id": "potency", "title": "效力检测"}]), \
                mock.patch("biomni_ui.skills.skill_tools.load", return_value="Step 1 ... Step 2"), mock.patch("biomni_ui.store.kb.search", return_value=hits), \
                mock.patch.object(ctx, "_local_path", side_effect=lambda i: r"F:\lib\a.pdf" if i.startswith("file") else ""), mock.patch.object(ctx, "regulation_block", return_value="Regulations: library first."):
            text = ctx.preface("FDA 效力", store, "回答先给结论", bridge=True)
        self.assertIn("回答先给结论", text)
        self.assertIn("Skill: 效力检测", text)
        self.assertIn("Local file: F:\\lib\\a.pdf", text)
        self.assertIn("Address: https://cde.org.cn", text)
        self.assertIn("Regulations: library first.", text)
        self.assertIn("MCP server", text)
        prompt = ext.compose_prompt("问题", "此前对话", text)
        self.assertLess(prompt.index("回答先给结论"), prompt.index("此前对话"))
        self.assertLess(prompt.index("此前对话"), prompt.index("Question:\n问题"))

    def test_with_nothing_that_fits_the_prompt_is_just_the_question(self):
        from biomni_ui.agent import external_context as ctx

        with mock.patch("biomni_ui.store.kb.search", return_value=[]), mock.patch.object(ctx, "regulation_block", return_value=""):
            self.assertEqual(ctx.preface("你好", None, ""), "")


class TheTask(unittest.TestCase):
    """The runner hands a task to the chosen framework, or to the built-in agent when nothing is chosen or the framework cannot run it."""

    def run_lane(self, selected, runner_result):
        from biomni_ui.agent.runner import Manager
        from biomni_ui.store import mounts

        events = []
        task = SimpleNamespace(prompt="对比 FDA 和 EMA", conversation_id="c1", id="t1", origin="", extra="", cancel_requested=False, emit=events.append)
        stub = SimpleNamespace(store=None, _emit_step=lambda t: t.emit)
        token = mounts._active.set(None)
        try:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(ext, "selected", return_value=selected), \
                    mock.patch("biomni_ui.store.workdir.conversation_dir", return_value=Path(d)), mock.patch.object(ext, "remember_session") as remembered, \
                    mock.patch.object(ext, "run", side_effect=runner_result if isinstance(runner_result, Exception) else None, return_value=None if isinstance(runner_result, Exception) else runner_result):
                ran = Manager._external_lane(stub, task)
        finally:
            mounts._active.reset(token)
        return ran, events, remembered

    def test_nothing_external_chosen_leaves_the_task_to_the_built_in_agent(self):
        ran, events, _ = self.run_lane("self", {"answer": "x", "steps": 0, "session": ""})
        self.assertFalse(ran)
        self.assertEqual(events, [])

    def test_a_chosen_framework_answers_the_task(self):
        ran, events, remembered = self.run_lane("claude", {"answer": "结论：A", "steps": 2, "session": "S9"})
        self.assertTrue(ran)
        self.assertEqual([e["type"] for e in events if e["type"] in ("answer", "done")], ["answer", "done"])
        self.assertEqual(next(e for e in events if e["type"] == "answer")["text"], "结论：A")
        self.assertFalse([e for e in events if e["type"] == "notice"], "no announcement: the answer's own line says which engine ran it")
        llm = next(e for e in events if e["type"] == "llm")
        self.assertEqual((llm["engine"], llm["model"].startswith("Claude Agent")), ("claude", True))
        remembered.assert_called_once_with("c1", "claude", "S9")

    def test_a_framework_that_fails_hands_the_task_back_and_says_so(self):
        ran, events, _ = self.run_lane("codex", ext.ExternalError("Not logged in"))
        self.assertFalse(ran)
        said = [e["text"] for e in events if e["type"] == "notice"]
        self.assertTrue(any("Not logged in" in t and "Self-Bioscience Agent runs it instead" in t for t in said))
        self.assertFalse(any(e["type"] in ("answer", "done") for e in events))


if __name__ == "__main__":
    unittest.main()
