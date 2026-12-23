#!/usr/bin/env python3
"""provenance_selftest — invariant checks for the L1 gate.

This gate reads **history**, so the fixtures are a real throwaway git repo built
commit by commit. Mocking git here would test the mock.

**The negative cases carry the weight, and one of them is the whole design.** A
version-header-only trigger would pass `no_bump_but_musts` — the shape that is
arch's *most common* normative edit under the cohort-finding carve-out, and the
reason the routed sketch was corrected before it was built.

    python3 spec-tool/tests/provenance_selftest.py   # exits non-zero on failure

Stdlib-only. Beside parity.sh, ledger_selftest, coherence_selftest.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import provenance  # noqa: E402

FAILURES = []


def ok(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, detail))


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


SPEC = """# EXTENSION-FIXTURE

**Version**: %s
**Status**: Active

## 1. Body

%s
"""


def commit(root, version, body, msg):
    (root / "specs").mkdir(exist_ok=True)
    (root / "specs" / "EXTENSION-FIXTURE.md").write_text(SPEC % (version, body),
                                                         encoding="utf-8")
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-q", "-m", msg, cwd=root)
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    run("git", "init", "-q", "-b", "main", cwd=root)
    run("git", "config", "user.email", "t@t", cwd=root)
    run("git", "config", "user.name", "t", cwd=root)

    # A proposal that exists on disk, so "names a proposal" can be satisfied.
    pdir = root / "docs" / "proposals" / "active" / "extensions"
    pdir.mkdir(parents=True)
    (pdir / "PROPOSAL-FIXTURE-THING.md").write_text("# p", encoding="utf-8")
    bdir = root / "docs" / "proposals" / "banked" / "extensions"
    bdir.mkdir(parents=True)
    (bdir / "PROPOSAL-FIXTURE-BANKED.md").write_text("# p", encoding="utf-8")

    base = commit(root, "1.0", "A peer SHOULD do the thing.", "init")
    stems = provenance.proposal_stems([root])
    ok("proposal existence is a directory listing", "PROPOSAL-FIXTURE-THING" in stems)
    ok("an active proposal is foldable", "PROPOSAL-FIXTURE-THING" in stems.foldable)
    ok("a banked proposal exists but is not foldable",
       "PROPOSAL-FIXTURE-BANKED" in stems and "PROPOSAL-FIXTURE-BANKED" not in stems.foldable)

    def case(name, version, body, msg, want_rule, want):
        sha = commit(root, version, body, msg)
        got = [f for f in provenance.analyze_commit(root, sha, stems)
               if f.rule == want_rule]
        ok(name, len(got) == want, "want %d got %d" % (want, len(got)))

    R = "normative-edit-without-proposal"
    V = "version-moved-without-proposal"

    def musts(n):
        """A body carrying exactly `n` normative tokens. Every satisfaction
        case below MUST move this count, or it passes vacuously — which two of
        them did on the first run of this file."""
        return " ".join("A peer MUST do thing %d." % i for i in range(n))

    print("triggers")
    # THE case the version-only design would have missed. Arch's two folds on
    # 2026-08-15 were exactly this: MUSTs added, version deliberately unchanged.
    case("no bump but MUSTs added still fires", "1.0", musts(1),
         "spec: add a rule", R, 1)
    case("version bump alone fires", "1.1", musts(1), "spec: bump", V, 1)
    case("a reworded MUST is not a new MUST — the rule trigger does not fire", "1.1",
         musts(1) + " Clarified.", "spec: reword", R, 0)
    # Founding case `8ba3b2a`: a tier moved, no version and no MUST did.
    S = "spec-edit-without-proposal"
    case("...but it is still a spec edit, and with no proposal it fires", "1.1",
         musts(1) + " Clarified again.", "spec: reword", S, 1)
    case("a text edit naming a proposal is clean", "1.1",
         musts(1) + " Clarified a third time.", "spec: reword per PROPOSAL-FIXTURE-THING", S, 0)
    case("a text edit declared hygiene is clean", "1.1",
         musts(1) + " Clarified a fourth time.", "spec: tidy\n\nSpec-Change: hygiene", S, 0)
    case("REMOVING a requirement fires too", "1.1", musts(0),
         "spec: drop the rule", R, 1)

    # The operator's release cut moves the number and nothing else (L14); found
    # 2026-12-02, the first cut since this gate went to error.
    print("release cut")
    RC = "release-cut-moves-more-than-the-number"
    body = musts(1) + " Clarified a fourth time."
    commit(root, "0.8.3.42", body, "spec: the last fold\n\nPer PROPOSAL-FIXTURE-THING.")
    case("without the trailer the cut is an unauthorized version move", "0.8.4", body,
         "release: cut 0.8.4", V, 1)
    commit(root, "0.8.3.42", body, "spec: back\n\nPer PROPOSAL-FIXTURE-THING.")
    cut = "release: cut 0.8.4\n\nSpec-Change: release-cut"
    case("a cut that moves only the number is clean", "0.8.4", body, cut, RC, 0)
    commit(root, "0.8.3.42", body, "spec: back\n\nPer PROPOSAL-FIXTURE-THING.")
    case("...and is not read as a version move either", "0.8.4", body, cut, V, 0)
    commit(root, "0.8.4.1", body, "spec: fold\n\nPer PROPOSAL-FIXTURE-THING.")
    case("a cut that moves a word beside the number fires", "0.8.5", body + " And more.",
         cut, RC, 1)
    commit(root, "0.8.4.2", body, "spec: fold\n\nPer PROPOSAL-FIXTURE-THING.")
    case("a cut that does not move the release number up fires", "0.8.4", body, cut, RC, 1)
    commit(root, "0.8.4.3", body, "spec: fold\n\nPer PROPOSAL-FIXTURE-THING.")
    case("a fourth-component bump claimed as a cut fires", "0.8.4.4", body, cut, RC, 1)
    commit(root, "0.8.6", body, "spec: as cut\n\nPer PROPOSAL-FIXTURE-THING.")
    case("a three-component number moved again is not a cut", "0.8.7", body, cut, RC, 1)
    # Back to the state the cases below were written against.
    commit(root, "1.1", body, "spec: restore\n\nPer PROPOSAL-FIXTURE-THING.")

    # Negative control: the satisfaction cases below must be capable of firing,
    # or they prove nothing. This is the same body-count move with a bare
    # message, and it MUST report.
    print("negative control — the guard can fire")
    case("the trigger the satisfaction cases rely on does fire unaided", "1.1",
         musts(2), "spec: land it", R, 1)

    print("satisfaction")
    case("naming an existing proposal satisfies it", "1.1", musts(3),
         "spec: land it\n\nPer PROPOSAL-FIXTURE-THING.", R, 0)
    # A routing packet is where a finding arrives, never what authorizes a
    # fold [operator, 2026-11-21]: cohort-finding no longer licenses a rule move.
    U = "spec-change-trailer-unknown"
    case("cohort-finding is retired: a rule move under it fires, packet or not", "1.1",
         musts(5), "spec: fix in place\n\nSpec-Change: cohort-finding\n\n"
         "Per ROUTING-2026-11-16-b-entity-system-architecture-x.", U, 1)
    case("...and so does a text-only edit under it", "1.1",
         musts(5) + " Fixed wording.",
         "spec: fix in place\n\nSpec-Change: cohort-finding", U, 1)
    case("...but naming a proposal under it is clean", "1.1",
         musts(5) + " Fixed wording again.",
         "spec: fix per PROPOSAL-FIXTURE-THING\n\nSpec-Change: cohort-finding", U, 0)

    # G-2 (arch AUDIT-11-14-c): a carve-out exempts a commit from the proposal
    # rule and from nothing else. The case above asserted only that, and the
    # gate read the trailer as `continue`, so four of five sampled hygiene
    # commits moved a rule with nothing reporting it.
    print("a carve-out's claim about itself is checked")
    H = "hygiene-trailer-on-normative-change"
    case("hygiene that ADDS a requirement contradicts its trailer", "1.1", musts(9),
         "spec: tidy\n\nSpec-Change: hygiene", H, 1)
    case("hygiene that REMOVES a requirement contradicts it too", "1.1", musts(3),
         "spec: tidy\n\nSpec-Change: hygiene", H, 1)
    case("hygiene that only rewords prose is clean", "1.1",
         musts(3) + " Plainer words.", "spec: tidy\n\nSpec-Change: hygiene", H, 0)
    # B-437 (arch PLAN-2026-12-06-b): the reworded-MUST case is no longer a
    # report a reviewer may skip. `spec hygiene` decides it, word by word.
    HN = "hygiene-not-equivalent"
    case("hygiene rewriting a MUST line, count unmoved, is not equivalent",
         "1.1", musts(3).replace("thing 0", "the first thing"),
         "spec: tidy\n\nSpec-Change: hygiene", HN, 1)
    case("...and is not the contradiction finding", "1.1",
         musts(3).replace("the first thing", "thing 0"),
         "spec: tidy\n\nSpec-Change: hygiene", H, 0)
    stamped = musts(3).replace("the first thing", "thing 0")
    commit(root, "1.1", stamped + " (0.8.3.27)", "spec: stamp\n\nPer PROPOSAL-FIXTURE-THING.")
    case("hygiene removing a stamp nobody recorded is not equivalent", "1.1", stamped,
         "spec: tidy\n\nSpec-Change: hygiene", HN, 1)
    commit(root, "1.1", stamped + " (0.8.3.27)", "spec: stamp\n\nPer PROPOSAL-FIXTURE-THING.")
    prov = root / "docs" / "provenance"
    prov.mkdir(parents=True, exist_ok=True)
    (prov / "EXTENSION-FIXTURE.provenance.md").write_text("- L7 `0.8.3.27`\n", encoding="utf-8")
    case("...and is equivalent once the provenance file records it", "1.1", stamped,
         "spec: tidy\n\nSpec-Change: hygiene", HN, 0)
    commit(root, "1.1", stamped + " A peer MAY also wave.", "spec: add\n\nPer PROPOSAL-FIXTURE-THING.")
    case("hygiene removing a MAY sentence, count of MUST unmoved, is not equivalent", "1.1",
         stamped, "spec: tidy\n\nSpec-Change: hygiene", HN, 1)
    case("hygiene naming a proposal is still checked as hygiene", "1.1",
         stamped + " A peer MAY also wave.",
         "spec: tidy per PROPOSAL-FIXTURE-THING\n\nSpec-Change: hygiene", HN, 1)
    case("hygiene that names a proposal is judged as a proposal fold", "1.1",
         musts(5), "spec: land\n\nPer PROPOSAL-FIXTURE-THING.\n\nSpec-Change: hygiene",
         H, 0)

    # ⛔ The founding case: arch `6cc6a97` renamed a REQUIRED field at
    # `EXTENSION-NETWORK` 1.19 -> 2.0 under `cohort-finding`, citing a packet and
    # no proposal, against a BANKED ruling that said delete rather than rename.
    # Widened the same day from major-only to any version [operator]: the
    # minor-bump cases below were this file's NEGATIVE controls, and are now
    # the positive ones.
    print("ANY version move names a foldable proposal")
    case("major bump under cohort-finding fires", "2.0",
         musts(5), "spec: fold the rename\n\nSpec-Change: cohort-finding\n\n"
         "ROUTING-2026-11-21-x-entity-core-go-y", V, 1)
    case("MINOR bump under cohort-finding fires", "2.1", musts(5),
         "spec: fix in place\n\nSpec-Change: cohort-finding", V, 1)
    case("MINOR bump under hygiene fires", "2.2", musts(5),
         "spec: tidy\n\nSpec-Change: hygiene", V, 1)
    case("2.9 -> 2.10 with no trailer and no proposal fires", "2.10", musts(5),
         "spec: bump", V, 1)
    case("a bump naming an ACTIVE proposal is clean", "2.11", musts(5),
         "spec: land it\n\nPer PROPOSAL-FIXTURE-THING.", V, 0)
    case("...and naming it under a trailer is clean too", "2.12", musts(5),
         "spec: land it\n\nPer PROPOSAL-FIXTURE-THING.\n\nSpec-Change: hygiene", V, 0)
    case("a bump naming only a BANKED proposal fires", "2.13", musts(5),
         "spec: fold\n\nPer PROPOSAL-FIXTURE-BANKED.", V, 1)
    case("a version move is reported once, not also as uncited", "2.14",
         musts(6), "spec: fold", R, 0)

    print("the exemption must be real")
    case("a proposal named but absent from disk does NOT satisfy", "1.1",
         musts(6), "spec: land\n\nPer PROPOSAL-NO-SUCH-THING.", V, 1)
    case("...nor for a rule move with no version move", "1.1",
         musts(12), "spec: land\n\nPer PROPOSAL-NO-SUCH-THING.", R, 1)
    case("an unrecognised trailer is its own finding, not a pass", "1.1",
         musts(7), "spec: land\n\nSpec-Change: because-i-said-so",
         "spec-change-trailer-unknown", 1)
    case("...and does not count as the missing-proposal finding", "1.1",
         musts(8), "spec: land\n\nSpec-Change: nonsense", R, 0)

    print("document class — L1 governs NORMATIVE spec edits")
    # This gate triggered on the `specs/` PATH PREFIX alone, so revising an
    # informative architecture reference was reported in the same words as a
    # wire-rule change: "the rationale has nowhere to go but the spec text".
    # For an arch-doc that is backwards — an architectural document is where
    # rationale legitimately lives (SPECIFICATION-FORMAT §11.3 row 2).
    #
    # The teeth stay where the harm is: class downgrades the VERSION-BUMP
    # trigger only. The anti-dodge cases are why this is not a blanket
    # exemption — MUSTs cannot be parked in an arch-doc to escape L1.

    def arch_commit(version, body, msg):
        (root / "specs" / "ARCHITECTURE-FIXTURE.md").write_text(
            SPEC % (version, body), encoding="utf-8")
        run("git", "add", "-A", cwd=root)
        run("git", "commit", "-q", "-m", msg, cwd=root)
        return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()

    def arch_case(name, version, body, msg, want_rule, want):
        sha = arch_commit(version, body, msg)
        got = [f for f in provenance.analyze_commit(root, sha, stems)
               if f.rule == want_rule and "ARCHITECTURE-FIXTURE" in f.text]
        ok(name, len(got) == want, "want %d got %d" % (want, len(got)))

    ok("ARCHITECTURE-* is classed arch-doc, not canonical-spec",
       provenance._CFG.doc_class("ARCHITECTURE-FIXTURE") == "arch-doc",
       provenance._CFG.doc_class("ARCHITECTURE-FIXTURE"))

    arch_commit("1.0", musts(2), "arch: seed the fixture")
    # The arch-doc downgrade is gone: every document under specs/ is a spec,
    # and its version moves through a proposal like any other.
    arch_case("an arch-doc version bump fires", "1.1", musts(2), "arch: revise", V, 1)
    arch_case("...and naming a proposal satisfies it", "1.2", musts(2),
              "arch: revise per PROPOSAL-FIXTURE-THING", V, 0)
    arch_case("adding a MUST to an arch-doc still fires L1",
              "1.2", musts(3), "arch: sneak a rule in", R, 1)
    case("a canonical spec version bump fires", "2.15", musts(8), "spec: bump", V, 1)

    print("scope")
    (root / "docs" / "note.md").write_text("A peer MUST do the thing.\n", encoding="utf-8")
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-q", "-m", "docs: a note with MUSTs", cwd=root)
    sha = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    ok("a non-specs/ file with MUSTs is out of scope",
       provenance.analyze_commit(root, sha, stems) == [])

    # --- the sibling-repo resolution gap, and BOTH directions of it ---------
    #
    # `entity-core-protocol` is a corpus whose normative folds are authored and
    # filed in `entity-system-architecture`. Resolving stems against the
    # inspected repo alone reported all four of its 0.8.2.x folds as uncited
    # while every one of them named its proposal correctly. A gate is validated
    # in both directions: a known-BAD input goes red AND a known-GOOD input goes
    # green — and the second is the half that catches a reference answer.
    print("sibling proposal roots")
    sib = root / "sibling"
    sdir = sib / "docs" / "proposals" / "implemented" / "core"
    sdir.mkdir(parents=True)
    (sdir / "PROPOSAL-LIVES-NEXT-DOOR.md").write_text("# p", encoding="utf-8")

    sha_sib = commit(root, "3.0", musts(9), "spec: fold PROPOSAL-LIVES-NEXT-DOOR")

    # KNOWN-BAD: the root is not searched, so the gate cannot tell a
    # sibling-filed proposal from an invented one. It stays at the SAME
    # severity — demoting it would make a fabricated name an escape hatch —
    # and what changes is that the text carries the unresolved stem and the
    # remedy, so the could-not-look reading reaches the reader who can act.
    got_r = [f for f in provenance.analyze_commit(root, sha_sib, stems) if f.rule == V]
    ok("an unresolved citation still fires — no severity hole", len(got_r) == 1,
       "got %d" % len(got_r))
    ok("...and the finding names the unresolved proposal",
       bool(got_r) and "PROPOSAL-LIVES-NEXT-DOOR" in got_r[0].text)
    ok("...and names the remedy rather than only the accusation",
       bool(got_r) and "--proposal-root" in got_r[0].text)
    ok("...and does NOT claim the commit named no proposal",
       bool(got_r) and "names no proposal" not in got_r[0].text)

    # KNOWN-GOOD: with the root supplied it resolves and nothing fires at all.
    stems_both = provenance.proposal_stems([root, sib])
    ok("a sibling root is unioned in", "PROPOSAL-LIVES-NEXT-DOOR" in stems_both)
    ok("...and the local root is still searched", "PROPOSAL-FIXTURE-THING" in stems_both)
    ok("a correctly-cited fold goes GREEN once its root is searched",
       provenance.analyze_commit(root, sha_sib, stems_both) == [])

    # A stem wrapped at one of its own hyphens across a commit-body line break
    # is ONE citation. Read per line it ended at the wrap and resolved nowhere.
    print("wrapped proposal names")
    (sdir / "PROPOSAL-A-LONG-NAME-THAT-WRAPS-IN-A-COMMIT-BODY.md").write_text("# p", encoding="utf-8")
    stems_wrap = provenance.proposal_stems([root, sib])
    ok("a name wrapped at a hyphen is read whole",
       provenance.proposal_names("fold: PROPOSAL-A-LONG-NAME-\nTHAT-WRAPS-IN-A-COMMIT-BODY. done")
       == ["PROPOSAL-A-LONG-NAME-THAT-WRAPS-IN-A-COMMIT-BODY"])
    sha_wrap = commit(root, "3.1", musts(10),
                      "spec: fold PROPOSAL-A-LONG-NAME-THAT-\nWRAPS-IN-A-COMMIT-BODY")
    ok("a dotted version inside a stem is part of the name",
       provenance.proposal_names("fold: PROPOSAL-POST-0.8.3.25-A-SESSION, revision 15.")
       == ["PROPOSAL-POST-0.8.3.25-A-SESSION"])
    ok("...wrapped after the version too",
       provenance.proposal_names("fold: PROPOSAL-POST-0.8.3.25-A-\nSESSION done")
       == ["PROPOSAL-POST-0.8.3.25-A-SESSION"])
    ok("...and a fold citing it wrapped goes GREEN",
       provenance.analyze_commit(root, sha_wrap, stems_wrap) == [])
    sha_fake = commit(root, "3.2", musts(11),
                      "spec: fold PROPOSAL-INVENTED-\nAND-WRAPPED")
    ok("...while a wrapped INVENTED name still fires",
       len([f for f in provenance.analyze_commit(root, sha_fake, stems_wrap) if f.rule == V]) == 1)
    ok("an ordinary line ending in a hyphen is not glued to the next",
       provenance.proposal_names("see PROPOSAL-X and a-\nB") == ["PROPOSAL-X"])

    # The anti-dodge: a commit naming NOTHING is still the L1 finding, whatever
    # roots are searched. Without this, widening resolution could silently
    # disarm the gate it was meant to un-blind.
    case("ANTI-DODGE: naming no proposal at all still fires L1",
         "3.1", musts(10), "spec: no citation here", V, 1)

    print("could-not-look")
    rc = provenance.run_check(root, "no-such-ref", as_json=False)
    ok("an unresolvable base ref exits 2, not 0", rc == 2, "got %d" % rc)

with tempfile.TemporaryDirectory() as tmp:
    rc = provenance.run_check(Path(tmp), "HEAD~1", as_json=False)
    ok("a non-repo exits 2, not 0", rc == 2, "got %d" % rc)

print("baselines only lower (G-5)")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    run("git", "init", "-q", cwd=root)
    run("git", "config", "user.email", "t@t", cwd=root)
    run("git", "config", "user.name", "t", cwd=root)

    def bl(total, msg, name=".spec-baseline.json", body=None):
        (root / name).write_text(body or json.dumps({"meta": {"total": total}, "debt": {}}),
                                 encoding="utf-8")
        run("git", "add", "-A", cwd=root)
        run("git", "commit", "-q", "-m", msg, cwd=root)
        sha = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
        return [f for f in provenance.analyze_baselines(root, sha)
                if f.rule == "baseline-grew-undeclared"]

    bl(10, "seed")
    ok("a baseline that grew with no trailer fires", len(bl(12, "widen to go green")) == 1)
    ok("a baseline that lowered is clean", bl(9, "burn down") == [])
    ok("growth claimed by a Baseline-Seeded trailer is clean",
       bl(14, "rule: x\n\nBaseline-Seeded: new-rule 5") == [])
    ok("a trailer with no count does not satisfy it",
       len(bl(16, "rule: y\n\nBaseline-Seeded: new-rule")) == 1)
    ok("a named published-narrative baseline is read too",
       len(bl(3, "x", name=".spec-baseline-published-narrative.json") +
           bl(4, "widen", name=".spec-baseline-published-narrative.json")) == 1)
    ok("a floor with no meta.total is not read",
       bl(0, "floor", name=".spec-declare-baseline.json", body='{"complete_floor": 9}') == [])

print()
if FAILURES:
    print("FAILED: %d" % len(FAILURES))
    raise SystemExit(1)
print("provenance self-test: all invariants hold")
