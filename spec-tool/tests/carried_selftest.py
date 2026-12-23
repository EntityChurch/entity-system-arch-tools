#!/usr/bin/env python3
"""carried self-test — every backlog row homed to a fold is in the fold's index.

The founding incident (2026-11-09): E-9 and E-10 were routed as "carried into
the index" and lived only on the backlog; found by reading the backlog by hand
before the fold. The first hand pass of the same diff (2026-11-10) then found
five of nine IDENTITY-homed rows absent, three of them homed to a section
(`repair set §8`) that exists and did not hold them. So a section that EXISTS
is not evidence, and a section with subsections is not even a pointer.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import carried  # noqa: E402

FAILURES = []


def ok(name, cond, extra=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, extra))


TRACKER = """# T

| id | finding | home |
|---|---|---|
| E-1 | rolls back | IDENTITY repair set §8 |
| E-2 | no sync road | repair set §8 |
| **E-9** *(go G-A3, 11-06 d)* | recovery | **→ repair set §7.11** |
| E-12 | cited by section | → IDENTITY 3.14, repair set §7.12 |
| E-13 | done | **✅ FOLDED IDENTITY 3.13.**
| E-21 | struck then closed | ~~repair set §8.2~~ **CLOSED 11-09: §7.9 rule 3** |
| E-30 | elsewhere | CONTINUATION revision |
| E-31 | nowhere | hygiene, next IDENTITY revision |
| E-32 | wrong section | → repair set §7.99 |
| E-33 | home split by a pipe | ~~repair set §8.2~~ **CLOSED 11-09** | → next IDENTITY revision |
| E-34 | home split, carried | repair set §7.12 | → IDENTITY 3.14 |

| id | where | next |
|---|---|---|
| **F214** *(keystone A-K09a-2)* | core | the identity check can; → next core revision |
"""

PROPOSAL = """# P

## 7. Rulings

### 7.11 The mint set

ruled (backlog E-9).

### 7.12 A handoff

text.

## 8. The index

### 8.1 Ruled

nothing named here but E-10 and E-12a.
"""

BACKLOG = """# B

| id | kind | item | state | owner | vehicle | source |
|---|---|---|---|---|---|---|
| **B-1** | question | homed by its source | closed | arch | none | IDENTITY repair set |
| **B-2** | defect | homed, state says withdrawn | withdrawn — a reason | arch | none | IDENTITY |
| **B-3** | defect | homed, still open | open | arch | none | IDENTITY |
| **B-4** | defect | the word closed in the item only, open | open | arch | none | closed in prose, IDENTITY |
| **B-5** | question | an item holding an escaped \\| pipe | closed | arch | none | IDENTITY |
"""

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    t, p = tmp / "T.md", tmp / "P.md"
    t.write_text(TRACKER, encoding="utf-8")
    p.write_text(PROPOSAL, encoding="utf-8")

    code, res = carried.scan(t, p, ["IDENTITY", "repair set"])
    by = {r["id"]: r for r in res["rows"]}

    print("which rows are homed here")
    ok("a row homed elsewhere is not judged", "E-30" not in by, by.get("E-30"))
    ok("a closed row is not judged (FOLDED)", by.get("E-13", {}).get("state") == "closed",
       by.get("E-13"))
    ok("CLOSED after a struck home is closed, the struck text is not the home",
       by.get("E-21", {}).get("state") == "closed", by.get("E-21"))

    print("\nwhat counts as carried")
    ok("an id the proposal cites is carried", by["E-9"]["state"] == "carried", by["E-9"])
    ok("a leaf section named by the home is carried-by-section, to be opened",
       by["E-12"]["state"] == "carried-by-section", by["E-12"])
    ok("THE INCIDENT: a section WITH SUBSECTIONS is not evidence",
       by["E-1"]["state"] == "homed-not-carried", by["E-1"])
    ok("...for every row homed to it", by["E-2"]["state"] == "homed-not-carried", by["E-2"])
    ok("an id is matched whole: E-10 in the text does not carry E-1",
       by["E-1"]["state"] != "carried")
    ok("a home with no section and no citation is not carried",
       by["E-31"]["state"] == "homed-not-carried", by["E-31"])
    ok("a section the proposal does not have is not carried",
       by["E-32"]["state"] == "homed-not-carried", by["E-32"])
    ok("findings make the scan VIOLATIONS", code == carried.VIOLATIONS, code)

    print("\nthe shapes the real tracker has")
    ok("a row with no trailing pipe is read, and does NOT end the table",
       by.get("E-13", {}).get("state") == "closed" and "E-32" in by and "E-34" in by,
       sorted(by))
    ok("a home split across cells is read whole (CLOSED in the first part)",
       by.get("E-33", {}).get("state") == "closed", by.get("E-33"))
    ok("a home split across cells finds its section in any part",
       by.get("E-34", {}).get("state") == "carried-by-section", by.get("E-34"))
    ok("a home term is case-sensitive: prose 'identity' does not home a core row",
       "F214" not in by and "A-K09a-2" not in by, sorted(by))
    code2, res2 = carried.scan(t, p, ["core revision"])
    ids2 = [r["id"] for r in res2.get("rows", [])]
    ok("the id is the FIRST token (F214), never a seat id in the attribution",
       ids2 == ["F214"], ids2)

    print("\na backlog's own state column")
    bl = tmp / "B.md"
    bl.write_text(BACKLOG, encoding="utf-8")
    code3, res3 = carried.scan(bl, p, ["IDENTITY"])
    by3 = {r["id"]: r for r in res3.get("rows", [])}
    ok("a row whose state cell is `closed` is not judged",
       by3.get("B-1", {}).get("state") == "closed", by3.get("B-1"))
    ok("...nor one whose state is `withdrawn`, with a reason after it",
       by3.get("B-2", {}).get("state") == "closed", by3.get("B-2"))
    ok("an escaped pipe inside a cell is not a column: the state is still read",
       by3.get("B-5", {}).get("state") == "closed", by3.get("B-5"))
    ok("an open row is still judged", by3.get("B-3", {}).get("state") == "homed-not-carried",
       by3.get("B-3"))
    ok("the word in the home's prose is not a state: lowercase `closed` there closes nothing",
       by3.get("B-4", {}).get("state") == "homed-not-carried", by3.get("B-4"))

    print("\ncould-not-look is not clean")
    code, res = carried.scan(t, p, ["NO-SUCH-HOME"])
    ok("a home term that matches no row is 2, never a clean 0",
       code == carried.CANNOT_LOOK, (code, res.get("error")))
    code, res = carried.scan(tmp / "missing.md", p, ["IDENTITY"])
    ok("a missing tracker is 2", code == carried.CANNOT_LOOK, code)
    code, res = carried.scan(t, tmp / "missing.md", ["IDENTITY"])
    ok("a missing proposal is 2", code == carried.CANNOT_LOOK, code)

    p.write_text(PROPOSAL + "\nE-1, E-2, E-31, E-32 and E-12 are carried here.\n",
                 encoding="utf-8")
    code, res = carried.scan(t, p, ["IDENTITY", "repair set"])
    ok("every homed row cited -> clean", code == carried.CLEAN,
       [r for r in res["rows"] if r["state"] not in ("carried", "closed")])

print()
if FAILURES:
    print("FAILED: %d" % len(FAILURES))
    raise SystemExit(1)
print("carried self-test: all invariants hold")
