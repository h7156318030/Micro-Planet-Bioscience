"""The film component: what is installed, the two copies of the package, and the installation (with npm and the downloads replaced, so that nothing is fetched)."""

import hashlib
import http.server
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.film import component


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        # a package of our own (small) so that nothing depends on the real one
        self.package = self.tmp / "package"
        (self.package / "dist").mkdir(parents=True)
        (self.package / "dist" / "index.js").write_text("// index\n", encoding="utf-8")
        (self.package / "package.json").write_text(json.dumps({"dependencies": {"zod": "^4", "sharp": "0.35.5"}}), encoding="utf-8")
        self.overlay = self.tmp / "overlay"
        self.overlay.mkdir()
        (self.overlay / "x.txt").write_text("one", encoding="utf-8")
        self.catalog = self.tmp / "catalog.json"
        self.blobs = {"a.bin": b"alpha" * 100, "b.json": b'{"b": 1}'}
        self.catalog.write_text(json.dumps([{"revision": f"kokoro-node-v2-{component.target()}", "assets": [
            {"file": name, "url": f"https://example.org/{name}", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in self.blobs.items()]}]), encoding="utf-8")
        for p in (mock.patch.object(component, "DIR", self.tmp / "film_component"), mock.patch.object(component, "PACKAGE", self.package), mock.patch.object(component, "OVERLAY", self.overlay),
                  mock.patch.object(component, "CATALOG", self.catalog), mock.patch.object(component, "node_version", lambda: (24, 1, 0)), mock.patch.object(component, "node_path", lambda: "node")):
            p.start()
            self.addCleanup(p.stop)
        # the overlay's work is its own test; here it only has to be called
        self.adapted = mock.patch.object(component, "apply_overlay", lambda package: (package / "ADAPTED").write_text("yes", encoding="utf-8"))
        self.adapted.start()
        self.addCleanup(self.adapted.stop)
        component._state.update(state="idle", phase="", percent=0.0, message="", error="", started=0.0)
        component._cancel.clear()

    def fake_npm(self, ok=True):
        calls = []

        def runner(cmd, cwd, cancelled):
            calls.append(cmd)
            if ok:
                for name in ("zod", "sharp", "@img/sharp-win32-x64"):
                    d = cwd / "node_modules" / name
                    d.mkdir(parents=True, exist_ok=True)
                    (d / "package.json").write_text("{}", encoding="utf-8")
                return 0, ""
            return 1, "npm ERR! network"

        runner.calls = calls  # type: ignore[attr-defined]
        return runner

    def fake_fetch(self, fail_for=()):
        got = []

        def fetch(url, dest, size, sha, cancelled, on_bytes):
            name = url.rsplit("/", 1)[-1]
            if name in fail_for:
                raise component.InstallError(f"{name}: no route")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.blobs[name])
            on_bytes(len(self.blobs[name]))
            got.append(name)

        fetch.got = got  # type: ignore[attr-defined]
        return fetch


class Status(Base):
    def test_nothing_is_installed_at_first_and_the_download_size_is_the_models(self):
        st = component.status()
        self.assertFalse(st["installed"])
        self.assertEqual(st["parts"], {"node": True, "dependencies": False, "package": False, "model": False})
        self.assertEqual(st["download_bytes"], sum(len(b) for b in self.blobs.values()))
        self.assertTrue(st["supported"])

    def test_an_old_node_is_a_missing_part_with_both_versions_named(self):
        with mock.patch.object(component, "node_version", lambda: (20, 9, 0)):
            st = component.status()
        self.assertFalse(st["parts"]["node"])
        self.assertEqual((st["node"], st["node_needed"]), ("20.9.0", "22.13"))

    def test_a_computer_without_a_narration_voice_is_unsupported(self):
        self.catalog.write_text("[]", encoding="utf-8")
        st = component.status()
        self.assertFalse(st["supported"])
        self.assertFalse(st["installed"])


class Install(Base):
    def test_everything_missing_is_installed_in_order_and_the_job_ends_done(self):
        npm, fetch = self.fake_npm(), self.fake_fetch()
        component.install(npm, fetch)
        st = component.status()
        self.assertTrue(st["installed"], st["parts"])
        self.assertEqual(sorted(fetch.got), ["a.bin", "b.json"])
        self.assertIn("install", npm.calls[0])
        self.assertIn("--omit=dev", npm.calls[0])
        self.assertEqual(json.loads((component.DIR / "package.json").read_text(encoding="utf-8"))["dependencies"], {"zod": "^4", "sharp": "0.35.5"})
        # both copies of the package are next to the libraries, the adapted one made from the overlay
        self.assertTrue((component.variant_dir("standard") / "dist" / "index.js").is_file())
        self.assertEqual((component.variant_dir("adapted") / "ADAPTED").read_text(encoding="utf-8"), "yes")
        self.assertFalse((component.variant_dir("standard") / "ADAPTED").exists())  # the standard one is the original

    def test_what_is_already_there_is_not_fetched_again(self):
        component.install(self.fake_npm(), self.fake_fetch())
        npm, fetch = self.fake_npm(), self.fake_fetch()
        component.install(npm, fetch)
        self.assertEqual((npm.calls, fetch.got), ([], []))

    def test_a_missing_file_is_fetched_and_the_others_are_kept(self):
        component.install(self.fake_npm(), self.fake_fetch())
        (component.model_dir() / "b.json").unlink()
        fetch = self.fake_fetch()
        component.install(self.fake_npm(), fetch)
        self.assertEqual(fetch.got, ["b.json"])

    def test_npm_is_tried_at_a_mirror_when_the_usual_registry_fails_and_the_reason_is_kept_when_both_fail(self):
        calls = []

        def runner(cmd, cwd, cancelled):
            calls.append(cmd)
            return 1, "npm ERR! getaddrinfo ENOTFOUND registry.npmjs.org"

        with self.assertRaisesRegex(component.InstallError, "ENOTFOUND"):
            component.install(runner, self.fake_fetch())
        self.assertEqual(len(calls), 2)
        self.assertIn("--registry", calls[1])

    def test_a_download_that_fails_names_the_file(self):
        with self.assertRaisesRegex(component.InstallError, "b.json: no route"):
            component.install(self.fake_npm(), self.fake_fetch(fail_for=("b.json",)))
        self.assertFalse(component.status()["installed"])

    def test_node_missing_or_old_stops_before_anything_is_done(self):
        with mock.patch.object(component, "node_version", lambda: None):
            with self.assertRaisesRegex(component.InstallError, "not installed"):
                component.install(self.fake_npm(), self.fake_fetch())
        with mock.patch.object(component, "node_version", lambda: (18, 0, 0)):
            with self.assertRaisesRegex(component.InstallError, "22.13 or newer"):
                component.install(self.fake_npm(), self.fake_fetch())
        self.assertFalse(component.DIR.exists())

    def test_the_background_job_reports_progress_and_the_end(self):
        job = component.start_install(self.fake_npm(), self.fake_fetch())
        self.assertEqual(job["state"], "running")
        component._thread.join(10)
        self.assertEqual(component.job()["state"], "done")
        self.assertEqual(component.job()["percent"], 100.0)

    def test_a_second_installation_while_one_runs_is_refused(self):
        gate = threading.Event()

        def slow(cmd, cwd, cancelled):
            gate.wait(5)
            return self.fake_npm()(cmd, cwd, cancelled)

        component.start_install(slow, self.fake_fetch())
        with self.assertRaisesRegex(ValueError, "already"):
            component.start_install(self.fake_npm(), self.fake_fetch())
        gate.set()
        component._thread.join(10)

    def test_cancelling_stops_the_job_and_keeps_what_was_fetched(self):
        gate = threading.Event()
        stopped = []

        def fetch(url, dest, size, sha, cancelled, on_bytes):
            name = url.rsplit("/", 1)[-1]
            if name == "a.bin":
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(self.blobs[name])
                gate.set()
                return
            for _ in range(100):
                if cancelled():
                    stopped.append(True)
                    raise component.Cancelled()
                threading.Event().wait(0.02)

        component.start_install(self.fake_npm(), fetch)
        self.assertTrue(gate.wait(5))
        self.assertTrue(component.cancel_install())
        component._thread.join(10)
        self.assertEqual(component.job()["state"], "cancelled")
        self.assertTrue((component.model_dir() / "a.bin").is_file())  # kept for the next try
        self.assertFalse(component.cancel_install())  # nothing is running now

    def test_a_failed_job_carries_the_reason(self):
        component.start_install(self.fake_npm(ok=False), self.fake_fetch())
        component._thread.join(10)
        job = component.job()
        self.assertEqual(job["state"], "failed")
        self.assertIn("The libraries could not be installed", job["error"])

    def test_uninstall_removes_it_all_but_not_while_installing(self):
        component.install(self.fake_npm(), self.fake_fetch())
        self.assertTrue(component.uninstall())
        self.assertFalse(component.DIR.exists())
        component._state["state"] = "running"
        self.assertFalse(component.uninstall())
        component._state["state"] = "idle"


class Variants(Base):
    def test_an_outdated_adapted_copy_is_made_again_without_a_download(self):
        component.install(self.fake_npm(), self.fake_fetch())
        self.assertTrue(component.status()["parts"]["package"])
        (self.overlay / "x.txt").write_text("two", encoding="utf-8")  # the overlay changed
        # status() makes the copy again: the files are part of the app, so this is not a download
        st = component.status()
        self.assertTrue(st["parts"]["package"])
        self.assertTrue(st["installed"])
        self.assertEqual((component.variant_dir("adapted") / ".overlay").read_text(encoding="utf-8"), component.overlay_digest())

    def test_the_digest_follows_the_overlay_and_the_package(self):
        first = component.overlay_digest()
        (self.overlay / "y.txt").write_text("new", encoding="utf-8")
        self.assertNotEqual(component.overlay_digest(), first)
        second = component.overlay_digest()
        (self.package / "package.json").write_text(json.dumps({"dependencies": {}}), encoding="utf-8")
        self.assertNotEqual(component.overlay_digest(), second)


class Downloads(unittest.TestCase):
    """component.download against a small local server: the file, a resumed file, a wrong checksum and a server that answers badly."""

    @classmethod
    def setUpClass(cls):
        cls.body = bytes(range(256)) * 40
        body = cls.body

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/missing":
                    self.send_response(404)
                    self.end_headers()
                    return
                data = body
                start = 0
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes=") and self.path == "/ranged":
                    start = int(rng[6:].split("-")[0])
                    self.send_response(206)
                    data = body[start:]
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.sha = hashlib.sha256(self.body).hexdigest()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_the_file_arrives_checked_and_the_part_file_is_gone(self):
        got = []
        component.download(self.url("/file"), self.tmp / "out" / "f.bin", len(self.body), self.sha, lambda: False, got.append)
        self.assertEqual((self.tmp / "out" / "f.bin").read_bytes(), self.body)
        self.assertFalse((self.tmp / "out" / "f.bin.part").exists())
        self.assertEqual(sum(got), len(self.body))

    def test_an_interrupted_download_goes_on_from_where_it_stopped(self):
        part = self.tmp / "f.bin.part"
        part.write_bytes(self.body[:3000])
        got = []
        component.download(self.url("/ranged"), self.tmp / "f.bin", len(self.body), self.sha, lambda: False, got.append)
        self.assertEqual((self.tmp / "f.bin").read_bytes(), self.body)
        self.assertEqual(sum(got), len(self.body) - 3000)  # only the rest was fetched

    def test_a_wrong_checksum_is_not_kept(self):
        with self.assertRaisesRegex(component.InstallError, "checksum"):
            component.download(self.url("/file"), self.tmp / "f.bin", len(self.body), "0" * 64, lambda: False, lambda n: None)
        self.assertFalse((self.tmp / "f.bin").exists())
        self.assertFalse((self.tmp / "f.bin.part").exists())

    def test_a_missing_file_is_an_error_with_its_name(self):
        with mock.patch.object(component.time, "sleep", lambda s: None):
            with self.assertRaisesRegex(component.InstallError, "f.bin"):
                component.download(self.url("/missing"), self.tmp / "f.bin", 10, self.sha, lambda: False, lambda n: None)

    def test_cancelling_stops_the_download(self):
        with self.assertRaises(component.Cancelled):
            component.download(self.url("/file"), self.tmp / "f.bin", len(self.body), self.sha, lambda: True, lambda n: None)

    def test_a_pinned_address_has_its_mirrors(self):
        self.assertEqual(component._candidates("https://huggingface.co/a/b/resolve/x/model.onnx"),
                         ["https://huggingface.co/a/b/resolve/x/model.onnx", "https://hf-mirror.com/a/b/resolve/x/model.onnx"])
        self.assertEqual(component._candidates("https://unpkg.com/kokoro-js@1.2.1/dist/kokoro.cjs"),
                         ["https://unpkg.com/kokoro-js@1.2.1/dist/kokoro.cjs", "https://registry.npmmirror.com/kokoro-js/1.2.1/files/dist/kokoro.cjs"])
        self.assertEqual(component._candidates("https://unpkg.com/@huggingface/transformers@3.5.0/dist/t.cjs")[1],
                         "https://registry.npmmirror.com/@huggingface/transformers/3.5.0/files/dist/t.cjs")
        self.assertEqual(component._candidates("https://raw.githubusercontent.com/x/y/LICENSE"), ["https://raw.githubusercontent.com/x/y/LICENSE"])


class TheRealCatalog(unittest.TestCase):
    def test_every_platform_has_files_with_sizes_and_checksums_and_only_known_hosts(self):
        entries = json.loads(Path(component.CATALOG).read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(entries), 5)
        for e in entries:
            self.assertTrue(e["revision"].startswith("kokoro-node-v2-"))
            self.assertTrue(any(a["file"] == "model_quantized.onnx" for a in e["assets"]), e["revision"])
            for a in e["assets"]:
                self.assertGreater(a["size"], 0)
                self.assertRegex(a["sha256"], r"^[0-9a-f]{64}$")
                self.assertRegex(a["url"], r"^https://(huggingface\.co|unpkg\.com|raw\.githubusercontent\.com)/")

    @unittest.skipUnless(component.PACKAGE.is_dir(), "third_party/aipoch/package is not present in this checkout")
    def test_the_package_pins_what_the_installation_needs(self):
        deps = component.package_dependencies()
        self.assertTrue({"zod", "papaparse", "fflate", "sharp"} <= set(deps))


if __name__ == "__main__":
    unittest.main()
