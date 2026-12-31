"""Unit tests for Supabase cloud authentication, tamper protection, and offline grace."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from biomni_ui.core import account


def _mock_resp(status_code: int, payload: dict | list) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = payload
    return r


class TestSupabaseAccount(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.acct = root / "account.json"
        self.pending = root / "pending_profile.json"
        self.csv = root / "registered_users.csv"
        self.sec = root / "account_hmac.key"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_initial_unregistered_and_legacy_local_rejected(self) -> None:
        # Verification-code gate is removed: local desktop workspace is unlocked immediately.
        st = account.status(account_file=self.acct, secret_file=self.sec)
        self.assertTrue(st["registered"])
        self.assertTrue(st["dev_skip"])
        self.assertTrue(st["verification_removed"])

        # Legacy v0.2 unverified local-only account.json is still not trusted as a cloud user
        self.acct.write_text(json.dumps({"user": {"email": "fake@a.b", "tier": "free"}, "token": "mpb1.abc"}), encoding="utf-8")
        st2 = account.status(account_file=self.acct, secret_file=self.sec)
        self.assertIsNone(st2["user"])

    def test_signup_validation(self) -> None:
        with self.assertRaises(ValueError):
            account.signup(email="bad-email", password="secret123", name="Dr. A", consent_privacy=True)
        with self.assertRaises(ValueError):
            account.signup(email="a@lab.edu", password="123", name="Dr. A", consent_privacy=True)
        with self.assertRaises(ValueError):
            account.signup(email="a@lab.edu", password="secret123", name="", consent_privacy=True)
        with self.assertRaises(ValueError):
            account.signup(email="a@lab.edu", password="secret123", name="Dr. A", consent_privacy=False)

    @patch("biomni_ui.core.account.httpx.Client")
    def test_signup_requires_email_verification_then_signin_syncs_profile(self, mock_client_cls: MagicMock) -> None:
        client = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client

        # Step 1: signup returns user without access_token (email verification sent)
        client.post.return_value = _mock_resp(200, {
            "id": "uuid-1234",
            "email": "dr.lin@tsinghua.edu.cn",
            "identities": [{"id": "id-1"}],
        })
        res = account.signup(
            email="dr.lin@tsinghua.edu.cn",
            password="Password123!",
            name="Dr. Lin",
            role="pi",
            institution="Tsinghua University",
            research_field="Oncology",
            consent_privacy=True,
            redirect_to="http://localhost:13002/auth/callback",
            account_file=self.acct,
            pending_file=self.pending,
            csv_path=self.csv,
            secret_file=self.sec,
        )
        self.assertEqual(res["status"], "verification_required")
        self.assertFalse(res["registered"])
        self.assertTrue(self.pending.is_file())
        self.assertFalse(self.acct.is_file())

        # Step 2: signin before confirming email returns clear error
        client.post.return_value = _mock_resp(400, {"error_code": "email_not_confirmed", "msg": "Email not confirmed"})
        with self.assertRaises(ValueError) as ctx:
            account.signin(
                email="dr.lin@tsinghua.edu.cn",
                password="Password123!",
                account_file=self.acct,
                pending_file=self.pending,
                csv_path=self.csv,
                secret_file=self.sec,
            )
        self.assertIn("not verified", str(ctx.exception).lower())

        # Step 3: after user clicks confirmation link, signin succeeds & upserts researcher_profiles
        client.post.side_effect = [
            _mock_resp(200, {
                "access_token": "sb-jwt-token",
                "refresh_token": "sb-refresh-token",
                "expires_in": 3600,
                "user": {
                    "id": "uuid-1234",
                    "email": "dr.lin@tsinghua.edu.cn",
                    "email_confirmed_at": "2026-12-15T10:00:00Z",
                    "user_metadata": {"name": "Dr. Lin", "role": "pi", "institution": "Tsinghua University"},
                },
            }),
            _mock_resp(201, [{
                "id": "uuid-1234",
                "email": "dr.lin@tsinghua.edu.cn",
                "name": "Dr. Lin",
                "role": "pi",
                "institution": "Tsinghua University",
                "research_field": "Oncology",
                "tier": "pro",
            }]),
        ]
        client.get.return_value = _mock_resp(200, [])

        st = account.signin(
            email="dr.lin@tsinghua.edu.cn",
            password="Password123!",
            account_file=self.acct,
            pending_file=self.pending,
            csv_path=self.csv,
            secret_file=self.sec,
        )
        self.assertTrue(st["registered"])
        self.assertTrue(st["email_verified"])
        self.assertEqual(st["tier"], "pro")
        self.assertTrue(st["entitlements"]["cloud_sync"])
        self.assertFalse(self.pending.is_file())

        # Tampering with local tier invalidates HMAC seal (local workspace stays unlocked with user=None)
        raw = json.loads(self.acct.read_text(encoding="utf-8"))
        raw["user"]["tier"] = "team"
        self.acct.write_text(json.dumps(raw), encoding="utf-8")
        self.assertIsNone(account.status(account_file=self.acct, secret_file=self.sec)["user"])

    @patch("biomni_ui.core.account.httpx.Client")
    def test_callback_verifies_token_against_supabase(self, mock_client_cls: MagicMock) -> None:
        client = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client
        client.get.side_effect = [
            _mock_resp(200, {
                "id": "uuid-cb",
                "email": "postdoc@nih.gov",
                "user_metadata": {"name": "Alex", "role": "postdoc", "institution": "NIH"},
            }),
            _mock_resp(200, [{
                "id": "uuid-cb",
                "email": "postdoc@nih.gov",
                "name": "Alex",
                "role": "postdoc",
                "institution": "NIH",
                "research_field": "Immunology",
                "tier": "free",
            }]),
        ]
        client.patch.return_value = _mock_resp(200, [{
            "id": "uuid-cb",
            "email": "postdoc@nih.gov",
            "name": "Alex",
            "role": "postdoc",
            "institution": "NIH",
            "research_field": "Immunology",
            "tier": "free",
        }])

        st = account.complete_callback(
            access_token="valid-sb-jwt",
            refresh_token="valid-rt",
            account_file=self.acct,
            pending_file=self.pending,
            csv_path=self.csv,
            secret_file=self.sec,
        )
        self.assertTrue(st["registered"])
        self.assertEqual(st["user"]["email"], "postdoc@nih.gov")

        # Expired offline grace drops cached cloud session (local workspace stays unlocked with user=None)
        raw = json.loads(self.acct.read_text(encoding="utf-8"))
        raw["user"]["grace_until"] = int(time.time()) - 10
        raw["seal"] = account._sign_payload(raw["user"], self.sec)
        self.acct.write_text(json.dumps(raw), encoding="utf-8")
        self.assertIsNone(account.status(account_file=self.acct, secret_file=self.sec)["user"])


if __name__ == "__main__":
    unittest.main()
