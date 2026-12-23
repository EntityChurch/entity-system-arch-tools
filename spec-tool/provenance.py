#!/usr/bin/env python3
"""provenance — the L1 gate: no normative spec edit without a proposal.

Every other analyzer checks **text**. This one checks a **change**, which is why
it could not be a corpus lint: *"was there a proposal for this edit?"* is
unanswerable from the file alone.

    spec provenance [--since REF] [--root PATH] [--json]

Why it exists. `entity-system-architecture` measured itself: **50 commits
touched `specs/` in two weeks and 34 carried no proposal**, 25 of them inside a
six-day window. The acute case was `EXTENSION-REVISION` v3.11 — folded with no
proposal in existence, two new MUSTs plus a rev bump — and its **second-order**
failure is the one that matters: because no proposal existed, **the rationale
had nowhere to go, so it went into the spec text.** One error produced the
other. The corpus's narrative-debt rules clean up the symptom; this gate is
aimed at the cause.

**The trigger is two-part, and this is the part that was got wrong first.** The
routed design keyed on the `**Version**` header changing. Measured against the
two normative folds landed the day it was written — `80d3ca2` (+2 MUSTs) and
`40586c5` (+4 MUSTs) — **both changed zero version headers**, correctly, under
arch's standing *"cohort impl findings fix the spec in place, no rev bump"*
carve-out. A version-triggered gate is **silent on precisely the class arch uses
most.** So either of these fires:

  1. the `**Version**` header of a `specs/**.md` changed, or
  2. a `specs/**.md`'s count of normative tokens (`MUST`, `MUST NOT`, `SHALL`,
     `[MUST]`) **changed** — added *or* removed; retiring a requirement is as
     normative as adding one.

**Trigger 2 counts the file, not the diff's `+` lines, and that was measured.**
Counting `+` lines reports every reworded sentence that merely *contains* a MUST
as a new requirement, so an editorial touch-up of an existing rule fires the
gate — caught by this module's own self-test before it shipped. The file-count
form distinguishes *a requirement was added or removed* from *a requirement was
rephrased*, which is the distinction L1 is about. **Residue, stated:** a rewrite
that swaps one MUST for a different MUST nets to zero and is invisible here.

and the commit must then **name a proposal that exists** under
`docs/proposals/{active,implemented,banked,declined,superseded}/`.

**The proposal must be one that can authorize the edit** — in `active/` or
`implemented/`, never `banked/`, `declined/` or `superseded/`. No trailer
exempts a version move, of any size `[operator, 2026-11-21]`.

**And a third trigger: any other change to a spec's text** — a new spec, a
removed one, a moved tier — because the rule is about touching the specs, not
about the two signals above.

**Two trailers remain, and each is a checked claim:**

    Spec-Change: hygiene          wording-only; no rule, no version moves

A `hygiene` commit that moves a rule or a version is an error. **And the
operator's release cut**, also checked:

    Spec-Change: release-cut      the version line only, A.B.C.N -> a higher A.B.D

A cut that moves any other line is an error. **The
`cohort-finding` trailer is retired**: it let a fold rest on a routing packet,
and a routing packet is where a finding arrives, never what authorizes a fold.

**Every rule here is `error`.** It ran at `warn` from 2026-08-15 to 2026-11-21
waiting for a backlog to burn down; it did not, and 119 version moves in 56
commits named no proposal over that window. History is not re-gated — run it
`--since` a ref after the promotion — and the backlog is a record to
reconstruct, not a reason to stay at warn.

Stdlib-only Python 3.11+. Exit **0** clean, **1** violations at
error severity, **2** could-not-look — no git dir, unresolvable base ref, a
shallow clone. **A gate that cannot see must never read as a pass**; this repo
learned that the expensive way (`7fd538f`).
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import config as _config

_CFG = _config.load()
_AN = _CFG.analyzer("provenance")
_RULES: Dict[str, str] = _AN.get("rules", {})
_SPEC_PREFIX: str = _AN.get("spec_prefix", "specs/")
_PROPOSAL_DIRS: List[str] = _AN.get("proposal_dirs", [])
_CARVE_OUTS: List[str] = _AN.get("carve_outs", [])
_CHECKED_CLAIMS: List[str] = _AN.get("checked_claims", [])
_DEFAULT_SINCE: str = _AN.get("default_since", "HEAD~1")

# A `+` line introducing a normative requirement. Deliberately NOT `SHOULD` /
# `MAY`: those are the tiers a proposal is least often written for, and folding
# them in doubles the finding count for the weakest signal.
NORMATIVE_RE = re.compile(r"\b(MUST NOT|MUST|SHALL NOT|SHALL)\b|\[MUST\]")

# `**Version**: 1.5` in the header region.
VERSION_RE = re.compile(r"^\*\*Version\*\*\s*:\s*(.*)$")

# The `version X -> Y` trigger string this module builds for itself, read back
# so the MAJOR-bump question can be asked without a second pair of git calls.
VERSION_TRIGGER_RE = re.compile(r"^version (\S+) -> (\S+)$")


# A proposal named anywhere in the commit message. The corpus names them bare
# (`PROPOSAL-SYSTEM-DEVICE`) as often as by path, so match the stem.
# A stem may carry a dotted version (`PROPOSAL-POST-0.8.3.25-A-...`): a dot
# between digits is part of the name. Cut at the first dot, the name resolves
# to nothing and a correctly-cited fold reads as citing a missing proposal.
PROPOSAL_NAME_RE = re.compile(r"\bPROPOSAL-[A-Z0-9](?:[A-Z0-9-]|(?<=[0-9])\.(?=[0-9]))*")
# A commit body is wrapped prose: a long stem breaks at one of its own hyphens
# and continues on the next line. Read per line, the name ends at the wrap and
# resolves to nothing — the gate then reports a correctly-cited fold as citing
# a proposal that does not exist. Rejoin a hyphen-terminated line onto an
# upper-case continuation before extracting names.
_WRAPPED_NAME_RE = re.compile(r"(PROPOSAL-(?:[A-Z0-9-]|(?<=[0-9])\.(?=[0-9]))*-)[ \t]*\n[ \t]*(?=[A-Z0-9])")


def proposal_names(msg: str) -> List[str]:
    joined = msg
    while True:
        nxt = _WRAPPED_NAME_RE.sub(r"\1", joined)
        if nxt == joined:
            break
        joined = nxt
    return PROPOSAL_NAME_RE.findall(joined)

TRAILER_RE = re.compile(r"^Spec-Change:\s*(\S+)\s*$", re.MULTILINE)


# Any normative keyword, SHOULD and MAY included, for the line-level hygiene
# report. Trigger 2 deliberately counts MUST/SHALL only; a hygiene commit claims
# NO normative change, so the weaker tiers count against that claim too.
BROAD_NORMATIVE_RE = re.compile(r"\b(MUST|SHALL|SHOULD|MAY)\b|\[(MUST|SHOULD|MAY)\]")


def normative_lines_touched(root: Path, sha: str, path: str) -> int:
    """Removed lines of `path` in `sha` that carry a normative keyword: the rules
    a commit rewrote. Counted on the `-` side, so a rule only reworded counts once."""
    diff = git(root, "show", "--format=", "--unified=0", sha, "--", path) or ""
    return sum(1 for ln in diff.splitlines()
               if ln.startswith("-") and not ln.startswith("---")
               and BROAD_NORMATIVE_RE.search(ln))


def hygiene_problems(root: Path, sha: str, path: str, msg: str) -> List[str]:
    """`spec hygiene`'s findings for `path` in commit `sha`, against its parent."""
    import hygiene
    old = git(root, "show", "%s^:%s" % (sha, path))
    new = git(root, "show", "%s:%s" % (sha, path))
    if old is None or new is None:
        return []          # an added or removed spec is triggers()' business
    prov_rel = hygiene.provenance_rel(path)
    prov = git(root, "show", "%s:%s" % (sha, prov_rel)) or ""
    rep = hygiene.compare(old, new, prov, hygiene.acks_from_message(msg, Path(path).stem))
    return ["L%d %s" % (n + 1, w) for n, w in rep.errors]


class Finding:
    __slots__ = ("rule", "commit", "text")

    def __init__(self, rule: str, commit: str, text: str):
        self.rule = rule
        self.commit = commit
        self.text = text

    def severity(self) -> str:
        return _RULES.get(self.rule, "warn")


def git(root: Path, *args: str) -> Optional[str]:
    """Run git in `root`; None if git is unavailable or this is not a repo."""
    try:
        p = subprocess.run(["git", "-C", str(root), *args],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode != 0:
        return None
    return p.stdout


def version_of(text: str) -> Optional[str]:
    for ln in text.splitlines():
        if ln.startswith("## "):
            break
        m = VERSION_RE.match(ln)
        if m:
            return m.group(1).strip()
    return None


# A proposal in one of these directories can authorize a version move; one that
# is banked, declined or superseded cannot. Founding case `6cc6a97`: the ruling a
# fold rested on sat in a BANKED proposal, on no live track.
FOLDABLE_STATES = ("active", "implemented")


class ProposalSet(set):
    """Every proposal stem on disk, plus `foldable`: the stems whose state
    directory can authorize a version move."""

    def __init__(self, *args):
        super().__init__(*args)
        self.foldable: set = set()


def proposal_stems(roots: List[Path]) -> set:
    """Every proposal that exists on disk, by stem, across every searched root.
    State is the directory (`INDEX.md` §0), so existence is a listing rather
    than a parse.

    **This takes a LIST because the proposal need not live in the repo being
    inspected.** `entity-core-protocol` is a corpus whose normative folds are
    authored, ratified and filed in `entity-system-architecture` — so resolving
    stems against the inspected repo alone reports every correctly-cited fold as
    uncited. Measured 2026-09-06: all four `0.8.2.x` folds in that repo named
    their proposal and all four were reported `normative-edit-without-proposal`.
    That is could-not-look wearing a verdict's clothes, the same defect
    `address` had before `--namespace-root`."""
    out = ProposalSet()
    seen = set()
    for root in roots:
        try:
            key = root.resolve()
        except OSError:
            continue
        if key in seen:
            continue
        seen.add(key)
        for d in _PROPOSAL_DIRS:
            base = root / d
            if base.is_dir():
                for p in base.rglob("PROPOSAL-*.md"):
                    out.add(p.stem)
                    if p.relative_to(base).parts[0] in FOLDABLE_STATES:
                        out.foldable.add(p.stem)
    return out


def triggers(root: Path, sha: str, path: str) -> List[str]:
    """Why this spec change needs a proposal — empty means it does not."""
    why: List[str] = []

    old = git(root, "show", "%s^:%s" % (sha, path)) or ""
    new = git(root, "show", "%s:%s" % (sha, path)) or ""
    if old and new and version_of(old) != version_of(new):
        why.append("version %s -> %s" % (version_of(old), version_of(new)))

    # Counted over the WHOLE FILE, before and after — not over the diff's `+`
    # lines. Measured: a `+` line count reports every reworded sentence that
    # merely CONTAINS a MUST as a new requirement, so an editorial touch-up of
    # an existing rule fires the gate. Counting the file's normative tokens
    # distinguishes "a requirement was added or removed" from "a requirement was
    # rephrased", which is the distinction L1 is actually about.
    old_n = len(NORMATIVE_RE.findall(old))
    new_n = len(NORMATIVE_RE.findall(new))
    if old_n != new_n:
        why.append("normative tokens %d -> %d" % (old_n, new_n))
    # Any other change to the text — a new spec, a removed one, a moved tier,
    # a claim reworded — is still a spec edit, and is worked from a proposal
    # unless it is declared wording-only. Founding case `8ba3b2a`: a tier move
    # in `SYSTEM-ARCHITECTURE` and `EXTENSION-SUBSTITUTE` moved no version and
    # no MUST, so neither trigger above could see it.
    if not why and old != new:
        why.append("text changed")
    return why


def release_cut_problem(root: Path, sha: str, path: str) -> Optional[str]:
    """None when this file's change is a release cut and nothing else: the one
    `**Version**:` line goes from four components to a HIGHER three-component
    number (`0.8.3.42` -> `0.8.4`), and no other line moves. Otherwise why not.

    The cut is the operator's (arch `L14`): it strips the fourth component and
    writes the release number, and it changes no text, so there is no proposal
    for it to name. Found 2026-12-02 at the `0.8.4` cut, the first since this
    gate went to error. The trailer is a CHECKED claim, as `hygiene` is: a
    commit that moves a word beside the number is not a cut."""
    old = (git(root, "show", "%s^:%s" % (sha, path)) or "").splitlines()
    new = (git(root, "show", "%s:%s" % (sha, path)) or "").splitlines()
    if not old or not new:
        return "the file is added or removed, which no cut does"
    if len(old) != len(new):
        return "lines were added or removed beside the number"
    moved = [i for i, (o, n) in enumerate(zip(old, new)) if o != n]
    if len(moved) != 1:
        return "%d lines moved; a cut moves the version line only" % len(moved)
    mo, mn = VERSION_RE.match(old[moved[0]]), VERSION_RE.match(new[moved[0]])
    if not (mo and mn):
        return "the one line that moved is not the version line"
    o, n = mo.group(1).strip().split("."), mn.group(1).strip().split(".")
    if not (len(o) == 4 and len(n) == 3 and all(x.isdigit() for x in o + n)):
        return "%s -> %s is not a four-component number cut to three" % (mo.group(1), mn.group(1))
    if tuple(map(int, n)) <= tuple(map(int, o[:3])):
        return "%s -> %s does not move the release number up" % (mo.group(1), mn.group(1))
    return None


def analyze_commit(root: Path, sha: str, stems: set) -> List[Finding]:
    """Every change to a `specs/**.md` names a proposal that can authorize it —
    one in `active/` or `implemented/` `[operator, 2026-11-21: "everything goes
    through a proposal for specs. That's always been the case"]`.

    **One exception, and it is a checked claim:** `Spec-Change: hygiene`, for a
    change that moves no version and no rule. A hygiene commit that moves
    either is an error; one that rewrites a line carrying MUST/SHOULD/MAY is
    reported for a reviewer. **There is no other route** — `cohort-finding`,
    which let a fold rest on a routing packet, is retired: a packet is where a
    finding arrives, never what authorizes a fold."""
    msg = git(root, "log", "-1", "--format=%B", sha) or ""

    declared = [m.group(1) for m in TRAILER_RE.finditer(msg)]
    carved = [d for d in declared if d in _CARVE_OUTS]
    unknown = [d for d in declared if d not in _CARVE_OUTS and d not in _CHECKED_CLAIMS]
    mentioned = proposal_names(msg)
    foldable = getattr(stems, "foldable", stems)
    authorizing = [n for n in mentioned if n in foldable]
    unfoldable = [n for n in mentioned if n in stems and n not in foldable]
    unresolved = [n for n in mentioned if n not in stems]

    files = [f for f in (git(root, "show", "--format=", "--name-only", sha) or "").split()
             if f.startswith(_SPEC_PREFIX) and f.endswith(".md")]

    out: List[Finding] = []
    for path in files:
        why = triggers(root, sha, path)
        if not why:
            continue
        # A `hygiene` trailer is a claim about the edit, and it is checked even
        # when a proposal is named: a cleanup commit citing the proposal that
        # schedules it is the natural way to write one, and skipping the check
        # there would exempt exactly the commits it exists for (arch B-437).
        # `one-home` exempts nothing; it is a claim checked when a proposal
        # authorizes the commit (`spec homed`, arch B-425 (a)).
        if authorizing and "one-home" in declared:
            import homed
            problems = homed.commit_problems(root, sha, path)
            if problems:
                out.append(Finding(
                    "one-home-not-ledgered", sha,
                    "%s: `Spec-Change: one-home` claims every removed restatement is ledgered and "
                    "its home still says it, and `spec homed` finds %d place(s) it is not — %s"
                    % (path, len(problems), "; ".join(problems[:3]))))
            continue
        if authorizing and "hygiene" in carved and "release-cut" not in carved:
            problems = hygiene_problems(root, sha, path, msg)
            if problems:
                out.append(Finding(
                    "hygiene-not-equivalent", sha,
                    "%s: `Spec-Change: hygiene` claims wording only, and `spec hygiene` finds "
                    "%d place(s) it is not — %s" % (path, len(problems), "; ".join(problems[:3]))))
            continue
        if authorizing:
            continue
        bump = next((VERSION_TRIGGER_RE.match(w) for w in why
                     if VERSION_TRIGGER_RE.match(w)), None)
        token_moved = any(w.startswith("normative tokens") for w in why)

        if "release-cut" in carved:
            problem = release_cut_problem(root, sha, path)
            if problem is None:
                continue
            out.append(Finding(
                "release-cut-moves-more-than-the-number", sha,
                "%s: `Spec-Change: release-cut` claims only the release number moved, and %s"
                % (path, problem)))
            continue

        if "hygiene" in carved and not bump and not token_moved:
            # The claim is checked word by word (`spec hygiene`, arch B-437): every
            # removed run is a stamp, a reference, or text that landed in the
            # provenance file at this commit, and no rule token, status code or
            # pseudocode moved without a `Hygiene-Ack:`.
            problems = hygiene_problems(root, sha, path, msg)
            if problems:
                out.append(Finding(
                    "hygiene-not-equivalent", sha,
                    "%s: `Spec-Change: hygiene` claims wording only, and `spec hygiene` finds "
                    "%d place(s) it is not — %s" % (path, len(problems), "; ".join(problems[:3]))))
            continue

        # Why the commit does not authorize this edit, in the order a reader
        # can act on: a proposal that cannot authorize, one the gate could not
        # find (a sibling root not passed is could-not-look, so it says so),
        # or nothing named at all.
        if unfoldable:
            detail = ("names %s, which is not active or implemented — a banked, declined "
                      "or superseded proposal cannot authorize a spec edit"
                      % ", ".join(unfoldable))
        elif unresolved:
            detail = ("names %s, which is in none of the searched proposal roots (%d "
                      "proposal(s) found) — the citation is wrong, or it is filed in "
                      "another repo: pass --proposal-root <repo> before reading this as "
                      "missing" % (unresolved[0], len(stems)))
        else:
            detail = "names no proposal"
        if unknown:
            detail += "; `Spec-Change: %s` is not a recognised trailer %s" % (
                unknown[0], _CARVE_OUTS)

        if bump:
            rule = "version-moved-without-proposal"
        elif "hygiene" in carved:
            rule = "hygiene-trailer-on-normative-change"
            detail += "; `hygiene` claims wording-only and a requirement was added or removed"
        elif unknown:
            rule = "spec-change-trailer-unknown"
        elif token_moved:
            rule = "normative-edit-without-proposal"
        else:
            rule = "spec-edit-without-proposal"
        out.append(Finding(rule, sha, "%s (%s) — the commit %s. Every spec edit is "
                           "worked from a proposal" % (path, "; ".join(why), detail)))
    return out


# G-5 (arch AUDIT-11-14-c): "the baselines only ever LOWER". A held-debt
# baseline may rise for one legitimate reason, seeding a NEW rule's existing
# findings, and that reason is claimed in the record, never inferred.
BASELINE_GLOB = ".spec-baseline*.json"
SEEDED_RE = re.compile(r"^Baseline-Seeded:\s*\S+.*\b\d+\b", re.MULTILINE)


def _baseline_total(text: str) -> Optional[int]:
    try:
        meta = json.loads(text).get("meta", {})
    except (ValueError, AttributeError):
        return None
    total = meta.get("total") if isinstance(meta, dict) else None
    return total if isinstance(total, int) else None


def analyze_baselines(root: Path, sha: str) -> List[Finding]:
    """A held-debt baseline whose `meta.total` rose, in a commit that does not
    say `Baseline-Seeded: <rule> <count>`. Floors that only rise (declare's
    `complete_floor`, expiry's `pinned`) have no `meta.total` and are not read."""
    msg = git(root, "log", "-1", "--format=%B", sha) or ""
    names = (git(root, "show", "--format=", "--name-only", sha) or "").split()
    out: List[Finding] = []
    for path in names:
        if not Path(path).match(BASELINE_GLOB) or "/" in path:
            continue
        old = _baseline_total(git(root, "show", "%s^:%s" % (sha, path)) or "")
        new = _baseline_total(git(root, "show", "%s:%s" % (sha, path)) or "")
        if old is None or new is None or new <= old:
            continue
        if SEEDED_RE.search(msg):
            continue
        out.append(Finding(
            "baseline-grew-undeclared", sha,
            "%s held debt %d -> %d, and the commit carries no `Baseline-Seeded: "
            "<rule> <count>` trailer. A baseline only lowers, except to seed a new "
            "rule's findings, which is claimed in the record" % (path, old, new)))
    return out


def run_check(root: Path, since: str, as_json: bool,
              proposal_roots: Optional[List[Path]] = None) -> int:
    if git(root, "rev-parse", "--git-dir") is None:
        print("not a git repository (or git unavailable): %s" % root, file=sys.stderr)
        print("  this gate reads CHANGES, not text — it cannot look here.", file=sys.stderr)
        return 2

    rng = git(root, "rev-list", "--no-merges", "%s..HEAD" % since)
    if rng is None:
        print("cannot resolve base ref: %s" % since, file=sys.stderr)
        print("  scanned 0 commits — this is not a pass, it is a gate that did not look.",
              file=sys.stderr)
        print("  pass --since <ref> with a ref this clone actually has"
              " (a shallow clone may not).", file=sys.stderr)
        return 2

    shas = rng.split()
    roots = [root] + list(proposal_roots or [])
    stems = proposal_stems(roots)
    findings: List[Finding] = []
    for sha in shas:
        findings.extend(analyze_commit(root, sha, stems))
        findings.extend(analyze_baselines(root, sha))

    n_error = sum(1 for f in findings if f.severity() == "error")
    n_warn = sum(1 for f in findings if f.severity() == "warn")

    if as_json:
        print(json.dumps({
            "summary": {"commits": len(shas), "since": since, "proposals": len(stems),
                        "proposal_roots": [str(r) for r in roots],
                        "errors": n_error, "warnings": n_warn},
            "findings": [{"rule": f.rule, "severity": f.severity(),
                          "commit": f.commit[:7], "text": f.text} for f in findings],
        }, indent=2))
        return 1 if n_error else 0

    for f in findings:
        print("  %-6s %-32s %s  %s"
              % (f.severity().upper(), f.rule, f.commit[:7], f.text))

    # The commit count is part of the answer: 0 findings over 0 commits is a
    # range that resolved to nothing, not a clean history.
    print("\nscanned %d commit(s) since %s, %d proposal(s) on disk — %d error(s), %d warning(s)."
          % (len(shas), since, len(stems), n_error, n_warn))
    print("proposal roots searched: %s" % ", ".join(str(r) for r in roots))
    return 1 if n_error else 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default=_DEFAULT_SINCE, help="base ref (default: %(default)s)")
    ap.add_argument("--root", type=Path, help="repo to inspect (default: the corpus)")
    ap.add_argument("--proposal-root", type=Path, action="append", metavar="REPO",
                    help="an ADDITIONAL repo whose docs/proposals/ files this corpus's "
                         "proposals; repeatable. Without it, a corpus whose folds are "
                         "authored in a sibling repo reports every correctly-cited "
                         "commit as uncited")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)
    return run_check(args.root or _CFG.corpus_dir, args.since, args.json,
                     args.proposal_root)


if __name__ == "__main__":
    raise SystemExit(main())
