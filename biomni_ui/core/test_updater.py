import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from biomni_ui.core import updater


def make_tree(root: Path, version: str, files: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{version}"\n', encoding="utf-8")
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


RELEASE_FILES = {"biomni_ui/server.py": "print('new server')\n", "web/package.json": "{}", "requirements.txt": "fastapi\nnewdep\n"}


def release_zip(version: str, files: dict[str, str], top: str = "repo-abc123") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{top}/pyproject.toml", f'[project]\nname = "x"\nversion = "{version}"\n')
        for rel, text in files.items():
            zf.writestr(f"{top}/{rel}", text)
    return buf.getvalue()


class Rules(unittest.TestCase):
    def test_the_users_data_and_environment_are_protected_wherever_they_sit(self):
        for rel in ("ui_data/settings.json", ".venv/Lib/x.py", "execution_trace/a.txt", "workspace/x", "uploads/a.pdf", "web/node_modules/x.js",
                    "web/.next/x.js", "biomni_ui/__pycache__/a.pyc", "ui_updates/history.jsonl", ".env", ".env.openrouter.bak", "ui_data/providers.json",
                    "biomni_ui/x.db", "server.log"):
            with self.subTest(rel=rel):
                self.assertTrue(updater.is_protected(Path(rel)))

    def test_code_and_documentation_are_not_protected(self):
        for rel in ("biomni_ui/server.py", "web/src/app/page.tsx", "docs/UPDATES.md", "requirements.txt", ".env.example", "biomni/config.py"):
            with self.subTest(rel=rel):
                self.assertFalse(updater.is_protected(Path(rel)))

    def test_versions_compare_numerically(self):
        self.assertTrue(updater.is_newer("2026.11.06.10", "2026.11.06.9"))
        self.assertTrue(updater.is_newer("2026.11.06.2", "2026.11.06.1"))
        self.assertFalse(updater.is_newer("2026.11.06.2", "2026.11.06.2"))
        self.assertTrue(updater.is_newer("v2026.11.07", "2026.11.06.2"))


class Check(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.updates = self.root / "ui_updates"
        p = mock.patch.object(updater, "UPDATES", self.updates)
        p.start()
        self.addCleanup(p.stop)

    def release(self, tag: str, prerelease: bool = False):
        return {"tag_name": tag, "name": tag, "html_url": f"https://github.com/x/y/releases/tag/{tag}", "body": "notes", "published_at": "2026-11-06T00:00:00Z",
                "prerelease": prerelease, "assets": [{"name": f"biomni-desk-{tag.lstrip('v')}.zip", "browser_download_url": "https://example.org/z.zip"},
                                                     {"name": "manifest.json", "browser_download_url": "https://example.org/m.json"}]}

    def test_stable_channel_reports_a_newer_release_without_downloading(self):
        def fetch(url):
            self.assertIn("/releases/latest", url)
            return self.release("v2026.11.06.3")

        info = updater.check(self.root, fetch_json=fetch, current="2026.11.06.2")
        self.assertTrue(info["available"])
        self.assertEqual(info["latest"], "2026.11.06.3")
        self.assertEqual(info["zip_url"], "https://example.org/z.zip")
        self.assertEqual(json.loads((self.updates / "last_check.json").read_text(encoding="utf-8"))["latest"], "2026.11.06.3")

    def test_a_release_that_is_not_newer_is_reported_as_up_to_date(self):
        info = updater.check(self.root, fetch_json=lambda url: self.release("v2026.11.06.2"), current="2026.11.06.2")
        self.assertFalse(info["available"])

    def test_the_preview_channel_takes_the_newest_release_including_pre_releases(self):
        self.updates.mkdir(parents=True)
        (self.updates / "source.json").write_text(json.dumps({"channel": "preview"}), encoding="utf-8")
        seen = {}

        def fetch(url):
            seen["url"] = url
            return [self.release("v2026.11.07-rc1", prerelease=True), self.release("v2026.11.06.2")]

        info = updater.check(self.root, fetch_json=fetch, current="2026.11.06.2")
        self.assertIn("/releases?per_page=", seen["url"])
        self.assertEqual(info["channel"], "preview")
        self.assertEqual(info["latest"], "2026.11.07-rc1")

    def test_the_source_can_only_be_the_known_settings(self):
        self.updates.mkdir(parents=True)
        (self.updates / "source.json").write_text(json.dumps({"repo": "evil/x", "channel": "nightly"}), encoding="utf-8")
        src = updater.load_source()
        self.assertEqual(src["repo"], "evil/x")  # the repository is a setting on this machine, chosen by the user
        self.assertEqual(src["channel"], "stable")  # an unknown channel falls back to stable


class Download(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.zip = release_zip("2026.11.06.3", RELEASE_FILES)
        self.info = {"latest": "2026.11.06.3", "zip_url": "https://example.org/z.zip", "manifest_url": "https://example.org/m.json"}

    def test_a_download_matching_its_manifest_is_verified_and_kept(self):
        manifest = {"sha256": hashlib.sha256(self.zip).hexdigest()}
        out = updater.download(self.info, self.root, fetch_bytes=lambda u: self.zip, fetch_json=lambda u: manifest)
        self.assertTrue(out["verified"])
        self.assertTrue(Path(out["path"]).is_file())

    def test_a_download_that_does_not_match_is_discarded(self):
        with self.assertRaises(ValueError):
            updater.download(self.info, self.root, fetch_bytes=lambda u: self.zip, fetch_json=lambda u: {"sha256": "0" * 64})
        self.assertFalse((self.root / "ui_updates" / "downloads" / "biomni-desk-2026.11.06.3.zip").exists())

    def test_a_release_without_a_manifest_is_kept_but_marked_unverified(self):
        info = {**self.info, "manifest_url": ""}
        out = updater.download(info, self.root, fetch_bytes=lambda u: self.zip)
        self.assertFalse(out["verified"])


class Stage(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)

    def test_the_archive_top_folder_is_dropped_and_the_release_is_complete(self):
        zp = self.root / "r.zip"
        zp.write_bytes(release_zip("2026.11.06.3", RELEASE_FILES, top="Biomni-Desk-deadbeef"))
        staged = updater.stage(zp, "2026.11.06.3", self.root)
        self.assertTrue((staged / "biomni_ui" / "server.py").is_file())
        self.assertFalse((staged / "Biomni-Desk-deadbeef").exists())

    def test_a_release_whose_version_differs_is_refused(self):
        zp = self.root / "r.zip"
        zp.write_bytes(release_zip("2026.11.06.9", RELEASE_FILES))
        with self.assertRaises(ValueError):
            updater.stage(zp, "2026.11.06.3", self.root)

    def test_an_incomplete_release_is_refused(self):
        zp = self.root / "r.zip"
        zp.write_bytes(release_zip("2026.11.06.3", {"biomni_ui/server.py": "x"}))
        with self.assertRaises(ValueError):
            updater.stage(zp, "2026.11.06.3", self.root)

    def test_an_archive_with_an_unsafe_path_is_refused(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("top/../../evil.txt", "x")
        zp = self.root / "r.zip"
        zp.write_bytes(buf.getvalue())
        with self.assertRaises(ValueError):
            updater.stage(zp, "2026.11.06.3", self.root)


class FinishSteps(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "app"
        make_tree(self.root, "2026.11.06.3", {"web/package.json": "{}"})
        (self.root / "ui_updates").mkdir()

    def pending(self, **flags):
        p = {"from": "2026.11.06.2", "to": "2026.11.06.3", "deps_changed": False, "web_changed": False, "state": "applied"}
        p.update(flags)
        (self.root / "ui_updates" / "pending.json").write_text(json.dumps(p), encoding="utf-8")

    def test_changed_dependencies_are_installed_into_the_existing_environment(self):
        self.pending(deps_changed=True)
        (self.root / ".venv" / "Scripts").mkdir(parents=True)
        (self.root / ".venv" / "Scripts" / "python.exe").write_text("", encoding="utf-8")
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="installed", stderr="")

        out = updater.finish_steps(self.root, run=run)
        self.assertEqual(out["state"], "finished")
        self.assertIn("pip", calls[0])
        self.assertIn("requirements.txt", calls[0])

    def test_a_changed_web_app_is_rebuilt(self):
        self.pending(web_changed=True)
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw.get("cwd")))
            return mock.Mock(returncode=0, stdout="built", stderr="")

        with mock.patch("shutil.which", return_value="npm"):
            out = updater.finish_steps(self.root, run=run)
        self.assertEqual(out["state"], "finished")
        self.assertEqual(calls[0][0][-2:], ["run", "build"])
        self.assertTrue(str(calls[0][1]).endswith("web"))

    def test_a_failed_step_is_kept_and_marked_for_attention(self):
        self.pending(web_changed=True)
        with mock.patch("shutil.which", return_value="npm"):
            out = updater.finish_steps(self.root, run=lambda cmd, **kw: mock.Mock(returncode=1, stdout="", stderr="build failed"))
        self.assertEqual(out["state"], "needs_attention")
        self.assertFalse(out["steps"][0]["ok"])
        self.assertIn("build failed", out["steps"][0]["tail"])


class ApplyAndRollback(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.app = base / "app"
        self.staged = base / "staged"
        make_tree(self.app, "2026.11.06.2", {"biomni_ui/server.py": "old server\n", "biomni_ui/removed.py": "gone in the new release\n",
                                             "requirements.txt": "fastapi\n", "web/package.json": "{}", "web/src/page.tsx": "old page"})
        (self.app / "ui_data").mkdir()
        (self.app / "ui_data" / "settings.json").write_text('{"mine": true}', encoding="utf-8")
        (self.app / ".venv").mkdir()
        (self.app / ".venv" / "keep.txt").write_text("environment", encoding="utf-8")
        make_tree(self.staged, "2026.11.06.3", RELEASE_FILES)

    def test_applying_needs_confirmation(self):
        with self.assertRaises(PermissionError):
            updater.apply(self.staged, self.app, confirm=False)
        self.assertEqual((self.app / "biomni_ui" / "server.py").read_text(encoding="utf-8"), "old server\n")

    def test_apply_replaces_code_keeps_data_and_the_environment_and_removes_stale_files(self):
        pending = updater.apply(self.staged, self.app, confirm=True)
        self.assertEqual((self.app / "biomni_ui" / "server.py").read_text(encoding="utf-8"), "print('new server')\n")
        self.assertFalse((self.app / "biomni_ui" / "removed.py").exists())
        self.assertEqual((self.app / "ui_data" / "settings.json").read_text(encoding="utf-8"), '{"mine": true}')
        self.assertEqual((self.app / ".venv" / "keep.txt").read_text(encoding="utf-8"), "environment")
        self.assertTrue(pending["deps_changed"])
        self.assertTrue(pending["web_changed"])  # the release has no web/src here, so the web build must be redone
        self.assertEqual(json.loads((self.app / "ui_updates" / "pending.json").read_text(encoding="utf-8"))["state"], "applied")
        self.assertIn("2026.11.06.3", (self.app / "pyproject.toml").read_text(encoding="utf-8"))

    def test_the_old_code_is_kept_and_rollback_puts_it_back(self):
        updater.apply(self.staged, self.app, confirm=True)
        out = updater.rollback(self.app, confirm=True)
        self.assertEqual((self.app / "biomni_ui" / "server.py").read_text(encoding="utf-8"), "old server\n")
        self.assertTrue((self.app / "biomni_ui" / "removed.py").is_file())
        self.assertIn("2026.11.06.2", (self.app / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertFalse((self.app / "ui_updates" / "pending.json").exists())
        self.assertEqual((self.app / "ui_data" / "settings.json").read_text(encoding="utf-8"), '{"mine": true}')
        self.assertTrue(out["restored_from"])

    def test_an_older_release_is_not_applied(self):
        make_tree(self.staged, "2026.11.06.1", RELEASE_FILES)
        with self.assertRaises(ValueError):
            updater.apply(self.staged, self.app, confirm=True)

    def test_rollback_without_a_snapshot_says_so(self):
        with self.assertRaises(FileNotFoundError):
            updater.rollback(self.app, confirm=True)

    def test_the_history_records_what_happened(self):
        updater.apply(self.staged, self.app, confirm=True)
        lines = (self.app / "ui_updates" / "history.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(lines[-1])["event"], "applied")


if __name__ == "__main__":
    unittest.main()
