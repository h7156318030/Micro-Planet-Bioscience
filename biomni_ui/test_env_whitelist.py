"""The shell and the Python session the agent controls do not inherit model or other credential variables."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import native_agent
from biomni_ui.core.secrets_store import TOOL_TOKENS, child_environment


class Filter(unittest.TestCase):
    def test_credential_names_are_removed_and_ordinary_names_kept(self):
        with mock.patch.dict(os.environ, {"FAKE_SERVICE_KEY": "abc", "FAKE_PASSWORD": "p", "BIOMNI_DATA_PATH": "/data"}, clear=False):
            env = child_environment()
        self.assertNotIn("FAKE_SERVICE_KEY", env)
        self.assertNotIn("FAKE_PASSWORD", env)
        self.assertEqual(env.get("BIOMNI_DATA_PATH"), "/data")

    def test_tool_tokens_stay_because_the_bundled_tools_need_them(self):
        self.assertIn("SYNAPSE_AUTH_TOKEN", TOOL_TOKENS)
        with mock.patch.dict(os.environ, {"SYNAPSE_AUTH_TOKEN": "t"}, clear=False):
            self.assertEqual(child_environment().get("SYNAPSE_AUTH_TOKEN"), "t")

    def test_model_provider_keys_are_removed(self):
        names = {"OPENAI_API_KEY": "a", "ANTHROPIC_API_KEY": "b", "BIOMNI_CUSTOM_API_KEY": "c", "GROQ_API_KEY": "d"}
        with mock.patch.dict(os.environ, names, clear=False):
            env = child_environment()
        for n in names:
            self.assertNotIn(n, env)

    def test_the_given_mapping_is_copied_not_changed(self):
        base = {"X_TOKEN": "1", "Y": "2"}
        self.assertEqual(child_environment(base), {"Y": "2"})
        self.assertIn("X_TOKEN", base)


class ShellEnvironment(unittest.TestCase):
    def test_bash_does_not_see_a_fake_credential(self):
        if native_agent.bash_path() is None:
            self.skipTest("bash is not installed here")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.dict(os.environ, {"FAKE_SERVICE_KEY": "very-secret-value"}, clear=False):
            out = native_agent.run_bash("env", Path(d))
        self.assertNotIn("FAKE_SERVICE_KEY", out)
        self.assertNotIn("very-secret-value", out)


if __name__ == "__main__":
    unittest.main()
