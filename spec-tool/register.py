#!/usr/bin/env python3
"""spec register — is every design document findable by the QUESTION it answers?

    spec register                    # reader, exits 0
    spec register --gate             # 0 clean · 1 findings · 2 could-not-look
    spec register --json
    spec register --owed             # just the worklist

WHAT THIS GATES, AND WHY IT IS NOT ANOTHER COUNTER

A corpus this size already has three ways to find a document and none of them
answer the question a session actually asks. You can find a document **by name**
(an index), **by subject** (a grep, or a subject map), and **by state** (which
directory it sits in, whether its header agrees). What none of those answer is
***does this question already have an answer?*** — and that is the one that
decides whether the next session re-derives.

The failure is measured, not hypothetical. In a single arc six settled
conclusions were re-derived from scratch — a serving rule, an ownership rule, a
supply-chain case, a refresh loop, an audience-control rule and a reader cost
model — and every one of them was already written down in the same repository.

**The asymmetry that makes proposals the expensive half:** an exploration reads
as an open question, so it gets re-opened. **A proposal's conclusion reads as
SETTLED, so it is the last place anyone re-searches** — which means the
documents with the strongest answers are the ones least likely to be found.

THE FIRST RULE — is every design document reachable FROM the register?

Every design document is either **cited by a row in the design register** — so
its conclusion is reachable from the question side — or it **declares that it
has no design conclusion to record**, with the marker:

    Design-Conclusions: none

The marker is deliberately an explicit act. A blank is indistinguishable from
*"nobody has looked at this one yet"*, and that ambiguity is precisely what let
99 proposals sit at 9 cited without anyone being able to say how many of the
other 90 mattered.

**Citation is matched on the document's distinctive stem**, not its full
filename, because the register cites `THE-REDUCTION §4.4` rather than
`EXPLORATION-THE-REDUCTION-MONOTONICITY-IS-THE-PATTERN-...`. Matching on the
full name reports 0 where the truth is 2 — a count of one spelling is not a
census of the thing, and this tool would have shipped that number as a finding.

THE SECOND RULE — is every register id reachable TO exactly one row?

The first rule asks whether a document can be found from the question side. It
says nothing about the other direction, and **that is where this gate was
silently half a gate for its whole life.** A register row's id is the unit every
citation in this ecosystem resolves on — a tracker writes `LK-10`, a proposal
writes `F-16a` — and a reader, human or grep, **finds the first row matching a
cited id and stops.** So a duplicated id resolves *cleanly and silently* to
whichever row came first: nothing warns, no count moves, and the register scores
a clean run while a live citation lands on the wrong answer.

Measured on the architecture corpus 2026-09-28: **15 ids named 30 rows, and 12
of the 15 were cited from outside the register** — trackers, explorations, a
proposal and a routed packet. Two of the thirty were minted the day before, by a
session that took the next free number from the wrong end of a long table.

**The sibling failure was found one day earlier and one file over**: duplicate
`§` heading ids in `docs/COHORT-OPEN-ITEMS.md`, caught by `sections` once its
scope reached the internal ledger. Nobody asked the same question of the
register on the same day, which is the whole reason this lives here as a check
and not as a sentence in a status document.

**Uniqueness is FILE-WIDE, never per-section.** The citation form is a bare
`LK-10` with no section qualifier, so a per-section id cannot be resolved by the
thing that cites it. A register that wants section-scoped ids has to change what
it asks readers to write first.

**This check does not renumber.** Which row of a duplicated pair keeps the id is
a judgment call that depends on what the outside citations meant, and renumbering
the wrong one breaks a live citation to make a gate green.

WHAT IT DELIBERATELY DOES NOT DO

* **It does not check that a register row is CORRECT**, or current, or that
  anyone read the document. A row is evidence of *attention*, never of accuracy
  — the same disclaimer `census` prints on every run.
* **It does not require a row per document.** One row may cite several; a
  document may be cited by several. The unit is *reachability*, not bookkeeping.
* **It never writes.** Adding the marker or the row is a judgment call about
  whether a conclusion exists, and a tool that guessed would fill the register
  with rows nobody stands behind.

**Reader by default.** The first run against a live corpus scores in the
hundreds. A gate that is red on day one teaches people to skip it — the same
reasoning that keeps `pins` a reader, `sdksync`'s backlog non-gating and
`coverage` at exit 0. Burn it down, then `--gate` in CI.

Exit codes are three-valued like every gate here: 0 clean, 1 findings, 2
could-not-look. **A missing register, or a scope that matches no document, is a
2** — never a pass over an unread set.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CLEAN, VIOLATIONS, CANNOT_LOOK = 0, 1, 2

REGISTER = "docs/DESIGN-REGISTER.md"

# Directories of design documents this gate covers, and the class prefixes whose
# stems the register is expected to cite.
SCAN = ("docs/proposals", "docs/research")
SKIP_DIRS = {"archive", "archived", "deprecated", ".git", "__pycache__",
             "node_modules", "status"}
SKIP_FILES = {"INDEX.md", "README.md"}

# A class prefix carries no information about the question a document answers,
# so the register cites the tail. Stripping them is what makes stem matching
# work at all.
#
# THIS LIST GOES STALE BY CONSTRUCTION and has now done so five times: the
# corpus mints a new document class, the register cites it in house style
# (tail only), and the gate reports a document that IS cited as owed. ABSORPTION
# cost 13 false owed before it was noticed; WALKTHROUGH cost one, caught the day
# the class was minted (2026-09-13).
#
# The failure is quiet in the expensive direction -- a FALSE OWED reads as
# "nobody has looked at this", so the honest response to an owed document whose
# row you can see is to check HERE before writing the row again.
CLASS_PREFIX = re.compile(
    r"^(PROPOSAL|EXPLORATION|ANALYSIS|REVIEW|REFERENCE|ARCH-RESPONSE"
    r"|ARCH-RULINGS|ABSORPTION|PLAN|CRITIQUE|SYNTHESIS|WALKTHROUGH)-")

MARKER = re.compile(r"^\s*Design-Conclusions:\s*none\s*$", re.M | re.I)

# A register row's id, as the house style writes one: the first cell of a table
# row, bolded, optionally struck through when the row is closed.
#
#   | **LK-10** | question | answer | source | state |
#   | ~~**A-17**~~ | ... closed ...
#
# Anchored at the start of the line and at the first cell, because an id
# MENTIONED inside another row's prose is a citation, not a definition — and
# counting citations as definitions would report every well-cited row as a
# duplicate of itself. Suffixed ids (`F-16a`, `PR-32c`) are separate ids: the
# house style uses them for a follow-on question, which is exactly the mechanism
# a session should reach for instead of reusing a number.
ROW_ID = re.compile(r"^\|\s*~{0,2}\s*\*\*([A-Z][A-Z0-9]{0,5}-\d+[a-z]?)\*\*")


def duplicate_ids(reg_text: str) -> List[dict]:
    """Ids that name more than one row, with the lines they name.

    Enumerated rather than counted. A count inherits the shape of the search and
    the shape is invisible in the number — and here the shape is the whole
    finding: which id, how many rows, and therefore how many outside citations
    are now resolving to a coin flip.
    """
    seen: Dict[str, List[int]] = {}
    for n, line in enumerate(reg_text.splitlines(), 1):
        m = ROW_ID.match(line)
        if m:
            seen.setdefault(m.group(1), []).append(n)
    return [{"id": rid, "rows": len(lines), "lines": lines}
            for rid, lines in sorted(seen.items()) if len(lines) > 1]

# THE SECOND RULE — a row carries a CONCLUSION, never a BUILD STATE.
#
# `docs/DESIGN-REGISTER.md` §1 states it itself: *"No build state. 'Seat X has
# implemented Y' expires (L9) and belongs in `docs/COHORT-OPEN-ITEMS.md` or a
# dated status doc. A row here is a design conclusion, which does not expire on
# someone else's commit."* **That rule had no enforcement point**, which this
# repo's own standard calls theater — and it was broken in the session that
# added this check, caught by a human re-reading §1 for an unrelated reason.
#
# What makes it mechanical is that a build-state claim has two signatures and
# both are cheap to recognise:
#
#   a BARE SHORT SHA     `be8b5c50`, `1bb1230`   — a pin, and a pin names a
#                                                  moment, which is what expires
#   a SOURCE-LINE CITE   `execute.go:875`        — a claim about code as it
#                                                  stands in one tree right now
#
# Deliberately NOT flagged, each for a stated reason:
#
#   * **64-hex content digests.** A content hash does not expire — it is the
#     citation form this ecosystem asks for. Bounded above at 12 so a sha256 and
#     a `core_gate_fingerprint` pass untouched, which is the same carve-out
#     `spec pins` makes.
#   * **Version strings** (`0.8.3.35`) and **section numbers** (`§3474`): a
#     digit run with no hex letter in it is never a sha, and a row must be able
#     to cite the text it rests on.
#   * **`.md:NNN`.** A prose document's line number is a bad citation but not a
#     build-state claim, and `spec address` already owns citation form.
#
# The detector requires BOTH a digit and an `a`–`f` letter inside the token,
# because without the digit every ordinary word spelled from those six letters
# (`decade`, `facade`, `deface`) reads as a sha, and a check that fires on
# English is a check that gets switched off.
SHORT_SHA = re.compile(r"(?<![0-9a-zA-Z])(?=[0-9a-f]{7,12}(?![0-9a-zA-Z]))"
                       r"(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,12}")

# Identifiers that are spelled entirely from hex characters and are not shas.
# Measured when this check was introduced: across 1,239 register rows this list
# has exactly one member, and leaving it out cost one false positive in
# sixty-one tokens. Kept as a list anyway, because the FIX for a false positive
# must not be loosening the pattern — that is the move the ratchet exists to
# prevent, and a named exception stays reviewable where a widened regex does not.
SHA_LOOKALIKES = {"ed25519"}
SOURCE_LINE = re.compile(r"\b[\w./-]+\.(?:go|rs|py|ts|tsx|js|c|h|cpp|java|"
                         r"toml|yaml|yml|sh|sql):\d+\b")


def build_state_rows(reg_text: str) -> List[dict]:
    """Rows carrying a pin or a source-line cite — a build state, per §1.

    Enumerated with the token, never counted: the whole value of the finding is
    *which row and which token*, because the remedy is to move that sentence to
    the ledger and leave the conclusion behind. A count would say a number and
    name no edit.
    """
    out: List[dict] = []
    for n, line in enumerate(reg_text.splitlines(), 1):
        m = ROW_ID.match(line)
        if not m:
            continue
        hits = sorted({h for h in SHORT_SHA.findall(line)
                       if h not in SHA_LOOKALIKES}
                      | set(SOURCE_LINE.findall(line)))
        if hits:
            out.append({"id": m.group(1), "line": n, "tokens": hits})
    return out


# The shortest tail we will accept as a citation. Below this a match is noise —
# a three-character stem would hit inside unrelated prose and report a false
# clean, which is the direction that costs the most.
MIN_STEM = 8

# What a filename carries in front of its subject, and a register row does not.
# A row cites a document by what it is ABOUT, so every one of these is noise on
# the left that breaks the prefix test in `is_cited`:
#
#   EXPLORATION-THE-P2P-COVERAGE-AUDIT-...  cited as  P2P-COVERAGE-AUDIT
#   REVIEW-2026-09-01-THE-KEYSTONE-AUDIT    cited as  THE-KEYSTONE-AUDIT
#
# Stripped iteratively and in any order, because the corpus writes them in any
# order. Measured here: 2 documents missed on the article alone, 11 more on the
# date and the absorption class prefix.
STEM_NOISE = re.compile(r"^(?:THE|A|AN|\d{4}-\d{2}-\d{2}|\d{4}-\d{2}|\d{4})-")


def stem_of(name: str) -> str:
    return CLASS_PREFIX.sub("", name[:-3] if name.endswith(".md") else name)


def spellings_of(stem: str) -> List[str]:
    """The stem as the register might actually spell it.

    One form per prefix the house style drops. New forms go in `STEM_NOISE`
    rather than into `is_cited`, so the prefix discipline stays in one place and
    stays testable: every spelling is still a PREFIX of the real stem, never a
    substring of it.
    """
    out = [stem]
    cur = stem
    while True:
        nxt = STEM_NOISE.sub("", cur, count=1)
        if nxt == cur or not nxt:
            break
        out.append(nxt)
        cur = nxt
    return out


# A citable token as the register actually writes one: SCREAMING-KEBAB, long
# enough that a match means something.
REG_TOKEN = re.compile(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+")


def register_tokens(reg_text: str) -> List[str]:
    """Every SCREAMING-KEBAB token the register mentions, longest first.

    Matching has to run in BOTH directions and the reason is the house style:
    the register cites `THE-REDUCTION`, while the file is
    `EXPLORATION-THE-REDUCTION-MONOTONICITY-IS-THE-PATTERN`. Testing only
    `stem in register` misses every truncated citation, and a first hand-run of
    exactly that comparison reported "0 of 97 cited" where the truth was 2.

    Tokens are ALSO recorded with the class prefix stripped, because the
    stripping was one-sided: `stem_of` removes `SYNTHESIS-`/`EXPLORATION-` from
    the FILENAME, so a register that cites the prefix **and truncates** — e.g.
    `SYNTHESIS-THE-FIVE-LOOKUPS-REDUCE-TO-ONE-LOOP` for a file two clauses
    longer — matched on neither side and was reported owed. The full-length
    form already worked (it contains the stripped stem as a substring), so this
    only ever fired on prefix-plus-truncation. Measured on this corpus 2026-09-13:
    one document, cited eight times, reported owed.

    Stripping here is safe in the direction that matters: `is_cited` still
    requires the stem to START WITH a token, so a shorter token cannot credit an
    unrelated document — only one whose stem it genuinely prefixes.
    """
    seen = set()
    for t in REG_TOKEN.findall(reg_text):
        if len(t) >= MIN_STEM:
            seen.add(t)
        bare = CLASS_PREFIX.sub("", t)
        if bare != t and len(bare) >= MIN_STEM:
            seen.add(bare)
    return sorted(seen, key=len, reverse=True)


def is_cited(stem: str, reg_text: str, tokens: List[str]) -> bool:
    """True when the register reaches this document under any spelling.

    Either it names the stem outright, or it cites a **leading clause** of it —
    a prefix, which is what truncation produces. A prefix is required rather
    than a bare substring: `EXTENSION-TREE` appearing anywhere in the register
    would otherwise credit every proposal whose name contains it, which is
    over-crediting in the direction that reports a false clean.

    The prefix is tested against every spelling of the stem, because dropping a
    leading article is truncation too. Measured on this corpus: two documents
    reported owed with a register row already pointing at each — the same
    "a count of one spelling is not a census" defect that produced the first
    0-of-97, recurring one article over.
    """
    for spelling in spellings_of(stem):
        if len(spelling) >= MIN_STEM and spelling in reg_text:
            return True
        if any(spelling.startswith(t) for t in tokens):
            return True
    return False


def iter_docs(root: Path) -> List[Path]:
    found: List[Path] = []
    for base in SCAN:
        b = root / base
        if not b.is_dir():
            continue
        for p in sorted(b.rglob("*.md")):
            rel = p.relative_to(root)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if p.name in SKIP_FILES:
                continue
            found.append(p)
    return found


def scan(root: Path) -> Tuple[int, dict]:
    reg = root / REGISTER
    if not reg.is_file():
        return CANNOT_LOOK, {
            "error": "no %s under %s — there is nothing to resolve citations "
                     "against, which is a could-not-look and not a pass"
                     % (REGISTER, root)}
    try:
        reg_text = reg.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return CANNOT_LOOK, {"error": "unreadable register: %s" % exc}

    docs = iter_docs(root)
    if not docs:
        return CANNOT_LOOK, {
            "error": "no design documents found under %s — the scope matched "
                     "nothing, which is not a clean corpus"
                     % ", ".join(SCAN)}

    tokens = register_tokens(reg_text)
    cited: List[str] = []
    declared: List[str] = []
    owed: List[dict] = []
    for p in docs:
        rel = str(p.relative_to(root))
        stem = stem_of(p.name)
        if is_cited(stem, reg_text, tokens):
            cited.append(rel)
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""
        if MARKER.search(text):
            declared.append(rel)
            continue
        owed.append({"file": rel, "stem": stem})

    dups = duplicate_ids(reg_text)
    build_state = build_state_rows(reg_text)

    res = {
        "root": str(root),
        "register": REGISTER,
        "scanned": len(docs),
        "cited": len(cited),
        "declared_none": len(declared),
        "owed": owed,
        "duplicate_ids": dups,
        "row_ids": len(set(ROW_ID.match(l).group(1)  # type: ignore[union-attr]
                           for l in reg_text.splitlines()
                           if ROW_ID.match(l))),
        "build_state": build_state,
    }
    # `build_state` is reported and NOT gated on introduction. This population
    # has never been reconciled — 51 rows at the check's first run — and a gate
    # that is red the day it ships is a gate someone switches off, which is the
    # reasoning `spec inbound` already applies to its own unreconciled
    # population. It becomes gateable the session the 51 are moved.
    return (VIOLATIONS if (owed or dups) else CLEAN), res


def report(res: dict, gate: bool, owed_only: bool) -> None:
    if "error" in res:
        print("could not look: %s" % res["error"], file=sys.stderr)
        return
    if owed_only:
        for o in res["owed"]:
            print(o["file"])
        for d in res.get("duplicate_ids", []):
            print("%s names %d rows: lines %s"
                  % (d["id"], d["rows"],
                     ", ".join(str(n) for n in d["lines"])))
        return
    by_dir: Dict[str, int] = {}
    for o in res["owed"]:
        d = os.path.dirname(o["file"])
        by_dir[d] = by_dir.get(d, 0) + 1
    for d in sorted(by_dir, key=lambda k: -by_dir[k]):
        print("  %-46s %4d owed" % (d, by_dir[d]))
    print("\n%d design doc(s) — %d cited by %s, %d declaring no design "
          "conclusion, %d owed."
          % (res["scanned"], res["cited"], res["register"],
             res["declared_none"], len(res["owed"])))
    print("a citation is evidence of ATTENTION, never that the row is correct.")

    dups = res.get("duplicate_ids", [])
    print("\n%d row id(s) — %d name more than one row."
          % (res.get("row_ids", 0), len(dups)))
    if dups:
        for d in dups:
            print("  %-10s %d rows at lines %s"
                  % (d["id"], d["rows"],
                     ", ".join(str(n) for n in d["lines"])))
        print("a cited id resolves to the FIRST matching row and stops — a "
              "duplicate is a wrong answer that looks like a right one.")
        print("to discharge one: read both rows, see which the outside "
              "citations meant, and give the OTHER a new id or an `a`/`b` "
              "suffix. Never renumber blind.")
    bs = res.get("build_state", [])
    if bs:
        print("\n%d row(s) carry a BUILD STATE — a bare short sha, or a "
              "source-line cite. §1 of the register puts those in "
              "docs/COHORT-OPEN-ITEMS.md or a dated status doc: a row is a "
              "design conclusion, and a conclusion does not expire on someone "
              "else's commit (L9)." % len(bs))
        for b in bs:
            print("  %-10s line %-6d %s"
                  % (b["id"], b["line"], ", ".join(b["tokens"])))
        print("counted and NOT gated: this population has never been "
              "reconciled, and a gate red on introduction is one people switch "
              "off. To discharge one, move the pinned sentence to the ledger "
              "and leave the conclusion in the row.")

    if not gate:
        print("reader mode — exits 0. Run with --gate to enforce.")
    print("to discharge one: add a register row pointing at it, or put "
          "`Design-Conclusions: none` in the document.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=None,
                    help="corpus root (default: --corpus / $SPEC_CORPUS / cwd)")
    ap.add_argument("--gate", action="store_true",
                    help="exit non-zero on findings (default: reader, exits 0)")
    ap.add_argument("--owed", action="store_true",
                    help="print only the worklist, one path per line")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)

    root = args.root
    if root is None:
        try:
            import config as _config
            root = _config.corpus_root()
        except Exception:  # noqa: BLE001
            root = Path.cwd()

    code, res = scan(Path(root))
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        report(res, args.gate, args.owed)
    if code == CANNOT_LOOK:
        return CANNOT_LOOK
    return code if args.gate else CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
