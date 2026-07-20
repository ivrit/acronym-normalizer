# acronym_normalizer

Standalone text normalizer for Hebrew. Its main job: conflate the different quote-mark
spellings of an acronym (ראשי תיבות) onto one canonical form.

```
עו"ד / עו”ד / עו״ד / עו''ד / עו׳׳ד   ->   עו״ד
```

A bare letter run with no quote mark (`עוד`) is left untouched, since it can be a real
word on its own (e.g. `עוד` = "more/still/yet").

Single file, no dependencies beyond the Python standard library.

## Scope

Handles quote-mark variation only: ASCII `"`/`'`, curly quotes, guillemets, primes, Hebrew
gershayim/geresh, and two single-quote-class characters typed back to back as a gershayim
substitute (`עו''ד`, `עו׳׳ד`). It does **not** handle acronyms marked with a hyphen, dot, or
slash instead of a quote mark (e.g. `ח-ן`, `א.נ.א.נ.`, `א/ק`) — that's a different marking
convention, not a quote variant, and isn't covered here.

## Install

Copy `acronym_normalizer.py` into your project.

## Usage (Python)

```python
from acronym_normalizer import Normalizer
from pathlib import Path

norm = Normalizer()

# string in, string out
norm.normalize('עו"ד וגם עו״ד')
# -> 'עו״ד וגם עו״ד'

# file in, normalized text out (optionally write to a new file)
norm.normalize(Path("corpus.txt"), out=Path("corpus.norm.txt"))

# directory in, mirrored + normalized tree out
norm.normalize(Path("corpus/"), out=Path("corpus_norm/"), pattern="*.txt")

# scan: report acronym variants found, without rewriting anything
norm.scan(Path("corpus/"))
# -> {'עו״ד': {'count': 42, 'variants': {'עו"ד': 40, 'עו״ד': 2}}, ...}
```

`source` can be a plain `str` (literal text), or a `pathlib.Path` to a file or a
directory — the class dispatches on type.

## Usage (CLI)

```bash
python acronym_normalizer.py normalize INPUT [-o OUT] [--known FILE] [--no-acronyms]
python acronym_normalizer.py scan INPUT [--known FILE]
```

`INPUT` is either literal text or a path to a file/directory. `scan` prints its report as
JSON.

**1. Normalize literal text, print to stdout:**
```bash
$ python acronym_normalizer.py normalize 'עו"ד וגם עו״ד'
עו״ד וגם עו״ד
```

**2. Normalize a file, write the result to a new file:**
```bash
$ python acronym_normalizer.py normalize notes.txt -o notes.norm.txt
$ cat notes.norm.txt
ד״ר כהן פגש את היו״ר
```

**3. Scan a directory and print a JSON report (no files are modified):**
```bash
$ python acronym_normalizer.py scan ./notes/
{
  "ד״ר": {
    "count": 1,
    "variants": {"ד\"ר": 1}
  },
  "היו״ר": {
    "count": 1,
    "variants": {"היו\"ר": 1}
  },
  "ח״כ": {
    "count": 1,
    "variants": {"ח\"כ": 1}
  }
}
```

## Options

```python
Normalizer(
    conflate_acronyms=True,     # off = just normalize quote chars, no acronym conflation
    collapse_whitespace=True,   # collapse runs of spaces/tabs, strip line ends
    known_list=None,            # path to a file of known acronym surfaces (one per line,
)                                #   or a CSV with a 'surface' column) to restrict conflation
```

## License

MIT — see [LICENSE](LICENSE).
