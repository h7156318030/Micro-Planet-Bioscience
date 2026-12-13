"""Unit tests for v0.2.0 OS-Level System Operator, Highest-Privilege Tier, Proactive OS Tools & Kilo Auto-Best."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from biomni_ui.agent import action_rules, assistant, proactive_tools
from biomni_ui.models import kilo_selector
from biomni_ui.tools import os_operator


class TestV020SystemOperatorAndKilo(unittest.TestCase):
    def tearDown(self) -> None:
        os_operator.set_paused(False)

    def test_system_tier_and_emergency_pause(self) -> None:
        self.assertIn("system", action_rules.TIERS)
        # In system tier, even system-level commands are permitted
        dec, reason = action_rules.decide("reg add HKCU\\Software\\Test", Path.cwd(), tier="system")
        self.assertEqual(dec, action_rules.ALLOW)
        self.assertEqual(reason, "")

        # Instant emergency pause immediately blocks system tier actions
        os_operator.set_paused(True)
        dec2, reason2 = action_rules.decide("echo hello", Path.cwd(), tier="system")
        self.assertEqual(dec2, action_rules.DENY)
        self.assertIn("pause", reason2.lower())

        # Standard auto tier still blocks system changes
        os_operator.set_paused(False)
        dec3, _ = action_rules.decide("reg add HKCU\\Software\\Test", Path.cwd(), tier="auto")
        self.assertEqual(dec3, action_rules.DENY)

    def test_os_system_info_and_proactive_tool_dispatch(self) -> None:
        names = set(proactive_tools.NAMES)
        for expected in ("os_system_info", "os_windows", "os_processes", "os_clipboard", "os_notify", "os_shell"):
            self.assertIn(expected, names)

        raw = assistant.agent_tool("os_system_info", {}, "quick")
        data = json.loads(raw)
        self.assertIn("os", data)
        self.assertIn("cpu_count", data)
        self.assertIn("disks", data)
        self.assertIsInstance(data["disks"], list)

    def test_os_processes_blocks_protected_pids(self) -> None:
        res = os_operator.os_processes("kill", pid=0)
        self.assertFalse(res["ok"])

    def test_os_operator_pause_blocks_shell(self) -> None:
        os_operator.set_paused(True)
        res = os_operator.os_shell("echo test")
        self.assertFalse(res["ok"])
        self.assertIn("paused", res["error"].lower())

    def test_kilo_curated_free_models_have_fast_default(self) -> None:
        curated = kilo_selector.list_curated()
        self.assertGreaterEqual(len(curated), 3)
        self.assertEqual(curated[0]["model"], "nvidia/nemotron-3.5-lightning:free")
        self.assertTrue(all(m["model"].endswith(":free") for m in curated))


if __name__ == "__main__":
    unittest.main()
