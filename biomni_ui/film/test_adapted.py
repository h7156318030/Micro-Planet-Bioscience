"""The adapted film maker, made from a copy of the real package: the name and the logos are this app's, the window is this app's, the edits all apply, and a package that changed is noticed."""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.film import adapted, component
from biomni_ui.film.adapted import brand

PACKAGE = component.PACKAGE


@unittest.skipUnless(PACKAGE.is_dir(), "third_party/aipoch/package is not present in this checkout")
class Made(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.copy = cls.dir / "research-film-bio"
        shutil.copytree(PACKAGE, cls.copy)
        adapted.adapt(cls.copy)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def read(self, rel):
        return (self.copy / rel).read_text(encoding="utf-8")

    def test_the_original_is_not_touched(self):
        self.assertIn("Open-Science", (PACKAGE / "resources" / "stage" / "js" / "stage.js").read_text(encoding="utf-8"))
        self.assertTrue((PACKAGE / "resources" / "stage" / "brand" / "logos" / "aipoch-logo-primary.svg").read_text(encoding="utf-8").count("<path") > 1)

    def test_the_name_the_viewer_sees_is_this_apps(self):
        for rel in ("resources/stage/js/stage.js", "resources/stage/js/panels.js", "resources/replay/generic.js", "resources/replay/libs/operation-end-card.js",
                    "resources/replay/libs/operation-opening.js", "resources/stage/ui/os-kit.js"):
            text = self.read(rel)
            self.assertNotIn("Open-Science", text, rel)
            self.assertNotIn("aipoch.com", text, rel)
        self.assertIn("Micro-Planet Bioscience", self.read("resources/stage/js/stage.js"))
        self.assertIn("Made with Micro-Planet Bioscience", self.read("resources/stage/js/panels.js"))

    def test_the_model_is_told_the_new_name_and_the_check_looks_for_it(self):
        prompts = self.read("dist/index.js")
        self.assertIn("A Micro-Planet Bioscience agent", prompts)
        self.assertTrue("Open[- ]Science" not in prompts)  # the review's patterns look for the new name
        self.assertIn("a Micro-Planet Bioscience agent", prompts)
        self.assertIn(r'caption: "Micro-Planet Bioscience \u2014 a research workbench for reproducible science."', prompts)  # the closing line the review asks for
        self.assertTrue("AI research workbench" not in prompts)
        authoring = self.read("resources/authoring/SCRIPT.md")
        self.assertTrue("Open-Science" not in authoring)

    def test_the_logos_are_ours_and_the_companys_is_blank(self):
        logos = self.copy / "resources" / "stage" / "brand" / "logos"
        self.assertIn(brand.PRODUCT, (logos / "open-science-lockup-black.svg").read_text(encoding="utf-8"))
        symbol = (logos / "open-science-symbol-black.svg").read_text(encoding="utf-8")
        self.assertEqual(symbol.count("<circle"), len(brand.dots()))
        self.assertNotIn("<path", (logos / "aipoch-logo-primary.svg").read_text(encoding="utf-8"))
        # the same dots drive the animation that gathers into the logo
        panels = self.read("resources/stage/js/panels.js")
        self.assertEqual(len(re.findall(r"\{ x: -?[\d.]+, y: -?[\d.]+, radius: [\d.]+ \}", panels)), len(brand.dots()))
        self.assertEqual(len(re.findall(r"\{ x: -?[\d.]+, y: -?[\d.]+, radius: [\d.]+ \}", self.read("resources/replay/libs/operation-end-card.js"))), len(brand.dots()))

    def test_the_window_is_this_apps(self):
        kit = self.read("resources/stage/ui/os-kit.js")
        for label in ("New task", "Schedules", "Resource center", "Library", "Files", "Compute", "Micro-Planet Bioscience", "Ready"):
            self.assertIn(f"'{label}'", kit)
        self.assertNotIn("navRow('toolbox', 'Customize')", kit)
        self.assertNotIn("osk-lights", kit)  # no macOS title bar
        css = self.read("resources/stage/ui/os-kit.css")
        self.assertIn("--primary: #2b6b5a", css)
        self.assertIn(".osk-titlebar", css)
        composer = self.read("resources/replay/libs/operations-composer-v2.js")
        self.assertIn("Ask a follow-up (Enter to send, @ to cite", composer)
        self.assertIn("Optimise the question", composer)
        self.assertIn("project: C.project_title || 'Quick task'", self.read("resources/replay/generic.js"))

    def test_the_languages_are_in_the_window_code_and_the_narration_code(self):
        self.assertIn("window.FILM_LANG !== 'zh'", self.read("resources/stage/ui/os-kit.js"))
        self.assertIn("FILM_NARRATION", self.read("dist/generation-worker.js"))
        self.assertIn("estimateOnly", self.read("dist/shared-AXS5Y247.js"))
        self.assertIn("FILM_LANG", self.read("dist/index.js"))

    def test_the_palette_is_this_apps_and_the_notice_of_changes_is_there(self):
        tokens = json.loads(self.read("resources/stage/tokens.json"))
        self.assertEqual(tokens["color"]["canvas"], "#F4F2EC")
        self.assertEqual(tokens["color"]["gold"], "#2B6B5A")
        self.assertTrue((self.copy / "LICENSE").is_file())  # the original's licence stays
        self.assertIn("modified copy", self.read("MODIFICATIONS.md"))
        for rel in ("dist/index.js", "resources/stage/js/stage.js", "resources/replay/generic.js"):
            self.assertTrue(self.read(rel).startswith("/* Modified by the Micro-Planet Bioscience project"), rel)

    def test_every_javascript_file_still_parses(self):
        import shutil as sh
        import subprocess

        node = sh.which("node")
        if not node:
            self.skipTest("Node is not installed")
        files = [p for p in (self.copy / "resources").rglob("*.js") if "icons" not in p.parts] + [self.copy / "dist" / n for n in ("index.js", "shared-AXS5Y247.js", "generation-worker.js", "shared-NP3AIOCE.js")]
        for p in files:
            done = subprocess.run([node, "--check", str(p)] if p.suffix == ".js" and "dist" not in p.parts else [node, "--input-type=module", "--check"],
                                  input=p.read_text(encoding="utf-8") if "dist" in p.parts else None, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, f"{p.name}: {done.stderr[:300]}")


class ANoticedChange(unittest.TestCase):
    @unittest.skipUnless(PACKAGE.is_dir(), "third_party/aipoch/package is not present in this checkout")
    def test_a_package_that_changed_stops_the_adaptation_and_names_the_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            copy = Path(tmp) / "pkg"
            shutil.copytree(PACKAGE, copy)
            target = copy / "resources" / "stage" / "ui" / "os-kit.js"
            target.write_text(target.read_text(encoding="utf-8").replace("navRow('plus', 'New'),", "navRow('plus', 'Start'),"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"os-kit\.js does not contain"):
                adapted.adapt(copy)

    def test_the_component_turns_that_into_its_own_error(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with mock.patch.object(adapted, "adapt", side_effect=ValueError("x.js does not contain 'y'")):
                with self.assertRaisesRegex(component.InstallError, "does not contain"):
                    component.apply_overlay(Path(tmp))


class Brand(unittest.TestCase):
    def test_the_dots_are_stable_and_inside_the_frame(self):
        d = brand.dots()
        self.assertEqual(d, brand.dots())
        self.assertGreater(len(d), 90)
        for dot in d:
            self.assertLessEqual(abs(dot["x"]), 0.5)
            self.assertLessEqual(abs(dot["y"]), 0.5)
            self.assertGreater(dot["radius"], 0)

    def test_the_lockup_has_the_size_of_the_original_and_the_name_at_a_fixed_width(self):
        svg = brand.lockup_svg()
        self.assertIn('width="1003" height="149"', svg)
        self.assertIn("textLength=", svg)
        self.assertIn(brand.PRODUCT, svg)


if __name__ == "__main__":
    unittest.main()
