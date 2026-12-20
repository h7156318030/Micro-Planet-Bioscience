"""Unit & contract tests for v0.2.1 M7: 2026 Bio-Model Hub registry, all 7 adapters, config persistence/masking, and routes."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from biomni_ui import server
from biomni_ui.models import bio_hub
from biomni_ui.routes import science_v2


class TestM7BioModelHub(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.secrets_file = self.root / "bio_hub.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_registry_has_seven_flagship_models(self) -> None:
        items = bio_hub.list_models(secrets_file=self.secrets_file)
        ids = {m["id"] for m in items}
        for expected in ("boltz-2", "alphafold3", "alphagenome", "evo-2", "esm3", "txgemma", "cell2sentence"):
            self.assertIn(expected, ids)
        by_id = {m["id"]: m for m in items}
        self.assertEqual(by_id["alphafold3"]["status"], "ready")

    def test_unconfigured_model_reports_endpoint_required(self) -> None:
        with patch.dict(os.environ, {"BOLTZ2_API_URL": "", "BOLTZ2_API_KEY": ""}, clear=False):
            res = bio_hub.probe_model("boltz-2", secrets_file=self.secrets_file)
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "endpoint_required")

    def test_configured_model_probes_http_mock(self) -> None:
        transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"status": "ok"}))
        with httpx.Client(transport=transport) as cli, patch.dict(
            os.environ, {"BOLTZ2_API_URL": "https://boltz.example/health"}, clear=False
        ):
            res = bio_hub.probe_model("boltz-2", client=cli, secrets_file=self.secrets_file)
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], "online")

    def test_config_persistence_and_key_masking(self) -> None:
        self.assertEqual(bio_hub.mask_api_key(""), "")
        self.assertEqual(bio_hub.mask_api_key("abcd"), "••••")
        self.assertEqual(bio_hub.mask_api_key("sk-secret-12345678"), "••••5678")

        with self.assertRaises(KeyError):
            bio_hub.configure_model("unknown-model", endpoint="https://x.test", secrets_file=self.secrets_file)
        with self.assertRaises(ValueError):
            bio_hub.configure_model("boltz-2", endpoint="ftp://invalid.test", secrets_file=self.secrets_file)

        m = bio_hub.configure_model(
            "boltz-2",
            endpoint="https://boltz.local/predict",
            api_key="tok-abc-9876",
            secrets_file=self.secrets_file,
        )
        self.assertTrue(m["endpoint_configured"])
        self.assertTrue(m["key_configured"])
        self.assertEqual(m["key_preview"], "••••9876")
        self.assertEqual(m["status"], "ready")
        self.assertNotIn("tok-abc-9876", json.dumps(m))

        raw = json.loads(self.secrets_file.read_text(encoding="utf-8"))
        self.assertEqual(raw["boltz-2"]["endpoint"], "https://boltz.local/predict")

        cleared = bio_hub.configure_model("boltz-2", clear_key=True, secrets_file=self.secrets_file)
        self.assertFalse(cleared["key_configured"])
        self.assertEqual(cleared["key_preview"], "")
        self.assertEqual(cleared["status"], "key_required")

    def test_all_seven_adapter_contracts_with_mock_transport(self) -> None:
        captured: list[tuple[str, str, dict[str, str], dict | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8")) if request.content else None
            captured.append((request.method, str(request.url), dict(request.headers), body))
            if "alphafold.ebi.ac.uk" in str(request.url):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "entryId": "AF-P04637-F1",
                            "uniprotAccession": "P04637",
                            "gene": "TP53",
                            "organismScientificName": "Homo sapiens",
                            "uniprotDescription": "Cellular tumor antigen p53",
                            "cifUrl": "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v4.cif",
                            "pdbUrl": "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v4.pdb",
                            "paeImageUrl": "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-predicted_aligned_error_v4.png",
                            "globalMetricValue": 82.4,
                            "latestVersion": 4,
                        }
                    ],
                )
            return httpx.Response(200, json={"ok": True, "model": "mocked"})

        transport = httpx.MockTransport(handler)
        configs = {
            "boltz-2": ("https://boltz.test/infer", "k-boltz", {"sequence": "MEEPQ", "smiles": "CCO"}),
            "alphagenome": ("https://ag.test/score", "k-ag", {"chromosome": "chr17", "position": 7674220, "ref": "C", "alt": "T"}),
            "evo-2": ("https://evo2.test/generate", "k-evo", {"sequence": "ATGC", "num_tokens": 32}),
            "esm3": ("https://esm3.test/fold", "k-esm", {"sequence": "MKTLL", "task": "design"}),
            "txgemma": ("https://tx.test/admet", "k-tx", {"smiles": "CCO"}),
            "cell2sentence": ("https://c2s.test/annotate", "k-c2s", {"cell_sentence": "TP53 MDM2", "tissue": "lung"}),
        }
        for mid, (ep, key, payload) in configs.items():
            bio_hub.configure_model(mid, endpoint=ep, api_key=key, secrets_file=self.secrets_file)

        with httpx.Client(transport=transport) as cli:
            # 1. AlphaFold 3 default AFDB GET adapter
            af_res = bio_hub.infer_model("alphafold3", {"uniprot_id": "p04637"}, client=cli, secrets_file=self.secrets_file)
            self.assertTrue(af_res["ok"])
            self.assertEqual(af_res["summary"]["entry_id"], "AF-P04637-F1")
            self.assertEqual(af_res["summary"]["gene"], "TP53")
            self.assertIn("cif_url", af_res["summary"])
            self.assertEqual(captured[-1][0], "GET")
            self.assertTrue(captured[-1][1].endswith("/P04637"))

            # 2-7. All POST adapters
            for mid, (_, key, payload) in configs.items():
                res = bio_hub.infer_model(mid, payload, client=cli, secrets_file=self.secrets_file)
                self.assertTrue(res["ok"], f"{mid} failed: {res}")
                method, _url, hdrs, body = captured[-1]
                self.assertEqual(method, "POST")
                self.assertEqual(hdrs.get("authorization"), f"Bearer {key}")
                self.assertIsNotNone(body)
                if mid == "alphagenome":
                    self.assertEqual(hdrs.get("x-goog-api-key"), key)
                    self.assertEqual(body["chromosome"], "chr17")
                elif mid == "boltz-2":
                    self.assertEqual(body["sequences"][0]["protein"]["sequence"], "MEEPQ")
                    self.assertEqual(body["ligands"][0]["ligand"]["smiles"], "CCO")
                elif mid == "evo-2":
                    self.assertEqual(body["sequence"], "ATGC")
                    self.assertEqual(body["num_tokens"], 32)
                elif mid == "esm3":
                    self.assertEqual(body["sequence"], "MKTLL")
                    self.assertEqual(body["task"], "design")
                elif mid == "txgemma":
                    self.assertEqual(body["smiles"], "CCO")
                    self.assertIn("CCO", body["prompt"])
                elif mid == "cell2sentence":
                    self.assertEqual(body["cell_sentence"], "TP53 MDM2")
                    self.assertEqual(body["tissue"], "lung")

    def test_adapter_error_paths(self) -> None:
        # Missing key on key-required model
        bio_hub.configure_model("esm3", endpoint="https://esm3.test/fold", clear_key=True, secrets_file=self.secrets_file)
        with patch.dict(os.environ, {"ESM_API_KEY": ""}, clear=False):
            r_no_key = bio_hub.infer_model("esm3", {"sequence": "MKT"}, secrets_file=self.secrets_file)
        self.assertFalse(r_no_key["ok"])
        self.assertEqual(r_no_key["status"], "key_required")

        # 429 rate_limited
        t_429 = httpx.MockTransport(lambda req: httpx.Response(429, headers={"Retry-After": "12"}, text="too many"))
        bio_hub.configure_model("txgemma", endpoint="https://tx.test/admet", api_key="k", secrets_file=self.secrets_file)
        with httpx.Client(transport=t_429) as cli:
            r_429 = bio_hub.infer_model("txgemma", {"smiles": "CCO"}, client=cli, secrets_file=self.secrets_file)
        self.assertEqual(r_429["status"], "rate_limited")
        self.assertEqual(r_429["retry_after"], "12")

        # Timeout
        def raise_timeout(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        with httpx.Client(transport=httpx.MockTransport(raise_timeout)) as cli:
            r_to = bio_hub.infer_model("txgemma", {"smiles": "CCO"}, client=cli, secrets_file=self.secrets_file)
        self.assertEqual(r_to["status"], "timeout")

    def test_bio_hub_and_bfts_routes(self) -> None:
        client = TestClient(server.app)

        with patch.object(bio_hub, "SECRETS_FILE", self.secrets_file):
            r_list = client.get("/api/bio-hub")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(r_list.json()["total"], 7)

            r_404 = client.put("/api/bio-hub/not-a-model/config", json={"endpoint": "https://x.test"})
            self.assertEqual(r_404.status_code, 404)

            r_400 = client.put("/api/bio-hub/boltz-2/config", json={"endpoint": "ftp://bad.test"})
            self.assertEqual(r_400.status_code, 400)

            r_cfg = client.put(
                "/api/bio-hub/boltz-2/config",
                json={"endpoint": "https://boltz.local/infer", "api_key": "secret-9999"},
            )
            self.assertEqual(r_cfg.status_code, 200)
            cfg_body = r_cfg.json()
            self.assertTrue(cfg_body["ok"])
            self.assertEqual(cfg_body["model"]["key_preview"], "••••9999")
            self.assertEqual(cfg_body["model"]["status"], "ready")

            r_pred_404 = client.post("/api/bio-hub/unknown-id/predict", json={})
            self.assertEqual(r_pred_404.status_code, 404)

            with patch.object(bio_hub, "infer_model", return_value={"ok": True, "model_id": "boltz-2", "status": "ok", "data": {"affinity": -8.2}}) as m_inf:
                r_pred = client.post("/api/bio-hub/boltz-2/predict", json={"sequence": "MEEPQ"})
            self.assertEqual(r_pred.status_code, 200)
            self.assertEqual(r_pred.json()["data"]["affinity"], -8.2)
            m_inf.assert_called_once_with("boltz-2", {"sequence": "MEEPQ"})

        # GET /api/science/bfts/{conversation_id}
        trees_dir = self.root / "trees"
        trees_dir.mkdir(parents=True)
        (trees_dir / "conv_123.json").write_text(
            json.dumps({"root_id": "h_root", "nodes": [{"id": "h_root", "statement": "TP53?"}], "best_path": ["h_root"]}),
            encoding="utf-8",
        )
        with patch.object(science_v2, "HYPOTHESIS_TREES_DIR", trees_dir):
            r_miss = client.get("/api/science/bfts/missing_conv")
            self.assertEqual(r_miss.status_code, 404)

            r_bad_id = client.get("/api/science/bfts/..%2Fsecret")
            self.assertEqual(r_bad_id.status_code, 404)

            r_hit = client.get("/api/science/bfts/conv_123")
            self.assertEqual(r_hit.status_code, 200)
            self.assertEqual(r_hit.json()["root_id"], "h_root")


if __name__ == "__main__":
    unittest.main()
