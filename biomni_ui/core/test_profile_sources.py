"""Profile sources: the ORCID record is read into the profile's fields (no network here), an iD and an address are checked, and the publications
of a profile are saved with their own limits."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import profile, profile_sources


PERSON = {"name": {"given-names": {"value": "Jo"}, "family-name": {"value": "Carberry"}, "credit-name": None},
          "researcher-urls": {"researcher-url": [{"url": {"value": "https://example.org/jo"}}]}}
EMPLOYMENTS = {"affiliation-group": [
    {"summaries": [{"employment-summary": {"organization": {"name": "Old Institute"}, "role-title": "Intern", "end-date": {"year": {"value": "2010"}}}}]},
    {"summaries": [{"employment-summary": {"organization": {"name": "Example University"}, "role-title": "Professor", "end-date": None}}]},
]}
WORKS = {"group": [
    {"work-summary": [{"title": {"title": {"value": "A study of things"}}, "publication-date": {"year": {"value": "2021"}},
                       "journal-title": {"value": "Journal X"}, "external-ids": {"external-id": [{"external-id-type": "doi", "external-id-value": "10.1/abc"}]}}]},
    {"work-summary": [{"title": {"title": {"value": "A study of things"}}, "publication-date": {"year": {"value": "2021"}}}]},
    {"work-summary": [{"title": {"title": {"value": "Another paper"}}, "publication-date": {"year": {"value": "2019"}}}]},
]}


class Orcid(unittest.TestCase):
    def test_the_public_record_becomes_the_profile_fields(self):
        p = profile_sources.parse_orcid(PERSON, EMPLOYMENTS, WORKS, "0000-0002-1825-0097")
        self.assertEqual((p["first_name"], p["last_name"], p["name"]), ("Jo", "Carberry", "Jo Carberry"))
        self.assertEqual((p["institution"], p["position"]), ("Example University", "Professor"))
        self.assertEqual(p["website"], "https://example.org/jo")
        self.assertEqual(p["source"], "orcid")

    def test_a_work_listed_twice_is_one_publication_with_its_doi(self):
        p = profile_sources.parse_orcid(PERSON, EMPLOYMENTS, WORKS, "0000-0002-1825-0097")
        self.assertEqual(p["publications"], ["A study of things. Journal X, 2021. doi:10.1/abc", "Another paper, 2019."])

    def test_an_iD_is_read_from_a_link_and_a_bad_one_is_refused(self):
        self.assertEqual(profile_sources.clean_orcid("https://orcid.org/0000-0002-1825-009x"), "0000-0002-1825-009X")
        with self.assertRaises(ValueError):
            profile_sources.clean_orcid("not an iD")

    def test_only_web_addresses_are_accepted(self):
        self.assertEqual(profile_sources.clean_url(" https://example.org/x "), "https://example.org/x")
        with self.assertRaises(ValueError):
            profile_sources.clean_url("file:///etc/passwd")

    def test_the_search_text_says_it_may_be_another_person(self):
        text = profile_sources.search_text("Jo Carberry", "Example University", [{"title": "Jo", "site": "site", "url": "https://x", "snippet": "a bio"}])
        self.assertIn("another person with the same name", text)
        self.assertIn("https://x", text)


class Publications(unittest.TestCase):
    def test_a_long_publication_list_is_saved_with_its_own_limits(self):
        titles = [f"Paper number {i:03d} about cells" for i in range(150)]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            store = profile.STORE
            with mock.patch.object(profile, "STORE", Path(d) / "prefs.json"):
                saved = profile.save({"publications": titles})
                self.assertEqual(len(saved["publications"]), 150)
                with self.assertRaises(ValueError):
                    profile.save({"publications": [f"p{i}" for i in range(301)]})
            self.assertEqual(profile.STORE, store)

    def test_the_other_lists_keep_their_small_limit(self):
        with self.assertRaises(ValueError):
            profile._items([f"x{i}" for i in range(31)], "interests")


if __name__ == "__main__":
    unittest.main()
