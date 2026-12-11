"""Unit tests for the Deterministic Scientific Recipes Engine."""

from __future__ import annotations

import unittest

from biomni_ui.agent import recipes


class TestRecipes(unittest.TestCase):
    def test_list_recipes_returns_all_curated_entries(self) -> None:
        items = recipes.list_recipes()
        ids = {r["id"] for r in items}
        self.assertEqual(ids, {"literature_curation", "bulk_rnaseq", "single_cell_qc", "manuscript_review"})
        for r in items:
            self.assertIn("ready", r)
            self.assertIn("missing_packs", r)

    def test_prepare_recipe_validates_required_params(self) -> None:
        with self.assertRaises(ValueError):
            recipes.prepare_recipe("bulk_rnaseq", {"counts_file": "a.csv"})
        with self.assertRaises(KeyError):
            recipes.prepare_recipe("nonexistent", {})

    def test_prepare_recipe_compiles_deterministic_prompt(self) -> None:
        res = recipes.prepare_recipe(
            "literature_curation",
            {"topic": "KRAS G12D resistance", "year_from": "2023", "max_papers": "20"},
        )
        self.assertTrue(res["ready"])
        self.assertIn("KRAS G12D resistance", res["prompt"])
        self.assertIn("2023", res["prompt"])


if __name__ == "__main__":
    unittest.main()
