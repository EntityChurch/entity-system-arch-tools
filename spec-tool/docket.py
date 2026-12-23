#!/usr/bin/env python3
"""spec docket — every open item, from every home, as one list.

    spec docket                      # reader: the docket, exits 0
    spec docket --gate               # 0 clean · 1 findings · 2 could-not-look
    spec docket --owed               # findings, one per line — the worklist
    spec docket --dups               # possible duplicates across homes (review)
    spec docket --json

WHY THIS EXISTS

A defect was filed twice — once in the core backlog, once in the cohort ledger —
and a third time inside a core proposal, because nothing a session reads at
start or at filing read the other homes. Every earlier remedy (a ledger, two
board consolidations, per-seat trackers, a global `D-nn` id, family maps, a core
backlog) was a PLACE TO WRITE. None came with a reader, so each was kept in
letter and drifted in spirit: every item held in more than one place went stale
in at least one of them. (Arch `AUDIT-2026-12-05-a-where-this-repo-tracks-work-
and-what-is-open-in-a-home-no-session-reads`, §A3, §A7.)

So each item is written in ONE home, chosen by its kind, and this tool is the
one docket generated from all of them.

THE HOMES — three questions, asked in order; the first yes decides

  1. It crosses to another team's repository (an ask they owe us, or we owe them)
     → `docs/status/TRACKER-<seat>.md`, under its open-asks / owed sections.
  2. It is an open question inside a draft proposal, which the draft will answer
     → that proposal's open-question table (`docs/proposals/active/`).
  3. Anything else arch must do or decide
     → `docs/status/BACKLOG.md`, one row, id `B-<n>`, assigned once.

  The backlog table is `| id | kind | item | state | owner | vehicle | source |`.
  A migrated row carries its old id as `*(was X-8)*` in the id cell.

WHAT IT CHECKS (each is a finding under --gate)

  backlog-vocab       a backlog row's kind or state is outside the closed
                      vocabulary. An unknown value is an error, never a default.
  id-collision        one backlog id on two rows; two live rows carrying the
                      same old id (one item migrated or filed twice); or a
                      backlog id minted as a row id in a seat tracker.
  dead-vehicle        an open backlog row whose vehicle names a proposal that is
                      no longer active (implemented, superseded, declined,
                      banked). The vehicle landed or left: close the row, or say
                      what carries it now. X-21 sat for a week on a withdrawn arm.
  journal-tracker     a seat tracker with no open-asks section. Its open state
                      cannot be read without replaying its history.
  closed-in-open      a seat tracker row under an open section that is marked
                      closed. The first row a grep returns is then the stale one.
  closed-in-history   a seat tracker row under an open section whose id the
                      tracker's own history closes: the LAST row below that
                      names it (alone, in a list, or inside a range such as
                      `A-01a-1..3` or `A-27k-1 … A-27k-4`) has a closing state.
                      The 12-05 migration closed the first id of
                      `| A-28e-1, A-28e-2 | … | superseded |` and carried the
                      second as open — 13 asks at go, already answered or
                      withdrawn, that the next packet would have asked about.
  expired-deferral    an active core proposal that says a row is *for fold at the
                      next cut*, where `ENTITY-CORE-PROTOCOL`'s `**Version**:`
                      header has moved on a later day than the amendment saying
                      it, and no fold record follows it in the document. The cut
                      it waited for happened, so the deferral is a build-state
                      claim that expired (L9). Fold the rows, or say what they
                      wait on now. `-C`'s wording rows 57-68 waited through five
                      cuts this way (arch 12-21), each read as on its way.

  The cut history is read with `git log` in the repo holding the core spec. A
  repo whose history cannot be read is reported as not measured, never as clean.

  REVIEW, never gated until its noise is measured: --dups. Two live items, under
  different ids, sharing a strong key (a hyphenated check id, a three-part snake
  name) or two weak keys of which one is a section number (`§9.5a` with `501`).
  Replayed on the tree before the second X-8 filing, that key finds X-8 alone.

EXIT CODES

  0 clean (or reader mode) · 1 findings under --gate · 2 could-not-look: no
  `docs/status/`, or no `BACKLOG.md`. A 2 scanned nothing and is not a pass.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carried import is_separator, row_id  # noqa: E402


def cells(line: str) -> Optional[List[str]]:
    """A Markdown table row's cells. `\\|` is a literal pipe inside a cell
    (GFM): the first map migration wrote rows whose text quoted other tables,
    and splitting on every pipe read 78 backlog rows' owner as their state."""
    s = line.strip()
    if not s.startswith("|"):
        return None
    body = s[1:-1] if s.endswith("|") and not s.endswith("\\|") and len(s) > 1 else s[1:]
    return [x.strip() for x in re.split(r"(?<!\\)\|", body)]

CANNOT_LOOK = 2
BACKLOG = "docs/status/BACKLOG.md"
STATUS = "docs/status"
ACTIVE = "docs/proposals/active"
GONE = ("implemented", "superseded", "declined", "banked")

KINDS = ("defect", "fold", "proposal", "gate", "blocker", "operator",
         "question", "cleanup")
LIVE_STATES = ("open", "ruled", "held")
DONE_STATES = ("closed", "withdrawn")

B_ID = re.compile(r"^B-\d+$")
ALIAS = re.compile(r"\(was ([^)]*)\)")
STEM = re.compile(r"\bPROPOSAL-[A-Z0-9][A-Z0-9.\-]*[A-Z0-9]")
STRUCK = re.compile(r"^\s*~~")

# A seat tracker's live sections (METHODOLOGY.md §13: open asks · corrections
# you owe them). Matched on the heading text, any level.
# Anchored at the heading's start (after an optional `§n`): formalization's
# "§3 What they have given us, unasked — … a tracker that only counts what we
# owe reads as a grievance" matched an unanchored "we owe" and was read live.
OPEN_HEADING = re.compile(
    r"^#{1,4}\s+(?:[⛔⭐⚠ ]*)(?:§\s*[\d.]+[a-z]?\s+)?(?:open asks?|"
    r"corrections? (?:we|arch) owes?|owed by arch|what (?:we|arch) owes?|"
    r"what this seat is owed)\b", re.I)
ANY_HEADING = re.compile(r"^(#{1,6})\s")
SEAT_CLOSED = re.compile(
    r"✅|\b(CLOSED|ANSWERED|FOLDED|WITHDRAWN|DECLINED|DONE|DISCHARGED)\b")

Q_HEADING = re.compile(
    r"^#{1,4}\s.*\b(open questions?|open\s*/\s*deferred|open items|"
    r"the holes|unresolved)\b"
    # A heading that is only "Open" (`## 6. Open`): the workload draft's, and
    # read as empty, two backlog rows closed into it vanished (12-06).
    r"|^#{1,4}\s+(?:§\s*)?(?:[\d.]+[a-z]?\.?\s+)?open\s*$"
    # "Open, <qualifier>" (`## §9 Open, for the implementers' review`,
    # `### 6.4 Open, added`, `## §6 Open — and the first two …`): five active
    # drafts, REVISION's among them, read as having no open questions (12-10).
    r"|^#{1,4}\s+(?:§\s*)?(?:[\d.]+[a-z]?\.?\s+)?open\s*(?:[,:;(—–]|-\s)", re.I)
Q_ANSWERED = re.compile(r"✅|\b(answered|Answered|ANSWERED|RULED|moved|Moved|MOVED)\b")

STRONG = (re.compile(r"\b[A-Z]{2,}(?:-[A-Z]{2,})+-\d+\b"),
          re.compile(r"\b[a-z]+(?:_[a-z0-9]+){2,}\b"))
SECTION_KEY = re.compile(r"§\s*(\d+(?:\.\d+)+[a-z]?|\d+[a-z])\b")
CODE_KEY = re.compile(r"\b([45]\d\d|[45]xx)\b")


class Item:
    __slots__ = ("home", "where", "id", "aliases", "kind", "state", "text",
                 "vehicle", "line", "owner")

    def __init__(self, home, where, id_, text, line, kind="", state="",
                 vehicle="", aliases=(), owner=""):
        self.owner = owner or (where if home == "seat" else "")
        self.home, self.where, self.id, self.text = home, where, id_, text
        self.line, self.kind, self.state = line, kind, state
        self.vehicle, self.aliases = vehicle, tuple(aliases)

    def qid(self) -> str:
        return self.id if self.home == "backlog" else "%s:%s" % (self.where, self.id)

    def as_dict(self) -> dict:
        return {"home": self.home, "where": self.where, "id": self.id,
                "aliases": list(self.aliases), "kind": self.kind,
                "state": self.state, "vehicle": self.vehicle, "owner": self.owner,
                "line": self.line, "text": self.text}


def _plain(s: str) -> str:
    return s.replace("**", "").replace("`", "").strip()


# --------------------------------------------------------------- the backlog
def read_backlog(path: Path) -> Tuple[List[Item], List[dict]]:
    items, findings = [], []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        c = cells(line)
        if not c or is_separator(c) or len(c) < 2:
            continue
        rid = row_id(c[0])
        if not rid or not B_ID.match(rid):
            continue
        if len(c) < 7:
            findings.append(_f("backlog-vocab", "backlog", rid, n,
                               "row has %d cells; the table is id · kind · item · "
                               "state · owner · vehicle · source" % len(c)))
            continue
        aliases = []
        for m in ALIAS.finditer(c[0]):
            aliases += [a.strip(" *`") for a in re.split(r"[,·]", m.group(1)) if a.strip(" *`")]
        kind, state = _plain(c[1]).lower(), _plain(c[3]).lower().split()[0] if _plain(c[3]) else ""
        it = Item("backlog", "BACKLOG", rid, _plain(c[2]), n, kind, state,
                  c[5], aliases, _plain(c[4]))
        if kind not in KINDS:
            findings.append(_f("backlog-vocab", "backlog", rid, n,
                               "kind %r is not one of %s" % (kind, ", ".join(KINDS))))
        if state not in LIVE_STATES + DONE_STATES:
            findings.append(_f("backlog-vocab", "backlog", rid, n,
                               "state %r is not one of %s" % (
                                   state, ", ".join(LIVE_STATES + DONE_STATES))))
        items.append(it)
    return items, findings


# ------------------------------------------------- one reader for every home
# An id is a hyphenated token (`A-29c-1`, `WGO-C2`, `PP-5`) or letters then
# digits (`Q12`, `O6`, `F207`). The first real run read a formalization row as
# id "The": a capitalised word is not an id.
STRICT_ID = re.compile(r"^(?:[A-Z][A-Za-z0-9]*-[A-Za-z0-9.′\-]*[A-Za-z0-9′]|[A-Z]{1,4}\d+[a-z]?)$")
LIST_ITEM = re.compile(r"^\s{0,3}(?:(\d+)[.)]|[-*])\s+(.*)$")
TOKEN = re.compile(r"[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9.′]+)+|[A-Z]{1,4}\d+[a-z]?")


PLACEHOLDER = re.compile(r"^[\s_*(]*(none|nothing)(\s+yet)?\b[^|]{0,80}$", re.I)


def _id_of(cell: str) -> Optional[str]:
    rid = row_id(cell.replace("`", ""))
    return rid if rid and STRICT_ID.match(rid) else None


def section_items(text: str, heading: "re.Pattern"):
    """Yield (line, id, text, struck, form) for every table row AND list item
    under a heading `heading` matches, until a heading of the same or a higher
    level. Lists matter: 23 of 39 drafts with an open-question heading, and the
    rust and generator trackers, hold their items as numbered lists — a reader
    of tables alone reported them empty."""
    level: Optional[int] = None
    ordinal = 0
    lines = text.splitlines()
    for n, line in enumerate(lines, 1):
        h = ANY_HEADING.match(line)
        if h:
            lv = len(h.group(1))
            if heading.match(line):
                level, ordinal = lv, 0
            elif level is not None and lv <= level:
                level = None
            continue
        if level is None:
            continue
        c = cells(line)
        if c:
            if is_separator(c):
                continue
            nxt = cells(lines[n]) if n < len(lines) else None
            if nxt and is_separator(nxt):
                continue                     # a header row
            if PLACEHOLDER.match(c[0]) and all(not x.strip(" —-") for x in c[1:]):
                continue                     # "_(none yet)_"
            if PLACEHOLDER.match(" ".join(c)) or (
                    not c[0].strip(" —-") and len(c) > 1 and PLACEHOLDER.match(c[1])):
                continue                     # "| — | none |"
            ordinal += 1
            # A row with no id is still an item: the maps' holes tables lead
            # with a description, and skipping them read nine maps as empty.
            rid = _id_of(c[0]) or "#%d" % ordinal
            # The WHOLE row: `| BRT-2 ✅ CLOSED 11-03 — … |` closes in the id
            # cell, and reading only the cells after it kept BRT-2 live.
            yield n, rid, " | ".join(c), bool(STRUCK.match(c[0])), "row"
            continue
        m = LIST_ITEM.match(line)
        if not m:
            continue
        body = m.group(2)
        if PLACEHOLDER.match(body):
            continue
        ordinal += 1
        struck = body.lstrip().startswith("~~")
        lead = body.replace("~~", "").replace("*", "").replace("`", "").strip()
        t = TOKEN.match(lead)
        rid = t.group(0) if t and STRICT_ID.match(t.group(0)) else "#%d" % ordinal
        yield n, rid, body, struck, "list"


# ---------------------------------------------------------- the seat trackers
def seat_trackers(status: Path) -> List[Path]:
    return sorted(p for p in status.glob("TRACKER-*.md")
                  if not p.name.startswith("TRACKER-THE-"))


# A history row's state cell closes the ids in its first cell. Lower case too:
# the passes write `**withdrawn**`, `**answered** by -27-e`. A negated word
# (`unanswered`, `not done`) is not a close.
HISTORY_CLOSED = re.compile(
    r"✅|(?<![A-Za-z])(closed|answered|folded|withdrawn|declined|done|discharged|"
    r"superseded|disposed|retired)\b", re.I)
NEGATED = re.compile(r"(?:\bnot|\bnever|\bun)\s*$", re.I)
# `A-01a-1..3` · `A-27k-1 … A-27k-4` · `A-28g-1…3` · `A-1–3`: the prefix, a
# first number, and an optional last number with or without the prefix again.
# Never stop inside an id: `A-5-9` is not `A-5`.
ID_RANGE = re.compile(
    r"\b([A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*?-)(\d+)"
    r"(?:\s*(?:…|\.\.\.?|–)\s*(?:\1)?(\d+))?(?![A-Za-z0-9]|-[A-Za-z0-9])")


# `⚠ ANSWERED IN PART` (generator GN-3), `HALF-DISCHARGED`: a part is not a close.
PARTIAL = re.compile(r"\bin part\b|\bpartly\b|\bpartial(?:ly)?\b|\bhalf\b", re.I)


def history_closes(state: str) -> bool:
    if PARTIAL.search(state):
        return False
    for m in HISTORY_CLOSED.finditer(state):
        if not NEGATED.search(state[:m.start()].replace("*", "")):
            return True
    return False


def ids_in(cell: str) -> List[str]:
    out = []
    for m in ID_RANGE.finditer(cell.replace("`", "").replace("*", "").replace("~", "")):
        pre, a, b = m.group(1), int(m.group(2)), m.group(3)
        last = int(b) if b else a
        if last < a or last - a > 50:
            last = a
        out += ["%s%d" % (pre, k) for k in range(a, last + 1)]
    return out


def read_tracker(path: Path) -> Tuple[List[Item], List[dict], bool]:
    seat = path.stem[len("TRACKER-"):]
    text = path.read_text(encoding="utf-8")
    has_open = any(OPEN_HEADING.match(l) for l in text.splitlines())
    items, findings = [], []
    open_lines = set()
    for n, rid, body, struck, _form in section_items(text, OPEN_HEADING):
        open_lines.add(n)
        if rid.lower() in ("id", "ask", "packet"):
            continue
        # A code span is a name — a cited stem can say DONE in its title — never a status.
        if struck or SEAT_CLOSED.search(re.sub(r"`[^`]*`", "", body)):
            findings.append(_f("closed-in-open", seat, rid, n,
                               "marked closed under an open section — move it to Closed"))
            continue
        items.append(Item("seat", seat, rid, _plain(body), n))
    # The last row outside the open sections that names an id is its history's
    # verdict on it.
    last: Dict[str, Tuple[int, bool, str]] = {}
    for n, line in enumerate(text.splitlines(), 1):
        if n in open_lines:
            continue
        c = cells(line)
        if not c or len(c) < 2 or is_separator(c) or STRUCK.match(c[0]):
            continue
        for rid in ids_in(c[0]):
            last[rid] = (n, history_closes(c[-1]), c[-1])
    live = []
    for it in items:
        h = last.get(it.id)
        if h and h[1]:
            findings.append(_f("closed-in-history", seat, it.id, it.line,
                               "open here, but the row at L%d closes it (%s) — move it to Closed"
                               % (h[0], _plain(h[2])[:60])))
            continue
        live.append(it)
    return live, findings, has_open


# ------------------------------------------------------ the proposal questions
def read_questions(active: Path) -> List[Item]:
    items = []
    for p in sorted(active.rglob("PROPOSAL-*.md")):
        for n, rid, body, struck, _form in section_items(
                p.read_text(encoding="utf-8"), Q_HEADING):
            if struck or rid.lower() in ("id", "q", "question") or Q_ANSWERED.search(body):
                continue
            items.append(Item("question", p.stem, rid, _plain(body), n))
    return items


# --------------------------------------------------------------------- checks
def _f(rule, where, rid, line, msg) -> dict:
    return {"rule": rule, "where": where, "id": rid, "line": line, "msg": msg}


def proposal_states(roots: List[Path]) -> Dict[str, str]:
    """stem -> the directory state it is in. `active` wins: a proposal partly
    folded can sit in both trees."""
    out: Dict[str, str] = {}
    for r in roots:
        base = r / "docs/proposals"
        if not base.is_dir():
            continue
        for p in base.rglob("PROPOSAL-*.md"):
            rel = p.relative_to(base).parts
            state = rel[0] if len(rel) > 1 else "flat"
            if out.get(p.stem) != "active":
                out[p.stem] = state
    return out


def _resolve(stem: str, states: Dict[str, str]) -> Optional[str]:
    if stem in states:
        return states[stem]
    hits = [s for s in states if s.startswith(stem)]
    if len(hits) == 1:
        return states[hits[0]]
    return None


def check_backlog(items: List[Item], seat_items: List[Item],
                  states: Dict[str, str]) -> List[dict]:
    findings = []
    seen: Dict[str, int] = {}
    for it in items:
        if it.id in seen:
            findings.append(_f("id-collision", "backlog", it.id, it.line,
                               "also the id of the row at line %d" % seen[it.id]))
        seen.setdefault(it.id, it.line)
    # Two rows carrying the same OLD id are one item migrated twice — X-8's
    # shape, by id. Found on the first migration: the core tracker's A-67 and
    # the ledger board's A-67 became two backlog rows.
    owner_of: Dict[str, Item] = {}
    for it in items:
        if it.state not in LIVE_STATES:
            continue
        for al in it.aliases:
            first = owner_of.get(al)
            if first is not None and first.id != it.id:
                findings.append(_f("id-collision", "backlog", it.id, it.line,
                                   "carries old id %s, as %s does — one item filed twice?"
                                   % (al, first.id)))
            owner_of.setdefault(al, it)
    for s in seat_items:
        if B_ID.match(s.id):
            findings.append(_f("id-collision", s.where, s.id, s.line,
                               "a seat row uses the backlog's B- namespace"))
    for it in items:
        if it.state not in LIVE_STATES:
            continue
        for stem in STEM.findall(it.vehicle):
            st = _resolve(stem, states)
            if st in GONE:
                findings.append(_f("dead-vehicle", "backlog", it.id, it.line,
                                   "vehicle %s is %s — close the row, or name what carries it now"
                                   % (stem[:60], st)))
    return findings


# A document stem is a citation, not a subject: every row naming a core draft
# shared `PROPOSAL-POST-0` on the first real run. Section 0.x is the ledger's
# own board, never a spec section; nor is a board's §0d / §0f.
NOT_A_KEY = re.compile(r"^(PROPOSAL|ROUTING|HANDOFF|AUDIT|ANALYSIS|EXTENSION|ENTITY|GUIDE|APP|SDK|SYSTEM|DOMAIN)-")


def keys(text: str) -> Tuple[set, set]:
    strong = set()
    for rx in STRONG:
        strong |= {k for k in rx.findall(text) if not NOT_A_KEY.match(k)}
    weak = ({"§" + m for m in SECTION_KEY.findall(text) if not m.startswith("0")}
            | set(CODE_KEY.findall(text)))
    return strong, weak


def duplicates(items: List[Item]) -> List[dict]:
    """Pairs of live items that look like one subject under two ids."""
    keyed = []
    for it in items:
        s, w = keys(it.text)
        if s or len(w) >= 2:
            keyed.append((it, s, w))
    out = []
    for i in range(len(keyed)):
        a, sa, wa = keyed[i]
        for j in range(i + 1, len(keyed)):
            b, sb, wb = keyed[j]
            if a.home == b.home and a.where == b.where and a.id == b.id:
                continue
            # Already linked: either row names the other by its id or by any
            # old id it carries (X-6's row says "→ I-3"; I-3 is now B-18).
            if (any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(n), a.text)
                    for n in (b.id,) + b.aliases)
                    or any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(n), b.text)
                           for n in (a.id,) + a.aliases)):
                continue
            shared_s = sa & sb
            shared_w = wa & wb
            if shared_s or (len(shared_w) >= 2 and any(k.startswith("§") for k in shared_w)):
                out.append({"a": a.qid(), "b": b.qid(),
                            "keys": sorted(shared_s | shared_w)})
    return out


# ---------------------------------------------------------------------- scan
CORE_SPEC = "specs/ENTITY-CORE-PROTOCOL.md"
DEFER = re.compile(r"for fold\**,? at the next (?:core )?cut", re.I)
FOLD_RECORD = re.compile(r"^#{2,4}\s.*\b(?:fold record|folded)\b", re.I)
DATED = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _git(root: Path, *args: str) -> Optional[str]:
    try:
        out = subprocess.run(["git", "-C", str(root)] + list(args),
                             capture_output=True, text=True, check=False)
    except OSError:
        return None
    return out.stdout if out.returncode == 0 else None


def core_cuts(root: Path) -> Optional[List[Tuple[int, str, str]]]:
    """(commit time, day, short sha) for each commit that moved the core spec's
    `**Version**:` header, newest first. None when the history cannot be read."""
    out = _git(root, "log", "--format=%ct %cs %h", "-G", r"^\*\*Version\*\*:",
               "--", CORE_SPEC)
    if out is None:
        return None
    cuts = []
    for l in out.splitlines():
        parts = l.split(" ")
        if len(parts) == 3 and parts[0].isdigit():
            cuts.append((int(parts[0]), parts[1], parts[2]))
    return cuts


def added_at(root: Path, path: Path, text: str) -> Optional[int]:
    """The commit time of the first commit that added this exact line, if git
    finds it. A same-day cut after the deferral is then counted, which a date
    in a heading cannot do (-C Am. 5 was written at 08:24 on 12-09, and two
    cuts landed that afternoon)."""
    needle = text.strip()
    if len(needle) < 12:
        return None
    out = _git(root, "log", "--reverse", "--format=%ct", "-S", needle, "--",
               str(path.relative_to(root)))
    if not out:
        return None
    first = out.split("\n", 1)[0].strip()
    return int(first) if first.isdigit() else None


def deferrals_in(text: str) -> List[Tuple[int, Optional[str], str]]:
    """(line, the date it was written) for each *for fold at the next cut* that
    no later fold record discharges. A deferral takes the date of the nearest
    dated heading above it, else the Status line's first date. A fold record
    discharges what precedes it in the document, never by date: two amendments
    of one day sit either side of one fold record (-C §10, §11)."""
    status_date = None
    pending: List[Tuple[int, Optional[str], str]] = []
    date, in_record = None, False
    for n, line in enumerate(text.split("\n"), 1):
        if status_date is None and line.startswith("**Status"):
            m = DATED.search(line)
            status_date = m.group(1) if m else None
        if ANY_HEADING.match(line):
            if FOLD_RECORD.match(line):
                pending, in_record = [], True
            else:
                in_record = in_record and not line.startswith("## ")
            m = DATED.search(line)
            if m:
                date = m.group(1)
            continue
        if not in_record and DEFER.search(line):
            pending.append((n, date or status_date, line))
    return pending


def expired_deferrals(roots: List[Path]) -> Tuple[List[dict], List[str]]:
    findings: List[dict] = []
    unmeasured: List[str] = []
    for r in roots:
        if not (r / CORE_SPEC).is_file() or not (r / ACTIVE).is_dir():
            continue
        cuts = core_cuts(r)
        if cuts is None:
            unmeasured.append(str(r))
            continue
        for p in sorted((r / ACTIVE).rglob("PROPOSAL-*.md")):
            for line, day, text in deferrals_in(p.read_text(encoding="utf-8")):
                at = added_at(r, p, text)
                if at is not None:
                    later = [c for c in cuts if c[0] > at]
                elif day is not None:
                    later = [c for c in cuts if c[1] > day]
                else:
                    continue
                if later:
                    first = later[-1]
                    findings.append(_f(
                        "expired-deferral", p.stem, "-", line,
                        "says *for fold at the next cut* (%s); %d core cut(s) "
                        "since, the first %s on %s, and no fold record follows "
                        "it: fold it, or say what it waits on" % (
                            day, len(later), first[2], first[1])))
    return findings, unmeasured


def scan(root: Path, proposal_roots: List[Path]) -> Tuple[int, dict]:
    status = root / STATUS
    backlog = root / BACKLOG
    if not status.is_dir():
        return CANNOT_LOOK, {"error": "no %s under %s" % (STATUS, root)}
    if not backlog.is_file():
        return CANNOT_LOOK, {"error": "no %s — the backlog is the home for "
                                      "everything arch owes; without it there is no docket"
                                      % BACKLOG}
    b_items, findings = read_backlog(backlog)
    seat_items, journals = [], []
    for t in seat_trackers(status):
        its, fs, has_open = read_tracker(t)
        seat_items += its
        findings += fs
        if not has_open:
            journals.append(t.name)
            findings.append(_f("journal-tracker", t.stem[len("TRACKER-"):], "-", 0,
                               "no open-asks section: what is open with this seat "
                               "cannot be read without replaying its history"))
    q_items = []
    roots = [root] + proposal_roots
    for r in roots:
        if (r / ACTIVE).is_dir():
            q_items += read_questions(r / ACTIVE)
    findings += check_backlog(b_items, seat_items, proposal_states(roots))
    expired, unmeasured = expired_deferrals(roots)
    findings += expired
    live_b = [i for i in b_items if i.state in LIVE_STATES]
    res = {
        "root": str(root),
        "backlog": [i.as_dict() for i in b_items],
        "seats": [i.as_dict() for i in seat_items],
        "questions": [i.as_dict() for i in q_items],
        "journals": journals,
        "deferrals_unmeasured": unmeasured,
        "findings": findings,
        "duplicates": duplicates(live_b + seat_items + q_items),
        "counts": {"backlog_live": len(live_b),
                   "backlog_done": len(b_items) - len(live_b),
                   "seat_asks": len(seat_items),
                   "questions": len(q_items),
                   "findings": len(findings)},
    }
    return (1 if findings else 0), res


# -------------------------------------------------------------------- report
def report(res: dict, show_dups: bool) -> None:
    if "error" in res:
        print("spec docket: could not look — %s" % res["error"])
        return
    c = res["counts"]
    print("spec docket — %s" % res["root"])
    print("  backlog %d live (%d done) · seat asks %d · proposal questions %d · findings %d"
          % (c["backlog_live"], c["backlog_done"], c["seat_asks"], c["questions"],
             c["findings"]))
    live = [i for i in res["backlog"] if i["state"] in LIVE_STATES]
    for kind in KINDS:
        rows = [i for i in live if i["kind"] == kind]
        if not rows:
            continue
        print("\nBACKLOG · %s (%d)" % (kind, len(rows)))
        for i in rows:
            al = " (was %s)" % ", ".join(i["aliases"]) if i["aliases"] else ""
            print("  %-6s %-6s %-12s %s%s" % (i["id"], i["state"], i["owner"][:12], i["text"][:84], al))
    by_seat: Dict[str, List[str]] = {}
    for i in res["seats"]:
        by_seat.setdefault(i["where"], []).append(i["id"])
    if by_seat:
        print("\nSEAT ASKS")
        for seat in sorted(by_seat):
            ids = by_seat[seat]
            print("  %-34s %3d  %s" % (seat, len(ids), " ".join(ids[:12])
                                       + (" …" if len(ids) > 12 else "")))
    by_p: Dict[str, int] = {}
    for i in res["questions"]:
        by_p[i["where"]] = by_p.get(i["where"], 0) + 1
    if by_p:
        print("\nPROPOSAL QUESTIONS (open, per draft)")
        for p in sorted(by_p, key=lambda k: -by_p[k]):
            print("  %3d  %s" % (by_p[p], p[:100]))
    for r in res.get("deferrals_unmeasured", []):
        print("\nexpired-deferral: NOT MEASURED at %s (its git history could not be read)" % r)
    if res["findings"]:
        print("\nFINDINGS")
        for f in res["findings"]:
            print("  %-16s %-30s %-10s %s" % (f["rule"], f["where"][:30], f["id"], f["msg"]))
    d = res["duplicates"]
    if show_dups:
        print("\nPOSSIBLE DUPLICATES — review, not gated (%d)" % len(d))
        for x in d:
            print("  %s ~ %s  on %s" % (x["a"], x["b"], ", ".join(x["keys"])))
    else:
        print("\n%d possible duplicate pair(s) — `--dups` lists them" % len(d))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(),
                    help="the repo holding docs/status/BACKLOG.md (default: cwd)")
    ap.add_argument("--proposal-root", action="append", type=Path, default=[],
                    help="another repo whose docs/proposals/ the backlog's vehicles "
                         "may name, and whose active drafts' questions are read "
                         "(repeatable; e.g. ../entity-core-protocol)")
    ap.add_argument("--gate", action="store_true", help="exit 1 on a finding")
    ap.add_argument("--owed", action="store_true", help="findings, one per line")
    ap.add_argument("--dups", action="store_true",
                    help="list possible duplicates across homes (review)")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)

    root = args.root.resolve()
    code, res = scan(root, [p.resolve() for p in args.proposal_root])
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif args.owed:
        for f in res.get("findings", []):
            print("%s\t%s\t%s\t%s" % (f["rule"], f["where"], f["id"], f["msg"]))
        if "error" in res:
            print("could-not-look\t%s" % res["error"])
    else:
        report(res, args.dups)
    if code == CANNOT_LOOK:
        return CANNOT_LOOK
    return code if args.gate else 0


if __name__ == "__main__":
    sys.exit(main())
