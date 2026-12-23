"""carried — is every backlog row homed to a fold in that fold's index?

    spec carried PROPOSAL --backlog TRACKER --home TERM [--home TERM ...]
                 [--gate|--owed|--json]

A backlog row says where its fix will land in its last cell, the HOME: *"→
repair set §7.11"*, *"next IDENTITY revision"*. A fold reads the proposal, not
the backlog. So a row homed to a fold and absent from the fold's proposal is
dropped AT the fold, silently, and reads as handled from both sides.

Measured. E-9 and E-10 were routed as "carried into the index" and lived only
on the backlog; found by reading the backlog by subject before the fold. The
first hand diff of the next fold found **five of nine** rows homed to it
absent from its index, three of them homed to `§8` — a section that exists,
and is itself an index of four subsections, none of which held them.

What counts, strongest first:

- **carried** — the proposal cites the row's id, whole (`E-10` does not
  carry `E-1`).
- **carried-by-section** — the home names a `§N` that is a LEAF heading in the
  proposal. A pointer, not evidence: open the section. Reported, not gated.
- **homed-not-carried** — neither. A home naming a section with subsections
  is here too: a section that holds sections names nothing in particular,
  which is the case that let three rows through. Gated.

A row is **homed** when its home cell contains a `--home` term
(CASE-SENSITIVE: homes write `IDENTITY 3.14`, and prose writes *the identity
check* — case-insensitive matching homed a core row by its prose), and **closed** when the home — struck text removed —
carries CLOSED, FOLDED, FIXED, WITHDRAWN or DECLINED, or when the table has a
`state` column and the row's state is `closed` or `withdrawn`. Closed rows are
not judged.

Its blind spot, stated: a row whose home names the fold in words no `--home`
term matches is not seen. A `--home` term that matches NO row exits 2: a scope
set wrong prints byte-identically to a clean run otherwise.

Exit: 0 clean (or reader mode) · 1 `homed-not-carried` under --gate · 2 could
not look.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import List, Optional, Tuple

CLEAN, VIOLATIONS, CANNOT_LOOK = 0, 1, 2

ROW_ID = re.compile(r"^\s*([A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9.′]+)*)")
STRUCK = re.compile(r"~~.*?~~")
CLOSED = re.compile(r"\b(CLOSED|FOLDED|FIXED|WITHDRAWN|DECLINED)\b")
STATE_CLOSED = re.compile(r"(closed|withdrawn)\b")  # a `state` cell, first word
SECTION = re.compile(r"§\s*(\d+(?:\.\d+)*)")
HEADING = re.compile(r"^(#{2,6})\s+(?:§\s*)?(\d+(?:\.\d+)*)[.\s]")


def cells(line: str) -> Optional[List[str]]:
    s = line.strip()
    if not s.startswith("|"):
        return None
    # The trailing pipe is optional in Markdown, and three rows of the real
    # tracker omit it. Requiring it ended the table at the first such row and
    # every row after it went unread — a could-not-look printing as clean.
    body = s[1:-1] if s.endswith("|") and len(s) > 1 else s[1:]
    # An escaped `\|` is a pipe inside a cell (Markdown), never a column: splitting
    # on it shifted every column after it, so a backlog row's `state` was read
    # from its owner cell (B-347, 2026-12-22).
    return [x.strip() for x in re.split(r"(?<!\\)\|", body)]


def is_separator(c: List[str]) -> bool:
    return all(set(x) <= set("-: ") for x in c)


def row_id(first: str) -> Optional[str]:
    """The id is the cell's FIRST token: `**F214** *(keystone A-K09a-2)*` is
    F214. Searching the cell instead picked the seat's id out of the
    attribution whenever the row's own id had no hyphen."""
    m = ROW_ID.match(first.replace("*", ""))
    return m.group(1) if m else None


def headings(text: str) -> Tuple[set, set]:
    """Section numbers in the proposal, and those that have subsections."""
    nums = set()
    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            nums.add(m.group(2))
    parents = {n for n in nums if any(o.startswith(n + ".") for o in nums)}
    return nums, parents


def cites(text: str, rid: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9-])%s(?![0-9A-Za-z])" % re.escape(rid),
                     text) is not None


def scan(tracker: Path, proposal: Path, homes: List[str]) -> Tuple[int, dict]:
    for f, what in ((tracker, "tracker"), (proposal, "proposal")):
        if not f.is_file():
            return CANNOT_LOOK, {"error": "no such %s: %s" % (what, f)}
    ttext = tracker.read_text(encoding="utf-8", errors="ignore")
    ptext = proposal.read_text(encoding="utf-8", errors="ignore")
    nums, parents = headings(ptext)
    terms = [h for h in homes if h.strip()]
    if not terms:
        return CANNOT_LOOK, {"error": "no --home term: nothing is homed to anything"}

    rows = []
    lines = ttext.splitlines()
    home_at = None  # the current table's home column, from its header
    state_at = None  # the current table's `state` column, where its header has one
    for lineno, line in enumerate(lines, 1):
        c = cells(line)
        if c is None:
            home_at = state_at = None
            continue
        if is_separator(c):
            continue
        nxt = cells(lines[lineno]) if lineno < len(lines) else None
        if nxt is not None and is_separator(nxt):
            home_at = len(c) - 1  # a header: its LAST column is the home
            # A backlog states its state in a column of its own (`spec docket`'s
            # closed list). Reading closedness from the home alone judged a row
            # whose state cell says `closed` (B-347, B-559 at the HOST-FILESYSTEM
            # 0.8 fold, 2026-12-22).
            low = [x.strip().lower() for x in c]
            state_at = low.index("state") if "state" in low else None
            continue
        if home_at is None or len(c) <= home_at:
            continue
        rid = row_id(c[0])
        if not rid:
            continue
        # A cell holding a `|` splits, and rows here routinely carry more cells
        # than their header: the overflow is the home's continuation, so the
        # home is every cell from the header's home column to the row's end.
        home = " | ".join(x for x in c[home_at:] if x)
        live = STRUCK.sub("", home)
        if not any(t in home for t in terms):
            continue
        r = {"id": rid, "line": lineno, "home": home}
        state = c[state_at] if state_at is not None and len(c) > state_at else ""
        if CLOSED.search(live) or STATE_CLOSED.match(state):
            r["state"] = "closed"
        elif cites(ptext, rid):
            r["state"] = "carried"
        else:
            secs = SECTION.findall(live)
            leaf = [s for s in secs if s in nums and s not in parents]
            if leaf:
                r["state"], r["section"] = "carried-by-section", leaf[0]
            else:
                r["state"] = "homed-not-carried"
                r["why"] = ("names §%s, which holds subsections — names nothing in "
                            "particular" % secs[0] if secs and secs[0] in parents
                            else "names §%s, which the proposal does not have" % secs[0]
                            if secs else "names no section and is not cited")
        rows.append(r)

    if not rows:
        return CANNOT_LOOK, {"error": "no row of %s has a home matching %r — a "
                             "scope set wrong, not a clean fold" % (tracker, homes)}
    bad = [r for r in rows if r["state"] == "homed-not-carried"]
    return (VIOLATIONS if bad else CLEAN), {
        "tracker": str(tracker), "proposal": str(proposal), "homes": homes,
        "rows": rows}


def report(res: dict) -> None:
    if "error" in res:
        print("\n  COULD NOT LOOK: %s" % res["error"])
        return
    order = ["homed-not-carried", "carried-by-section", "carried", "closed"]
    for st in order:
        rs = [r for r in res["rows"] if r["state"] == st]
        if not rs:
            continue
        print("\n%s  (%d)" % (st, len(rs)))
        for r in rs:
            extra = r.get("why") or ("open §%s to confirm" % r["section"]
                                     if "section" in r else "")
            print("  %-8s %s:%d  %s" % (r["id"], Path(res["tracker"]).name,
                                        r["line"], extra))
    n = {st: sum(1 for r in res["rows"] if r["state"] == st) for st in order}
    print("\n%d row(s) homed by %s: %d not carried · %d by section only · "
          "%d cited · %d closed." % (len(res["rows"]), res["homes"],
                                     n["homed-not-carried"],
                                     n["carried-by-section"], n["carried"],
                                     n["closed"]))
    print("a row is carried when the proposal CITES ITS ID; a section is a pointer, "
          "and a section with subsections is not even that.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proposal", type=Path, help="the fold's proposal (its index)")
    ap.add_argument("--backlog", type=Path, required=True,
                    help="the tracker whose rows are homed to the fold")
    ap.add_argument("--home", action="append", default=[],
                    help="a term that, in a row's home cell, homes it to this "
                         "fold (repeatable; case-sensitive)")
    ap.add_argument("--gate", action="store_true",
                    help="exit 1 on homed-not-carried (default is reader mode)")
    ap.add_argument("--owed", action="store_true",
                    help="print the not-carried row ids, one per line")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)

    code, res = scan(args.backlog, args.proposal, args.home)
    if args.json:
        print(json.dumps(res, indent=2))
    elif args.owed:
        for r in res.get("rows", []):
            if r["state"] == "homed-not-carried":
                print(r["id"])
    else:
        report(res)
    if code == CANNOT_LOOK:
        return CANNOT_LOOK
    if not args.gate:
        if not args.json and not args.owed and code == VIOLATIONS:
            print("reader mode — exits 0. Run with --gate to enforce.")
        return CLEAN
    return code


if __name__ == "__main__":
    raise SystemExit(main())
