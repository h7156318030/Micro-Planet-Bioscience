import unittest

from biomni_ui.core import literature_access


class FakeStore:
    def __init__(self):
        self.data = {}

    def load_json(self, name, base=None):
        return self.data.get(name)

    def save_json(self, name, obj, base=None):
        self.data[name] = obj

    def delete(self, name, base=None):
        self.data.pop(name, None)


class LiteratureAccessTest(unittest.TestCase):
    def setUp(self):
        self._real = literature_access.secrets_store
        literature_access.secrets_store = FakeStore()

    def tearDown(self):
        literature_access.secrets_store = self._real

    def test_empty_by_default(self):
        self.assertEqual(literature_access.public_state(), {"contact_email": "", "ncbi_key_saved": False})
        self.assertEqual(literature_access.ncbi_params(), {})
        self.assertEqual(literature_access.mailto_param(), {})

    def test_saves_and_never_reports_the_key(self):
        state = literature_access.update(" me@lab.org ", "SECRET-KEY")
        self.assertEqual(state, {"contact_email": "me@lab.org", "ncbi_key_saved": True})
        self.assertNotIn("SECRET-KEY", str(state))
        self.assertEqual(literature_access.ncbi_params(), {"api_key": "SECRET-KEY"})
        self.assertEqual(literature_access.mailto_param(), {"mailto": "me@lab.org"})

    def test_none_keeps_and_empty_clears(self):
        literature_access.update("me@lab.org", "K")
        self.assertEqual(literature_access.update(None, None)["contact_email"], "me@lab.org")
        state = literature_access.update("", "")
        self.assertEqual(state, {"contact_email": "", "ncbi_key_saved": False})
        self.assertEqual(literature_access.ncbi_params(), {})


if __name__ == "__main__":
    unittest.main()
