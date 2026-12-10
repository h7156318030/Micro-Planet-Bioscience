"""Encrypted credential storage: nothing is written in plain text, plain files are migrated, and nothing real is touched."""

import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import secrets_store
from biomni_ui.models import chatgpt_api as api
from biomni_ui.models.providers import ProviderStore

SECRET = "sk-test-secret-value-1234567890"


class EncryptedFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / "secrets"

    def test_roundtrip_and_no_plain_text_on_disk(self):
        secrets_store.save_json("thing", {"api_key": SECRET}, self.base)
        raw = (self.base / "thing.bin").read_bytes()
        self.assertNotIn(SECRET.encode(), raw)
        self.assertEqual(secrets_store.load_json("thing", self.base), {"api_key": SECRET})

    def test_a_refused_replace_is_retried_and_does_not_lose_the_update(self):
        from unittest import mock

        real = Path.replace
        calls = {"n": 0}

        def flaky(self_, target):
            calls["n"] += 1
            if calls["n"] <= 3:
                raise PermissionError(5, "access denied")  # a scanner holds the file for a moment
            return real(self_, target)

        with mock.patch.object(Path, "replace", flaky):
            secrets_store.save_json("thing", {"a": 1}, self.base)
        self.assertEqual(secrets_store.load_json("thing", self.base), {"a": 1})
        self.assertEqual([p.name for p in self.base.iterdir()], ["thing.bin"])  # no temp file left behind

    def test_a_replace_that_never_works_falls_back_to_writing_in_place(self):
        from unittest import mock

        with mock.patch.object(Path, "replace", side_effect=PermissionError(5, "access denied")), mock.patch.object(secrets_store.time, "sleep"):
            secrets_store.save_json("thing", {"b": 2}, self.base)
        self.assertEqual(secrets_store.load_json("thing", self.base), {"b": 2})
        self.assertEqual([p.name for p in self.base.iterdir()], ["thing.bin"])

    def test_writers_in_two_threads_do_not_share_a_temp_file(self):
        import threading

        errors = []

        def write(i):
            try:
                for k in range(30):
                    secrets_store.save_json("thing", {"w": i, "k": k}, self.base)
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        ts = [threading.Thread(target=write, args=(i,)) for i in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertIn("w", secrets_store.load_json("thing", self.base))

    def test_unknown_bytes_are_refused(self):
        with self.assertRaises(ValueError):
            secrets_store.unprotect(b"not ours")

    def test_missing_file_reads_as_none(self):
        self.assertIsNone(secrets_store.load_json("absent", self.base))
        self.assertFalse(secrets_store.exists("absent", self.base))

    def test_plain_file_is_migrated_and_removed(self):
        plain = Path(self.tmp.name) / "old.json"
        plain.write_text(json.dumps({"access_token": SECRET}), encoding="utf-8")
        migrated = secrets_store.migrate_plain(plain, "old", self.base)
        self.assertEqual(migrated, {"access_token": SECRET})
        self.assertFalse(plain.exists())
        self.assertEqual(secrets_store.load_json("old", self.base), {"access_token": SECRET})

    def test_nothing_to_migrate_is_a_no_op(self):
        self.assertIsNone(secrets_store.migrate_plain(Path(self.tmp.name) / "none.json", "none", self.base))


class TokensAndProviders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def test_chatgpt_tokens_are_saved_encrypted_next_to_the_given_path(self):
        p = Path(self.tmp.name) / "login.json"
        api.save_tokens({"access_token": SECRET, "refresh_token": "r"}, p)
        self.assertTrue((Path(self.tmp.name) / "login.bin").is_file())
        self.assertNotIn(SECRET.encode(), (Path(self.tmp.name) / "login.bin").read_bytes())
        self.assertEqual(api.load_tokens(p)["access_token"], SECRET)
        api.logout(p)
        self.assertFalse(api.is_logged_in(p))

    def test_provider_keys_are_not_in_the_provider_file_and_still_work(self):
        path = Path(self.tmp.name) / "providers.json"
        store = ProviderStore(path)
        store.add("DeepSeek", "https://api.deepseek.com/v1", SECRET, preset="deepseek")
        self.assertNotIn(SECRET, path.read_text(encoding="utf-8"))
        self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["providers"][0]["has_key"])
        self.assertEqual(ProviderStore(path).credentials("deepseek"), ("https://api.deepseek.com/v1", SECRET))

    def test_plain_keys_written_by_an_earlier_version_are_moved_on_first_read(self):
        path = Path(self.tmp.name) / "providers.json"
        path.write_text(json.dumps({"providers": [
            {"id": "deepseek", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "api_key": SECRET, "local": False}
        ]}), encoding="utf-8")
        self.assertEqual(ProviderStore(path).credentials("deepseek"), ("https://api.deepseek.com/v1", SECRET))
        self.assertNotIn(SECRET, path.read_text(encoding="utf-8"))
        self.assertEqual(ProviderStore(path).credentials("deepseek")[1], SECRET)

    def test_deleting_a_provider_drops_its_key(self):
        path = Path(self.tmp.name) / "providers.json"
        store = ProviderStore(path)
        store.add("DeepSeek", "https://api.deepseek.com/v1", SECRET, preset="deepseek")
        store.delete("deepseek")
        name, base = store._keys_slot()
        self.assertIsNone(secrets_store.load_json(name, base))


if __name__ == "__main__":
    unittest.main()
