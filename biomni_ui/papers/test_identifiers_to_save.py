import unittest

from biomni_ui.papers import papers


class IdentifiersToSave(unittest.TestCase):
    def test_a_pmid_is_preferred_to_the_doi(self):
        hits = [{"pmid": "38412345", "doi": "10.1000/abc"}]
        self.assertEqual(papers.identifiers_to_save(hits), "38412345")

    def test_a_doi_is_used_when_there_is_no_pmid(self):
        hits = [{"pmid": "", "doi": "10.1000/abc"}, {"pmid": "PPR123", "doi": "10.1000/def"}]
        self.assertEqual(papers.identifiers_to_save(hits), "10.1000/abc\n10.1000/def")

    def test_a_hit_with_no_identifier_is_skipped_and_repeats_are_kept_once(self):
        hits = [{"pmid": "", "doi": ""}, {"pmid": "1", "doi": ""}, {"pmid": "1", "doi": "10.1/x"}]
        self.assertEqual(papers.identifiers_to_save(hits), "1")

    def test_no_hits_give_no_text(self):
        self.assertEqual(papers.identifiers_to_save([]), "")


if __name__ == "__main__":
    unittest.main()
