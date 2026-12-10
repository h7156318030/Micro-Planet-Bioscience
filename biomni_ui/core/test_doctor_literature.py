import unittest

from biomni_ui.core import doctor


class LiteratureRows(unittest.TestCase):
    def test_all_reachable_is_ok(self):
        row = doctor.check_literature([("PubMed (NCBI)", True), ("OpenAlex", True)])
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["vars"], {"names": "PubMed (NCBI), OpenAlex"})

    def test_one_unreachable_is_a_warning_with_a_fix(self):
        row = doctor.check_literature([("PubMed (NCBI)", True), ("Crossref", False)])
        self.assertEqual(row["status"], "warn")
        self.assertEqual(row["vars"], {"names": "Crossref"})
        self.assertIn("proxy", row["fix"])

    def test_run_includes_the_row_only_when_probed(self):
        base = dict(setup_problem=None, agent_error=None, agent_ready=True, data_dir=__import__("pathlib").Path("."),
                    dpapi_ok=True, python_probe=lambda names=(): ([], []), r_probe=lambda: None)
        self.assertNotIn("literature", {c["id"] for c in doctor.run(**base)["checks"]})
        ids = {c["id"] for c in doctor.run(**base, literature_probe=lambda: [("OpenAlex", True)])["checks"]}
        self.assertIn("literature", ids)


if __name__ == "__main__":
    unittest.main()
