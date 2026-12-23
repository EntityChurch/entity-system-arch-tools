#!/usr/bin/env python3
"""admit — does an app-tier draft let possession of a hash stand in for the right to it?

    spec admit                         # reader: every in-scope draft under --root
    spec admit --gate                  # 0 clean · 1 a held-admits finding · 2 could-not-look
    spec admit FILE.md [FILE.md …]     # just these files (preflight passes the changed ones)
    spec admit --owed                  # the no-road worklist, one sentence per line
    spec admit --json

WHY THIS EXISTS

Core §6.8 already says it: *a hash the request names is authority to nothing.* The app-tier drafts broke it three
times in two days (arch B-545), each time the same way: a hash one party wrote was fetched, bound or skipped under
another party's authority, and what decided it was that the hash was HELD.

1. RUNNER 16.1 fetched a bound mount's bundle *"by content from any holder"*: a caller binds the hash of a bundle the
   host holds for someone else and reads it from the run's outputs (a confused deputy).
2. The download draft's update *"fetches the new release's closure, minus what is held"*: skipping what the store holds
   tells the source what the device holds (a confirmation oracle).
3. A rebuild's plan named the hash of a person's private file and the step fetched it from the person's own store.

Each was ruled; the rule was already landed. **So the ratchet's move was an enforcement point, not a rule** — the
question *"who named this hash, and could they read it?"* asked of every fetch a draft describes. This is it.

WHAT IT CHECKS

A draft is in scope when it is an active proposal under `applications/`, or any active proposal whose `**Tier:**`
line names the applications tier, extra extensions, a bridge or the host kind. Derived from the header, never a list.

Text is cut into blocks (a paragraph, a list item, a table row; code fences skipped) and blocks into sentences.
Quoted text (`"…"`) is removed first: a draft quoting the defect it corrects is not committing it.

- **`held-admits`** (gated) — a sentence that fetches, skips or obtains something **on the condition that it is
  held**: *from any holder*, *minus what is held*, *skips what is held*, *fetch only nodes not held*, *from the
  person's store*. Cleared when the same sentence names an admission road (*supplied*, *can read*, *caller's input*,
  *the release's road*, *obtained by*, core §6.8, P-13, WORKLOAD §4.2), or is the hazard described rather than
  committed (*never*, *oracle*, *discloses*, *tells the …*), or when its block carries a correction pointer
  (*Corrected by …*) or an explicit disposition, an `*Admission:* …` sentence saying what admits it or that it is open.
- **`no-road`** (advisory, never gated) — a sentence that fetches, skips or obtains by hash or by content, or binds a
  hash, in a block that names no admission road. **Measured at roughly one in three worth reading** on the corpus of
  2026-12-11 (99 hits in 39 drafts): most are a fetch by a hash the reader was handed and checks, which is fine. So it
  is a worklist for a review of a draft, never a verdict.

WHAT IT DOES NOT DECIDE

Whether the road a sentence names is the right one. A named road is evidence the question was ASKED, never that the
answer is correct. And a block with no possession wording can still commit the defect in other words: this catches
the shape the three incidents had, and nothing it has not seen.

EXIT CODES

0 — looked, no held-admits finding (or reader mode). 1 — a held-admits finding, with --gate. 2 — could not look: no
in-scope draft found, or a named file is missing. A 2 scanned nothing and is never a pass.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

CLEAN, VIOLATIONS, CANNOT_LOOK = 0, 1, 2

ACTIVE = Path("docs") / "proposals" / "active"
APP_DIR = ACTIVE / "applications"

TIER = re.compile(r"^\*\*Tier:\*\*(.*)$", re.M)
TIER_IN = re.compile(r"extra extension|application|bridge|host kind", re.I)

ACT = re.compile(r"\b(?:fetch(?:es|ed|ing)?|skip(?:s|ped|ping)?|obtain(?:s|ed|ing)?)\b"
                 r"|\bbinds? (?:the |a |its )?hash|\bbound (?:mount|bundle|hash)", re.I)
OBJ = re.compile(r"\b(?:hash(?:es)?|by content|bundle names?|bundles?|closure|nodes?|chunks?|held|holders?|store)\b",
                 re.I)
# Possession as the condition of the act. Each alternative is one of the incidents' shapes.
HELD = re.compile(
    r"from any holder"
    r"|(?:minus|except|skip(?:s|ped|ping)?) what (?:is|it|the device|the host|the store|the reader) (?:already )?(?:held|holds)"
    r"|skip(?:s|ped|ping)?\b[^.;]{0,80}\b(?:is |are |already )held\b"
    r"|(?:already )?(?:held|in the [\w' ]{0,20}store)\b[^.;]{0,60}\bskip(?:s|ped)?\b"
    r"|\bonly [^.;]{0,40}\bnot held\b"
    r"|from (?:the person'?s|its|the device'?s|the host'?s) (?:own )?store", re.I)
ROAD = re.compile(r"supplied|can (?:already )?read|could (?:already )?read|readable|caller'?s input"
                  r"|release'?s road|obtained by|§\s?6\.8|\bP-13\b|WORKLOAD §4\.2|admitted only|admits only"
                  r"|admits? nothing", re.I)
DESCRIBED = re.compile(r"\bnever\b|not an admission|oracle|disclos|tells the|confirmation", re.I)
CLEARED = re.compile(r"Corrected by|\*Admission:\*", re.I)
QUOTE = re.compile(r"\*?\"[^\"]*\"\*?|“[^”]*”")
SENTENCE = re.compile(r"(?<=[.;:])\s+")
NEW_BLOCK = re.compile(r"^\s*(?:[-*] |\| |\d+\.\s|>)")


def in_scope(root: Path) -> List[Path]:
    out: List[Path] = []
    if (root / APP_DIR).is_dir():
        out.extend(sorted((root / APP_DIR).glob("PROPOSAL-*.md")))
    active = root / ACTIVE
    if active.is_dir():
        for p in sorted(active.rglob("PROPOSAL-*.md")):
            if p in out:
                continue
            m = TIER.search(p.read_text(encoding="utf-8", errors="replace"))
            if m and TIER_IN.search(m.group(1)):
                out.append(p)
    return out


def blocks(text: str) -> Iterator[Tuple[int, str]]:
    """(first line, joined text) for each paragraph, list item or table row; code fences skipped."""
    cur: List[str] = []
    start = 0
    fence = False
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("```"):
            fence = not fence
            if cur:
                yield start, " ".join(cur)
                cur = []
            continue
        if fence:
            continue
        if (not s or line.startswith("#") or NEW_BLOCK.match(line)) and cur:
            yield start, " ".join(cur)
            cur = []
        if s and not line.startswith("#"):
            if not cur:
                start = i
            cur.append(s)
    if cur:
        yield start, " ".join(cur)


def judge(text: str) -> List[Dict]:
    found: List[Dict] = []
    for ln, block in blocks(text):
        bare = QUOTE.sub(" ", block)
        cleared = bool(CLEARED.search(block))
        road_in_block = bool(ROAD.search(bare))
        for s in SENTENCE.split(bare):
            if not (ACT.search(s) and OBJ.search(s)):
                continue
            if HELD.search(s) and not ROAD.search(s) and not DESCRIBED.search(s) and not cleared:
                found.append({"line": ln, "rule": "held-admits", "text": s.strip()})
            elif not road_in_block and not cleared and not DESCRIBED.search(s):
                found.append({"line": ln, "rule": "no-road", "text": s.strip()})
    return found


def scan(root: Path, files: List[Path]) -> Tuple[int, dict]:
    if files:
        missing = [str(f) for f in files if not f.is_file()]
        if missing:
            return CANNOT_LOOK, {"error": "no such file: " + ", ".join(missing)}
        docs = files
    else:
        docs = in_scope(root)
        if not docs:
            return CANNOT_LOOK, {"error": "no in-scope draft under %s (an applications/ proposal, or a **Tier:** "
                                          "naming applications, extra extensions, a bridge or the host kind)"
                                          % (root / ACTIVE)}
    results = []
    for p in docs:
        try:
            rel = str(p.resolve().relative_to(root.resolve()))
        except ValueError:
            rel = str(p)
        results.append({"doc": rel, "findings": judge(p.read_text(encoding="utf-8", errors="replace"))})
    held = sum(1 for r in results for f in r["findings"] if f["rule"] == "held-admits")
    noroad = sum(1 for r in results for f in r["findings"] if f["rule"] == "no-road")
    res = {"root": str(root), "scanned": len(results), "held_admits": held, "no_road": noroad, "documents": results}
    return (VIOLATIONS if held else CLEAN), res


def report(res: dict, gate: bool, owed: bool) -> None:
    if "error" in res:
        print("admit: COULD NOT LOOK — " + res["error"])
        return
    if owed:
        for r in res["documents"]:
            for f in r["findings"]:
                if f["rule"] == "no-road":
                    print("%s:%d\t%s" % (r["doc"], f["line"], f["text"][:200]))
        return
    for r in res["documents"]:
        for f in r["findings"]:
            if f["rule"] == "held-admits":
                print("  ERROR  held-admits  %s:%d\n         %s" % (r["doc"], f["line"], f["text"][:220]))
    print()
    for r in res["documents"]:
        n = sum(1 for f in r["findings"] if f["rule"] == "no-road")
        if n:
            print("  %3d no-road  %s" % (n, r["doc"][:110]))
    print("\n%d draft(s) scanned · %d held-admits · %d no-road (advisory; --owed lists them)"
          % (res["scanned"], res["held_admits"], res["no_road"]))
    print("a road named is evidence the question was ASKED — who named this hash, and could they read it? — "
          "never that the answer is right.")
    if not gate:
        print("reader mode — exits 0. Run with --gate to enforce held-admits.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="spec admit", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("files", nargs="*", type=Path, help="drafts to check (default: every in-scope draft)")
    ap.add_argument("--root", type=Path, default=None, help="corpus root (default: --corpus / $SPEC_CORPUS / cwd)")
    ap.add_argument("--gate", action="store_true", help="exit 1 on a held-admits finding")
    ap.add_argument("--owed", action="store_true", help="print the no-road worklist only")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    a = ap.parse_args(argv)
    root = a.root
    if root is None:
        try:
            import config as _config
            root = _config.corpus_root()
        except Exception:  # noqa: BLE001
            root = Path.cwd()
    root = Path(root)
    code, res = scan(root, list(a.files))
    if a.json and code != CANNOT_LOOK:
        print(json.dumps(res, indent=1))
    else:
        report(res, a.gate, a.owed)
    if code == CANNOT_LOOK:
        return CANNOT_LOOK
    return code if a.gate else CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
