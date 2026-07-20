#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for acronym_normalizer.py (stdlib unittest, no shoshan dependency)."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from acronym_normalizer import Normalizer, _bare, _canonicalize

GERSHAYIM = "״"


class TestConflation(unittest.TestCase):
    def setUp(self):
        self.norm = Normalizer()

    def test_ascii_quote_conflates_to_gershayim(self):
        self.assertEqual(self.norm.normalize('עו"ד'), f"עו{GERSHAYIM}ד")

    def test_gershayim_input_stays_canonical(self):
        self.assertEqual(self.norm.normalize(f"עו{GERSHAYIM}ד"), f"עו{GERSHAYIM}ד")

    def test_curly_double_quote_conflates(self):
        self.assertEqual(self.norm.normalize("עו”ד"), f"עו{GERSHAYIM}ד")

    def test_variants_conflate_to_same_form(self):
        forms = ['עו"ד', f"עו{GERSHAYIM}ד", "עו”ד"]
        normalized = {self.norm.normalize(f) for f in forms}
        self.assertEqual(len(normalized), 1)

    def test_quoteless_bare_letters_untouched(self):
        # עוד is also the common word "more/still/yet" -- must not be touched (out of
        # scope: sense disambiguation).
        self.assertEqual(self.norm.normalize("עוד"), "עוד")

    def test_multi_quote_collapses_to_one_gershayim(self):
        # e.g. א"א"ב-style multi-internal-quote token collapses to a single gershayim
        # before the last letter.
        result = self.norm.normalize('א"א"ב')
        self.assertEqual(result.count(GERSHAYIM), 1)
        self.assertTrue(result.endswith(f"{GERSHAYIM}ב"))

    def test_conflate_disabled_only_maps_ascii(self):
        norm = Normalizer(conflate_acronyms=False)
        self.assertEqual(norm.normalize('עו"ד'), 'עו"ד')
        self.assertEqual(norm.normalize(f"עו{GERSHAYIM}ד"), 'עו"ד')

    def test_doubled_geresh_conflates_like_gershayim(self):
        # Two geresh characters typed back to back (אמ׳׳ן) are a common gershayim
        # substitute -- must conflate the same as a real gershayim/quote.
        self.assertEqual(self.norm.normalize("אמ׳׳ן"), f"אמ{GERSHAYIM}ן")

    def test_doubled_ascii_apostrophe_conflates_like_gershayim(self):
        self.assertEqual(self.norm.normalize("אמ''ן"), f"אמ{GERSHAYIM}ן")

    def test_sentence_context(self):
        s = 'הפגישה עם העו"ד וגם עו' + GERSHAYIM + 'ד התקיימה במשרד'
        out = self.norm.normalize(s)
        self.assertNotIn('"', out)


class TestKnownList(unittest.TestCase):
    def test_known_list_restricts_conflation(self):
        with TemporaryDirectory() as d:
            list_path = Path(d) / "known.txt"
            list_path.write_text("עוד\n", encoding="utf-8")
            norm = Normalizer(known_list=list_path)
            self.assertEqual(norm.normalize('עו"ד'), f"עו{GERSHAYIM}ד")
            self.assertEqual(norm.normalize('מנכ"ל'), 'מנכ"ל')  # not in allowlist


class TestHelpers(unittest.TestCase):
    def test_bare_strips_quote_chars(self):
        self.assertEqual(_bare(f'עו"ד'), "עוד")
        self.assertEqual(_bare(f"עו{GERSHAYIM}ד"), "עוד")

    def test_canonicalize_single_letter_unchanged(self):
        self.assertEqual(_canonicalize("א"), "א")


class TestFileDispatch(unittest.TestCase):
    def test_normalize_file_returns_text_and_writes_out(self):
        with TemporaryDirectory() as d:
            src = Path(d) / "in.txt"
            src.write_text('עו"ד', encoding="utf-8")
            dst = Path(d) / "out.txt"
            norm = Normalizer()
            result = norm.normalize(src, out=dst)
            self.assertEqual(result, f"עו{GERSHAYIM}ד")
            self.assertEqual(dst.read_text(encoding="utf-8"), f"עו{GERSHAYIM}ד")

    def test_normalize_dir_mirrors_tree(self):
        with TemporaryDirectory() as d:
            src_dir = Path(d) / "src"
            (src_dir / "sub").mkdir(parents=True)
            (src_dir / "a.txt").write_text('עו"ד', encoding="utf-8")
            (src_dir / "sub" / "b.txt").write_text('מנכ"ל', encoding="utf-8")
            out_dir = Path(d) / "out"
            norm = Normalizer()
            result = norm.normalize(src_dir, out=out_dir)
            self.assertEqual(result["a.txt"], f"עו{GERSHAYIM}ד")
            self.assertEqual(result[str(Path("sub") / "b.txt")], f"מנכ{GERSHAYIM}ל")
            self.assertEqual((out_dir / "a.txt").read_text(encoding="utf-8"), f"עו{GERSHAYIM}ד")
            self.assertEqual((out_dir / "sub" / "b.txt").read_text(encoding="utf-8"),
                              f"מנכ{GERSHAYIM}ל")

    def test_missing_path_raises(self):
        norm = Normalizer()
        with self.assertRaises(FileNotFoundError):
            norm.normalize(Path("/nonexistent/path/xyz"))


class TestScan(unittest.TestCase):
    def test_scan_string_counts_variants(self):
        norm = Normalizer()
        text = 'עו"ד עו"ד ' + f"עו{GERSHAYIM}ד"
        report = norm.scan(text)
        canon = f"עו{GERSHAYIM}ד"
        self.assertIn(canon, report)
        self.assertEqual(report[canon]["count"], 3)
        self.assertEqual(report[canon]["variants"]['עו"ד'], 2)
        self.assertEqual(report[canon]["variants"][canon], 1)

    def test_scan_does_not_rewrite_source_file(self):
        with TemporaryDirectory() as d:
            src = Path(d) / "in.txt"
            original = 'עו"ד'
            src.write_text(original, encoding="utf-8")
            norm = Normalizer()
            norm.scan(src)
            self.assertEqual(src.read_text(encoding="utf-8"), original)

    def test_scan_dir_aggregates(self):
        with TemporaryDirectory() as d:
            src_dir = Path(d)
            (src_dir / "a.txt").write_text('עו"ד', encoding="utf-8")
            (src_dir / "b.txt").write_text(f"עו{GERSHAYIM}ד", encoding="utf-8")
            report = Normalizer().scan(src_dir)
            self.assertEqual(report[f"עו{GERSHAYIM}ד"]["count"], 2)


class TestNoShoshanDependency(unittest.TestCase):
    def test_module_does_not_import_shoshan(self):
        src = Path(__file__).with_name("acronym_normalizer.py").read_text(encoding="utf-8")
        for line in src.splitlines():
            stripped = line.strip()
            if stripped.startswith("import shoshan") or stripped.startswith("from shoshan"):
                self.fail(f"acronym_normalizer.py must not depend on shoshan: {stripped!r}")


class TestCLI(unittest.TestCase):
    def test_cli_normalize_literal_text(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("acronym_normalizer.py")),
             "normalize", 'עו"ד'],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), f"עו{GERSHAYIM}ד")

    def test_cli_scan_literal_text(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("acronym_normalizer.py")),
             "scan", 'עו"ד עו"ד'],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report[f"עו{GERSHAYIM}ד"]["count"], 2)


if __name__ == "__main__":
    unittest.main()
