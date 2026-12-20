import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.store import recipes

TASK = SimpleNamespace(id="t1", conversation_id="c1", prompt="Compare the groups", mode="auto", delegation="auto", delegate_count=None, tools_off=["web_search"],
                       origin="", effort_override=None, allow_ask=True)
PROVIDER = {"kind": "chat endpoint", "host": "api.example.test", "protocol": "chat"}


def build(**kw):
    args = dict(model="model-a", effort="high", ceiling="high", provider=PROVIDER, roles={"subagent_max": 3, "result_check": True}, instructions="You are an agent. Private note: my patient list.")
    args.update(kw)
    return recipes.build(TASK, **args)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class Content(Base):
    def test_the_recipe_holds_the_settings_and_environment(self):
        r = build()
        self.assertEqual((r["task_id"], r["conversation_id"], r["prompt"]), ("t1", "c1", "Compare the groups"))
        self.assertEqual((r["model"]["name"], r["model"]["effort"], r["model"]["host"], r["model"]["protocol"]), ("model-a", "high", "api.example.test", "chat"))
        self.assertEqual(r["task"]["tools_off"], ["web_search"])
        self.assertEqual(r["roles"]["subagent_max"], 3)
        self.assertIn(r["permissions"]["action_tier"], ("manual", "auto", "full", "system"))
        self.assertIn(r["permissions"]["network"]["mode"], ("off", "allowlist", "strict"))
        self.assertIn("python", r["environment"])
        self.assertIn("app_version", r["environment"])
        self.assertTrue(r["environment"]["packages"])  # at least numpy or pandas is installed here

    def test_the_instructions_are_fingerprinted_not_copied(self):
        r = build()
        text = json.dumps(r)
        self.assertNotIn("my patient list", text)
        self.assertEqual(r["instructions"]["chars"], len("You are an agent. Private note: my patient list."))
        self.assertEqual(len(r["instructions"]["sha256"]), 64)
        self.assertNotEqual(build(instructions="another")["instructions"]["sha256"], r["instructions"]["sha256"])

    def test_no_secret_is_written(self):
        env = {"BIOMNI_UI_FLAG": "1", "BIOMNI_UI_PROVIDER_KEY": "sk-should-not-appear", "BIOMNI_UI_TOKEN": "tok", "OPENAI_API_KEY": "sk-also-not"}
        with mock.patch.dict(os.environ, env):
            text = json.dumps(build(roles={"api_key": "sk-in-roles", "subagent_max": 2}))
        self.assertIn("BIOMNI_UI_FLAG", text)
        for secret in ("sk-should-not-appear", "tok", "sk-also-not", "sk-in-roles"):
            self.assertNotIn(secret, text.replace("BIOMNI_UI_TOKEN", ""))


class Immutable(Base):
    def test_a_recipe_is_written_once_and_never_rewritten(self):
        first = build()
        path = recipes.write(self.dir, first)
        before = path.read_text(encoding="utf-8")
        second = build(model="model-b", effort="low")
        self.assertIsNone(recipes.write(self.dir, second))  # the task already has one
        self.assertEqual(path.read_text(encoding="utf-8"), before)
        self.assertEqual(recipes.read(self.dir, "t1")["recipe"]["model"]["name"], "model-a")

    def test_changing_the_settings_afterwards_does_not_change_an_old_recipe(self):
        with mock.patch("biomni_ui.agent.action_rules.current_tier", return_value="auto"), \
                mock.patch("biomni_ui.core.network_policy.load", return_value={"mode": "off", "hosts": []}):
            recipes.write(self.dir, build())
        with mock.patch("biomni_ui.agent.action_rules.current_tier", return_value="full"), \
                mock.patch("biomni_ui.core.network_policy.load", return_value={"mode": "strict", "hosts": ["a.example"]}):
            kept = recipes.read(self.dir, "t1")["recipe"]
            now = build()
        self.assertEqual(kept["permissions"]["action_tier"], "auto")
        self.assertEqual(kept["permissions"]["network"]["mode"], "off")
        self.assertEqual(now["permissions"]["action_tier"], "full")  # the new setting is real, the old record is untouched

    def test_the_end_of_a_task_goes_to_its_own_file_and_the_recipe_is_unchanged(self):
        path = recipes.write(self.dir, build())
        before = path.read_text(encoding="utf-8")
        recipes.finish(self.dir, "t1", {"steps": 7, "answer": recipes.fingerprint("done"), "files": ["a.csv"]})
        recipes.finish(self.dir, "t1", {"steps": 99})  # ignored: written once
        self.assertEqual(path.read_text(encoding="utf-8"), before)
        kept = recipes.read(self.dir, "t1")
        self.assertEqual((kept["end"]["steps"], kept["end"]["files"]), (7, ["a.csv"]))

    def test_a_task_without_a_recipe_reads_as_none(self):
        self.assertIsNone(recipes.read(self.dir, "unknown"))

    def test_a_task_that_has_not_ended_has_no_end_record(self):
        recipes.write(self.dir, build())
        self.assertIsNone(recipes.read(self.dir, "t1")["end"])

    def test_a_task_id_cannot_escape_the_folder(self):
        evil = build()
        evil["task_id"] = "../../outside"
        path = recipes.write(self.dir, evil)
        self.assertEqual(path.parent, self.dir / "execution_trace" / "recipes")


class Listing(Base):
    def test_recipes_are_listed_newest_first_with_their_state(self):
        for i, (tid, created) in enumerate((("t1", 100.0), ("t2", 200.0))):
            r = build()
            r.update(task_id=tid, created=created)
            recipes.write(self.dir, r)
        recipes.finish(self.dir, "t1", {"steps": 1})
        rows = recipes.listing(self.dir)
        self.assertEqual([(r["task_id"], r["finished"]) for r in rows], [("t2", False), ("t1", True)])
        self.assertEqual(rows[0]["model"], "model-a")

    def test_differences_say_what_changed_since_the_run(self):
        then = build()
        now = build(model="model-b", effort="low")
        now["permissions"] = {**now["permissions"], "action_tier": "full" if then["permissions"]["action_tier"] != "full" else "auto"}
        lines = recipes.differences(then, now)
        self.assertTrue(any(l.startswith("model: model-a then, model-b now") for l in lines))
        self.assertTrue(any(l.startswith("effort: high then, low now") for l in lines))
        self.assertTrue(any(l.startswith("action tier") for l in lines))
        self.assertEqual(recipes.differences(then, then), [])


class InTheRunner(Base):
    """The recipe is written by a real task run (the native loop is scripted), once, with the settings of that run."""

    def run_task(self, answer="done"):
        from biomni_ui.agent.runner import Manager
        from biomni_ui.agent.test_runner import collect, native_model, use_native

        use_native(self, [answer], steps=[{"type": "code", "language": "python", "code": "print(1)"}, {"type": "observation", "text": "1", "files": []}])
        task = Manager(native_model).start("who is better?")
        collect(task)
        return task

    def test_a_run_leaves_a_recipe_and_an_end_record(self):
        with mock.patch("biomni_ui.store.workdir.results_base", return_value=self.dir):
            task = self.run_task("The groups differ.")
            from biomni_ui.store import workdir

            kept = recipes.read(workdir.conversation_dir(task.conversation_id), task.id)
        self.assertIsNotNone(kept)
        r = kept["recipe"]
        self.assertEqual((r["task_id"], r["prompt"], r["model"]["name"], r["model"]["host"]), (task.id, "who is better?", "test-model", "127.0.0.1"))
        self.assertEqual(r["model"]["kind"], "chat endpoint")
        self.assertEqual(kept["end"]["answer"], recipes.fingerprint("The groups differ."))
        self.assertEqual(kept["end"]["verification_problems"], [])

    def test_a_recipe_that_cannot_be_written_does_not_stop_the_task(self):
        with mock.patch("biomni_ui.store.workdir.results_base", return_value=self.dir), mock.patch.object(recipes, "write", side_effect=OSError("disk full")):
            task = self.run_task("still answered")
        answers = [e for e in task.events if e.get("type") == "answer"]
        self.assertTrue(answers and answers[0]["text"].startswith("still answered"))


if __name__ == "__main__":
    unittest.main()
