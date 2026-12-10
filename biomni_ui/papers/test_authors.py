import unittest

from biomni_ui.papers import authors as A


def fg(text, hint=""):
    a = A.parse_name(text, hint)
    return (a["particle"], a["family"], a["given"], a["suffix"], a["guess"])


class Parse(unittest.TestCase):
    def test_pubmed_style_has_the_order_from_the_initials(self):
        self.assertEqual(fg("Smith JA"), ("", "Smith", "JA", "", False))
        self.assertEqual(fg("van den Bovenkamp M", "pubmed"), ("van den", "Bovenkamp", "M", "", False))
        self.assertEqual(fg("Luna de Abia A"), ("", "Luna de Abia", "A", "", False))

    def test_given_first_names_keep_lower_case_particles_with_the_surname(self):
        self.assertEqual(fg("C de Wolf"), ("de", "Wolf", "C", "", False))
        self.assertEqual(fg("M van den Bovenkamp"), ("van den", "Bovenkamp", "M", "", False))
        self.assertEqual(fg("Ludwig van Beethoven"), ("van", "Beethoven", "Ludwig", "", True))

    def test_a_capital_particle_stays_in_the_family_name(self):
        self.assertEqual(fg("K Le Blanc"), ("", "Le Blanc", "K", "", True))

    def test_comma_forms_are_reliable_and_read_suffixes(self):
        self.assertEqual(fg("Smith, John"), ("", "Smith", "John", "", False))
        self.assertEqual(fg("van den Bovenkamp, M"), ("van den", "Bovenkamp", "M", "", False))
        self.assertEqual(fg("Smith, Jr., John"), ("", "Smith", "John", "Jr", False))
        self.assertEqual(fg("John Smith Jr"), ("", "Smith", "John", "Jr", True))

    def test_groups_and_single_words_are_literal_or_family_only(self):
        self.assertEqual(A.parse_name("The ATLAS Collaboration")["literal"], "The ATLAS Collaboration")
        self.assertEqual(fg("Madonna"), ("", "Madonna", "", "", False))

    def test_a_chinese_name_written_surname_first_is_flagged(self):
        self.assertTrue(A.parse_name("Zhang Wei")["guess"])
        self.assertTrue(A.parse_name("John Smith")["guess"])  # text alone cannot prove the order
        self.assertFalse(A.parse_name("Smith, John")["guess"])

    def test_empty_is_nothing(self):
        self.assertIsNone(A.parse_name("  "))

    def test_make_moves_a_particle_out_of_the_family_field(self):
        a = A.make("van den Bovenkamp", "M")
        self.assertEqual((a["particle"], a["family"]), ("van den", "Bovenkamp"))
        self.assertEqual(A.make("Le Blanc", "K")["family"], "Le Blanc")


class Lists(unittest.TestCase):
    def test_splitting_text_keeps_family_given_whole_when_lines_or_semicolons_are_used(self):
        self.assertEqual(A.split_text("Smith, John; Doe, Jane"), ["Smith, John", "Doe, Jane"])
        self.assertEqual(A.split_text("Smith, John\nDoe, Jane"), ["Smith, John", "Doe, Jane"])
        self.assertEqual(A.split_text("Smith JA, Lee K and others"), ["Smith JA", "Lee K"])

    def test_names_round_trip_through_text_json_and_the_editing_form(self):
        people = A.parse_list("Smith, John; van den Bovenkamp, M")
        self.assertEqual(A.text_of(people), "John Smith, M van den Bovenkamp")
        self.assertEqual([A.reversed_name(a) for a in people], ["Smith, John", "van den Bovenkamp, M"])
        self.assertEqual(A.loads(A.dumps(people)), people)
        self.assertEqual(A.loads("not json"), [])
        self.assertEqual(A.guessed(A.parse_list("John Smith, Lee K")), 1)

    def test_csl_names_carry_the_particle_separately_and_read_back(self):
        a = A.make("Bovenkamp", "M", particle="van den")
        self.assertEqual(A.to_csl(a), {"family": "Bovenkamp", "given": "M", "non-dropping-particle": "van den"})
        self.assertEqual(A.from_csl({"family": "Bovenkamp", "given": "M", "non-dropping-particle": "van den"})["particle"], "van den")
        self.assertEqual(A.to_csl(A.make(literal="The Consortium")), {"literal": "The Consortium"})

    def test_initials(self):
        self.assertEqual(A.initials("JA"), ["J", "A"])
        self.assertEqual(A.initials("Jean-Luc"), ["J", "L"])
        self.assertEqual(A.initials("J.A."), ["J", "A"])

    def test_clean_list_drops_junk(self):
        self.assertEqual(A.clean_list([{"family": " Smith ", "x": 1, "guess": 1}, "no", {}]), [dict(A.blank(), family="Smith", guess=True)])


if __name__ == "__main__":
    unittest.main()
