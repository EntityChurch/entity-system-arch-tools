#!/usr/bin/env python3
"""contract — does a core proposal say what a counterparty observes, and grade itself against the design contract?

    spec contract --proposal-root ../entity-core-protocol          # reader, exits 0
    spec contract --proposal-root … --gate                         # 0 clean · 1 findings · 2 could-not-look
    spec contract --proposal-root … PROPOSAL.md [PROPOSAL.md …]    # just these files
    spec contract --proposal-root … --json

WHAT IT ASKS, AND WHY

The core's design contract (`PROPOSAL-POST-0.8.3.26-THE-CORE-STATES-THE-DESIGN-CONTRACT-EVERY-CHANGE-IS-GRADED-AGAINST`,
adopted 2026-11-12) says every core proposal grades itself against DC-1…DC-20 in its header, and that *a breaks stops
the proposal*. Nothing checked it. Of the fifteen core proposals written after 0.8.4, none carried the grading, and one
of them, `-I`, folded a rule no counterparty could observe: a local context flag that kept a peer's own background
dispatches from dialing, whose only consumer was an application's timer policy. It broke DC-10 (*the core legislates
what a counterparty can observe, or what harms a counterparty; everything else is the peer's*) and DC-13 (the core is
irreducible), went from draft to fold in under seven hours, and was removed at 0.8.4.15. So a core proposal carries
two header lines:

    **Counterparty:** what a remote peer observes because of this change — bytes, a response or code, state it reads —
                      or the harm to a counterparty it prevents
    **Contract:** DC-10 holds — … · DC-13 holds — … · (every other principle that bends or breaks, named)

**`Counterparty: none …` is a finding, `local-only`**: a core rule no counterparty observes is the peer's, not the
core's. A proposal that adds no peer rule (a removal, an editorial move, a document split) writes
`**Counterparty:** n/a — <why>`, which is a disposition and passes.

**The Contract line names DC-10 and DC-13 explicitly**, because those two are the questions `-I` never asked. A line
that says only *"every principle holds"* is a finding, `unnamed`: it is the form of an answer without the question.
A Contract line that says a principle **breaks** needs an `**Overturns:**` line naming the break as the point of the
proposal (the contract's Q-4); without one it is `breaks`.

**A third question, from 2026-12-11: is this core at all, or our use of it?** (casebook `AP-25` question one, fourth
shape.) Arch kept answering a defect in how an EXTENSION uses the core with a core patch: on 2026-12-10 a rule that no
handler may hold a write grant over the capability prefixes was proposed when landed §6.2 already says what such a grant
reaches and that who holds one is the operator's call; the same day a backlog row called §6.8 "in tension with itself"
by reading one sentence without the next. So every core proposal, and every amendment section, dated from
`LANDED_FROM` on, carries:

    **Landed:** what the landed core text already says on this subject (cite the §), read whole, and why it does not
                decide the case — or `n/a — <why>` (a removal, an editorial move)

A missing line is `no-landed`; one that cites no `§` and is not an `n/a — <why>` is `uncited`. Dated so the history
is not re-judged: a proposal by the first date in its Status line, an amendment by its `## §N Amendment K — DATE`
heading.

WHAT IT DOES NOT DECIDE

Whether the grading is TRUE. This checks that the question was asked in writing, where a reviewer reads it first. A
proposal whose status is REMOVED, WITHDRAWN, DECLINED or SUPERSEDED is history, and is not judged; so is one in
`implemented/` whose Status line is dated before the contract's adoption (`CONTRACT_FROM`) and that carries no amendment
dated after it.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

CANNOT_LOOK = 2
FIELD_RE = re.compile(r"^\*\*([A-Za-z][A-Za-z ]*?):\*\*\s*(.*)$")
RETIRED_RE = re.compile(r"\b(REMOVED|WITHDRAWN|DECLINED|SUPERSEDED)\b")
BREAKS_RE = re.compile(r"\bbreaks?\b", re.I)
REQUIRED_DC = ("DC-10", "DC-13")
LANDED_FROM = "2026-12-11"
# The contract was adopted on this date (its own Status line). A proposal FOLDED before it is history: it was never
# asked the questions, and asking them now changes nothing, because nothing is left to fold. Judging it whenever its
# record is edited (a status correction, a citation fix) made every such edit red on a grading nobody owed.
CONTRACT_FROM = "2026-11-12"
DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
AMEND_RE = re.compile(r"^## §\d+ Amendment \d+ — (\d{4}-\d{2}-\d{2})", re.M)
LANDED_LINE_RE = re.compile(r"^\*\*Landed:\*\*\s*(.*)$", re.M)


def landed_finding(value: Optional[str], where: str) -> Optional[str]:
    """None when the Landed answer is present and cited; else the finding."""
    if value is None or not value.strip():
        return ("no-landed — %s: no **Landed:** line. What does landed core already say on this subject, and why does it "
                "not decide the case? (AP-25 q1: is this core, or our use of it?)" % where)
    v = value.strip()
    if v.lower().startswith("n/a"):
        return None if len(v) >= len("n/a — ") + 8 else "uncited — %s: **Landed:** n/a without a reason" % where
    if "§" not in v:
        return "uncited — %s: **Landed:** names no § of the landed text" % where
    return None


def amendments(text: str):
    """(heading, date, body) for each `## §N Amendment K — DATE` section."""
    ms = list(AMEND_RE.finditer(text))
    for k, m in enumerate(ms):
        end = len(text)
        nxt = re.compile(r"^## ", re.M).search(text, m.end())
        if nxt:
            end = nxt.start()
        yield text[m.start():text.index("\n", m.start())], m.group(1), text[m.end():end]


def header(text: str) -> Dict[str, str]:
    """The `**Field:** value` header, a field running until the next field, a blank line or `---`."""
    out: Dict[str, str] = {}
    cur: Optional[str] = None
    for line in text.splitlines()[:80]:
        if line.strip() in ("", "---"):
            if out:
                cur = None
                if line.strip() == "---":
                    break
            continue
        m = FIELD_RE.match(line)
        if m:
            cur = m.group(1).strip()
            out[cur] = m.group(2)
        elif cur:
            out[cur] += " " + line.strip()
    return out


def judge(path: Path) -> Dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    fields = header(text)
    status = fields.get("Status", "")
    findings: List[str] = []
    if RETIRED_RE.search(status[:200]):
        return {"proposal": path.name, "state": "retired", "findings": []}
    # Folded before the contract existed, and no amendment since: history, by the same dating as the Landed line. An
    # amendment written after adoption is still owed its grading, so it keeps the proposal judged.
    first = DATE_RE.search(status)
    if (path.parent.name == "implemented" and first and first.group(1) < CONTRACT_FROM
            and not any(date >= CONTRACT_FROM for _, date, _ in amendments(text))):
        return {"proposal": path.name, "state": "retired", "findings": []}
    cp = fields.get("Counterparty", "").strip()
    no_rule = cp.lower().startswith("n/a")
    if not cp:
        findings.append("no **Counterparty:** line — what does a remote peer observe? (DC-10)")
    elif cp.lower().startswith("none"):
        findings.append("local-only — no counterparty observes it, so it is the peer's, not the core's (DC-10)")
    elif no_rule and len(cp) < len("n/a — ") + 8:
        findings.append("**Counterparty:** n/a without a reason")
    ct = fields.get("Contract", "").strip()
    if not ct:
        findings.append("no **Contract:** line — the grading against DC-1…DC-20 (contract §3)")
    else:
        if not no_rule:
            missing = [d for d in REQUIRED_DC if not re.search(r"\b%s\b" % d, ct)]
            if missing:
                findings.append("unnamed — the Contract line does not answer %s" % ", ".join(missing))
        if BREAKS_RE.search(ct) and not fields.get("Overturns", "").strip():
            findings.append("breaks — a principle breaks and no **Overturns:** line names it (contract Q-4)")
    d = DATE_RE.search(status)
    if d and d.group(1) >= LANDED_FROM:
        f = landed_finding(fields.get("Landed"), "the proposal")
        if f:
            findings.append(f)
    for heading, date, body in amendments(text):
        if date >= LANDED_FROM:
            m = LANDED_LINE_RE.search(body)
            f = landed_finding(m.group(1) if m else None, heading[3:60])
            if f:
                findings.append(f)
    return {"proposal": path.name, "state": "FINDINGS" if findings else "ok", "findings": findings}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="spec contract", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("files", nargs="*", help="proposal files (default: every active proposal)")
    ap.add_argument("--proposal-root", required=True, help="the core repo (entity-core-protocol)")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    root = Path(a.proposal_root).resolve()
    if a.files:
        files = [Path(f).resolve() for f in a.files]
        absent = [f for f in files if not f.is_file()]
        if absent:
            print("spec contract: COULD NOT LOOK — no such file: %s" % ", ".join(str(f) for f in absent))
            return CANNOT_LOOK
    else:
        active = root / "docs" / "proposals" / "active"
        if not active.is_dir():
            print("spec contract: COULD NOT LOOK — no %s" % active)
            return CANNOT_LOOK
        files = sorted(active.glob("PROPOSAL-*.md"))
        if not files:
            print("spec contract: COULD NOT LOOK — %s holds no proposal" % active)
            return CANNOT_LOOK
    results = [judge(f) for f in files]
    bad = [r for r in results if r["state"] == "FINDINGS"]

    if a.json:
        print(json.dumps(results, indent=2))
    else:
        print("spec contract — %d core proposal(s): does each say what a counterparty observes, and grade itself?"
              % len(results))
        for r in bad:
            print("  %s" % r["proposal"][:100])
            for f in r["findings"]:
                print("      %s" % f)
        print("%d judged · %d ok · %d with findings · %d retired"
              % (len(results), sum(r["state"] == "ok" for r in results), len(bad),
                 sum(r["state"] == "retired" for r in results)))
        print("a graded header is evidence the question was ASKED, never that the answer is right.")
        if not a.gate:
            print("reader mode — exits 0; --gate enforces it.")
    return 1 if (a.gate and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
