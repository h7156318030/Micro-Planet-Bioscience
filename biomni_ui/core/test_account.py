"""Unit tests for v0.2.0 account registration, offline-grace HMAC tokens & CSV export."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import account


class TestAccountSystem(unittest.TestCase):
    def test_register_verify_export_and_signout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            acc_f = root / "account.json"
            csv_f = root / "users.csv"
            sec_f = root / "hmac.key"

            # Unregistered initially
            st0 = account.status(account_file=acc_f, secret_file=sec_f)
            self.assertFalse(st0["registered"])

            # Invalid email rejected
            with self.assertRaises(ValueError):
                account.register(email="bad-email", name="Alice", consent_privacy=True, account_file=acc_f, csv_path=csv_f, secret_file=sec_f)

            # Missing consent rejected
            with self.assertRaises(ValueError):
                account.register(email="alice@lab.org", name="Alice", consent_privacy=False, account_file=acc_f, csv_path=csv_f, secret_file=sec_f)

            # Valid registration succeeds and persists
            st1 = account.register(
                email="Alice@Lab.org",
                name="Dr. Alice Chen",
                role="pi",
                institution="Bio Institute",
                research_field="Oncology",
                consent_privacy=True,
                account_file=acc_f,
                csv_path=csv_f,
                secret_file=sec_f,
            )
            self.assertTrue(st1["registered"])
            self.assertEqual(st1["user"]["email"], "alice@lab.org")
            self.assertEqual(st1["tier"], "free")
            self.assertTrue(st1["entitlements"]["proactive_os_agent"])

            # CSV export contains the registered user
            csv_txt = account.export_registry_csv(csv_path=csv_f)
            self.assertIn("alice@lab.org", csv_txt)
            self.assertIn("Bio Institute", csv_txt)

            # Tampering invalidates token cleanly
            raw = acc_f.read_text(encoding="utf-8").replace('"tier": "free"', '"tier": "team"')
            acc_f.write_text(raw, encoding="utf-8")
            self.assertFalse(account.status(account_file=acc_f, secret_file=sec_f)["registered"])

            # Sign out cleans file
            st2 = account.sign_out(account_file=acc_f)
            self.assertFalse(st2["registered"])


if __name__ == "__main__":
    unittest.main()
