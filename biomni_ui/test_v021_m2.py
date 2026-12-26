"""Unit tests for v0.2.1 M2: cold-start lazy loading, HTTP pooling, modular routes & biomni 0.0.8 debt cleanup."""

from __future__ import annotations

import ast
import importlib
import json
import os
import re
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestM2DebtCleanup(unittest.TestCase):
    def test_no_retired_claude3_defaults_in_biomni(self) -> None:
        pat = re.compile(r"claude-3-[a-z0-9-]+")
        hits: list[str] = []
        for path in (ROOT / "biomni").rglob("*.py"):
            txt = path.read_text(encoding="utf-8", errors="ignore")
            for m in pat.finditer(txt):
                hits.append(f"{path.relative_to(ROOT)}:{m.group(0)}")
        self.assertEqual(hits, [], f"Found retired claude-3 references: {hits}")

    def test_server_lazy_proxies_and_deferred_background(self) -> None:
        os.environ["BIOMNI_UI_NO_BACKGROUND"] = "1"
        import biomni_ui.server as srv

        self.assertTrue(hasattr(srv, "_start_background_services"))
        self.assertTrue(hasattr(srv.fast_tools, "register"))
        self.assertTrue(hasattr(srv.research, "bind"))
        self.assertEqual(os.environ.get("BIOMNI_UI_WORKERS", "0"), "0")


class TestM2HttpPooling(unittest.TestCase):
    def test_shared_pooled_client_and_close_pool(self) -> None:
        from biomni_ui.core import http_cache

        http_cache.close_pool()
        c1 = http_cache.get_client(trust_env=True)
        c2 = http_cache.get_client(trust_env=True)
        c3 = http_cache.get_client(trust_env=False)
        self.assertIs(c1, c2)
        self.assertIsNot(c1, c3)
        self.assertFalse(c1.is_closed)
        http_cache.close_pool()
        self.assertTrue(c1.is_closed)
        self.assertTrue(c3.is_closed)

    def test_pooled_get_and_retry_after_429(self) -> None:
        from biomni_ui.core import http_cache

        state = {"calls": 0}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                state["calls"] += 1
                if state["calls"] == 1:
                    self.send_response(429)
                    self.send_header("Retry-After", "0")
                    self.send_header("Content-Length", "4")
                    self.end_headers()
                    self.wfile.write(b"slow")
                    return
                body = json.dumps({"ok": True, "calls": state["calls"]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        httpd = HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{httpd.server_port}/ping"
            resp = http_cache.pooled_get(url, timeout=5, retries=2)
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.ok)
            self.assertEqual(resp.json(), {"ok": True, "calls": 2})
        finally:
            httpd.shutdown()
            httpd.server_close()
            http_cache.close_pool()


class TestM2LazyImportsAndRoutes(unittest.TestCase):
    def test_phase_a_modules_have_zero_eager_heavy_imports(self) -> None:
        code = (
            "import sys; "
            "import biomni_ui.clinical, biomni_ui.models.providers, biomni_ui.models.catalog, "
            "biomni_ui.web, biomni_ui.lit, biomni_ui.civic, biomni_ui.core.http_cache, "
            "biomni_ui.models.chatgpt_api, biomni_ui.models.codex_llm, "
            "biomni_ui.agent.assist, biomni_ui.agent.research, biomni.llm; "
            "heavy = [m for m in ('requests', 'httpx', 'rich', 'langchain', 'langchain_core') if m in sys.modules]; "
            "print(','.join(heavy))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env={**os.environ, "PYTHONPATH": str(ROOT), "BIOMNI_UI_NO_BACKGROUND": "1"},
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        self.assertEqual(proc.stdout.strip(), "", f"Unexpected eager heavy imports: {proc.stdout}")

    def test_no_top_level_requests_or_httpx_in_lazy_modules(self) -> None:
        targets = [
            ROOT / "biomni_ui" / "models" / "providers.py",
            ROOT / "biomni_ui" / "models" / "catalog.py",
            ROOT / "biomni_ui" / "clinical.py",
            ROOT / "biomni_ui" / "core" / "http_cache.py",
            ROOT / "biomni_ui" / "web.py",
            ROOT / "biomni_ui" / "lit.py",
            ROOT / "biomni_ui" / "civic.py",
            ROOT / "biomni_ui" / "models" / "chatgpt_api.py",
            ROOT / "biomni_ui" / "agent" / "assist.py",
            ROOT / "biomni_ui" / "agent" / "research.py",
        ]
        for path in targets:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                    self.assertFalse(
                        any(n in ("requests", "httpx", "rich", "langchain", "langchain_core") for n in names),
                        f"Top-level heavy import in {path.relative_to(ROOT)}: {names}",
                    )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(
                        top,
                        ("requests", "httpx", "rich", "langchain", "langchain_core"),
                        f"Top-level heavy from-import in {path.relative_to(ROOT)}: {node.module}",
                    )

    def test_modular_routers_export_all_routes_without_eager_server_import(self) -> None:
        routers = [
            "papers",
            "projects",
            "conversations",
            "library",
            "skills",
            "models",
            "settings_routes",
            "tools_routes",
        ]
        code = (
            "import importlib, sys; "
            "from fastapi import FastAPI; "
            "app = FastAPI(); "
            f"mods = [importlib.import_module('biomni_ui.routes.' + n) for n in {routers!r}]; "
            "counts = [len(m.router.routes) for m in mods]; "
            "[app.include_router(m.router) for m in mods]; "
            "schema = app.openapi(); "
            "heavy = [m for m in ('biomni_ui.server', 'requests', 'httpx', 'rich', 'langchain', 'langchain_core') if m in sys.modules]; "
            "print(str(sum(counts)) + '|' + str(len(schema['paths'])) + '|' + ','.join(heavy))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env={**os.environ, "PYTHONPATH": str(ROOT), "BIOMNI_UI_NO_BACKGROUND": "1"},
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        total_str, paths_str, heavy = proc.stdout.strip().split("|")
        self.assertGreaterEqual(int(total_str), 479)
        self.assertGreater(int(paths_str), 350)
        self.assertEqual(heavy, "", f"Unexpected eager imports on router load: {heavy}")

    def test_bench_startup_reports_own_overhead(self) -> None:
        txt = (ROOT / "scripts" / "bench_startup.py").read_text(encoding="utf-8")
        self.assertIn("TOTAL_SERVER_IMPORT_MS", txt)
        self.assertIn("SERVER_OWN_OVERHEAD_MS", txt)
        self.assertIn("BARE_FASTAPI_MS", txt)

    def test_server_import_has_no_eager_heavy_imports(self) -> None:
        code = (
            "import sys, biomni_ui.server as srv; "
            "heavy = [m for m in ('requests', 'httpx', 'rich', 'langchain', 'langchain_core') if m in sys.modules]; "
            "paths = len(srv.app.openapi()['paths']); "
            "print(f\"{paths}|{','.join(heavy)}\")"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env={**os.environ, "PYTHONPATH": str(ROOT), "BIOMNI_UI_NO_BACKGROUND": "1"},
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        path_count_str, heavy = proc.stdout.strip().split("|")
        self.assertGreater(int(path_count_str), 400)
        self.assertEqual(heavy, "", f"Unexpected eager heavy imports on server load: {heavy}")


if __name__ == "__main__":
    unittest.main()
