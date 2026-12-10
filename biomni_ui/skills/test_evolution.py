"""Unit tests for Hermes-style closed-loop self-improving skills."""

from __future__ import annotations

import unittest

from biomni_ui.skills import evolution


class TestSkillEvolution(unittest.TestCase):
    def test_simple_clean_task_does_not_trigger(self) -> None:
        events = [
            {"type": "code", "code": "print(1+1)"},
            {"type": "observation", "text": "2"},
            {"type": "answer", "text": "The result is 2."},
        ]
        res = evolution.analyze_task_for_skill("What is 1+1?", events)
        self.assertFalse(res["should_suggest"])
        self.assertEqual(res["reasons"], [])

    def test_error_recovery_triggers_suggestion(self) -> None:
        events = [
            {"type": "code", "code": "import scanpy; scanpy.read('a.h5ad')"},
            {"type": "observation", "text": "FileNotFoundError: a.h5ad not found"},
            {"type": "code", "code": "import scanpy; scanpy.read('data/a.h5ad')"},
            {"type": "observation", "text": "AnnData object with n_obs x n_vars = 1000 x 2000"},
            {"type": "answer", "text": "Loaded AnnData successfully."},
        ]
        res = evolution.analyze_task_for_skill("Load single-cell AnnData file", events)
        self.assertTrue(res["should_suggest"])
        self.assertIn("error_recovery", res["reasons"])
        self.assertEqual(res["stats"]["recovered_errors"], 1)

    def test_user_steering_triggers_and_matches_existing_skill_with_diff(self) -> None:
        events = [
            {"type": "code", "code": "run_deseq2(counts)"},
            {"type": "steer", "text": "Use Benjamini-Hochberg FDR < 0.05 and log2FC > 1"},
            {"type": "answer", "text": "Filtered DEGs using FDR < 0.05 and |log2FC| > 1."},
        ]
        existing = [
            {
                "id": "deseq2-deg-analysis",
                "title": "DESeq2 DEG Analysis",
                "description": "Differential expression analysis with DESeq2",
                "category": "Genomics",
                "when_to_use": "When running DESeq2 differential expression",
                "avoid": "",
                "body": "1. Load raw count matrix.\n2. Run DESeq2.",
                "builtin": False,
            }
        ]
        res = evolution.analyze_task_for_skill("Run DESeq2 differential expression analysis", events, existing)
        self.assertTrue(res["should_suggest"])
        self.assertIn("user_steered", res["reasons"])
        self.assertEqual(res["action"], "revise")
        self.assertEqual(res["target_skill_id"], "deseq2-deg-analysis")

        draft = evolution.build_skill_evolution_draft(
            "Run DESeq2 differential expression analysis",
            events,
            existing_skill=existing[0],
            llm=None,
            analysis=res,
        )
        self.assertEqual(draft["action"], "revise")
        self.assertIn("+## User Steering Constraints", draft["diff"])
        self.assertIn("Benjamini-Hochberg FDR < 0.05", draft["body"])

    def test_builtin_skills_are_never_targeted_for_revision(self) -> None:
        events = [
            {"type": "steer", "text": "Always report p-values."},
            {"type": "answer", "text": "Done."},
        ]
        existing = [
            {
                "id": "deseq2-builtin",
                "title": "DESeq2 DEG Analysis",
                "description": "Differential expression analysis with DESeq2",
                "builtin": True,
            }
        ]
        res = evolution.analyze_task_for_skill("Run DESeq2 differential expression analysis", events, existing)
        self.assertEqual(res["action"], "create")
        self.assertIsNone(res["target_skill_id"])


if __name__ == "__main__":
    unittest.main()
