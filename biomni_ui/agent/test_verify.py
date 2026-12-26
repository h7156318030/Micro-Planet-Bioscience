import unittest
from unittest import mock

from biomni_ui.agent import citation_check, statcheck, verify


def one(text):
    found = statcheck.check(text)
    assert len(found) == 1, found
    return found[0]


class Ratios(unittest.TestCase):
    def test_a_consistent_hazard_ratio_passes(self):
        # HR 0.71 (0.47-1.06): the interval implies p of about 0.10 (the v4 survival result)
        f = one("The adjusted HR = 0.71 (95% CI 0.47-1.06), p = 0.09 in the treated group.")
        self.assertTrue(f["consistent"], f)

    def test_a_p_value_on_the_other_side_of_0_05_is_caught(self):
        f = one("The adjusted HR = 0.71 (95% CI 0.47-1.06), p = 0.01.")
        self.assertFalse(f["consistent"])
        self.assertIn("other side of 0.05", f["note"])

    def test_a_significant_ratio_with_a_matching_p_passes(self):
        f = one("OR = 2.10 (95% CI 1.30-3.40), p = 0.003.")
        self.assertTrue(f["consistent"], f)

    def test_p_below_a_bound_is_checked_against_it(self):
        self.assertTrue(one("HR 0.50 (95% CI 0.40-0.62), p < 0.001")["consistent"])
        self.assertFalse(one("HR 0.80 (95% CI 0.60-1.07), p < 0.001")["consistent"])

    def test_an_estimate_outside_its_own_interval_is_caught(self):
        f = one("HR = 1.50 (95% CI 0.47-1.06), p = 0.09")
        self.assertFalse(f["consistent"])
        self.assertIn("outside its own confidence interval", f["note"])

    def test_an_estimate_far_from_the_centre_of_its_interval_is_caught(self):
        f = one("HR = 0.95 (95% CI 0.20-1.10), p = 0.50")
        self.assertFalse(f["consistent"])
        self.assertIn("centre", f["note"])

    def test_words_work_as_well_as_the_abbreviation(self):
        self.assertTrue(one("hazard ratio of 0.71 (95% CI 0.47 to 1.06; p = 0.09)")["consistent"])

    def test_a_ratio_without_a_p_value_is_not_listed(self):
        self.assertEqual(statcheck.check("HR = 0.71 (95% CI 0.47-1.06) in the treated group."), [])


class Tests(unittest.TestCase):
    def test_t_test(self):
        self.assertTrue(one("A difference was found, t(24) = 2.31, p = 0.03.")["consistent"])
        wrong = one("A difference was found, t(24) = 2.31, p = 0.001.")
        self.assertFalse(wrong["consistent"])

    def test_a_t_that_misses_significance_is_caught(self):
        f = one("The groups differed, t(30) = 1.20, p = 0.01.")
        self.assertFalse(f["consistent"])
        self.assertIn("other side of 0.05", f["note"])

    def test_f_test(self):
        self.assertTrue(one("F(2, 57) = 4.10, p = 0.02")["consistent"])
        self.assertFalse(one("F(2, 57) = 4.10, p = 0.40")["consistent"])

    def test_chi_square(self):
        self.assertTrue(one("χ2(3) = 7.81, p = 0.05")["consistent"])
        self.assertTrue(one("chi-square(1, N = 120) = 3.84, p = 0.05")["consistent"])
        self.assertFalse(one("χ²(3) = 7.81, p = 0.50")["consistent"])

    def test_rounding_of_the_statistic_is_allowed_for(self):
        self.assertTrue(one("t(10) = 2.2, p = 0.05")["consistent"])  # t = 2.2 stands for 2.15 to 2.25, p from 0.057 to 0.045

    def test_several_results_in_one_text_are_each_checked(self):
        found = statcheck.check("First, t(24) = 2.31, p = 0.03. Second, F(2, 57) = 4.10, p = 0.40.")
        self.assertEqual([f["consistent"] for f in found], [True, False])
        self.assertEqual([f["kind"] for f in found], ["t-test", "F-test"])

    def test_text_without_statistics_gives_nothing(self):
        self.assertEqual(statcheck.check("TP53 is a tumour suppressor on chromosome 17."), [])


def registry(doi_ok=(), pmid_ok=(), titles=None):
    """A stand-in for the two registries."""
    titles = titles or {}

    def fake(url, **kw):
        if "doi.org/api/handles/" in url:
            doi = url.split("/api/handles/")[1]
            return (200, {"responseCode": 1}) if doi in doi_ok else (404, {"responseCode": 100})
        if "crossref.org/works/" in url:
            doi = url.split("/works/")[1]
            if doi in titles:
                return 200, {"message": {"title": [titles[doi][0]], "issued": {"date-parts": [[titles[doi][1]]]}}}
            return 404, None
        if "esummary" in url:
            pid = kw["params"]["id"]
            if pid in pmid_ok:
                return 200, {"result": {pid: {"title": "A paper", "pubdate": "2019 Mar"}}}
            return 200, {"result": {pid: {"error": "cannot get document summary"}}}
        raise AssertionError(url)
    return fake


class Citations(unittest.TestCase):
    def test_identifiers_are_found_once_each_with_their_line(self):
        text = "Smith 2020, doi:10.1038/nature12373.\nSee also PMID: 23868258 and again PMID 23868258.\nAnd 10.1038/nature12373 again."
        found = citation_check.identifiers(text)
        self.assertEqual([(f["kind"], f["id"]) for f in found], [("doi", "10.1038/nature12373"), ("pmid", "23868258")])
        self.assertIn("Smith 2020", found[0]["line"])

    def test_trailing_punctuation_is_not_part_of_a_doi(self):
        self.assertEqual(citation_check.identifiers("(doi 10.1000/abc.def).")[0]["id"], "10.1000/abc.def")
        self.assertEqual(citation_check.identifiers("see https://doi.org/10.1000/xyz123, then")[0]["id"], "10.1000/xyz123")
        self.assertEqual(
            citation_check.identifiers("https://www.frontiersin.org/journals/oncology/articles/10.3389/fonc.2024.1328728/full")[0]["id"],
            "10.3389/fonc.2024.1328728",
        )
        self.assertEqual(
            citation_check.identifiers("综述见（DOI: 10.1038/s41586-021-03819-2），另见《10.1056/NEJMoa2035389》")[0]["id"],
            "10.1038/s41586-021-03819-2",
        )
        self.assertEqual(
            citation_check.identifiers("综述见（DOI: 10.1038/s41586-021-03819-2），另见《10.1056/NEJMoa2035389》")[1]["id"],
            "10.1056/nejmoa2035389",
        )
        self.assertEqual(
            citation_check.identifiers("Lancet 2022 (DOI: 10.1016/S0140-6736(22)01245-X).")[0]["id"],
            "10.1016/s0140-6736(22)01245-x",
        )

    def test_a_real_and_an_invented_doi(self):
        text = "Real: 10.1038/nature12373 (Nature 2013). Invented: 10.9999/made.up.2020."
        with mock.patch.object(citation_check, "_json", side_effect=registry(doi_ok={"10.1038/nature12373"}, titles={"10.1038/nature12373": ("Nanometre-scale thermometry", 2013)})):
            results = {r["id"]: r for r in citation_check.check(text)}
        self.assertEqual(results["10.1038/nature12373"]["status"], "ok")
        self.assertEqual(results["10.1038/nature12373"]["title"], "Nanometre-scale thermometry")
        self.assertEqual(results["10.9999/made.up.2020"]["status"], "not_found")

    def test_a_doi_of_another_registrar_counts_as_existing_without_crossref(self):
        with mock.patch.object(citation_check, "_json", side_effect=registry(doi_ok={"10.5281/zenodo.12345"})):
            result = citation_check.check("Data: 10.5281/zenodo.12345")[0]
        self.assertEqual(result["status"], "ok")
        self.assertNotIn("title", result)

    def test_pmids(self):
        with mock.patch.object(citation_check, "_json", side_effect=registry(pmid_ok={"12345678"})):
            results = {r["id"]: r["status"] for r in citation_check.check("PMID: 12345678 and PMID: 87654321")}
        self.assertEqual(results, {"12345678": "ok", "87654321": "not_found"})

    def test_an_unreachable_registry_claims_nothing(self):
        with mock.patch.object(citation_check, "_json", side_effect=ConnectionError("offline")):
            results = citation_check.check("10.1038/nature12373 and PMID: 12345678")
        self.assertEqual({r["status"] for r in results}, {"unchecked"})
        self.assertEqual(citation_check.problems(results), [])

    def test_a_server_error_is_unchecked_not_missing(self):
        with mock.patch.object(citation_check, "_json", return_value=(503, None)):
            self.assertEqual(citation_check.check("10.1038/nature12373")[0]["status"], "unchecked")

    def test_a_year_that_does_not_fit_is_a_warning(self):
        fake = registry(doi_ok={"10.1038/nature12373"}, titles={"10.1038/nature12373": ("T", 2013)})
        with mock.patch.object(citation_check, "_json", side_effect=fake):
            fits = citation_check.check("Smith (2013) doi:10.1038/nature12373")[0]
            differs = citation_check.check("Smith (2019) doi:10.1038/nature12373")[0]
            two_years = citation_check.check("Smith 2019, cited in 2021: doi:10.1038/nature12373")[0]
            next_year = citation_check.check("Smith (2014) doi:10.1038/nature12373")[0]
        self.assertEqual(fits["status"], "ok")
        self.assertEqual(differs["status"], "year_differs")
        self.assertIn("2019", differs["why"])
        self.assertEqual(two_years["status"], "ok")  # two years on the line: nothing to compare
        self.assertEqual(next_year["status"], "ok")  # online-first and print years may be a year apart

    def test_at_most_the_limit_is_looked_up(self):
        text = "\n".join(f"10.1000/id{i}" for i in range(40))
        with mock.patch.object(citation_check, "_json", return_value=(404, {"responseCode": 100})):
            self.assertEqual(len(citation_check.check(text)), citation_check.MAX_ITEMS)


class Review(unittest.TestCase):
    """P2-4 acceptance: a deliberately wrong DOI is named in the report, and a recomputed statistic that disagrees is marked."""

    ANSWER = ("The treated group did better, HR = 0.71 (95% CI 0.47-1.06), p = 0.01 (Smith 2013, doi:10.1038/nature12373; "
              "Jones, doi:10.9999/made.up.2020).")

    def run_review(self, answer):
        with mock.patch.object(citation_check, "_json", side_effect=registry(doi_ok={"10.1038/nature12373"})):
            return verify.review(answer)

    def test_the_wrong_doi_and_the_wrong_p_value_are_both_reported(self):
        report = self.run_review(self.ANSWER)
        text = " ".join(report["problems"])
        self.assertIn("10.9999/made.up.2020 does not exist", text)
        self.assertIn("p = 0.01", text)
        self.assertIn("other side of 0.05", text)
        self.assertNotIn("10.1038/nature12373 does not exist", text)

    def test_a_clean_answer_has_no_problem(self):
        clean = "The treated group did better, HR = 0.71 (95% CI 0.47-1.06), p = 0.09 (Smith 2013, doi:10.1038/nature12373)."
        self.assertEqual(self.run_review(clean)["problems"], [])

    def test_unchecked_identifiers_are_counted_not_passed(self):
        with mock.patch.object(citation_check, "_json", side_effect=ConnectionError("offline")):
            report = verify.review("see doi:10.1038/nature12373")
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["checked"]["unchecked"], 1)

    def test_the_send_back_request_names_each_problem_and_what_to_do(self):
        report = self.run_review(self.ANSWER)
        request = verify.request_text(report)
        self.assertIn("10.9999/made.up.2020", request)
        self.assertIn("never write an identifier you have not seen in a tool result", request)

    def test_the_final_note_lists_what_is_left(self):
        report = self.run_review(self.ANSWER)
        self.assertIn("Worth a second look", verify.final_note(report))
        self.assertEqual(verify.final_note({"problems": []}), "")

    def test_the_switch_turns_it_off(self):
        with mock.patch.dict("os.environ", {"BIOMNI_UI_VERIFY": "0"}):
            self.assertFalse(verify.enabled())
        with mock.patch.dict("os.environ", {"BIOMNI_UI_VERIFY": ""}), mock.patch.object(verify, "_saved_choice", return_value=True):
            self.assertTrue(verify.enabled())

    def test_the_setting_in_the_app_decides_when_the_variable_is_not_set(self):
        env = {k: v for k, v in __import__("os").environ.items() if k != "BIOMNI_UI_VERIFY"}
        with mock.patch.dict("os.environ", env, clear=True):
            with mock.patch.object(verify, "_saved_choice", return_value=False):
                self.assertFalse(verify.enabled())
            with mock.patch.object(verify, "_saved_choice", return_value=True):
                self.assertTrue(verify.enabled())

    def test_the_variable_wins_over_the_setting(self):
        with mock.patch.dict("os.environ", {"BIOMNI_UI_VERIFY": "1"}), mock.patch.object(verify, "_saved_choice", return_value=False):
            self.assertTrue(verify.enabled())
        with mock.patch.dict("os.environ", {"BIOMNI_UI_VERIFY": "0"}), mock.patch.object(verify, "_saved_choice", return_value=True):
            self.assertFalse(verify.enabled())

    def test_the_saved_choice_reads_the_preferences_file_and_defaults_to_on(self):
        import json
        import tempfile
        from pathlib import Path

        from biomni_ui.agent import action_rules

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "prefs.json"
            with mock.patch.object(action_rules, "PREFS", path):
                self.assertTrue(verify._saved_choice())  # no file
                path.write_text(json.dumps({"prefs": {"verify_answers": False}}), encoding="utf-8")
                self.assertFalse(verify._saved_choice())
                path.write_text(json.dumps({"prefs": {}}), encoding="utf-8")
                self.assertTrue(verify._saved_choice())


if __name__ == "__main__":
    unittest.main()
