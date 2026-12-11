"""Unit tests for Reproducibility Bundle (.zip) and Shareable Project Pack (.mpbpack)."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from biomni_ui.store import repro_bundle, world_model as wm


class TestReproBundle(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_reproducibility_bundle_contains_artifacts_and_scrubs_secrets(self) -> None:
        wm.save(
            "proj_r",
            {
                "objective": "Validate EGFR resistance signature",
                "findings": [{"claim": "MET amp drives bypass", "sources": ["PMID:36111222"], "verified": True}],
            },
            base_dir=self.base,
        )
        fake_secret = "sk-" + "1234567890abcdef123456"
        sessions = [
            {
                "id": "conv_1",
                "title": "Analysis run",
                "tasks": [
                    {
                        "prompt": f"Load data from C:\\Users\\alice\\secret.csv with key {fake_secret}",
                        "answer": "Confirmed effect (PMID:36111222).",
                        "events": [{"type": "code", "code": "import pandas as pd\nprint('ok')"}],
                    }
                ],
            }
        ]
        blob = repro_bundle.build_reproducibility_bundle(
            "proj_r", project_name="EGFR Study", sessions=sessions, world_model_dir=self.base
        )
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            names = set(zf.namelist())
            self.assertIn("README_REPRODUCIBILITY.md", names)
            self.assertIn("world_model.md", names)
            self.assertIn("citations_audit.json", names)
            self.assertIn("requirements.lock.txt", names)
            self.assertIn("scripts/conv_1_step01.py", names)
            transcript = zf.read("sessions/01_conv_1.md").decode("utf-8")
            self.assertNotIn(fake_secret, transcript)
            self.assertNotIn("C:\\Users\\alice", transcript)
            self.assertIn("[REDACTED_SECRET]", transcript)
            audit = json.loads(zf.read("citations_audit.json").decode("utf-8"))
            self.assertIn("PMID:36111222", audit["citations"])

    def test_export_and_import_mpbpack(self) -> None:
        wm.save(
            "proj_src",
            {
                "objective": "Antibody affinity maturation",
                "hypotheses": [{"statement": "CDR-H3 loop stabilizes binding", "status": "untested"}],
            },
            base_dir=self.base,
        )
        pack = repro_bundle.export_project_pack("proj_src", name="Ab Pack", world_model_dir=self.base)
        self.assertEqual(pack["format"], "mpbpack")
        res = repro_bundle.import_project_pack("proj_dst", pack, world_model_dir=self.base)
        self.assertEqual(res["hypotheses_count"], 1)
        dst = wm.load("proj_dst", base_dir=self.base)
        self.assertEqual(dst["objective"], "Antibody affinity maturation")


if __name__ == "__main__":
    unittest.main()
