"""2D molecule drawings for .smi results (biomni_ui/chem_view.py), and the file types the native viewers need to be served at all."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.results import chem_view
from biomni_ui.store import files


class ChemView(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "mols.smi"
        self.path.write_text("SMILES Name\nCC(=O)Oc1ccccc1C(=O)O aspirin\n# a comment\n\nnot-a-smiles broken\nc1ccccc1 benzene\n",
                             encoding="utf-8")

    def test_header_comments_and_blank_lines_are_skipped_and_names_read(self):
        entries = chem_view.read_entries(self.path)
        self.assertEqual(entries, [("CC(=O)Oc1ccccc1C(=O)O", "aspirin"), ("not-a-smiles", "broken"), ("c1ccccc1", "benzene")])

    def test_a_valid_molecule_is_drawn_and_an_invalid_one_is_reported(self):
        svg, reason = chem_view.depict("c1ccccc1")
        self.assertIsNotNone(svg)
        self.assertIn("<svg", svg)
        self.assertIsNone(reason)
        svg, reason = chem_view.depict("not-a-smiles")
        self.assertIsNone(svg)
        self.assertIn("could not be parsed", reason)

    def test_a_page_gives_one_block_and_where_the_next_starts(self):
        first = chem_view.page(self.path, 0, 2)
        self.assertEqual(first["total"], 3)
        self.assertEqual([i["name"] for i in first["items"]], ["aspirin", "broken"])
        self.assertEqual(first["next"], 2)
        self.assertIsNotNone(first["items"][1]["error"])
        last = chem_view.page(self.path, 2, 2)
        self.assertEqual([i["name"] for i in last["items"]], ["benzene"])
        self.assertIsNone(last["next"])

    def test_a_file_over_the_size_limit_is_refused(self):
        big = Path(self._tmp.name) / "big.smi"
        big.write_bytes(b"C\n" * 1)
        with mock.patch.object(chem_view, "MAX_BYTES", 1):
            with self.assertRaises(ValueError):
                chem_view.read_entries(big)


class ServedTypes(unittest.TestCase):
    def test_the_scientific_formats_the_viewers_read_are_allowed(self):
        for ext in (".ipynb", ".pdb", ".cif", ".sdf", ".fasta", ".aln", ".bed", ".bedgraph", ".narrowpeak", ".smi", ".smiles"):
            self.assertIn(ext, files.ALLOWED_EXT, ext)

    def test_a_scientific_file_resolves_inside_its_root(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            nb = Path(tmp) / "analysis.ipynb"
            nb.write_text("{}", encoding="utf-8")
            self.assertEqual(files.resolve(str(nb), [Path(tmp)]), nb.resolve())


if __name__ == "__main__":
    unittest.main()
