"""Identifiers the model dressed up in bold or code are still citations: linked on the page, listed and checked."""

from __future__ import annotations

import unittest

from biomni_ui.agent import audit, citation_check, native_agent
from biomni_ui.agent.id_text import normalize_ids


class NormalizeIdsTest(unittest.TestCase):
    def test_dressed_mentions_are_written_plainly(self):
        for s in ("PMID **41602161**", "**PMID**: 41602161", "**PMID:** 41602161", "**PMID**: **41602161**", "PMID：41602161",
                  "PMID `41602161`", "PMID *41602161*", "PMID号：41602161", "PMID ID: 41602161"):
            self.assertEqual(normalize_ids(s), "PMID 41602161", s)

    def test_readable_mentions_stay(self):
        for s in ("PMID 41602161", "PMID: 41602161", "**PMID 41602161**", "**结论见 PMID 41602161**", "`PMID: 41602161`", "```\nPMID **41602161**\n```"):
            self.assertEqual(normalize_ids(s), s)

    def test_a_longer_bold_span_stays_closed(self):
        self.assertEqual(normalize_ids("**结论（PMID** 41602161）"), "**结论（PMID 41602161**）")
        self.assertEqual(normalize_ids("PMID **41602161 说明**"), "**PMID 41602161 说明**")

    def test_several_numbers_after_one_label(self):
        self.assertEqual(citation_check.identifiers("PMIDs: **41602161**, **38164158** and 41573733").__len__(), 3)
        self.assertEqual([i["id"] for i in citation_check.identifiers("PMID 41602161, 2024 年发表，1234567 例")], ["41602161"])

    def test_a_dressed_doi(self):
        self.assertEqual(normalize_ids("**DOI**: 10.1182/blood.2026012345"), "DOI 10.1182/blood.2026012345")
        self.assertEqual(normalize_ids("DOI `10.1182/blood.2026012345`"), "DOI 10.1182/blood.2026012345")

    def test_the_checks_see_a_bold_or_chinese_prefixed_pmid(self):
        answer = "研究PMID **41602161**，另见（PMID **38164158**）。"
        self.assertEqual(audit.cited(answer)["PMID"], {"41602161", "38164158"})
        self.assertEqual(audit.unsupported(answer, "PMID: 41602161 | a title"), ["PMID 38164158"])
        self.assertEqual([i["id"] for i in citation_check.identifiers(answer)], ["41602161", "38164158"])

    def test_the_stored_answer_is_plain(self):
        self.assertEqual(native_agent.clean_answer("见（PMID **41602161**）。"), "见（PMID 41602161）。")


if __name__ == "__main__":
    unittest.main()
