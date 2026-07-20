#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone text normalizer with Hebrew acronym conflation.

Normalizes quote/prime variants to one ASCII convention, and — as its headline feature —
CONFLATES Hebrew acronym (ראשי תיבות) spellings that differ only in which quote mark they
use, e.g. `עו"ד` (ASCII), `עו״ד` (Hebrew gershayim), `עו”ד` (curly), or two single-quote-class
characters typed back to back as a gershayim substitute (`עו''ד`, `עו׳׳ד`), onto one canonical
form: a single Hebrew gershayim (״, U+05F4) before the last letter -> `עו״ד`.

Conflation only fires on tokens that ALREADY carry an internal quote mark between Hebrew
letters. A quoteless letter run is left untouched on purpose: `עוד` is also the common
word "more/still/yet", so collapsing `עו"ד` -> `עוד` would conflate an acronym with
an unrelated real word. Recovering that would need sense disambiguation, which is out of
scope here.

Usage as a library:
    from acronym_normalizer import Normalizer

    norm = Normalizer()
    norm.normalize('עו"ד וגם עו״ד')          # -> 'עו״ד וגם עו״ד'   (str -> str)
    norm.normalize(Path("corpus.txt"))         # -> normalized str
    norm.normalize(Path("corpus.txt"), out=Path("corpus.norm.txt"))   # also writes
    norm.normalize(Path("corpus/"), out=Path("corpus_norm/"))         # dir -> mirrored tree

    report = norm.scan(Path("corpus/"))        # {canonical: {count, variants}}, never rewrites

Usage as a CLI:
    python acronym_normalizer.py normalize INPUT [-o OUT]
    python acronym_normalizer.py scan INPUT
"""

import argparse
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

# --- Unicode quote/prime variants -> the ASCII straight quotes -------------------------
# One codepoint -> one codepoint. Covers curly double/single quotes, guillemets, primes,
# and the Hebrew GERSHAYIM (״, marks acronyms) / GERESH (׳, marks single-letter abbrevs).
_QUOTE_MAP = {
    0x201C: '"', 0x201D: '"', 0x201E: '"', 0x201F: '"',   # curly / low / high double quotes
    0x00AB: '"', 0x00BB: '"',                             # guillemets « »
    0x2033: '"', 0x05F4: '"',                             # double prime, Hebrew GERSHAYIM ״
    0x2018: "'", 0x2019: "'", 0x201A: "'", 0x201B: "'",   # curly single quotes
    0x2032: "'", 0x05F3: "'",                             # prime, Hebrew GERESH ׳
}

_HEB = "א-ת"                    # Hebrew letters, incl. final forms (U+05D0-U+05EA)
_GERSHAYIM = "״"            # ״ canonical acronym marker

# Every codepoint that counts as a "double quote" marker for acronym purposes: ASCII '"'
# plus every source character _QUOTE_MAP folds onto it (curly quotes, guillemets, prime,
# Hebrew gershayim). Matching on this class directly -- rather than on ASCII '"' after
# translation -- lets scan() see which original variant a token used.
_DQUOTE_CHARS = '"' + "".join(chr(cp) for cp, ascii_ch in _QUOTE_MAP.items() if ascii_ch == '"')
_DQUOTE_CLASS = "".join(re.escape(ch) for ch in _DQUOTE_CHARS)

# Every codepoint that counts as a "single quote" marker (geresh, ASCII ', curly ', prime).
# Writers sometimes type two of these in a row as a gershayim substitute (אמ׳׳ן instead of
# אמ"ן/אמ״ן) -- typically when a keyboard/input method makes a real gershayim awkward to
# reach. Two single-quote-class characters back to back count as one double-quote marker.
_SQUOTE_CHARS = "'" + "".join(chr(cp) for cp, ascii_ch in _QUOTE_MAP.items() if ascii_ch == "'")
_SQUOTE_CLASS = "".join(re.escape(ch) for ch in _SQUOTE_CHARS)

# An acronym candidate: >=1 Hebrew letter, an internal quote-class marker (one double-quote-
# class char, OR two single-quote-class chars in a row), then >=1 more Hebrew letter(s), with
# optional further internal-quote groups (א"א"ב), as ONE token.
_ACRONYM_RE = re.compile(rf'[{_HEB}]+(?:(?:[{_DQUOTE_CLASS}]|[{_SQUOTE_CLASS}]{{2}})[{_HEB}]+)+')

# Whitespace runs (for collapse_whitespace)
_WS_RE = re.compile(r"[ \t]+")


class Normalizer:
    """Normalize text: unicode quote variants -> ASCII, optional whitespace collapsing,
    and optional Hebrew acronym conflation onto a canonical gershayim form."""

    def __init__(self, conflate_acronyms: bool = True, collapse_whitespace: bool = True,
                 known_list=None):
        """
        conflate_acronyms  -- fold acronym quote variants onto one canonical gershayim
                               form (see module docstring). Off => quote chars still map
                               to ASCII, but no gershayim re-insertion happens.
        collapse_whitespace -- collapse runs of spaces/tabs to one space, strip line ends.
        known_list         -- optional path to a file of known acronym surfaces (one per
                               line, or a CSV with a 'surface' column). When given, only
                               acronyms whose bare-letter form appears in this list are
                               conflated (conservative mode). None = conflate any token
                               that already carries an internal quote mark.
        """
        self.conflate_acronyms = conflate_acronyms
        self.collapse_whitespace = collapse_whitespace
        self._known = self._load_known(known_list) if known_list else None

    @staticmethod
    def _load_known(path) -> frozenset:
        path = Path(path)
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".csv":
            import csv
            import io
            reader = csv.DictReader(io.StringIO(text))
            if reader.fieldnames and "surface" in reader.fieldnames:
                return frozenset(_bare(r["surface"]) for r in reader if r.get("surface", "").strip())
            # no 'surface' column: fall through to line-based reading below
        return frozenset(_bare(ln) for ln in text.splitlines() if ln.strip())

    # -- core string transform -----------------------------------------------------------

    def _normalize_str(self, s: str) -> str:
        s = unicodedata.normalize("NFC", s or "").translate(_QUOTE_MAP)
        if self.collapse_whitespace:
            s = "\n".join(_WS_RE.sub(" ", line).strip() for line in s.splitlines())
        if self.conflate_acronyms:
            s = _ACRONYM_RE.sub(self._canon_match, s)
        return s

    def _canon_match(self, m: "re.Match") -> str:
        token = m.group(0)
        bare = _bare(token)
        if self._known is not None and bare not in self._known:
            return token          # not in the allowlist: leave as-is
        return _canonicalize(bare)

    # -- public API: normalize -------------------------------------------------------------

    def normalize(self, source, out=None, pattern: str = "*.txt"):
        """Normalize `source` (str, or Path to a file/dir).

        str            -> returns the normalized string.
        file Path      -> returns the normalized string; also writes to `out` if given.
        directory Path -> returns {relative_path: normalized_text}; also mirrors the tree
                           under `out` if given (matching files by `pattern`, default *.txt).
        """
        if isinstance(source, str):
            return self._normalize_str(source)

        path = Path(source)
        if path.is_dir():
            return self._normalize_dir(path, out, pattern)
        if path.is_file():
            text = self._normalize_str(path.read_text(encoding="utf-8"))
            if out is not None:
                Path(out).write_text(text, encoding="utf-8")
            return text
        raise FileNotFoundError(f"no such file or directory: {path}")

    def _normalize_dir(self, path: Path, out, pattern: str = "*.txt"):
        results = {}
        for f in sorted(path.rglob(pattern)):
            rel = f.relative_to(path)
            text = self._normalize_str(f.read_text(encoding="utf-8"))
            results[str(rel)] = text
            if out is not None:
                dest = Path(out) / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8")
        return results

    # -- public API: scan (report only, never rewrites) -----------------------------------

    def scan(self, source, pattern: str = "*.txt") -> dict:
        """Scan `source` (str, or Path to a file/dir) for acronym tokens and report, per
        canonical form, how many times each surface variant occurred. Does not rewrite
        anything.

        Returns: {canonical_form: {"count": N, "variants": {surface: count, ...}}}
        """
        if isinstance(source, str):
            texts = [source]
        else:
            path = Path(source)
            if path.is_dir():
                texts = [f.read_text(encoding="utf-8") for f in sorted(path.rglob(pattern))]
            elif path.is_file():
                texts = [path.read_text(encoding="utf-8")]
            else:
                raise FileNotFoundError(f"no such file or directory: {path}")

        report: dict = {}
        for text in texts:
            # NFC only -- deliberately NOT quote-translated, so the original quote
            # variant (ASCII, curly, gershayim, ...) survives into `surface` below.
            base = unicodedata.normalize("NFC", text)
            for m in _ACRONYM_RE.finditer(base):
                surface = m.group(0)
                bare = _bare(surface)
                if self._known is not None and bare not in self._known:
                    continue
                canon = _canonicalize(bare)
                entry = report.setdefault(canon, {"count": 0, "variants": {}})
                entry["count"] += 1
                entry["variants"][surface] = entry["variants"].get(surface, 0) + 1
        return report


_STRIP_RE = re.compile(f"[{_DQUOTE_CLASS}{_SQUOTE_CLASS}]")


def _bare(token: str) -> str:
    """Strip quote/gershayim characters, leaving just the Hebrew letters."""
    return _STRIP_RE.sub("", token)


def _canonicalize(bare: str) -> str:
    """Insert one canonical gershayim before the last letter of a bare acronym.
    Single-letter abbreviations (e.g. 'א') use geresh (׳) by convention instead."""
    if len(bare) < 2:
        return bare
    return bare[:-1] + _GERSHAYIM + bare[-1]


# --- CLI ---------------------------------------------------------------------------------

def _main(argv=None):
    ap = argparse.ArgumentParser(prog="acronym_normalizer",
                                  description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_norm = sub.add_parser("normalize", help="normalize text/file/dir")
    p_norm.add_argument("input", help="literal text, or a path to a file/dir")
    p_norm.add_argument("-o", "--out", help="output file/dir path")
    p_norm.add_argument("--no-acronyms", action="store_true", help="disable acronym conflation")
    p_norm.add_argument("--known", help="path to a known-acronym allowlist")

    p_scan = sub.add_parser("scan", help="report acronym variants found (no rewrite)")
    p_scan.add_argument("input", help="literal text, or a path to a file/dir")
    p_scan.add_argument("--known", help="path to a known-acronym allowlist")

    args = ap.parse_args(argv)
    source = Path(args.input) if os.path.exists(args.input) else args.input

    if args.cmd == "normalize":
        norm = Normalizer(conflate_acronyms=not args.no_acronyms, known_list=args.known)
        result = norm.normalize(source, out=Path(args.out) if args.out else None)
        if isinstance(result, str):
            print(result)
    elif args.cmd == "scan":
        norm = Normalizer(known_list=args.known)
        print(json.dumps(norm.scan(source), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(_main())
