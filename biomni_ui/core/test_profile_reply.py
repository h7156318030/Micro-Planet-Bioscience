"""Reading a CV's answer: the model's reply in any of the shapes providers send, the name split, the contact fields, and the kept CV's text."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import profile

CV = "Jane Doe\nSenior scientist at Example Lab, PhD in biology 2019.\nSkills: flow cytometry, single-cell RNA sequencing.\n"


class Reply:
    def __init__(self, content):
        self.content = content


class FakeLLM:
    def __init__(self, content):
        self.content = content

    def invoke(self, messages):
        return Reply(self.content)


class ReplyParsing(unittest.TestCase):
    def test_a_plain_string_answer(self):
        self.assertEqual(profile._parse_json('{"name": "A"}'), {"name": "A"})

    def test_a_fenced_answer_with_prose_around_it(self):
        reply = 'Here is the result:\n```json\n{"name": "A"}\n```\nDone.'
        self.assertEqual(profile._parse_json(reply), {"name": "A"})

    def test_a_list_of_content_blocks_is_joined_before_it_is_read(self):
        content = [{"type": "text", "text": '{"name": "A"}'}]
        self.assertEqual(profile._parse_json(profile._reply_text(Reply(content))), {"name": "A"})

    def test_an_answer_without_an_object_is_reported(self):
        with self.assertRaises(ValueError):
            profile._parse_json("no object here")


class NameSplit(unittest.TestCase):
    def test_a_chinese_name_has_its_family_name_first(self):
        self.assertEqual(profile._split_name("郝方元"), ("方元", "郝"))

    def test_a_western_name_is_split_at_the_last_word(self):
        self.assertEqual(profile._split_name("Jane Q Doe"), ("Jane Q", "Doe"))

    def test_a_single_word_name_has_no_last_name(self):
        self.assertEqual(profile._split_name("Madonna"), ("Madonna", ""))


class ResumeFields(unittest.TestCase):
    def test_the_contact_and_name_fields_are_proposed(self):
        answer = json.dumps(
            {
                "name": "Jane Doe",
                "first_name": "Jane",
                "last_name": "Doe",
                "position": "Senior scientist",
                "institution": "Example Lab",
                "scholar": "https://scholar.google.com/citations?user=x",
                "orcid": "0000-0002-1825-0097",
                "website": "https://example.org",
                "languages": "English",
                "interests": ["single-cell"],
                "projects": [],
                "skills": ["flow cytometry"],
                "background": ["PhD 2019"],
            }
        )
        p = profile.resume_proposal(CV, FakeLLM(answer))
        self.assertEqual(
            (p["first_name"], p["last_name"], p["institution"], p["orcid"], p["website"]),
            ("Jane", "Doe", "Example Lab", "0000-0002-1825-0097", "https://example.org"),
        )
        self.assertTrue(p["scholar"].startswith("https://scholar.google.com"))
        self.assertEqual(p["interests"], ["single-cell"])

    def test_without_first_and_last_name_they_are_split_from_the_name(self):
        p = profile.resume_proposal(CV, FakeLLM(json.dumps({"name": "郝方元"})))
        self.assertEqual((p["first_name"], p["last_name"]), ("方元", "郝"))

    def test_a_provider_that_answers_with_content_blocks_is_read(self):
        content = [{"type": "text", "text": json.dumps({"name": "Jane Doe", "institution": "Example Lab"})}]
        p = profile.resume_proposal(CV, FakeLLM(content))
        self.assertEqual(p["institution"], "Example Lab")


class KeptText(unittest.TestCase):
    def test_the_kept_text_is_the_text_of_the_kept_cv(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            with mock.patch.object(profile, "CV_DIR", Path(d)):
                self.assertEqual(profile.kept_text(), "")
                (Path(d) / "cv.json").write_text(json.dumps({"name": "cv.pdf", "text": CV}), encoding="utf-8")
                self.assertEqual(profile.kept_text(), CV)


if __name__ == "__main__":
    unittest.main()
