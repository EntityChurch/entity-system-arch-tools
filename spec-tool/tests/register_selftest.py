#!/usr/bin/env python3
"""register self-test — builds a synthetic corpus and asserts the contract.

Fixtures rather than corpus counts, like `standards_selftest`, so corpus
corrections never make this stale.

**The invariant that earns most of this file is stem matching.** The register
cites a document's distinctive tail (`THE-REDUCTION §4.4`), never its full
filename, so a gate that matches whole names reports every document as owed —
a wall of red that is really one wrong comparison. The first hand-run of that
comparison returned "0 of 97 cited" where the truth was 2. A count of one
spelling is not a census of the thing, and this gate would have shipped that
number as its headline.

Every assertion runs in BOTH directions: a document that should be owed is
owed, AND a document that should be discharged is discharged. A negative
control proves the gate can fire; only the positive one shows the pass
condition is right.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import register  # noqa: E402

FAILURES = []


def ok(name, cond, extra=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, extra))


def build(tmp: Path, register_text: str, docs: dict) -> Path:
    root = tmp / "corpus"
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "DESIGN-REGISTER.md").write_text(register_text,
                                                      encoding="utf-8")
    for rel, body in docs.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return root


with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)

    print("stem matching — the comparison that decides everything")
    root = build(
        tmp,
        "# REGISTER\n\n| F-1 | q | a | exploration `THE-REDUCTION` §4.4 | OK |\n",
        {
            # cited by its TAIL, which is how the register actually writes it
            "docs/research/explorations/"
            "EXPLORATION-THE-REDUCTION-MONOTONICITY-IS-THE-PATTERN.md": "# x\n",
            # not cited anywhere
            "docs/proposals/active/PROPOSAL-SOMETHING-UNMENTIONED-ENTIRELY.md": "# y\n",
        })
    code, res = register.scan(root)
    ok("a document cited by its stem counts as cited",
       res["cited"] == 1, "res=%r" % res)
    ok("an uncited document is owed",
       len(res["owed"]) == 1
       and res["owed"][0]["file"].endswith("UNMENTIONED-ENTIRELY.md"),
       "owed=%r" % res["owed"])
    ok("owed findings make it VIOLATIONS", code == register.VIOLATIONS)

    print("\na dropped leading article is truncation too")
    root = build(
        tmp / "a2",
        "# REGISTER\n\n| F-1 | q | a | exploration `P2P-COVERAGE-AUDIT` §2 "
        "| MEASURED |\n",
        {
            # the house style: file says THE-, the register row does not
            "docs/research/explorations/"
            "EXPLORATION-THE-P2P-COVERAGE-AUDIT-AND-THE-AXES.md": "# x\n",
            # negative control: the article is not a licence to match anything
            "docs/research/explorations/"
            "EXPLORATION-THE-UNRELATED-SUBJECT-ENTIRELY.md": "# y\n",
        })
    code, res = register.scan(root)
    ok("a row citing the article-stripped stem discharges the document",
       res["cited"] == 1, "res=%r" % res)
    ok("and stripping it does not credit an unrelated document",
       len(res["owed"]) == 1
       and res["owed"][0]["file"].endswith("UNRELATED-SUBJECT-ENTIRELY.md"),
       "owed=%r" % res["owed"])
    ok("the prefix discipline survives: a mid-name substring still misses",
       not register.is_cited("SOMETHING-P2P-COVERAGE-AUDIT-INSIDE",
                             "cites `P2P-COVERAGE-AUDIT`",
                             ["P2P-COVERAGE-AUDIT"]))

    # The stripping was ONE-SIDED (2026-09-13): stem_of removes the class prefix
    # from the FILENAME, so a register that keeps the prefix AND truncates
    # matched on neither side. Measured: one document, cited eight times,
    # reported owed. The full-length form always worked -- it contains the
    # stripped stem as a substring -- so this only ever fired on
    # prefix-plus-truncation, which is why it survived until a long name was
    # cited short.
    print("\na register citation that keeps its class prefix and truncates")
    root = build(
        tmp / "a2b",
        "# REGISTER\n\n| **X-1** | q | a | synthesis "
        "`SYNTHESIS-THE-FIVE-LOOKUPS-REDUCE-TO-ONE-LOOP` | MEASURED |\n",
        {
            "docs/research/explorations/"
            "SYNTHESIS-THE-FIVE-LOOKUPS-REDUCE-TO-ONE-LOOP"
            "-AND-THE-SET-YOU-SERVE.md": "# x\n",
            # the negative control that matters: stripping a prefix off a token
            # must not start crediting unrelated documents of the same class
            "docs/research/explorations/"
            "SYNTHESIS-A-COMPLETELY-DIFFERENT-SUBJECT.md": "# y\n",
        })
    code, res = register.scan(root)
    ok("a prefixed, truncated citation discharges the document",
       res["cited"] == 1, "res=%r" % res)
    ok("...and it does not credit an unrelated document of the same class",
       len(res["owed"]) == 1
       and res["owed"][0]["file"].endswith("DIFFERENT-SUBJECT.md"),
       "owed=%r" % res["owed"])

    # Fifth instance of the stale-class-list defect (2026-09-13): the corpus
    # minted WALKTHROUGH, the register cited it in house style (tail only), and
    # a document that WAS cited reported owed. The assertion is here so the next
    # class minted is added with a test rather than after a false owed.
    print("\na newly-minted class prefix is stripped like the others")
    root = build(
        tmp / "a3b",
        "# REGISTER\n\n| **X-1** | q | a | walkthrough "
        "`I-HAVE-A-MANIFEST-AND-FIVE-HUNDRED-CHUNK-HASHES` | DERIVED |\n",
        {
            "docs/research/explorations/"
            "WALKTHROUGH-I-HAVE-A-MANIFEST-AND-FIVE-HUNDRED-CHUNK-HASHES"
            "-HOW-DO-I-FIND-THEM.md": "# x\n",
        })
    code, res = register.scan(root)
    ok("a WALKTHROUGH-class document is discharged by a tail citation",
       res["cited"] == 1 and not res["owed"], "res=%r" % res)

    print("\na date prefix and an absorption class prefix are noise too")
    root = build(
        tmp / "a3",
        "# REGISTER\n\ncites `THE-KEYSTONE-AUDIT` and `compute-axis1-results`\n",
        {
            # date between the class prefix and the subject
            "docs/research/reviews/"
            "REVIEW-2026-09-01-THE-KEYSTONE-AUDIT-AND-WHAT-IT-INHERITS.md":
                "# x\n",
            # ABSORPTION is a class prefix in this corpus like any other
            "docs/research/reviews/ABSORPTION-compute-axis1-results.md": "# y\n",
            "docs/research/reviews/REVIEW-2026-09-01-SOMETHING-ELSE.md": "# z\n",
        })
    code, res = register.scan(root)
    ok("a dated review is discharged by a row citing its subject",
       res["cited"] == 2, "res=%r" % res)
    ok("and the date alone does not credit a different document",
       len(res["owed"]) == 1
       and res["owed"][0]["file"].endswith("SOMETHING-ELSE.md"),
       "owed=%r" % res["owed"])
    ok("every spelling stays a PREFIX of the real stem",
       all(register.stem_of("REVIEW-2026-09-01-THE-KEYSTONE-AUDIT.md")
           .endswith(s) for s in
           register.spellings_of(
               register.stem_of("REVIEW-2026-09-01-THE-KEYSTONE-AUDIT.md"))))

    print("\nthe explicit marker — a blank is not a declaration")
    root = build(
        tmp / "b", "# REGISTER\n\nnothing here\n",
        {"docs/proposals/active/PROPOSAL-NO-CONCLUSION-TO-RECORD.md":
             "# t\n\nDesign-Conclusions: none\n",
         "docs/proposals/active/PROPOSAL-STILL-OWED.md": "# t\n"})
    code, res = register.scan(root)
    ok("`Design-Conclusions: none` discharges a document",
       res["declared_none"] == 1, "res=%r" % res)
    ok("a document without it is still owed",
       len(res["owed"]) == 1
       and res["owed"][0]["file"].endswith("STILL-OWED.md"),
       "owed=%r" % res["owed"])

    print("\nthe positive control — a fully discharged corpus goes GREEN")
    root = build(
        tmp / "c",
        "# REGISTER\n\ncites `A-CLEAN-CONCLUSION`\n",
        {"docs/proposals/active/PROPOSAL-A-CLEAN-CONCLUSION.md": "# t\n",
         "docs/research/explorations/EXPLORATION-NOTHING-SETTLED-HERE.md":
             "# t\n\nDesign-Conclusions: none\n"})
    code, res = register.scan(root)
    ok("no owed documents is CLEAN, not merely quiet",
       code == register.CLEAN and not res["owed"], "res=%r" % res)
    ok("and both discharge paths are counted separately",
       res["cited"] == 1 and res["declared_none"] == 1, "res=%r" % res)

    print("\nscope — dev history and the indexes themselves are not design docs")
    root = build(
        tmp / "d", "# REGISTER\n\nnothing\n",
        {"docs/proposals/INDEX.md": "# i\n",
         "docs/research/README.md": "# r\n",
         "docs/research/archive/EXPLORATION-OLD-AND-ARCHIVED.md": "# o\n",
         "docs/proposals/active/PROPOSAL-REAL-ONE.md": "# p\n"})
    code, res = register.scan(root)
    ok("INDEX, README and archived docs are out of scope",
       res["scanned"] == 1 and len(res["owed"]) == 1,
       "scanned=%r owed=%r" % (res["scanned"], res["owed"]))

    print("\nthree-valued contract — scanning nothing is never passing")
    bare = tmp / "e" / "corpus"
    (bare / "docs" / "proposals").mkdir(parents=True)
    (bare / "docs" / "DESIGN-REGISTER.md").write_text("# R\n", encoding="utf-8")
    code, res = register.scan(bare)
    ok("a scope matching no document is 2, not a clean corpus",
       code == register.CANNOT_LOOK and "error" in res, "got %d" % code)
    noreg = tmp / "f" / "corpus"
    (noreg / "docs" / "proposals" / "active").mkdir(parents=True)
    (noreg / "docs" / "proposals" / "active" / "PROPOSAL-X.md").write_text(
        "# x\n", encoding="utf-8")
    code, res = register.scan(noreg)
    ok("a missing register is 2 — there is nothing to resolve against",
       code == register.CANNOT_LOOK and "error" in res, "got %d" % code)

    print("\na too-short stem must not match noise")
    ok("MIN_STEM keeps a tiny tail from reporting a false clean",
       register.MIN_STEM >= 8)

    print("\nrow ids — a cited id resolves to ONE row or the citation is a "
          "coin flip")
    # The negative control first: the gate has to fire on a duplicate at all.
    dup_reg = (
        "# REGISTER\n\n"
        "| **LK-10** | first question | first answer | src | OK |\n"
        "| **LK-11** | unrelated | answer | src | OK |\n"
        "| **LK-10** | a DIFFERENT question | other answer | src | OK |\n")
    dups = register.duplicate_ids(dup_reg)
    ok("a duplicated id is reported, with every line it names",
       len(dups) == 1 and dups[0]["id"] == "LK-10"
       and dups[0]["lines"] == [3, 5], "dups=%r" % dups)
    ok("an id used once is not reported",
       all(d["id"] != "LK-11" for d in dups), "dups=%r" % dups)

    # The positive control: a clean register must not be graded red, or the
    # check is a counter of table rows rather than a finding.
    ok("a register whose ids are unique reports nothing",
       register.duplicate_ids(
           "# R\n\n| **A-1** | q | a |\n| **A-2** | q | a |\n") == [])

    print("  a suffixed id is a SEPARATE id — that is the mechanism to reach "
          "for instead of reusing a number")
    ok("F-16 and F-16a do not collide",
       register.duplicate_ids(
           "| **F-16** | q | a |\n| **F-16a** | q | a |\n") == [])

    print("  an id MENTIONED in another row is a citation, not a definition")
    ok("a well-cited row is not a duplicate of itself",
       register.duplicate_ids(
           "| **LK-10** | q | a |\n"
           "| **LK-12** | see `LK-10` and **LK-10** again | a |\n") == [])

    print("  a closed row keeps its id and still has to be unique")
    ok("strikethrough does not hide a row from the check",
       [d["id"] for d in register.duplicate_ids(
           "| ~~**A-17**~~ | closed | a |\n| **A-17** | reused | a |\n")]
       == ["A-17"])

    print("  and the whole-scan contract")
    root = build(
        tmp / "g", dup_reg,
        {"docs/proposals/active/PROPOSAL-NO-CONCLUSION.md":
         "# p\n\nDesign-Conclusions: none\n"})
    code, res = register.scan(root)
    ok("a duplicate id alone makes the run a finding, not a pass",
       code == register.VIOLATIONS and len(res["duplicate_ids"]) == 1,
       "code=%r dups=%r" % (code, res.get("duplicate_ids")))
    ok("and it is reported SEPARATELY from the coverage worklist",
       res["owed"] == [] and res["row_ids"] == 2,
       "owed=%r row_ids=%r" % (res["owed"], res.get("row_ids")))

    print("\n  THE SECOND RULE — a row carries a conclusion, never a build state")

    bs = register.build_state_rows(
        "| **SC-45** | q | built at `be8b5c50` `core/protocol/execute.go:875` |\n")
    ok("a bare short sha in a row is a finding",
       len(bs) == 1 and "be8b5c50" in bs[0]["tokens"], "bs=%r" % bs)
    ok("a source-line cite in a row is a finding",
       len(bs) == 1 and "core/protocol/execute.go:875" in bs[0]["tokens"],
       "bs=%r" % bs)
    ok("the finding names the row id and its line, never just a count",
       bs[0]["id"] == "SC-45" and bs[0]["line"] == 1, "bs=%r" % bs)

    print("  and the carve-outs, each of which would make it fire on English "
          "or on the citation form this ecosystem asks for")
    ok("a 64-hex CONTENT digest passes — it does not expire",
       register.build_state_rows(
           "| **A-1** | q | `%s` |\n" % ("a" * 63 + "1")) == [])
    ok("a version string is not a sha",
       register.build_state_rows("| **A-1** | q | `0.8.3.35` and §3474 |\n") == [])
    ok("a word spelled from hex letters is not a sha (no digit)",
       register.build_state_rows("| **A-1** | q | a facade, a decade |\n") == [])
    ok("`ed25519` is a named lookalike, not a loosened pattern",
       register.build_state_rows("| **A-1** | q | signed `ed25519` |\n") == []
       and "ed25519" in register.SHA_LOOKALIKES)
    ok("a prose document's line number is not a build state",
       register.build_state_rows("| **A-1** | q | `GUIDE.md:412` |\n") == [])
    ok("a sha OUTSIDE a row is not this check's business",
       register.build_state_rows("prose at `be8b5c50` is fine\n") == [])

    print("  and it is reported, NOT gated, on introduction")
    root = build(
        tmp / "h",
        "# R\n\n| **A-1** | q | measured at `be8b5c50` |\n",
        {"docs/proposals/active/PROPOSAL-NO-CONCLUSION.md":
         "# p\n\nDesign-Conclusions: none\n"})
    code, res = register.scan(root)
    ok("a build-state row alone does not make the run a finding",
       code == register.CLEAN and len(res["build_state"]) == 1,
       "code=%r bs=%r" % (code, res.get("build_state")))

print()
if FAILURES:
    print("FAILED: %d" % len(FAILURES))
    raise SystemExit(1)
print("register self-test: all invariants hold")
