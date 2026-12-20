"""Unit tests for v0.2.1 M8: Marimo, Typst, MolViewSpec, RO-Crate, MCP ui://, A2A & Export v2."""

from __future__ import annotations

import ast
import base64
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from biomni_ui.export import marimo_export, molviewspec, rocrate, typst_report
from biomni_ui.routes import export_v2
from biomni_ui.store import repro_bundle, world_model as wm


class _FakeResp:
    def __init__(self, status_code: int, content: bytes = b"", headers: dict[str, str] | None = None, url: str = "") -> None:
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}
        self.url = url

    def close(self) -> None:
        pass


class TestM8OpenScientificStack(unittest.TestCase):
    def setUp(self) -> None:
        app = FastAPI()
        app.include_router(export_v2.router)
        self.client = TestClient(app)

    def test_marimo_export_is_valid_python(self) -> None:
        src = marimo_export.build_marimo_notebook(
            "TP53 Analysis",
            [
                {"kind": "markdown", "content": "## Overview\nExpression analysis."},
                {"kind": "code", "content": "x = [1, 2, 3]\ntotal = sum(x)"},
            ],
        )
        ast.parse(src)
        self.assertIn("marimo.App()", src)
        self.assertIn("total = sum(x)", src)

    def test_typst_export_reportlab_fallback_produces_real_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            typ = typst_report.build_typst_source(
                "KRAS Study",
                [
                    {"heading": "Results", "body": "IC50 = $12 nM #1 @kras \\path"},
                    {"heading": "Conclusion", "body": "Significant reduction observed."},
                ],
            )
            with mock.patch("biomni_ui.export.typst_report.shutil.which", return_value=None):
                res = typst_report.compile_typst_or_fallback(typ, Path(tmp) / "report.pdf")
            self.assertTrue(res["ok"])
            self.assertEqual(res["engine"], "reportlab_fallback")
            self.assertTrue(Path(res["typ_path"]).is_file())
            pdf_path = Path(res["pdf_path"])
            self.assertTrue(pdf_path.is_file())
            raw_pdf = pdf_path.read_bytes()
            self.assertTrue(raw_pdf.startswith(b"%PDF-"))
            self.assertGreater(len(raw_pdf), 500)

    def test_molviewspec_scene_json(self) -> None:
        raw = molviewspec.dumps_mvsj(pdb_id="1tup", highlight_residues=[175, 248])
        data = json.loads(raw)
        self.assertEqual(data["metadata"]["version"], "1")
        self.assertIn("1TUP.cif", raw)

    def test_rocrate_and_sandbox_and_a2a(self) -> None:
        rc = rocrate.build_rocrate_metadata(
            name="EGFR Bundle",
            files=[{"path": "results/deg.csv", "name": "DEG Table", "mime": "text/csv"}],
        )
        self.assertEqual(rc["@graph"][0]["conformsTo"]["@id"], "https://w3id.org/ro/crate/1.1")
        pol = rocrate.mcp_app_sandbox_policy("ui://demo/widget")
        self.assertFalse(pol["allow_top_navigation"])
        self.assertIn("connect-src 'none'", pol["csp"])
        card = rocrate.a2a_agent_card("http://127.0.0.1:18765")
        self.assertEqual(card["version"], "0.2.1")
        self.assertGreaterEqual(len(card["skills"]), 4)

    def test_repro_bundle_includes_m8_artifacts_and_scrubs_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_secret = "sk-" + "abcdef1234567890abcdef"
            fake_home = "C:\\Users\\researcher\\private_data"
            wm.save(
                "proj_m8",
                {
                    "objective": f"Analyze {fake_home}\\panel.csv with token {fake_secret}",
                    "hypotheses": [{"statement": "KRAS G12D drives proliferation", "status": "supported"}],
                    "findings": [{"claim": "Confirmed pathway activation", "sources": ["PMID:36111222"], "verified": True}],
                },
                base_dir=base,
            )
            sessions = [
                {
                    "id": "conv_m8",
                    "title": f"Run {fake_secret}",
                    "tasks": [
                        {
                            "prompt": f"Read {fake_home}\\counts.csv using {fake_secret}",
                            "answer": "Done (PMID:36111222).",
                            "events": [
                                {"type": "code", "code": f'path = r"{fake_home}\\counts.csv"\nkey = "{fake_secret}"\nprint(1)'}
                            ],
                        }
                    ],
                }
            ]
            blob = repro_bundle.build_reproducibility_bundle(
                "proj_m8",
                project_name=f"M8 Study ({fake_secret})",
                app_version="0.2.1",
                sessions=sessions,
                world_model_dir=base,
            )
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                names = set(zf.namelist())
                for expected in ("notebook.py", "report.typ", "ro-crate-metadata.json", "README_REPRODUCIBILITY.md"):
                    self.assertIn(expected, names)

                nb = zf.read("notebook.py").decode("utf-8")
                typ = zf.read("report.typ").decode("utf-8")
                rc_raw = zf.read("ro-crate-metadata.json").decode("utf-8")

                ast.parse(nb)
                for member_text in (nb, typ, rc_raw):
                    self.assertNotIn(fake_secret, member_text)
                    self.assertNotIn("C:\\Users\\researcher", member_text)
                    self.assertIn("[REDACTED_SECRET]", member_text)

                rc = json.loads(rc_raw)
                dataset = next(item for item in rc["@graph"] if item.get("@id") == "./")
                part_ids = {p["@id"] for p in dataset["hasPart"]}
                self.assertIn("notebook.py", part_ids)
                self.assertIn("report.typ", part_ids)
                self.assertIn("sessions/01_conv_m8.md", part_ids)
                self.assertIn("scripts/conv_m8_step01.py", part_ids)

    def test_export_v2_typst_and_mcp_ui_policy_routes(self) -> None:
        with mock.patch("biomni_ui.export.typst_report.shutil.which", return_value=None):
            r = self.client.post(
                "/api/export/typst",
                json={"title": "BRCA1 Report", "markdown": "# Overview\nAll variants screened.", "compile_pdf": True},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["filename"], "report.typ")
        self.assertIn("BRCA1 Report", data["content"])
        self.assertEqual(data["engine"], "reportlab_fallback")
        pdf_bytes = base64.b64decode(data["pdf_base64"])
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        ok_pol = self.client.get("/api/export/mcp-ui-policy", params={"uri": "ui://mol/viewer"})
        self.assertEqual(ok_pol.status_code, 200)
        self.assertEqual(ok_pol.json()["sandbox"], "allow-scripts")
        self.assertFalse(ok_pol.json()["allow_top_navigation"])

        for bad_uri in ("", "https://evil.com/app", "http://127.0.0.1:8765/", "javascript:alert(1)"):
            bad = self.client.get("/api/export/mcp-ui-policy", params={"uri": bad_uri})
            self.assertEqual(bad.status_code, 400, msg=f"Expected 400 for {bad_uri!r}")

    def test_structure_proxy_ssrf_blocks_and_allowlist_pass(self) -> None:
        disallowed = [
            "",
            "http://files.rcsb.org/download/1TUP.cif",
            "https://127.0.0.1/download/1TUP.cif",
            "https://169.254.169.254/latest/meta-data",
            "https://user:pass@files.rcsb.org/download/1TUP.cif",
            "https://files.rcsb.org:8443/download/1TUP.cif",
            "https://files.rcsb.org.evil.com/download/1TUP.cif",
            "https://evil.com/1TUP.cif",
            "file:///etc/passwd",
            "https://files.rcsb.org",
        ]
        for url in disallowed:
            resp = self.client.get("/api/export/structure-proxy", params={"url": url})
            self.assertEqual(resp.status_code, 400, msg=f"Expected 400 for {url!r}, got {resp.status_code}")

        # Redirect to metadata IP must be blocked with 400
        redir_resp = _FakeResp(
            302,
            headers={"location": "http://169.254.169.254/latest/meta-data"},
            url="https://files.rcsb.org/download/1TUP.cif",
        )
        with mock.patch("biomni_ui.core.http_cache.pooled_get", return_value=redir_resp):
            r_redir = self.client.get(
                "/api/export/structure-proxy",
                params={"url": "https://files.rcsb.org/download/1TUP.cif"},
            )
            self.assertEqual(r_redir.status_code, 400)

        # Allowlisted RCSB & AlphaFold URLs succeed and use non-redirect client
        for ok_url in (
            "https://files.rcsb.org/download/1TUP.cif",
            "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v4.cif",
        ):
            seen_clients: list[bool] = []

            def fake_get(url: str, **kwargs: object) -> _FakeResp:
                client_arg = kwargs.get("client")
                seen_clients.append(bool(client_arg is not None and getattr(client_arg, "follow_redirects", True) is False))
                return _FakeResp(200, content=b"data_1TUP\n# mmCIF", headers={"content-type": "chemical/x-cif"}, url=url)

            with mock.patch("biomni_ui.core.http_cache.pooled_get", side_effect=fake_get):
                r_ok = self.client.get("/api/export/structure-proxy", params={"url": ok_url})
            self.assertEqual(r_ok.status_code, 200)
            self.assertIn(b"data_1TUP", r_ok.content)
            self.assertEqual(seen_clients, [True])


if __name__ == "__main__":
    unittest.main()
