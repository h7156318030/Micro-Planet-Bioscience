import importlib
import unittest
from unittest import mock

from biomni_ui.tools import biomni_tools, registry


def sample(gene: str, limit: int = 10, flags: list = None, mode="fast"):
    """Used as the tool function in these tests."""
    return f"{gene}:{limit}:{flags}:{mode}"


def with_kwargs(gene, **options):
    return f"{gene}:{sorted(options)}"


ENTRY = {"name": "sample", "import": __name__, "description": "d", "status": "available",
         "required": [("gene", "str")], "optional": [("limit", "int", 10), ("flags", "List[str]", None), ("mode", "str", "fast")]}


class Types(unittest.TestCase):
    def test_simple_and_container_types(self):
        cases = {
            "str": {"type": "string"}, "int": {"type": "integer"}, "float": {"type": "number"}, "bool": {"type": "boolean"}, "dict": {"type": "object"},
            "list": {"type": "array"}, "List[str]": {"type": "array", "items": {"type": "string"}}, "list[int]": {"type": "array", "items": {"type": "integer"}},
            "list of dict": {"type": "array", "items": {"type": "object"}}, "List[Dict[str, str]]": {"type": "array", "items": {"type": "object"}},
            "Dict[str, int]": {"type": "object"},
        }
        for text, expected in cases.items():
            self.assertEqual(registry.type_schema(text), expected, text)

    def test_unions_and_optional(self):
        self.assertEqual(registry.type_schema("str|list[str]"), {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]})
        self.assertEqual(registry.type_schema("int or float"), {"anyOf": [{"type": "integer"}, {"type": "number"}]})
        self.assertEqual(registry.type_schema("Union[str, List[str]]")["anyOf"][1]["type"], "array")
        self.assertEqual(registry.type_schema("Optional[dict]"), {"anyOf": [{"type": "object"}, {"type": "null"}]})
        self.assertEqual(registry.type_schema("tuple or None"), {"anyOf": [{"type": "array"}, {"type": "null"}]})

    def test_a_tuple_has_a_fixed_length(self):
        schema = registry.type_schema("Tuple[int, int]")
        self.assertEqual((schema["minItems"], schema["maxItems"]), (2, 2))

    def test_types_json_cannot_carry_accept_anything(self):
        for text in ("numpy.ndarray", "array-like", "pd.DataFrame", "callable", "list or numpy.ndarray", "list[float] | dict[str, list[float]]x", ""):
            self.assertEqual(registry.type_schema(text), {}, text)


class Checking(unittest.TestCase):
    def check(self, args, fn=sample, entry=ENTRY):
        return registry.check_arguments(entry, args, fn)

    def test_a_right_call_passes_unchanged(self):
        args, problems = self.check({"gene": "TP53", "limit": 5, "flags": ["a"]})
        self.assertEqual((args, problems), ({"gene": "TP53", "limit": 5, "flags": ["a"]}, []))

    def test_an_unknown_parameter_is_refused_with_a_suggestion(self):
        _, problems = self.check({"gene": "TP53", "limt": 5})
        self.assertEqual(problems, ["it has no parameter 'limt' (did you mean 'limit'?)"])

    def test_a_missing_required_parameter_is_named(self):
        _, problems = self.check({"limit": 5})
        self.assertEqual(problems, ["the required parameter 'gene' is missing"])

    def test_a_wrong_kind_is_refused_and_says_what_was_given(self):
        _, problems = self.check({"gene": "TP53", "flags": "a,b"})
        # the sample function annotates flags as a bare list while the description says List[str], so either is accepted
        self.assertEqual(problems, ["parameter 'flags' should be a list of text or a list, but text was given"])
        _, problems = self.check({"gene": 7})
        self.assertEqual(problems, ["parameter 'gene' should be text, but an integer was given"])

    def test_numbers_and_booleans_written_as_text_are_read_as_such(self):
        args, problems = self.check({"gene": "TP53", "limit": "5"})
        self.assertEqual((args["limit"], problems), (5, []))
        entry = {**ENTRY, "optional": [("on", "bool", None), ("rate", "float", None)]}
        args, problems = registry.check_arguments(entry, {"gene": "x", "on": "true", "rate": "0.5"}, None)
        self.assertEqual((args["on"], args["rate"], problems), (True, 0.5, []))

    def test_text_that_is_not_a_number_is_refused(self):
        _, problems = self.check({"gene": "TP53", "limit": "many"})
        self.assertEqual(problems, ["parameter 'limit' should be an integer, but text was given"])

    def test_a_float_that_is_whole_counts_as_an_integer(self):
        args, problems = self.check({"gene": "TP53", "limit": 5.0})
        self.assertEqual((args["limit"], problems), (5, []))

    def test_several_problems_are_all_reported_once(self):
        _, problems = self.check({"limit": "x", "bogus": 1})
        self.assertEqual(len(problems), 3)
        self.assertEqual(len(set(problems)), 3)

    def test_the_function_decides_what_is_required(self):
        # the description calls "mode" required, but the function gives it a default
        entry = {**ENTRY, "required": [("gene", "str"), ("mode", "str")], "optional": []}
        self.assertEqual(self.check({"gene": "TP53"}, entry=entry)[1], [])

    def test_a_parameter_the_description_lists_but_the_function_lacks_is_refused_not_demanded(self):
        entry = {**ENTRY, "required": [("gene", "str"), ("ghost", "str")]}
        self.assertEqual(self.check({"gene": "TP53"}, entry=entry)[1], [])  # not demanded
        self.assertEqual(self.check({"gene": "TP53", "ghost": "x"}, entry=entry)[1], ["it has no parameter 'ghost'"])  # not accepted

    def test_a_parameter_the_function_needs_but_the_description_omits_is_required(self):
        entry = {**ENTRY, "required": []}
        self.assertEqual(self.check({}, entry=entry)[1], ["the required parameter 'gene' is missing"])

    def test_a_function_with_kwargs_accepts_any_name(self):
        entry = {"name": "with_kwargs", "required": [("gene", "str")], "optional": []}
        self.assertEqual(self.check({"gene": "x", "anything": 1}, fn=with_kwargs, entry=entry)[1], [])

    def test_an_annotation_that_disagrees_with_the_description_widens_the_type(self):
        def tool(ids: list):  # the description says str, the function says list
            return ids

        entry = {"name": "tool", "required": [("ids", "str")], "optional": []}
        self.assertEqual(registry.check_arguments(entry, {"ids": ["a"]}, tool)[1], [])
        self.assertEqual(registry.check_arguments(entry, {"ids": "a"}, tool)[1], [])
        self.assertEqual(registry.check_arguments(entry, {"ids": 5}, tool)[1], ["parameter 'ids' should be text or a list, but an integer was given"])

    def test_without_the_function_the_description_alone_decides(self):
        _, problems = registry.check_arguments(ENTRY, {"gene": "x", "extra": 1}, None)
        self.assertEqual(problems, ["it has no parameter 'extra'"])

    def test_a_type_json_cannot_carry_accepts_whatever_comes(self):
        entry = {"name": "t", "required": [("matrix", "numpy.ndarray")], "optional": []}
        self.assertEqual(registry.check_arguments(entry, {"matrix": [[1, 2]]}, None)[1], [])

    def test_the_refusal_names_the_tool_the_reasons_and_the_parameters(self):
        text = registry.refusal("sample", ENTRY, ["it has no parameter 'x'"])
        self.assertIn("Tool sample was not run", text)
        self.assertIn("it has no parameter 'x'", text)
        self.assertIn("Required: gene: str.", text)


class InsideRunTool(unittest.TestCase):
    def run_tool(self, args):
        with mock.patch.object(biomni_tools, "catalog", return_value=[ENTRY]), mock.patch("biomni_ui.store.connectors.enabled", return_value=True):
            return biomni_tools.run_tool("sample", args)

    def test_a_wrong_call_is_refused_before_the_tool_runs(self):
        text = self.run_tool({"gene": "TP53", "limt": 3})
        self.assertTrue(text.startswith("Tool sample was not run"))
        self.assertIn("did you mean 'limit'", text)

    def test_a_right_call_still_runs(self):
        self.assertEqual(self.run_tool({"gene": "TP53", "limit": "3"}), "TP53:3:None:fast")  # "3" was read as 3 by the check, then passed on

    def test_a_check_that_crashes_does_not_stop_the_call(self):
        with mock.patch.object(registry, "check_arguments", side_effect=RuntimeError("boom")):
            self.assertEqual(self.run_tool({"gene": "TP53"}), "TP53:10:None:fast")


class RealCatalog(unittest.TestCase):
    """P2-2 acceptance: every tool in the catalog (Biomni's stock tools and ours) has a valid argument schema that matches its function."""

    @classmethod
    def setUpClass(cls):
        cls.catalog = biomni_tools.catalog()
        if len(cls.catalog) < 200:
            raise unittest.SkipTest("the Biomni tool catalogue is not available here")
        cache: dict = {}

        def load(entry):
            mod = entry["import"]
            if mod not in cache:
                try:
                    cache[mod] = importlib.import_module(mod)
                except BaseException:
                    cache[mod] = None
            return getattr(cache[mod], entry["name"], None) if cache[mod] else None

        cls.report = registry.audit(cls.catalog, load)

    def test_every_tool_has_a_valid_schema(self):
        self.assertEqual(self.report["bad_schema"], [])

    def test_no_name_is_listed_twice(self):
        self.assertEqual(self.report["duplicates"], [])

    def test_every_listed_parameter_matches_the_function(self):
        self.assertEqual(self.report["mismatch"], [])

    def test_every_type_in_the_catalog_is_read(self):
        self.assertEqual(self.report["unreadable_types"], [])

    def test_the_catalog_is_the_size_the_audit_saw(self):
        self.assertEqual(self.report["tools"], len(self.catalog))
        self.assertGreaterEqual(self.report["tools"], 225)


if __name__ == "__main__":
    unittest.main()
