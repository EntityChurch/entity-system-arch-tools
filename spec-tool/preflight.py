#!/usr/bin/env python3
"""spec preflight — one entry point: what changed, what kind of file it is, and the gates that kind needs.

    spec preflight                      # the working tree (staged, unstaged, untracked) against HEAD
    spec preflight --base HEAD~3        # everything since a ref
    spec preflight --commit d626cd7     # one commit against its parent (a replay)

Run from a corpus repo root (`entity-system-architecture` or `entity-core-protocol`).

WHAT IT DOES

1. Lists the changed files and puts each in a class by directory: spec, guide, proposal, exploration,
   glossary, packet, internal, or unclassified. An unclassified path is reported, never skipped.
2. Runs the gates each class needs, once each: `check` (both corpora when a spec changed), `provenance`
   (both directions), `standards --scope published-narrative`, `glossary --gate`, and the packet header
   fields. Every gate reports against its own baseline, so a red is a NEW red.
3. Lists every rule (a paragraph, list item or table row with MUST / SHOULD) and every schema field the
   change ADDS, in specs, guides and proposals. **This part is not gated and cannot be.** It is the review
   list for question 8 of `docs/agents/DESIGN-PRINCIPLES-AND-THE-QUESTIONS-A-REVIEW-ASKS.md`: what
   operation, parameter and grant does this rule rest on, and which layer owns each term in it? It
   exists because the 11-25 replay (`docs/agents/INCIDENTS-AGAINST-THE-TOOLS.md`) found that no gate
   moved on either device incident, while the rule that carried the error was one added MUST line.
4. Lists the terms `coined` finds new in each changed proposal, for review. Not gated: the replay
   measured one relevant term among six to ten harmless ones. A declared term the landed text already
   uses is listed apart, as REDEFINES: a new sense for an existing word (keep DRAFT's *hold*, 12-19).
5. Gates every changed guide on its own version: a guide carries a `**Version**` header, and a guide
   whose text changed moved it. The public surface promises guides are versioned by their header, and
   on 2026-12-08 35 of 36 carried none (arch B-478); a header nothing moves is a version nobody can pin.
6. Gates every changed spec whose header version moved on a change to `CHANGELOG.md` in the same change
   set. A version move is a changed obligation, and the fold checklist's *"every changed obligation has a
   CHANGELOG line"* was a checkbox: a fold went out without its line, caught by reading the list after
   the commit (arch, 2026-12-14, `EXTENSION-HOST-FILESYSTEM` 0.4).
7. Gates every changed spec whose header version moved on every roster copy of that version saying the new
   one (`spec roster`). A roster row is a copy of a header, and nothing moved the copies: at the
   `EXTENSION-REVISION` 4.0 fold (2026-12-19) nine rows across three roster documents were stale, one of them
   five versions behind, because `roster` ran only when someone remembered it. Scoped to the specs whose
   version moved, so drift nobody touched is reported by `roster` and does not turn this red.

EXIT

0 — every gate that ran is green. 1 — a gate is red. 2 — could not look: not a git repo, a sibling corpus
is missing, or a gate itself could not look. A 2 checked nothing and is never a pass.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
CLI = HERE / "cli.py"
sys.path.insert(0, str(HERE))
import glossary  # noqa: E402
import pins  # noqa: E402

CANNOT_LOOK = 2

# First match wins. Order matters: docs/proposals before docs/.
CLASSES: List[Tuple[str, str]] = [
    ("specs/", "spec"),
    ("guides/", "guide"),
    ("docs/proposals/", "proposal"),
    ("docs/research/explorations/", "exploration"),
    ("docs/research/", "internal"),
    ("glossary/", "glossary"),
    ("docs/outbox/", "packet"),
    ("docs/archive/", "internal"),
    ("docs/status/", "internal"),
    ("docs/agents/", "internal"),
    ("docs/maps/", "internal"),
    ("docs/adr/", "internal"),
    ("docs/", "internal"),
    ("ENTITY-CORE-PROTOCOL", "spec"),
    ("AGENTS.md", "internal"),
    ("AGENTS-STANDARD.md", "internal"),
    ("CLAUDE.md", "internal"),
    ("METHODOLOGY.md", "internal"),
    ("Makefile", "internal"),
    (".spec-pointer-map.json", "internal"),
    ("README.md", "published"),
    ("CHANGELOG.md", "published"),
    ("CANONICAL-DOCS.toml", "published"),
    # The release-removals list: each entry tells a reader following an old link where to look,
    # so its prose is held to the published bar (found 2026-12-05: a directory move flagged it).
    (".release-removals", "published"),
]

NORMATIVE = re.compile(r"\bMUST\b|\bSHOULD\b|\bSHALL\b|\bREQUIRED\b")
HEADERS = ("**To:**", "**From:**", "**Tip:**")


def packet_header_missing(text: str) -> list[str]:
    """The required header fields a packet lacks. The header is everything above the first
    `## ` section, not a fixed count of lines: one `**cc:**` line per recipient (the shape the
    fleet's inbox can read) and a wrapped `**Re:**` pushed `**Tip:**` past a 12-line window,
    and a complete header read as missing a field (arch, 2026-12-12)."""
    head = []
    for line in text.splitlines()[:80]:
        if line.startswith("## "):
            break
        head.append(line)
    return [h for h in HEADERS if not any(l.startswith(h) for l in head)]

# A document's own version, in its header region (before the first `## `): `**Version**: 1.2`.
GUIDE_VERSION_RE = re.compile(r"^\*\*Version\*\*:?\s*`?([0-9][0-9.]*)", re.M)


def header_version(text: str) -> Optional[str]:
    head = re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
    m = GUIDE_VERSION_RE.search(head)
    return m.group(1) if m else None


def guide_version_finding(old: Optional[str], new: Optional[str]) -> Optional[str]:
    """Why a changed guide fails its version rule, or None. `old` is the text at the base (None: the
    guide is new); `new` is the text now (None: the guide was removed, which this rule does not judge)."""
    if new is None:
        return None
    v = header_version(new)
    if v is None:
        return "no **Version** header"
    if old is not None and old != new and header_version(old) == v:
        return "text changed, version still %s" % v
    return None


def version_moved(old: Optional[str], new: Optional[str]) -> bool:
    """Whether a spec's header version moved: a new spec with a version, or a changed one."""
    v_new = header_version(new) if new is not None else None
    return v_new is not None and v_new != (header_version(old) if old is not None else None)


def roster_drift_for(findings: Dict[str, list], stem: str) -> List[str]:
    """The roster's version-drift findings that name `stem`, as `doc:line text`. `findings` is
    `spec roster --json`'s `findings` map, document -> list of findings."""
    out = []
    for doc, items in sorted(findings.items()):
        for f in items:
            if f.get("rule") == "roster-version-drift" and ("`%s`" % stem) in f.get("text", ""):
                out.append("%s:%s %s" % (doc, f.get("line"), f.get("text", "")))
    return out


def changelog_finding(old: Optional[str], new: Optional[str], changelog_changed: bool) -> Optional[str]:
    """Why a changed spec fails the changelog rule, or None. A spec whose header version moved, in a change
    set that does not touch `CHANGELOG.md`, fails. A new spec counts as a move; a removed one is not this
    rule's; a spec whose version did not move is the provenance gate's, not this one's."""
    if new is None:
        return None
    v_new = header_version(new)
    v_old = header_version(old) if old is not None else None
    if v_new is None or v_new == v_old or changelog_changed:
        return None
    return "version %s -> %s, CHANGELOG.md unchanged" % (v_old or "(new)", v_new)


def classify(path: str, declared: Optional[Set[str]] = None) -> str:
    for prefix, cls in CLASSES:
        if path.startswith(prefix):
            return cls
    # The prefix table names the shapes every corpus shares; a file this corpus itself declares in
    # CANONICAL-DOCS.toml is published whatever its name (found 2026-12-02: the core's declared
    # ROADMAP-CORE-PROTOCOL.md read as unclassified at the release prep).
    if declared and path in declared:
        return "published"
    return "unclassified"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          check=True).stdout


def changed(root: Path, base: Optional[str], commit: Optional[str]) -> Tuple[List[str], str]:
    """The changed paths, and the diff text their added lines are read from."""
    if commit:
        names = git(root, "diff", "--name-only", commit + "^", commit).split()
        diff = git(root, "diff", "-U0", commit + "^", commit)
        return names, diff
    ref = base or "HEAD"
    names = set(git(root, "diff", "--name-only", ref).split())
    diff = git(root, "diff", "-U0", ref)
    for u in git(root, "ls-files", "--others", "--exclude-standard").split():
        names.add(u)
        if u.endswith(".md"):
            text = (root / u).read_text(encoding="utf-8", errors="replace")
            body = text.splitlines()
            # A hunk header, or added_line_numbers records nothing and every NEW file is invisible to the
            # rule list (found 2026-11-25: a new core proposal's [MUST] was reported as "none added").
            diff += "\n+++ b/%s\n@@ -0,0 +1,%d @@\n" % (u, len(body)) + "".join("+" + ln + "\n" for ln in body)
    return sorted(names), diff


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_FIELD = re.compile(r"^\s*([a-z][a-z0-9_]*)\s*:\s*\S")


def added_line_numbers(diff: str) -> Dict[str, set]:
    """Per file, the line numbers (in the new file) the change added."""
    out: Dict[str, set] = {}
    cur = None
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            cur = ln[6:] if ln.startswith("+++ b/") else None
            if cur is not None:
                out.setdefault(cur, set())
            continue
        m = _HUNK.match(ln)
        if m and cur:
            start, count = int(m.group(1)), int(m.group(2) or "1")
            out[cur].update(range(start, start + count))
    return out


def blocks(lines: List[str]) -> List[Tuple[int, int, bool]]:
    """The file as (first, last, in_code) blocks, 1-based. A block is a paragraph, a list item or a table
    row, so a rule that wraps across lines is read whole: F-1's MUST and its 'device' were two lines apart."""
    out = []
    i, n, fence = 0, len(lines), False
    while i < n:
        ln = lines[i]
        if ln.lstrip().startswith("```"):
            fence = not fence
            i += 1
            continue
        if not ln.strip():
            i += 1
            continue
        j = i
        if fence or ln.lstrip().startswith("|"):
            out.append((i + 1, i + 1, fence))
            i += 1
            continue
        j = i + 1
        while j < n and lines[j].strip() and not lines[j].lstrip().startswith(("- ", "* ", "|", "#", "```", ">"))\
                and not re.match(r"^\s*\d+\.\s", lines[j]):
            j += 1
        out.append((i + 1, j, False))
        i = j
    return out


def needs_pointers(by: Dict[str, List[str]]) -> bool:
    """A spec or guide edit can move the span a declared pointer was written against, in either corpus."""
    return "spec" in by or "guide" in by


def pointer_runs(arch: Path, core: Path) -> List[Tuple[str, List[str], Path]]:
    """The pointers gate from EACH corpus root: each repo keeps its own pointer map over its own documents.

    Run from arch alone, the gate read arch's map and arch's documents; the core's own map (41 pins over 13
    documents, last re-taken 12-03) was read by no gate, and 0.8.4.8 to 0.8.4.20 moved eleven of its
    authorities with every preflight green (found 2026-12-21)."""
    return [("pointers (arch's map, both corpora)", ["pointers", "--namespace-root", str(core), "--gate"], arch),
            ("pointers (core's map, both corpora)", ["pointers", "--namespace-root", str(arch), "--gate"], core)]


TIER0 = ("AGENTS.md", "AGENTS-STANDARD.md", "CLAUDE.md")


def tracking_gates(names: List[str], root: Path) -> List[str]:
    """The tracking gates a change needs, run only where their home exists.

    `guidance` when a file under an indexed directory or a tier-0 file changes: G-8 closed the
    unlisted-file gap on 11-16 with the gate in hand, and by 12-05 68 dated documents were unlisted
    again — red, and outside preflight, so unread. `docket` when `docs/status/` changes and a backlog
    exists: the homes it reads are edited there, and a duplicate or a dead vehicle is caught at the
    commit that makes it (arch `AUDIT-2026-12-05-a-…` T31, §A8)."""
    out = []
    if (root / "docs/status/INDEX.md").is_file() and any(
            n.startswith(("docs/status/", "docs/agents/")) or n in TIER0 for n in names):
        out.append("guidance")
    if (root / "docs/status/BACKLOG.md").is_file() and any(n.startswith("docs/status/") for n in names):
        out.append("docket")
    return out


def run_gate(label: str, args: List[str], cwd: Path, env: Optional[Dict[str, str]] = None) -> int:
    import os
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run([sys.executable, str(CLI), *args], cwd=str(cwd), capture_output=True, text=True, env=e)
    mark = {0: "ok  ", 1: "RED ", 2: "CANNOT LOOK"}.get(r.returncode, "exit %d" % r.returncode)
    print("  %-11s %s" % (mark, label))
    if r.returncode:
        tail = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()][-6:]
        for l in tail:
            print("              | " + l[:200])
    return r.returncode


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="spec preflight", description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--base", help="compare the working tree against this ref (default HEAD)")
    g.add_argument("--commit", help="replay one commit against its parent")
    ap.add_argument("--root", default=".", help="corpus repo root (default .)")
    ap.add_argument("--glossary", help="use this glossary for the glossary gate and coined, instead of the tree's")
    a = ap.parse_args(argv)

    root = Path(a.root).resolve()
    try:
        top = Path(git(root, "rev-parse", "--show-toplevel").strip())
        names, diff = changed(top, a.base, a.commit)
    except subprocess.CalledProcessError as ex:
        print("spec preflight: COULD NOT LOOK — %s" % (ex.stderr or ex).strip())
        return CANNOT_LOOK
    here = top.name
    root = top
    wt = None
    if a.commit:
        # A replay runs every gate on the commit's own files, never on today's.
        wt = Path("/tmp/spec-preflight-%s" % a.commit)
        subprocess.run(["git", "-C", str(top), "worktree", "remove", "--force", str(wt)], capture_output=True)
        try:
            git(top, "worktree", "add", "-q", "--detach", str(wt), a.commit)
        except subprocess.CalledProcessError as ex:
            print("spec preflight: COULD NOT LOOK — %s" % (ex.stderr or ex).strip())
            return CANNOT_LOOK
        root = wt
    try:
        return _run(a, top, root, here, names, diff)
    finally:
        if wt is not None:
            subprocess.run(["git", "-C", str(top), "worktree", "remove", "--force", str(wt)], capture_output=True)


def _run(a, top: Path, root: Path, here: str, names: List[str], diff: str) -> int:
    other = top.parent / ("entity-system-architecture" if here == "entity-core-protocol" else "entity-core-protocol")
    if not other.is_dir():
        print("spec preflight: COULD NOT LOOK — the sibling corpus %s is missing" % other)
        return CANNOT_LOOK
    arch = root if here != "entity-core-protocol" else other
    core = other if here != "entity-core-protocol" else root

    what = ("commit %s against its parent" % a.commit) if a.commit else ("working tree against %s" % (a.base or "HEAD"))
    print("spec preflight — %s, in %s" % (what, here))
    if not names:
        print("  nothing changed.")
        return 0

    declared = set(pins.declared_docs(top) or [])
    by: Dict[str, List[str]] = {}
    for n in names:
        by.setdefault(classify(n, declared), []).append(n)
    print("\nCHANGED")
    for cls in sorted(by):
        # The full path: two READMEs in one class printed as `README.md, README.md`.
        print("  %-12s %d  %s" % (cls, len(by[cls]), ", ".join(by[cls][:4])
                                + (" …" if len(by[cls]) > 4 else "")))

    worst = 0
    print("\nGATES")
    worst = max(worst, run_gate("check (this corpus)", ["check"], root))
    if "spec" in by or "guide" in by:
        worst = max(worst, run_gate("check (%s)" % other.name, ["check"], root, {"SPEC_CORPUS": str(other)}))
    if needs_pointers(by):
        # A declared pointer's authority can live in EITHER corpus, and each corpus keeps its own map: a core fold that
        # moved a span another document restates passed this preflight green (0.8.3.39, 2026-11-27).
        # And the core keeps a map too: see pointer_runs.
        for label, args, cwd in pointer_runs(arch, core):
            worst = max(worst, run_gate(label, args, cwd))
    if "spec" in by:
        since = (a.commit + "^") if a.commit else (a.base or "HEAD")
        worst = max(worst, run_gate("provenance (proposals in %s)" % other.name,
                                    ["provenance", "--since", since, "--root", str(root),
                                     "--proposal-root", str(other)], root))
    # A one-home ledger's rows quote homes; any edit to a spec that has a ledger — a fold, not only a
    # `one-home` commit — must leave every quoted home saying it (`spec homed`, arch B-425 (a)). On the
    # working tree only: a replayed commit's one-home claim is `provenance`'s to check.
    if not a.commit:
        import homed
        ledgered = set()
        for n in names:
            if n.startswith("specs/") and n.endswith(".md") and (root / homed.ledger_rel(n)).is_file():
                ledgered.add(n)
            if n.endswith(".ledger.md"):
                stem = Path(n).name[:-len(".ledger.md")]
                ledgered |= {p.relative_to(root).as_posix() for p in (root / "specs").rglob(stem + ".md")}
        for n in sorted(ledgered):
            worst = max(worst, run_gate("homed --all (%s: every ledger row's home still says it)" % Path(n).stem,
                                        ["homed", str(root / n), "--all"], root))
    props_all = by.get("proposal", []) + by.get("exploration", [])
    if props_all:
        # The changed files themselves, never the corpus scope: that scope's layout is this repo's, and in
        # entity-core-protocol it found no spec and checked nothing (2026-11-25), while gating a whole corpus
        # with no baseline would go red on debt nobody touched. The baseline still applies per file.
        published = [p for p in props_all if (root / p).exists()]
        if published:
            worst = max(worst, run_gate("standards --scope published-narrative (%d changed)" % len(published),
                                        ["standards", "--scope", "published-narrative"]
                                        + [x for p in published for x in ("--root", p)], root))
    # B-545: three app-tier roads in two days let a HELD hash stand in for the right to it (core §6.8). Gated on the
    # changed drafts in admit's scope, so a draft answers the question when it is next written to.
    if props_all and here == "entity-system-architecture":
        import admit
        scope = {q.resolve() for q in admit.in_scope(root)}
        touched = [str(root / p) for p in props_all if (root / p).exists() and (root / p).resolve() in scope]
        if touched:
            worst = max(worst, run_gate("admit --gate (%d app-tier draft(s): possession is never the admission)"
                                        % len(touched), ["admit", "--root", str(root), "--gate"] + touched, root))
    # The design contract (DC-1…DC-20) has bound every core proposal since 2026-11-12 and nothing checked it: `-I`
    # folded a rule no counterparty observes (DC-10) with no grading at all. Gated, on the core proposals this change
    # touches, so a proposal is graded when it is next written to and the untouched ones are not held hostage.
    if here == "entity-core-protocol":
        graded = [p for p in props_all if Path(p).name.startswith("PROPOSAL-") and (root / p).exists()]
        if graded:
            worst = max(worst, run_gate("contract --gate (%d core proposal(s): counterparty and grading)" % len(graded),
                                        ["contract", "--proposal-root", str(root), "--gate"]
                                        + [str(root / p) for p in graded], root))
    for g in tracking_gates(names, root):
        if g == "guidance":
            worst = max(worst, run_gate("guidance --gate (indexes and tier-0 caps)", ["guidance", "--gate"], root))
        else:
            worst = max(worst, run_gate("docket --gate (every open item, one home)",
                                        ["docket", "--proposal-root", str(core), "--gate"], root))
    gloss = Path(a.glossary).resolve() if a.glossary else arch / "glossary" / "GLOSSARY.md"
    if "glossary" in by:
        worst = max(worst, run_gate("glossary --gate", ["glossary", "--glossary", str(gloss), "--landed-root",
                                                        str(core), "--landed-root", str(arch), "--gate"], root))
    for p in by.get("packet", []):
        f = root / p
        if not f.exists():
            continue
        missing = packet_header_missing(f.read_text(encoding="utf-8", errors="replace"))
        print("  %-11s packet header: %s%s" % ("RED " if missing else "ok  ", Path(p).name[:70],
                                               (" — missing " + ", ".join(missing)) if missing else ""))
        if missing:
            worst = max(worst, 1)
    since_ref = (a.commit + "^") if a.commit else (a.base or "HEAD")
    for p in by.get("guide", []):
        if not p.endswith(".md"):
            continue
        f = root / p
        new = f.read_text(encoding="utf-8", errors="replace") if f.exists() else None
        try:
            old = git(top, "show", "%s:%s" % (since_ref, p))
        except subprocess.CalledProcessError:
            old = None
        why = guide_version_finding(old, new)
        print("  %-11s guide version: %s%s" % ("RED " if why else "ok  ", Path(p).name[:70],
                                               (" — " + why) if why else ""))
        if why:
            worst = max(worst, 1)
    moved: List[str] = []
    if (root / "CHANGELOG.md").is_file():
        for p in by.get("spec", []):
            if not p.endswith(".md"):
                continue
            f = root / p
            new = f.read_text(encoding="utf-8", errors="replace") if f.exists() else None
            try:
                old = git(top, "show", "%s:%s" % (since_ref, p))
            except subprocess.CalledProcessError:
                old = None
            why = changelog_finding(old, new, "CHANGELOG.md" in names)
            if why:
                print("  %-11s changelog: %s — %s" % ("RED ", Path(p).name[:70], why))
                worst = max(worst, 1)
            if version_moved(old, new):
                moved.append(Path(p).stem)
    if moved and here == "entity-system-architecture":
        import json
        r = subprocess.run([sys.executable, str(CLI), "roster", "--json"], cwd=str(root),
                           capture_output=True, text=True)
        try:
            findings = json.loads(r.stdout).get("findings", {})
        except ValueError:
            print("  %-11s roster: could not look (%s)" % ("RED ", (r.stderr or "no output").strip()[:120]))
            worst = max(worst, CANNOT_LOOK)
            findings = None
        for stem in moved if findings is not None else []:
            drift = roster_drift_for(findings, stem)
            print("  %-11s roster: %s%s" % ("RED " if drift else "ok  ", stem,
                                            (" — " + "; ".join(drift)) if drift else ", every copy says its version"))
            if drift:
                worst = max(worst, 1)
    for p in by.get("unclassified", []):
        print("  FLAG        unclassified path: %s — say which class it belongs to" % p)

    print("\nNEW RULES and NEW FIELDS — question 8 for each: what operation, parameter and grant does it rest on,"
          " and which layer owns each term? (review, not gated)")
    added = added_line_numbers(diff)
    n_shown = 0
    for path in sorted(added):
        if classify(path) not in ("spec", "guide", "proposal") or path.endswith("INDEX.md"):
            continue
        f = root / path
        if not f.exists() or not added[path]:
            continue
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        for first, last, code in blocks(lines):
            if not added[path] & set(range(first, last + 1)):
                continue
            text = " ".join(l.strip() for l in lines[first - 1:last])
            if code:
                m = _FIELD.match(lines[first - 1])
                if not m:
                    continue
                kind = "field"
            elif NORMATIVE.search(text):
                kind = "rule "
            else:
                continue
            n_shown += 1
            print("  %s %s:%d  %s" % (kind, Path(path).name[:50], first, text[:240]))
    if not n_shown:
        print("  none added.")

    props = [p for p in by.get("proposal", []) + by.get("exploration", []) if (root / p).exists()]
    core_props = [p for p in props if here == "entity-core-protocol" and Path(p).name.startswith("PROPOSAL-")]
    if core_props:
        # Advisory by the operator's choice. Ruled 2026-12-14: a model run comes generally before the fold, as
        # context and budget allow, and always for authority and grant rules (arch's fold checklist §4). Context
        # is a judgment, so this never moves `worst`.
        print("\nSECURITY MODEL — a core proposal touching a §1.12 row says what a model found (advisory, not gated)")
        r = subprocess.run([sys.executable, str(CLI), "secmodel", "--proposal-root", str(core)]
                           + [str(root / p) for p in core_props], cwd=str(root), capture_output=True, text=True)
        shown = [l for l in r.stdout.splitlines()[1:] if l.strip() and not l.startswith(("a **Model", "reader mode"))]
        print("\n".join("  " + l for l in shown) if shown else "  none touched.")
    if props:
        print("\nNEW TERMS (coined) — review, not gated")
        for p in props:
            r = subprocess.run([sys.executable, str(CLI), "coined", p, "--landed-root", str(core),
                                "--landed-root", str(arch), "--glossary", str(gloss), "--owed"],
                               cwd=str(root), capture_output=True, text=True)
            lines = [t for t in r.stdout.split("\n") if t.strip()]
            redef = [t[len("REDEFINES "):] for t in lines if t.startswith("REDEFINES ")]
            terms = [t for t in lines if not t.startswith("REDEFINES ")]
            print("  %-60s %d: %s" % (Path(p).name[:60], len(terms), ", ".join(terms[:12])
                                      + (" …" if len(terms) > 12 else "")))
            # A declared term the landed text already uses: few, and each one is either a
            # landed word declared needlessly or a new sense for an existing word (12-19).
            if redef:
                print("  %-60s REDEFINES a landed word: %s" % ("", ", ".join(redef)))

    print("\n%s" % {0: "preflight: green.", 1: "preflight: RED — a gate above failed.",
                     2: "preflight: COULD NOT LOOK — a gate above checked nothing."}[min(worst, 2)])
    return min(worst, 2)


if __name__ == "__main__":
    sys.exit(main())
