"""Choosing a model or a reasoning effort while a task runs: the choice is accepted (it is for the next task), and a running task is not touched.
Before, both routes refused with 409 whenever any task was running, so a second task could not pick its own model or effort."""

import unittest
from unittest import mock
from unittest.mock import PropertyMock

from biomni_ui import server as srv


class ChoiceWhileBusy(unittest.TestCase):
    def setUp(self):
        busy = mock.patch.object(type(srv.manager), "busy", new_callable=PropertyMock, return_value=True)
        busy.start()
        self.addCleanup(busy.stop)
        view = mock.patch.object(srv, "_models_view", return_value={"ok": True})
        view.start()
        self.addCleanup(view.stop)

    def test_the_active_model_can_be_chosen_while_a_task_runs(self):
        with mock.patch.object(srv, "ui_settings") as settings, mock.patch.object(srv, "_build_llm", return_value=object()), \
                mock.patch.object(srv, "models") as models, mock.patch.object(srv, "_active_entry", return_value=None):
            models.get.return_value = {"id": "m1", "source": "Codex", "model": "gpt-6-luna", "label": "x", "cost": "included", "provider": ""}
            out = srv.set_active(srv.ActiveIn(id="m1"))
        self.assertEqual(out, {"ok": True})  # not a 409

    def test_the_effort_can_be_chosen_while_a_task_runs(self):
        with mock.patch.object(srv, "_validated_effort", return_value="high") as validated, mock.patch.object(srv, "models") as models, \
                mock.patch.object(srv, "_active_entry", return_value=None):
            models.get.return_value = {"id": "m1", "source": "Codex", "model": "gpt-6-luna"}
            out = srv.set_model_effort("m1", srv.EffortIn(effort="high"))
        validated.assert_called_once()
        self.assertEqual(out, {"ok": True})


if __name__ == "__main__":
    unittest.main()
