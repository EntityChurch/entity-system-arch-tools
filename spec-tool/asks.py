#!/usr/bin/env python3
"""spec asks — is everything a status document puts before the operator theirs to decide?

    spec asks [--root PATH] [--since YYYY-MM-DD] [--gate|--owed|--json] [FILE ...]

WHY THIS EXISTS

Arch's guidance says *"The operator is not a menu"*: a design question is ruled
from fundamentals, and only what fundamentals cannot settle goes to the operator
(`AGENTS.md` L0 item 6). Between 2026-11-14 and 2026-11-16 that rule was in force
and arch still put design calls before the operator in five documents: `-H`'s H4
and H8 (*"keep or drop?"*), six fixes to its own gates (*"held for the
operator"*), ROLE RL2 (*"brought to the operator; not ruled"*), and the narrowing
of a core rule (*"operator reads first"*). Every one was settled from the landed
text in the session the operator said so. Nothing had checked the rule, so it was
prose.

WHAT IT CHECKS

In each dated status document (`docs/status/<KIND>-YYYY-MM-DD-*.md`, dated on or
after --since), every item **addressed to the operator** names which of L0's
categories makes it theirs, as a tag on the item:

    [release]   a release number or the release boundary
    [fact]      a fact nobody in the ecosystem holds
    [priority]  sequencing or priority between pieces of work
    [track]     opening a track to work a filed defect
    [asked]     the operator asked for this explanation and is owed it back

An item is addressed to the operator if it sits in a section whose heading (or
bold lead line) says *for the operator*, or if the line itself says the call is
the operator's (*"the operator's decision"*, *"the operator's call"*, *"the
operator decides"*, *"held for the operator"*, *"brought to the operator"*).
Blockquotes and struck-through text are history and are not read.

**An untagged item is a finding.** Tagging it is not the remedy unless the tag is
true: a design question has no tag, and the remedy is to rule it.

**A tag in the item's home counts.** A status document cites items by id; the
item itself lives in one home, `docs/status/BACKLOG.md`. An item that cites a
backlog id (`B-522`) is covered when that id's backlog row carries a tag. Before
this, a dated handoff that is immutable once written (HANDOFF-2026-12-10-f, on
B-522) stayed a finding forever: the only remedy the gate named was to edit a
document nobody may edit, while the row it cited sat in the one place the tag
belongs.

EXIT CODES

0 — looked, every item tagged. 1 — an untagged item (with --gate).
2 — could not look: no status directory, or a named file is missing.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CANNOT_LOOK = 2
DEFAULT_SINCE = "2026-11-17"
TAGS = ("release", "fact", "priority", "track", "asked")

_DATED = re.compile(r"^[A-Z]+-(\d{4}-\d{2}-\d{2})\b")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BOLD_LEAD = re.compile(r"^\W*\*\*[^*]*\bfor the operator\b", re.I)
_FOR_OP = re.compile(r"\bfor the operator\b", re.I)
_INLINE = re.compile(
    r"\boperator'?s (decision|call)\b|\bthe operator decides\b|"
    r"\bheld for the operator\b|\bbrought to the operator\b", re.I)
_TAG = re.compile(r"\[(%s)\]" % "|".join(TAGS))
_ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\S")
_TABLE_SEP = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_STRUCK = re.compile(r"~~.*?~~")


def _is_history(line: str) -> bool:
    return line.lstrip().startswith(">")


def _is_continuation(line: str) -> bool:
    """An indented, non-blank line that starts no item, row or heading: the
    wrapped text of the item above it."""
    return (bool(line.strip()) and line[:1].isspace() and not _ITEM.match(line)
            and not line.lstrip().startswith(("|", "#", ">")))


def _item_span(lines: List[str], i: int) -> Tuple[int, int]:
    """(lead, last) of the logical item line `i` belongs to, or (i, i) when it
    belongs to none. A tag anywhere in the item covers all of it."""
    j = i
    while j >= 0 and _is_continuation(lines[j]):
        j -= 1
    if j < 0 or not _ITEM.match(lines[j]):
        return (i, i)
    k = j + 1
    while k < len(lines) and _is_continuation(lines[k]):
        k += 1
    return (j, k - 1)


_BACKLOG_ROW = re.compile(r"^\|\s*\*\*(B-\d+)\*\*")
_CITED = re.compile(r"\bB-(\d+)\b")


def backlog_tags(root: Path) -> set:
    """Backlog ids whose row in `docs/status/BACKLOG.md` carries a tag."""
    p = root / "docs" / "status" / "BACKLOG.md"
    out = set()
    if not p.is_file():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        m = _BACKLOG_ROW.match(line)
        if m and _TAG.search(_STRUCK.sub("", line)):
            out.add(m.group(1))
    return out


def scan_text(text: str, tagged_ids: Optional[set] = None) -> List[Dict]:
    """Untagged operator-addressed items in one document: [{line, text}].
    An item citing a backlog id in `tagged_ids` is covered by that row's tag."""
    tagged_ids = tagged_ids or set()
    lines = text.splitlines()
    out: List[Dict] = []
    section_level: Optional[int] = None   # heading depth of an open for-the-operator section
    bold_open = False                     # a bold lead line opened one, until a blank line
    reported = set()                      # an item is reported once, at its lead line
    for i, raw in enumerate(lines):
        line = _STRUCK.sub("", raw)
        h = _HEADING.match(line)
        if h:
            level = len(h.group(1))
            if section_level is not None and level <= section_level:
                section_level = None
            # A document's title (`# …`) names the whole file and never opens a
            # section: HANDOFF-2026-11-14-d's title says "for the operator to
            # review", and read as a section it addressed every line below it.
            if level > 1 and _FOR_OP.search(h.group(2)):
                section_level = level
            bold_open = False
            continue
        if not line.strip():
            bold_open = False
            continue
        if _is_history(line):
            continue
        if _BOLD_LEAD.match(line):
            bold_open = True
        in_section = section_level is not None or bold_open
        is_row = line.lstrip().startswith("|")
        if is_row:
            if _TABLE_SEP.match(line):
                continue
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if _TABLE_SEP.match(nxt):
                continue   # a table's header row
        addressed = ((in_section and (is_row or _ITEM.match(line)))
                     or _INLINE.search(line))
        if not addressed:
            continue
        lead, last = (i, i) if is_row else _item_span(lines, i)
        if lead in reported:
            continue
        if any(_TAG.search(_STRUCK.sub("", lines[x])) for x in range(lead, last + 1)):
            continue
        if any("B-" + n in tagged_ids
               for x in range(lead, last + 1) for n in _CITED.findall(lines[x])):
            continue
        reported.add(lead)
        out.append({"line": lead + 1, "text": lines[lead].strip()[:160]})
    return out


def dated_files(status: Path, since: str) -> List[Path]:
    out = []
    for p in sorted(status.glob("*.md")):
        m = _DATED.match(p.name)
        if m and m.group(1) >= since:
            out.append(p)
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", type=Path,
                    help="documents to read whatever their date (default: the dated status docs)")
    ap.add_argument("--root", type=Path, default=Path("."), help="corpus root (default: cwd)")
    ap.add_argument("--since", default=DEFAULT_SINCE,
                    help="earliest document date read (default %(default)s, the day the gate landed)")
    ap.add_argument("--gate", action="store_true", help="exit 1 on an untagged item")
    ap.add_argument("--owed", action="store_true", help="print findings only, one per line")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    a = ap.parse_args(argv)

    if a.files:
        missing = [str(f) for f in a.files if not f.exists()]
        if missing:
            print("spec asks: COULD NOT LOOK — missing: %s" % ", ".join(missing), file=sys.stderr)
            return CANNOT_LOOK
        files = list(a.files)
    else:
        status = a.root / "docs" / "status"
        if not status.is_dir():
            print("spec asks: COULD NOT LOOK — no %s" % status, file=sys.stderr)
            return CANNOT_LOOK
        files = dated_files(status, a.since)

    tagged_ids = backlog_tags(a.root)
    results = [{"path": str(f),
                "untagged": scan_text(f.read_text(encoding="utf-8"), tagged_ids)}
               for f in files]
    n = sum(len(r["untagged"]) for r in results)
    if a.json:
        print(json.dumps({"files": len(files), "since": a.since, "untagged": n,
                          "results": [r for r in results if r["untagged"]]}, indent=2))
    else:
        for r in results:
            for u in r["untagged"]:
                print("%s:%d  %s" % (r["path"], u["line"], u["text"]))
        if not a.owed:
            print("\n%d document(s) read (dated >= %s, or named); %d untagged item(s) "
                  "addressed to the operator." % (len(files), a.since, n))
            if n:
                print("tag each with one of %s — or, if none is true, rule it: a design "
                      "question is not the operator's." % " ".join("[%s]" % t for t in TAGS))
    return (1 if n else 0) if a.gate else 0


if __name__ == "__main__":
    sys.exit(main())
