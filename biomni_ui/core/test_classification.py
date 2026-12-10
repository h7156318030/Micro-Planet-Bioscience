import os
import unittest

from biomni_ui.core import classification


class FakeStore:
    def __init__(self):
        self.data = {}

    def load_json(self, name, base=None):
        return self.data.get(name)

    def save_json(self, name, obj, base=None):
        self.data[name] = obj

    def delete(self, name, base=None):
        self.data.pop(name, None)


class ClassificationConfig(unittest.TestCase):
    def setUp(self):
        self._real = classification.secrets_store
        classification.secrets_store = FakeStore()
        self._env = os.environ.pop(classification.ENV_KEY, None)

    def tearDown(self):
        classification.secrets_store = self._real
        os.environ.pop(classification.ENV_KEY, None)
        if self._env is not None:
            os.environ[classification.ENV_KEY] = self._env

    def test_by_default_nothing_is_sent_because_there_is_no_key(self):
        state = classification.public_state()
        self.assertFalse(state["active"])
        self.assertFalse(state["key_saved"])
        self.assertEqual(state["model"], "jev-1.14.0")  # a pinned version, not the moving alias
        self.assertEqual(state["base_url"], "https://api.typesafe.ai")
        self.assertFalse(classification.use_for("route"))

    def test_a_saved_key_turns_the_service_on_and_is_never_shown(self):
        state = classification.update({"api_key": " tsk-secret "})
        self.assertTrue(state["active"])
        self.assertTrue(state["key_saved"])
        self.assertNotIn("tsk-secret", str(state))
        self.assertEqual(classification.api_key(), "tsk-secret")
        self.assertTrue(classification.use_for("route"))
        self.assertTrue(classification.use_for("select"))

    def test_the_environment_key_wins_and_an_empty_string_removes_the_saved_one(self):
        classification.update({"api_key": "saved"})
        os.environ[classification.ENV_KEY] = "from-env"
        self.assertEqual(classification.api_key(), "from-env")
        self.assertTrue(classification.public_state()["key_from_env"])
        del os.environ[classification.ENV_KEY]
        classification.update({"api_key": ""})
        self.assertFalse(classification.active())

    def test_the_master_switch_and_each_purpose_can_be_turned_off(self):
        classification.update({"api_key": "k"})
        classification.update({"route_tasks": False})
        self.assertFalse(classification.use_for("route"))
        self.assertTrue(classification.use_for("select"))
        classification.update({"enabled": False})
        self.assertFalse(classification.active())
        self.assertFalse(classification.use_for("select"))

    def test_values_that_are_not_allowed_are_refused(self):
        with self.assertRaises(ValueError):
            classification.update({"provider": "other"})
        with self.assertRaises(ValueError):
            classification.update({"model": "bad model!"})
        with self.assertRaises(ValueError):
            classification.update({"base_url": "http://example.org"})
        classification.update({"provider": "custom", "base_url": "http://localhost:9000/"})
        self.assertEqual(classification.config()["base_url"], "http://localhost:9000")

    def test_the_typesafe_provider_always_uses_its_own_address(self):
        classification.update({"provider": "custom", "base_url": "https://my.example.org"})
        classification.update({"provider": "typesafe"})
        self.assertEqual(classification.config()["base_url"], "https://api.typesafe.ai")


if __name__ == "__main__":
    unittest.main()
