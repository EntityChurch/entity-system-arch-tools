#!/usr/bin/env python3
"""spec scenarios — has an authority proposal been walked through the standing scenario set?

    spec scenarios PROPOSAL.md --set ../entity-system-architecture/docs/agents/AUTHORITY-SCENARIOS.md
    spec scenarios --all ../entity-core-protocol/docs/proposals/active --set …   # every proposal under a root
    spec scenarios … --gate        # 0 clean · 1 unwalked scenarios · 2 could-not-look
    spec scenarios … --owed        # PROPOSAL<TAB>id, one per line
    spec scenarios … --json

WHY THIS EXISTS

The authority arc of 2026-11-10…13 ran seven core drafts in four days. Each round's
defect was a scenario somebody happened to think of — a two-peer handler, a delegated
administrator, a synced role record — and the next draft was attacked only on the
scenarios its author remembered. The review that ruled a standing set of step tables
was owed (11-12, §15.5 item 3) left it as prose, and it was never built. When the set
was finally written, its first walk found a hole in the draft that four seats had just
reviewed (the delegated administrator could not be constructed).

A scenario nobody walked reads identically to one that passed. So the walk is a
section of the proposal, with one row per scenario id, and this gate checks the ids.

WHAT IT CHECKS

The *set* is a markdown file whose scenarios are headings `### S<n> — <title>`. A
heading whose title contains `*retired*` is not owed.

A proposal is *in scope* when it declares a line `**Scenario set:** <anything>`, or
when its `**Layer:**` line names the core and one of its authority sections
(§3.6, §4.4, §5.x, §6.2, §6.8, §6.9a). An extension's own §5.1 is not the core's. An out-of-scope proposal is reported as such,
never silently passed.

An in-scope proposal must have a heading containing `Scenario walk`. Under it, until
the next heading of the same or higher level, every live scenario id must appear at
the start of a table row (`| S7 |` or `| **S7** |`) whose row also carries a verdict
word: `holds`, `fails`, `cost` or `untouched`. A missing id, a row with no verdict, and
an id the set does not have are each a finding.

EXIT CODES

0 — looked, every in-scope proposal walked every live scenario. 1 — findings (with
--gate). 2 — could not look: the set is missing or holds no scenarios, a proposal
is missing, or --all found no proposals. A 2 scanned nothing and is never a pass.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CANNOT_LOOK = 2
CLOSED_DIRS = {"declined", "implemented", "banked", "superseded"}

_SET_HEADING = re.compile(r"^###\s+(S\d+)\s+[—-]\s+(.*)$", re.M)
_SCOPE_LINE = re.compile(r"^\*\*Scenario set:\*\*", re.M)
_LAYER_LINE = re.compile(r"^\*\*Layer:\*\*(.*)$", re.M)
_AUTH_SECTIONS = re.compile(r"§\s?(3\.6|4\.4|5(\.\d+)?\b|6\.2|6\.8|6\.9a)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$", re.M)
_ROW_ID = re.compile(r"^\|\s*\**\s*(S\d+)\s*\**\s*\|", re.M)
_VERDICT = re.compile(r"\b(holds|fails|cost|untouched)\b", re.I)


def load_set(path: Path) -> Optional[List[str]]:
    if not path.is_file():
        return None
    ids = []
    for m in _SET_HEADING.finditer(path.read_text(encoding="utf-8")):
        if "*retired*" not in m.group(2):
            ids.append(m.group(1))
    return ids


def in_scope(text: str) -> bool:
    if _SCOPE_LINE.search(text):
        return True
    m = _LAYER_LINE.search(text)
    if not m:
        return False
    layer = m.group(1)
    # an extension's own §5.1 is not the core's §5: the core must be named on the line
    return bool(re.search(r"\bcore\b", layer, re.I) and _AUTH_SECTIONS.search(layer))


def walk_section(text: str) -> Optional[str]:
    heads = list(_HEADING.finditer(text))
    for i, h in enumerate(heads):
        if "scenario walk" in h.group(2).lower():
            level = len(h.group(1))
            end = len(text)
            for nxt in heads[i + 1:]:
                if len(nxt.group(1)) <= level:
                    end = nxt.start()
                    break
            return text[h.end():end]
    return None


def check(prop: Path, ids: List[str]) -> Dict:
    text = prop.read_text(encoding="utf-8")
    res = {"proposal": str(prop), "in_scope": in_scope(text), "findings": []}
    if not res["in_scope"]:
        return res
    sec = walk_section(text)
    if sec is None:
        res["findings"].append({"id": "*", "why": "no 'Scenario walk' section"})
        return res
    rows: Dict[str, str] = {}
    for line in sec.splitlines():
        m = _ROW_ID.match(line)
        if m:
            rows.setdefault(m.group(1), line)
    for sid in ids:
        if sid not in rows:
            res["findings"].append({"id": sid, "why": "not walked"})
        elif not _VERDICT.search(rows[sid].split("|", 2)[-1]):
            res["findings"].append({"id": sid, "why": "row has no verdict (holds/fails/cost/untouched)"})
    for sid in rows:
        if sid not in ids:
            res["findings"].append({"id": sid, "why": "not in the set (retired or unknown)"})
    return res


def scan(props: List[Path], set_path: Path) -> Tuple[int, List[Dict]]:
    ids = load_set(set_path)
    if not ids:
        return CANNOT_LOOK, []
    if not props or any(not p.is_file() for p in props):
        return CANNOT_LOOK, []
    results = [check(p, ids) for p in props]
    return (1 if any(r["findings"] for r in results) else 0), results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="spec scenarios", description=__doc__.split("\n")[0])
    ap.add_argument("proposal", nargs="*")
    ap.add_argument("--set", required=True, dest="set_path")
    ap.add_argument("--all", dest="all_root")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--owed", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    props = [Path(p) for p in a.proposal]
    closed: List[Path] = []
    if a.all_root:
        root = Path(a.all_root)
        found = sorted(root.rglob("PROPOSAL-*.md")) if root.is_dir() else []
        # A declined, implemented, banked or superseded proposal will not fold as written,
        # so a walk it lacks is owed by nobody. Scanning them buried the one live finding
        # (-C) under four declined drafts on 2026-11-14. Skipped by name, and counted.
        closed = [p for p in found if CLOSED_DIRS & set(p.relative_to(root).parts[:-1])]
        props += [p for p in found if p not in closed]
    set_path = Path(a.set_path)
    code, results = scan(props, set_path)

    if code == CANNOT_LOOK:
        print("could not look: set %s (%s scenarios), %d proposal(s) given"
              % (set_path, len(load_set(set_path) or []), len(props)), file=sys.stderr)
        print("  scanned nothing — this is not a pass.", file=sys.stderr)
        return CANNOT_LOOK
    if a.json:
        print(json.dumps({"set": str(set_path), "results": results}, indent=2))
    elif a.owed:
        for r in results:
            for f in r["findings"]:
                print("%s\t%s" % (r["proposal"], f["id"]))
    else:
        ids = load_set(set_path)
        print("set: %s — %d live scenario(s)" % (set_path, len(ids)))
        for r in results:
            name = Path(r["proposal"]).name
            if not r["in_scope"]:
                print("  out of scope   %s" % name)
            elif not r["findings"]:
                print("  walked         %s" % name)
            else:
                print("  UNWALKED       %s" % name)
                for f in r["findings"]:
                    print("      %-4s %s" % (f["id"], f["why"]))
        if closed:
            print("  skipped %d closed proposal(s) under %s — not owed a walk"
                  % (len(closed), "/".join(sorted(CLOSED_DIRS))))
        n = sum(len(r["findings"]) for r in results)
        print("%d finding(s)." % n)
    return code if a.gate or code == CANNOT_LOOK else 0


if __name__ == "__main__":
    sys.exit(main())
