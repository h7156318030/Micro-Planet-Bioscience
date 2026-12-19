"""Unit tests for v0.2.1 M7: 2026 Bio-Model Hub registry & real probe behavior."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import httpx

from biomni_ui.models import bio_hub


class TestM7BioModelHub(unittest.TestCase):
    def test_registry_has_seven_flagship_models(self) -> None:
        items = bio_hub.list_models()
        ids = {m["id"] for m in items}
        for expected in ("boltz-2", "alphafold3", "alphagenome", "evo-2", "esm3", "txgemma", "cell2sentence"):
            self.assertIn(expected, ids)
        by_id = {m["id"]: m for m in items}
        self.assertEqual(by_id["alphafold3"]["status"], "ready")

    def test_unconfigured_model_reports_endpoint_required(self) -> None:
        with patch.dict(os.environ, {"BOLTZ2_API_URL": "", "BOLTZ2_API_KEY": ""}, clear=False):
            res = bio_hub.probe_model("boltz-2")
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "endpoint_required")

    def test_configured_model_probes_http_mock(self) -> None:
        transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"status": "ok"}))
        with httpx.Client(transport=transport) as cli, patch.dict(os.environ, {"BOLTZ2_API_URL": "https://boltz.example/health"}, clear=False):
            res = bio_hub.probe_model("boltz-2", client=cli)
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], "online")


if __name__ == "__main__":
    unittest.main()
