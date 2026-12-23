#!/usr/bin/env python3
"""spec coined — does a proposal introduce vocabulary the landed text does not have?

    spec coined PROPOSAL.md --landed-root ../entity-core-protocol --landed-root .
    spec coined PROPOSAL.md ... --gate        # 0 clean · 1 undeclared terms · 2 could-not-look
    spec coined PROPOSAL.md ... --owed        # the undeclared terms, one per line, then
                                              # each redefinition as `REDEFINES <term>`
    spec coined PROPOSAL.md ... --json

WHY THIS EXISTS

The post-0.8.3.25 session proposal grew from 35 KB to 263 KB in eleven revisions.
Every revision from 4 to 10 built a mechanism around one rule that should not have
existed, and each mechanism arrived with a name the protocol never had: *the chosen
set*, *a chosen party*, *the held group*, *the clock seam*, *a stranger*, *a named
key*, *a free identity*, *a withdrawer*, *pre-threshold*. Every one of those names
was a new concept entering a core proposal, and no review asked why the concept
was needed, because nothing showed that it was new. Prose review reads coined
words as if they were the protocol's own.

A new term is a claim that the landed model cannot express something. That claim
must be visible, and the author must make it on purpose.

WHAT IT REPORTS

A *candidate* is a word (longer than three letters) or a two-word phrase (neither
word a stopword) that occurs at least --min times in the proposal's prose and
**nowhere** in the landed text — every `specs/` and `guides/` tree under each
--landed-root. Code blocks, inline code, ALL-CAPS identifiers and item ids
(`S-7`, `K-23`) are not prose and are skipped: wire names are the style gate's.

A candidate is **defined** if the glossary (`--glossary`) has it as an entry's
head word or an *Also:* alias, or if it is in the reviewed stoplist of ordinary
phrases beside this file (`coined-stoplist.txt`). Otherwise it is a finding.

A draft names a term it introduces by a line of its own in the proposal:

    **Term:** held group — a gloss saying what it is and why the landed words do not serve

one term per line, the term before the `—`. A declaration matches exactly. The
line is one line on purpose: a block that ran on would swallow whatever prose
followed it, and a parse that can swallow prose can blind the gate. Every line is
still counted as prose. A word that only occurs inside a candidate phrase is
reported as the phrase, not again on its own. **A declaration adopts nothing.** A declared
term prints as *awaiting acceptance* and still fails the gate: it is adopted when
the proposal introducing it is accepted and its entry lands in the glossary
(`PROPOSAL-EVERY-TECHNICAL-TERM-IS-DEFINED-IN-ONE-GLOSSARY-AND-A-NEW-TERM-IS-ADOPTED-ON-ACCEPTANCE-NOT-BY-DECLARING-IT`
§3.3). Until 2026-11-14 a declaration made the gate green, and `-H` DRAFT 5
declared four new concepts to pass it (arch AUDIT-11-14-c, G-1). **The cheap move
is now to drop the word and use the landed one.**

**A declaration of a word the landed text already uses is a finding too** (REDEFINES).
A lexical detector cannot see an ordinary word given a new technical sense: *hold* and
*adopt* occur in the landed text as English, so keep DRAFT Am. 5's coined *hold* (for
the core's *cached remote data*) and *adopt* (for its *authoritative data*) were never
candidates, and their **Terms:** lines declared them past every review (arch, 12-19).
The declaration is the one place the new sense is visible, so it is checked there: a
declared term the landed text already uses, and the glossary does not define, is either the landed word in
its landed sense, which needs no declaration, or a new sense for an existing word,
which needs a different word.

The detector is lexical, so it has false positives — ordinary phrases the landed
text happens never to use. Those go in the stoplist, which is one reviewed file
in this tool, and never in a proposal. A phrase that names a concept never goes
there. Missing a coined concept cost eight revisions.

EXIT CODES

0 — looked, every candidate defined. 1 — a candidate undeclared or awaiting
acceptance (with --gate).
2 — could not look: a proposal or a landed root is missing, or the landed roots
hold no `specs/` or `guides/` text. A 2 scanned nothing and is never a pass.
"""

import argparse
import collections
import json
import re
import sys
from pathlib import Path
from typing import Counter, Dict, Iterable, List, Optional, Set, Tuple

CANNOT_LOOK = 2
DEFAULT_MIN = 4
LANDED_DIRS = ("specs", "guides")

STOPWORDS = set("""
a an the of to in on at by for from with and or not no is are be been being was were it its this that
these those as if then than so but each every any all one two which who whom whose what when where how
their there here has have had do does did can may must shall should will would only also never ever more
most less own same other another into onto out over under before after once both either neither per via
up i we you he she they them our us his her itself themselves such some none nor yet still just very
""".split())

_FENCE = re.compile(r"```.*?```", re.S)
_INLINE = re.compile(r"`[^`\n]*`")
_CAPS_ID = re.compile(r"\b[A-Z]{2,}[A-Z0-9_-]*\b")
_ITEM_ID = re.compile(r"\b[A-Za-z]{1,3}-\d+[a-z]?\b")
_SENTENCE = re.compile(r"[.;:!?()\[\]|*_\"—–,/]")
_WORD = re.compile(r"[a-z][a-z-]*[a-z]")
_TERM_LINE = re.compile(r"^[ \t]*\*\*Terms?:?\*\*:?[ \t]*(.+)$", re.M)


def prose(text: str) -> str:
    text = _FENCE.sub(" ", text)
    text = _INLINE.sub(" ", text)
    text = _CAPS_ID.sub(" ", text)
    text = _ITEM_ID.sub(" ", text)
    return text.lower()


def grams(text: str) -> Counter:
    out: Counter = collections.Counter()
    for chunk in _SENTENCE.split(prose(text)):
        words = _WORD.findall(chunk)
        out.update(w for w in words if w not in STOPWORDS and len(w) > 3)
        out.update("%s %s" % (a, b) for a, b in zip(words, words[1:])
                   if a not in STOPWORDS and b not in STOPWORDS)
    return out


def declared_terms(text: str) -> Set[str]:
    terms: Set[str] = set()
    for line in _TERM_LINE.findall(text):
        # A line may declare several terms, comma-separated, before the dash. Stored
        # unsplit, "holds, bends, breaks" matched none of its three words, while the
        # report joined declared terms with ", " and so printed it as three declared.
        for part in line.split("—")[0].split(","):
            term = part.strip().strip("*_`'\"").strip().lower()
            # Tokenize as grams() does. Its word pattern drops one-letter words, so the
            # prose "runs a session" yields the gram "runs session", and a declaration
            # kept verbatim could never match it — a term that cannot be declared.
            words = _WORD.findall(term)
            if words:
                terms.add(" ".join(words))
            # A declared phrase declares the grams the prose makes of it. Candidates are
            # adjacent-pair grams, so "the anchor's controller" in the prose is counted as
            # "anchor controller", and a declaration kept only whole could never cover it.
            if len(words) > 2:
                terms.update("%s %s" % (a, b) for a, b in zip(words, words[1:])
                             if a not in STOPWORDS and b not in STOPWORDS)
    return terms


def declared_heads(text: str) -> Set[str]:
    """Each declared term whole, as declared: the words a REDEFINES check compares."""
    heads: Set[str] = set()
    for line in _TERM_LINE.findall(text):
        for part in line.split("—")[0].split(","):
            words = _WORD.findall(part.strip().strip("*_`'\"").strip().lower())
            if words:
                heads.add(" ".join(words))
    return heads


def is_declared(candidate: str, terms: Set[str]) -> bool:
    return candidate in terms


STOPLIST = Path(__file__).resolve().parent / "coined-stoplist.txt"
_GLOSS_HEAD = re.compile(r"^###[ \t]+(.+?)[ \t]*$", re.M)
_GLOSS_ALSO = re.compile(r"^\*Also:\*[ \t]*(.+)$", re.M)


def _as_grams(phrase: str) -> Set[str]:
    """A phrase tokenized as grams() tokenizes prose: the whole, and its pairs."""
    words = _WORD.findall(phrase.strip().strip("*_`'\"").lower())
    out: Set[str] = set()
    if words:
        out.add(" ".join(words))
    if len(words) > 2:
        out.update("%s %s" % (a, b) for a, b in zip(words, words[1:])
                   if a not in STOPWORDS and b not in STOPWORDS)
    return out


def glossary_terms(paths: Iterable[Path]) -> Set[str]:
    """The defined set: every entry's head word and every *Also:* alias."""
    out: Set[str] = set()
    for p in paths:
        text = p.read_text(encoding="utf-8")
        for head in _GLOSS_HEAD.findall(text):
            for part in head.split("/"):
                out |= _as_grams(part)
        for also in _GLOSS_ALSO.findall(text):
            for part in also.split(","):
                out |= _as_grams(part)
    return out


def stoplist(path: Path = STOPLIST) -> Set[str]:
    if not path.exists():
        return set()
    out: Set[str] = set()
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.split("#", 1)[0].strip()
        if ln:
            out |= _as_grams(ln)
    return out


def landed_files(roots: Iterable[Path]) -> List[Path]:
    files: List[Path] = []
    for root in roots:
        for d in LANDED_DIRS:
            base = root / d
            if base.is_dir():
                files.extend(sorted(base.rglob("*.md")))
    return files


def scan(proposals: List[Path], roots: List[Path], minimum: int = DEFAULT_MIN,
         glossaries: Optional[List[Path]] = None,
         stop: Optional[Set[str]] = None) -> Tuple[int, Dict]:
    glossaries = list(glossaries or [])
    missing = [str(p) for p in list(proposals) + list(roots) + glossaries if not p.exists()]
    if missing:
        return CANNOT_LOOK, {"error": "missing: %s" % ", ".join(missing)}
    files = landed_files(roots)
    if not files:
        return CANNOT_LOOK, {"error": "no specs/ or guides/ markdown under %s"
                             % ", ".join(str(r) for r in roots)}
    landed: Counter = collections.Counter()
    for f in files:
        landed.update(grams(f.read_text(encoding="utf-8")))
    defined = glossary_terms(glossaries) | (stoplist() if stop is None else stop)
    report = {"landed_files": len(files), "minimum": minimum,
              "glossaries": [str(g) for g in glossaries], "proposals": []}
    undeclared_total = 0
    for p in proposals:
        text = p.read_text(encoding="utf-8")
        terms = declared_terms(text)
        found = grams(text)
        raw = {g: n for g, n in found.items() if n >= minimum and landed[g] == 0}
        # Phrase words are counted BEFORE the defined set is applied: a word seen
        # only inside a glossary phrase ("held" in "held group") is that phrase,
        # and must not resurface on its own once the phrase is defined.
        phrase_words = collections.Counter()
        for g, n in raw.items():
            if " " in g:
                for w in g.split():
                    phrase_words[w] += n
        cands = sorted(((n, g) for g, n in raw.items()
                        if g not in defined and (" " in g or phrase_words[g] < n)),
                       key=lambda x: (-x[0], x[1]))
        undeclared = [{"term": g, "count": n} for n, g in cands if not is_declared(g, terms)]
        declared = [{"term": g, "count": n} for n, g in cands if is_declared(g, terms)]
        # A declaration adopts nothing: an awaiting term fails the gate as an
        # undeclared one does, and is reported apart so the author's intent shows.
        undeclared_total += len(undeclared) + len(declared)
        # A declaration of a word the landed text already uses: the landed sense needs
        # no declaration, and a new sense needs another word. A glossary entry does not
        # excuse it: the glossary holds the landed sense (keep DRAFT's *keeper* against
        # GROUP §4.2's), and a term this proposal coined has no landed uses until it folds.
        redefines = [{"term": t, "landed": landed[t]}
                     for t in sorted(declared_heads(text)) if landed[t]]
        undeclared_total += len(redefines)
        report["proposals"].append({"path": str(p), "declared_terms": sorted(terms),
                                    "undeclared": undeclared, "declared": declared,
                                    "redefines": redefines})
    return (1 if undeclared_total else 0), report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proposal", nargs="+", type=Path, help="proposal file(s) to read")
    ap.add_argument("--landed-root", action="append", type=Path, default=None,
                    help="a repo whose specs/ and guides/ are the landed text (repeatable; "
                         "REQUIRED — the core corpus and the extension corpus are two repos)")
    ap.add_argument("--glossary", action="append", type=Path, default=None,
                    help="the glossary whose entries are the defined set (repeatable). "
                         "Without it only the landed text and the stoplist define a term")
    ap.add_argument("--min", type=int, default=DEFAULT_MIN,
                    help="occurrences in the proposal before a term is a candidate (default %d)"
                         % DEFAULT_MIN)
    ap.add_argument("--gate", action="store_true", help="exit 1 on an undeclared term")
    ap.add_argument("--owed", action="store_true", help="print undeclared terms, one per line")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)

    if not args.landed_root:
        print("spec coined: COULD NOT LOOK — pass --landed-root for every corpus the proposal "
              "builds on (both the core and the extension corpus)", file=sys.stderr)
        return CANNOT_LOOK

    code, res = scan([p.resolve() for p in args.proposal],
                     [r.resolve() for r in args.landed_root], args.min,
                     [g.resolve() for g in (args.glossary or [])])
    if code == CANNOT_LOOK:
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print("spec coined: COULD NOT LOOK — %s" % res["error"], file=sys.stderr)
        return CANNOT_LOOK

    if args.json:
        print(json.dumps(res, indent=2))
    elif args.owed:
        for p in res["proposals"]:
            for u in p["undeclared"]:
                print(u["term"])
            for r in p["redefines"]:
                print("REDEFINES %s" % r["term"])
    else:
        print("landed text: %d file(s); candidate = ≥%d uses here, 0 in landed text, "
              "not in the glossary or the stoplist" % (res["landed_files"], res["minimum"]))
        if not res["glossaries"]:
            print("glossary: NOT READ (pass --glossary) — terms it defines report as findings")
        for p in res["proposals"]:
            print("\n%s" % p["path"])
            print("  declared terms: %s" % (", ".join(p["declared_terms"]) or "(none)"))
            for u in p["undeclared"]:
                print("  UNDECLARED %4d  %s" % (u["count"], u["term"]))
            for d in p["declared"]:
                print("  AWAITING   %4d  %s   (declared; adopted on acceptance)"
                      % (d["count"], d["term"]))
            for r in p["redefines"]:
                print("  REDEFINES  %4d  %s   (declared, and already a landed word: use it "
                      "in its landed sense undeclared, or choose another word)"
                      % (r["landed"], r["term"]))
        n = sum(len(p["undeclared"]) for p in res["proposals"])
        w = sum(len(p["declared"]) for p in res["proposals"])
        r = sum(len(p["redefines"]) for p in res["proposals"])
        print("\n%d undeclared term(s), %d awaiting acceptance, %d redefining a landed word."
              % (n, w, r))
    return code if args.gate else 0


if __name__ == "__main__":
    sys.exit(main())
