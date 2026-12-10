import unittest
from unittest import mock

from biomni_ui.agent import native_agent
from biomni_ui.core import settings


class LibraryAccess(unittest.TestCase):
    def test_the_switch_is_on_by_default(self):
        self.assertTrue(settings.DEFAULTS["library_access"])
        self.assertIn("library_access", settings.BOOL_KEYS)

    def test_the_library_tools_are_not_offered_when_the_switch_is_off(self):
        with mock.patch.object(native_agent, "_switch", lambda key: False), \
                mock.patch("biomni_ui.store.kb.has_items", return_value=True):
            self.assertFalse(native_agent._libraries_on())

    def test_the_library_tools_are_offered_when_on_and_a_library_exists(self):
        with mock.patch.object(native_agent, "_switch", lambda key: True), \
                mock.patch("biomni_ui.store.kb.has_items", return_value=True):
            self.assertTrue(native_agent._libraries_on())

    def test_no_library_means_no_library_tools_even_when_on(self):
        with mock.patch.object(native_agent, "_switch", lambda key: True), \
                mock.patch("biomni_ui.store.kb.has_items", return_value=False):
            self.assertFalse(native_agent._libraries_on())


if __name__ == "__main__":
    unittest.main()
