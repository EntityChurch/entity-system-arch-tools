#!/usr/bin/env python3
"""guidance — is the agent-facing working tree navigable, and inside its caps?

    spec guidance                  # reader, exits 0
    spec guidance --gate           # 0 clean · 1 findings · 2 could-not-look
    spec guidance --owed           # one path per line, the findings
    spec guidance --json

TWO CHECKS, AND THEY ARE THE SAME QUESTION AT TWO SCALES

**① The tier-0 byte caps** — see below.

**② An INDEX enumerates its directory.** `AGENTS-STANDARD.md` requires a breadcrumb
index for an archive and a declared, indexed home for memory; several directories
here carry one. **An index that has stopped listing what is beside it is worse
than no index**, because a reader who finds one stops looking — which is the same
failure the caps have, one scale up: the document is present and the content is
unreachable.

Measured on introduction, 2026-09-27: `docs/status/` held **120 files and no
index at all**, and the session that found it had opened by hunting for the newest
handoff with `ls -t` — which reads **mtime, a property of the checkout and not of
the document**, so a clone or a restore reorders it silently. The archive next
door had 86 files and an index; the live directory was the one nobody could
navigate.

WHY THIS EXISTS, AND IT IS THE PLAINEST CASE IN THE TOOLKIT

`AGENTS-STANDARD.md` states the rule itself: *"Keep both small — `AGENTS.md`
<= 30 KiB, this file <= 24 KiB, measured in bytes, not lines. Each cap governs
its own file on disk, not the sum an agent loads — the binding constraint is a
loader that reads `AGENTS.md` alone and truncates above 32 KiB."*

**Measured 2026-09-27 in the architecture tree: `AGENTS.md` was 138,626 bytes.
4.5x the cap.** It crossed 30,720 on 2026-08-17 and **136 of the 156 commits
since had been over it.** Nothing measured it, so nothing said so.

⭐ **The cost is not untidiness — it is that the cap has a mechanism behind it.**
Simulating the truncation at 32 KiB showed **20 of 26 top-level sections past the
cut**: every gate invocation, the search path, *"spec text is not our log"*,
*"verify build state before you assert it"*, the boundaries list, and — last in
the file and therefore first to go — the section named **FOREGROUND**, whose own
text says to internalize it *before touching any spec*. **The process commentary
survived and the operating instructions did not.**

⛔ **AND THE REASON A CHECK IS THE RIGHT REMEDY RATHER THAN A RESOLUTION.** That
file had already been cut once, deliberately, to 62,763 bytes — *still twice the
cap* — and **more than doubled back inside the following arc.** Every incident
record in that repo ends by adding a paragraph to the very file whose size is the
defect, which is the promotion ladder's own finding: **a remedy written as an
intention is not an enforcement point.** So the split ships with this.

WHAT IT DELIBERATELY DOES NOT DO

* **It does not judge CONTENT.** Whether a paragraph belongs in tier 0 or tier 3
  is a judgement about what an agent needs in context every session, and no
  byte count can make it. This answers *"is the file inside the cap the standard
  set"* and nothing else.
* **It does not read the caps from the standard's prose.** They are constants
  here, and the standard is the authority — if it changes a number, this file is
  wrong until somebody updates it. That is stated rather than hidden, because a
  parser guessing at a number inside a sentence is a worse failure than a
  constant somebody has to maintain: it would go quiet on a reworded sentence
  and print clean while doing it.
* **A file that does not exist is COULD-NOT-LOOK, never a pass.** An absent
  `AGENTS.md` is not a small one. Every seat in this ecosystem is told to keep
  one, so its absence is the strongest possible finding and the easiest to
  mis-score as zero.

THE WARN BAND, AND WHY IT IS 90%

Over the cap is an ERROR and gates. **Between 90% and the cap is a WARNING that
never gates** — the signal an author needs is *"you are nearly out of room"*
while there is still room to act, and a gate that only fires after the fact
teaches the next author to cut in a panic. 90% of 30 KiB is about 3 KiB of
headroom, which is roughly one section.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CLEAN, VIOLATIONS, CANNOT_LOOK = 0, 1, 2

# The caps `AGENTS-STANDARD.md` sets, in BYTES. KiB, not KB — the standard says
# KiB and says "measured in bytes, not lines", so 30 * 1024 and 24 * 1024.
#
# ⚠ These are constants and the standard is the authority. See the docstring:
# parsing them out of its prose would go quiet on a reworded sentence and print
# clean, which is strictly worse than a number somebody has to maintain.
CAPS: Dict[str, int] = {
    "AGENTS.md": 30 * 1024,
    "AGENTS-STANDARD.md": 24 * 1024,
}

# Fraction of a cap above which a file WARNS. Never gates — see the docstring.
WARN_AT = 0.90

# Directories that keep an `INDEX.md` enumerating their contents, and are
# expected to stay complete. **Named, not discovered**: a directory acquires an
# index because somebody decided it needed one, and globbing for `INDEX.md`
# would silently adopt every future one — including `docs/proposals/INDEX.md`,
# which is a STATE ledger rather than a file enumeration and is `spec ledger`'s
# job. Two gates claiming one document is how a rule ends up half-enforced from
# both ends.
INDEXED_DIRS: Tuple[str, ...] = (
    "docs/status",
    "docs/agents",
)

# ⛔ WHAT WAS TAKEN OUT OF THAT LIST ON ITS FIRST RUN, AND WHY IT MATTERS MORE
# THAN WHAT IS IN IT `[2026-09-27]`
#
# `docs/archive/status` and `docs/archive/outbox` were in it, and the first run
# reported **84 missing entries** against the archive. That was a category error
# on this gate's part, not a backlog.
#
# **An archive `INDEX.md` is a RETENTION RECORD, not a file enumeration**, and
# the live one is a good document precisely because it is: it states the
# criterion each archival pass was run under — *a dated document is archived when
# its cycle is closed by a later document and no living board still routes work
# through it* — with the per-pass counts, the computation behind the second
# clause, and two recorded corrections to it. Requiring it to list 85 filenames
# would have replaced that with a directory listing.
#
# ⇒ **The axis is not "is there an index", it is "is this index an ENUMERATION".**
# A gate that cannot tell those apart files confident findings against the better
# document. Same shape as `pointers --floor`: whether a row RESTATES a rule or IS
# its sole statement is decided by opening it, which is why that reader never
# gates either.
#
# ⭐ And the archive index answered a question this session had just declared
# unanswerable — it had the retention criterion, stated and computed, while the
# session was calling it "a judgement per document, not a measurement". `L7`.

# A document that declares an internal index of its OWN sections, and the id
# prefix that index lives under. **`{document: index-id-prefix}`.**
#
# Same rule as the directory check, one layer in: the reconciled ledger's board
# opened with *"Read this first and nothing else … THIS BOARD IS THE INDEX"* and
# *"~70 dated sections"*. Measured 2026-09-27: **123 sections, 31 of them cited
# by the board.** Two false claims in one sentence, and the second is the one
# that costs — **a reader who does exactly what the document says missed 92
# sections.**
#
# ⭐ This is also why that file was not SPLIT. Splitting 1.1 MB was on the plan
# and the `AP-24` test retired it: **no mechanism fails because a file is large**,
# and that one is progressively disclosed by design. **A mechanism does fail when
# the index is 25% complete**, so the index is what a check can be built on.
INDEXED_DOCS: Dict[str, str] = {
    "docs/COHORT-OPEN-ITEMS.md": "§0.0",
}

# `## §0ck TITLE` — a top-level section carrying a `§` id.
_SECTION_RE = re.compile(r"^## (§[0-9a-z.]+)(?=\s)", re.M)

# An index entry is a backticked filename.
_ENTRY_RE = re.compile(r"`([A-Za-z0-9][A-Za-z0-9._-]*\.md)`")

# ⛔ THERE IS NO `index-dangling` RULE, AND THAT IS A DECISION `[2026-09-27]`
#
# The first cut reported an entry naming a file that is not there. Every one of
# those findings was FALSE: an index legitimately backticks documents it is not
# listing — `AGENTS.md`, a sibling directory's file, a superseded name kept so an
# old citation resolves — and a bare filename in prose is not a claim that the
# file is in this directory.
#
# **Keeping only `index-incomplete` is also the right asymmetry on the merits.**
# A file the index does not list is invisible to every reader who trusts the
# index, which is the entire failure mode. A dangling entry is visible the moment
# somebody follows it. **For a gate, a false accusation against correct text is
# the expensive direction** — the opposite of the rule for a reader, where
# under-reporting costs the fix.




def doc_index_rows(root: Path) -> List[dict]:
    """For each `INDEXED_DOCS` entry: sections the in-document index omits.

    The index region runs from the top of the file to the first section whose id
    is NOT under the index prefix — which is how these documents are actually
    laid out, and is checkable rather than declared.

    **A section is "indexed" if its id appears anywhere in that region.** Not
    "in a table row": the board legitimately cites a section mid-sentence, and
    requiring a row would file findings against correct prose.
    """
    rows: List[dict] = []
    for rel, prefix in sorted(INDEXED_DOCS.items()):
        f = root / rel
        if not f.is_file():
            continue
        lines = f.read_text(encoding="utf-8", errors="ignore").split("\n")
        ids = []
        first_body = len(lines)
        for i, ln in enumerate(lines):
            m = _SECTION_RE.match(ln)
            if not m:
                continue
            sid = m.group(1)
            if sid.startswith(prefix):
                continue
            ids.append(sid)
            first_body = min(first_body, i)
        region = "\n".join(lines[:first_body])
        missing = [s for s in ids if s not in region]
        rows.append({
            "doc": rel,
            "sections": len(ids),
            "indexed": len(ids) - len(missing),
            "missing": missing,
            "level": "error" if missing else "ok",
        })
    return rows

def index_rows(root: Path) -> Tuple[List[dict], List[str]]:
    """For each named indexed directory: what the INDEX lists vs what is there.

    **One finding: `index-incomplete`** — a file beside the index that the index
    does not list. The reader who trusts the index never learns it exists, which
    is the whole failure mode. There is deliberately no dangling rule; see the
    `_ENTRY_RE` block.

    **A directory with no index is REPORTED, never scored.** Most directories
    legitimately have none, and an archive's index is a retention record rather
    than an enumeration — see `INDEXED_DIRS`. This check is about an index that
    has stopped being true, not about mandating one.
    """
    rows: List[dict] = []
    absent: List[str] = []
    for d in INDEXED_DIRS:
        base = root / d
        if not base.is_dir():
            continue
        idx = base / "INDEX.md"
        if not idx.is_file():
            absent.append(d)
            continue
        listed = set(_ENTRY_RE.findall(idx.read_text(encoding="utf-8",
                                                     errors="ignore")))
        # The index never lists itself.
        present = {p.name for p in base.glob("*.md")} - {"INDEX.md"}
        listed.discard("INDEX.md")
        missing = sorted(present - listed)
        rows.append({
            "dir": d,
            "files": len(present),
            "listed": len(listed & present),
            "missing": missing,
            "level": "error" if missing else "ok",
        })
    return rows, absent

def measure(root: Path) -> Tuple[int, dict]:
    """Byte size of each tier-0 file against its cap."""
    root = root.resolve()
    rows: List[dict] = []
    missing: List[str] = []

    for name, cap in sorted(CAPS.items()):
        f = root / name
        if not f.is_file():
            missing.append(name)
            continue
        # `stat`, not `len(read_text())`. The cap is a property of the file on
        # disk, and decoding then re-measuring a str counts CODE POINTS — which
        # for this corpus is a real gap, not a pedantic one: it is dense with
        # multi-byte characters (⛔ ⭐ ⚠ — §), and a code-point count of the
        # 2026-09-27 file reads about 8% under its true byte size. That is the
        # wrong direction for a cap check.
        size = f.stat().st_size
        pct = size / cap
        if size > cap:
            level = "error"
        elif pct >= WARN_AT:
            level = "warn"
        else:
            level = "ok"
        rows.append({
            "file": name,
            "bytes": size,
            "cap": cap,
            "pct": round(100 * pct, 1),
            "over": max(0, size - cap),
            "headroom": max(0, cap - size),
            "level": level,
        })

    if missing and not rows:
        return CANNOT_LOOK, {
            "error": "none of %s exist under %s — an absent tier-0 file is not a "
                     "small one, and every seat in this ecosystem is told to keep "
                     "one. Pass --root if the corpus is elsewhere"
                     % (", ".join(sorted(CAPS)), root)}

    idx_rows, idx_absent = index_rows(root)
    doc_rows = doc_index_rows(root)

    res = {
        "root": str(root),
        "rows": rows,
        "indexes": idx_rows,
        "index_absent": idx_absent,
        "doc_indexes": doc_rows,
        # Reported, never silently treated as a pass. `AGENTS-STANDARD.md` is
        # injected in some repos rather than committed, so its absence is a
        # legitimate state for a seat — but it is stated, not assumed.
        "absent": sorted(missing),
        "errors": [r for r in rows if r["level"] == "error"],
        "warns": [r for r in rows if r["level"] == "warn"],
        "index_errors": [r for r in idx_rows if r["level"] == "error"],
        "doc_index_errors": [r for r in doc_rows if r["level"] == "error"],
    }
    bad = (bool(res["errors"]) or bool(res["index_errors"])
           or bool(res["doc_index_errors"]))
    return (VIOLATIONS if bad else CLEAN), res


def report(res: dict, gate: bool, owed: bool) -> None:
    if "error" in res:
        print("could not look: %s" % res["error"], file=sys.stderr)
        return
    if owed:
        for r in res["errors"]:
            print(r["file"])
        for r in res.get("index_errors", []):
            for n in r["missing"]:
                print("%s/%s" % (r["dir"], n))
        return

    for r in res["rows"]:
        mark = {"error": "ERROR ", "warn": "WARN  ", "ok": "ok    "}[r["level"]]
        tail = ("over cap by %d" % r["over"]) if r["over"] else \
               ("headroom %d" % r["headroom"])
        print("  %s %-22s %7d / %6d bytes  %5.1f%%  %s"
              % (mark, r["file"], r["bytes"], r["cap"], r["pct"], tail))

    for name in res["absent"]:
        print("  absent %-21s not in this tree — REPORTED, not scored. Some "
              "repos have this file injected rather than committed." % name)

    for r in res.get("indexes", []):
        mark = "ERROR " if r["level"] == "error" else "ok    "
        tail = ("%d file(s) NOT listed" % len(r["missing"])) if r["missing"] \
               else "complete"
        print("  %s %-22s %4d file(s), %4d indexed  —  %s"
              % (mark, r["dir"] + "/INDEX.md", r["files"], r["listed"], tail))
        for n in r["missing"][:8]:
            print("           unlisted: %s" % n)
        if len(r["missing"]) > 8:
            print("           ... +%d more (--owed for all)"
                  % (len(r["missing"]) - 8))
    for r in res.get("doc_indexes", []):
        mark = "ERROR " if r["level"] == "error" else "ok    "
        tail = ("%d section(s) NOT indexed" % len(r["missing"])) if r["missing"] \
               else "complete"
        print("  %s %-22s %4d section(s), %4d indexed  —  %s"
              % (mark, r["doc"], r["sections"], r["indexed"], tail))
        for s in r["missing"][:8]:
            print("           unindexed: %s" % s)
        if len(r["missing"]) > 8:
            print("           ... +%d more" % (len(r["missing"]) - 8))
    for d in res.get("index_absent", []):
        print("  absent %-22s no INDEX.md — REPORTED, never scored: most "
              "directories legitimately have none." % d)

    if res.get("index_errors"):
        print("\n⛔ %d INDEX(es) have stopped listing what is beside them. A file "
              "the index omits is invisible to every reader who trusts it — which "
              "is why an index that is wrong is worse than none."
              % len(res["index_errors"]))

    if res["errors"]:
        print("\n⛔ %d tier-0 file(s) OVER CAP. `AGENTS-STANDARD.md` sets these, "
              "and the binding constraint is a loader that reads AGENTS.md alone "
              "and truncates above 32 KiB — so the sections at the END of the "
              "file are the ones that stop being read."
              % len(res["errors"]))
        print("The fix is to MOVE content to a tier-3 document and leave a "
              "trigger pointer, not to trim adjectives. A partial cut is the "
              "move that has already failed here: this file was cut to 62,763 "
              "bytes once — still twice the cap — and more than doubled back "
              "inside a month.")
    elif res["warns"]:
        print("\n⚠ %d file(s) above %d%% of cap. A warning, never a gate: the "
              "signal is useful while there is still room to act."
              % (len(res["warns"]), int(WARN_AT * 100)))
    else:
        print("\n✓ every tier-0 file is inside its cap.")

    print("this measures SIZE. Whether a paragraph belongs in tier 0 is a "
          "judgement no byte count can make.")
    if not gate:
        print("reader mode — exits 0. Run with --gate to enforce.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=None,
                    help="corpus root (default: --corpus / $SPEC_CORPUS / cwd)")
    ap.add_argument("--gate", action="store_true",
                    help="exit non-zero when a file is over cap")
    ap.add_argument("--owed", action="store_true",
                    help="print only the files over cap, one per line")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)

    root = args.root
    if root is None:
        try:
            import config as _config
            root = _config.corpus_root()
        except Exception:  # noqa: BLE001
            root = Path.cwd()

    code, res = measure(Path(root))
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        report(res, args.gate, args.owed)
    if code == CANNOT_LOOK:
        return CANNOT_LOOK
    return code if args.gate else CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
