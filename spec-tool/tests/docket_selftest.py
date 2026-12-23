#!/usr/bin/env python3
"""docket self-test — the founding incident, both directions, and every finding.

The duplicate key is replayed on the three real rows it was built for: the
core backlog's X-7 and X-8 and the ledger's D-05f-1, verbatim from the arch
tree before and at the second X-8 filing (`418ddec`). It must pair D-05f-1 with
X-8 and must NOT pair either with X-7, which shares only the section.
"""

import io
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docket  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


X7 = ("core §9.5a/§6.10 vs NTS §4.9 | core requires a marker-aware listing filter with no "
      "normative home (its §6.3 and §1.2a citations dangle); NTS keeps the tree layer "
      "type-blind | go/rust/py bind + filter at the tree handler and unbind at revision "
      "apply; keystone 44 bind, forth and smalltalk unbind (get 404), scored WARN | "
      "core_tree_delete_1 FAILs a")
X8 = ("core §9.5a | vector needs 4xx from an op a core peer answers 501 | oracle text | — | "
      "T1 | re-target. 11-06 d: both *_malformed_*_total checks SKIP at 5 of 5 keystone M1 "
      "(501) — skips count as failures")
D05F1 = ("⛔ CORE-PARAMS-PATH-TOTAL-1 (§9.5a) cannot be passed by a conformant core peer. "
         "It drives tree:extract (and names :merge), both EXTENSION-TREE §9 ops; a core peer "
         "must answer 501 unsupported_operation (§3.3) and the vector requires 4xx. Fix: a "
         "core proposal moving or re-scoping it to the ops that carry a params path. Scored "
         "OUT under core until then")


def replay():
    print("replay: the X-8 / D-05f-1 incident")
    items = [docket.Item("seat", "core-backlog", "X-7", X7, 79),
             docket.Item("seat", "core-backlog", "X-8", X8, 87),
             docket.Item("seat", "ledger", "D-05f-1", D05F1, 13003)]
    pairs = {(d["a"], d["b"]) for d in docket.duplicates(items)}
    check(("core-backlog:X-8", "ledger:D-05f-1") in pairs, "D-05f-1 pairs with X-8")
    check(not any("X-7" in a or "X-7" in b for a, b in pairs),
          "X-7 pairs with neither (it shares only §9.5a)")
    linked = [docket.Item("seat", "ledger", "D-05f-1", D05F1 + " — this is X-8", 1),
              docket.Item("seat", "core-backlog", "X-8", X8, 2)]
    check(docket.duplicates(linked) == [], "a row that already cites the other is not reported")


BACKLOG = """# BACKLOG

## Open

| id | kind | item | state | owner | vehicle | source |
|---|---|---|---|---|---|---|
| **B-1** *(was X-8)* | defect | core §9.5a vector needs 4xx from an op a core peer answers 501 | open | arch | none | core backlog X-8 |
| **B-2** | gate | a gate | open | arch-tools | — | audit |
| **B-2** | gate | the same id again | open | arch-tools | — | audit |
| **B-3** | wish | an unknown kind | open | arch | — | audit |
| **B-4** | fold | carried by a folded draft | ruled | arch | `PROPOSAL-GONE-ONE` B2 | audit |
| **B-5** | fold | carried by a live draft | open | arch | `PROPOSAL-LIVE` | audit |
| **B-6** | defect | §9.5a, something else entirely | open | arch | — | audit |
| **B-7** | blocker | short row | open |
| **B-10** | question | quotes a table: a \\| b \\| c | open | arch | none | map |
| **B-9** *(was X-8 · D-05f-1)* | defect | the same item, migrated from a second home | open | arch | none | ledger |

## Closed

| id | kind | item | state | owner | vehicle | source |
|---|---|---|---|---|---|---|
| **B-8** | fold | landed | closed | arch | `PROPOSAL-GONE-ONE` | audit |
"""

APPS = """# TRACKER — entity-apps

## Open asks

| id | ask | state |
|---|---|---|
| A-1 | CORE-PARAMS-PATH-TOTAL-1 (§9.5a): a core peer must answer 501 and the vector requires 4xx | ⬜ open |
| A-2 | something they answered | ✅ answered 12-01 |
| A-4 ✅ CLOSED 11-03 — reply received | closed in the id cell | — |
| ~~A-3~~ | struck | — |
| B-9 | a row in the backlog's namespace | open |

## Closed

| id | ask | state |
|---|---|---|
| A-0 | old | ✅ |
"""

PROPOSAL = """# PROPOSAL-LIVE

## 7. Open questions

| id | question | leaning |
|---|---|---|
| Q1 | is it open? | yes |
| Q2 | was it answered? | ✅ answered in §3 |
| ~~Q3~~ | struck | — |

| a question with no id in a table | — | — |

## 8. Other
| Q9 | not under an open heading | — |
"""


def build(base: Path, with_backlog=True) -> Path:
    root = base / "entity-system-architecture"
    st = root / "docs/status"
    st.mkdir(parents=True)
    if with_backlog:
        (st / "BACKLOG.md").write_text(BACKLOG, encoding="utf-8")
    (st / "TRACKER-entity-apps.md").write_text(APPS, encoding="utf-8")
    (st / "TRACKER-entity-core-go.md").write_text(
        "# TRACKER — go\n\n## Pass 2026-11-28\n\n| A-28a-1 | a ruling | owed by arch |\n",
        encoding="utf-8")
    (st / "TRACKER-THE-CORE-AUDIT-BACKLOG.md").write_text("# not a seat\n", encoding="utf-8")
    act = root / "docs/proposals/active/extensions"
    act.mkdir(parents=True)
    (act / "PROPOSAL-LIVE.md").write_text(PROPOSAL, encoding="utf-8")
    imp = root / "docs/proposals/implemented/core"
    imp.mkdir(parents=True)
    (imp / "PROPOSAL-GONE-ONE-WITH-A-LONG-TAIL.md").write_text("# gone\n", encoding="utf-8")
    return root


def scan_fixture():
    print("scan: every finding, and what it must not report")
    with tempfile.TemporaryDirectory() as td:
        root = build(Path(td))
        code, res = docket.scan(root, [])
        rules = {(f["rule"], f["id"]) for f in res["findings"]}
        check(code == 1, "findings make the scan exit 1")
        check(("id-collision", "B-2") in rules, "a backlog id on two rows")
        check(("backlog-vocab", "B-3") in rules, "an unknown kind is an error")
        check(("backlog-vocab", "B-7") in rules, "a short row is reported, not skipped")
        check(not any(f["id"] == "B-10" for f in res["findings"]),
              "an escaped pipe inside a cell does not split it")
        check(("dead-vehicle", "B-4") in rules, "a ruled row whose draft is implemented (prefix stem)")
        check(("dead-vehicle", "B-5") not in rules, "a live draft is not dead")
        check(("dead-vehicle", "B-8") not in rules, "a closed row is never a dead vehicle")
        check(("journal-tracker", "-") in rules
              and any(f["where"] == "entity-core-go" for f in res["findings"]
                      if f["rule"] == "journal-tracker"),
              "a tracker with no open-asks section is a journal")
        check(not any(f["where"] == "THE-CORE-AUDIT-BACKLOG" for f in res["findings"]),
              "a subject tracker is not read as a seat")
        check(("closed-in-open", "A-2") in rules, "a closed row under Open asks")
        check(("closed-in-open", "A-4") in rules, "a row closed in its id cell (BRT-2's shape)")
        check(any(f["rule"] == "id-collision" and f["where"] == "entity-apps" and f["id"] == "B-9"
                  for f in res["findings"]), "a seat row in the B- namespace")
        check(any(f["rule"] == "id-collision" and f["where"] == "backlog" and f["id"] == "B-9"
                  and "X-8" in f["msg"] for f in res["findings"]),
              "two live rows carrying one old id (X-8) are one item filed twice")
        seat_ids = {i["id"] for i in res["seats"]}
        check(seat_ids == {"A-1", "B-9"}, "seat asks: live rows only, struck and Closed skipped (%s)"
              % sorted(seat_ids))
        q = {(i["where"], i["id"]) for i in res["questions"]}
        check(q == {("PROPOSAL-LIVE", "Q1"), ("PROPOSAL-LIVE", "#4")},
              "questions: open rows under an open heading only (%s)" % sorted(q))
        b1 = [i for i in res["backlog"] if i["id"] == "B-1"][0]
        check(b1["aliases"] == ["X-8"], "the old id is kept as an alias")
        check(b1["owner"] == "arch", "the owner is read (who it waits on)")
        pairs = {(d["a"], d["b"]) for d in res["duplicates"]}
        check(("B-1", "entity-apps:A-1") in pairs, "a backlog row and a seat ask on one subject")
        check(not any("B-6" in a or "B-6" in b for a, b in pairs),
              "a shared section alone is not a duplicate")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = docket.main(["--root", str(root)])
        check(rc == 0, "reader mode exits 0 with findings")
        check("BACKLOG · defect" in out.getvalue(), "the docket prints by kind")
        with redirect_stdout(io.StringIO()):
            rc = docket.main(["--root", str(root), "--gate"])
        check(rc == 1, "--gate exits 1")

    with tempfile.TemporaryDirectory() as td:
        root = build(Path(td), with_backlog=False)
        with redirect_stdout(io.StringIO()):
            rc = docket.main(["--root", str(root), "--gate"])
        check(rc == 2, "no BACKLOG.md is could-not-look (2), never a pass")
        with redirect_stdout(io.StringIO()):
            rc = docket.main(["--root", str(root)])
        check(rc == 2, "could-not-look is 2 in reader mode too")
    with tempfile.TemporaryDirectory() as td:
        with redirect_stdout(io.StringIO()):
            rc = docket.main(["--root", td])
        check(rc == 2, "no docs/status is could-not-look")


RUST = """# TRACKER — rust

## §2 What this seat is owed by arch, ranked

1. ~~**`RS-7`**~~ ✅ ruled 2026-09-30. Owed: DELIVERY.
2. **`RS-2`** — rides the operator's question.
3. A ruling with no id of its own.

| The | first cell is a word, not an id | open |

| `RS-11` | a backticked id | open |
| _(none yet)_ | | |
| — | none — nothing has passed either way | — |

## §3 What they have given us, unasked — a tracker that only counts what we owe reads as a grievance

| A gift | not an ask | — |

## §4 Findings arch HOLDS

- **`RS-9`** — not under an open heading.
"""

LISTED = """# PROPOSAL-LISTED

## 11. Open / deferred

1. **O3 — deepening a shallow import.** open
2. ~~**O4**~~ moved.
- a question with no id
"""

# 2026-12-10: five active drafts head their open table "Open, <qualifier>"
# ("## §9 Open, for the implementers' review", "## §6 Open — and the first two
# …", "### 6.4 Open, added"). Neither heading form matched, so each draft's
# open questions read as none, and REVISION's Q4–Q8 never reached a docket.
QUALIFIED = """# PROPOSAL-QUALIFIED

## §9 Open, for the implementers' review

- **Q1** *Answered in DRAFT 2.* settled.
- **Q4** *Open.* is the smallest hash good enough?

## §10 What changed

- **Q9** not under an open heading.

### 6.4 Open, added

| id | question |
|---|---|
| Q6 | one more |

## §11 Open — and the first is the one to attack

1. **Q7** the sharpest

## §12 Opening moves

- **Q8** a heading that only begins with "open" is not one
"""


def real_run_defects():
    print("real run, 2026-12-05: the three defects the first run on the arch tree showed")
    with tempfile.TemporaryDirectory() as td:
        root = build(Path(td))
        st = root / "docs/status"
        (st / "TRACKER-entity-core-rust.md").write_text(RUST, encoding="utf-8")
        (root / "docs/proposals/active/extensions/PROPOSAL-LISTED.md").write_text(LISTED, encoding="utf-8")
        code, res = docket.scan(root, [])
        rust = {i["id"] for i in res["seats"] if i["where"] == "entity-core-rust"}
        check(rust == {"RS-2", "#3", "#4", "RS-11"},
              "a numbered list and an id-less row under an open heading are read (%s)" % sorted(rust))
        check("The" not in rust, "a capitalised word is not an id")
        check(any(f["rule"] == "closed-in-open" and f["id"] == "RS-7" for f in res["findings"]),
              "a struck list item under an open heading is closed-in-open")
        q = {i["id"] for i in res["questions"] if i["where"] == "PROPOSAL-LISTED"}
        check(q == {"O3", "#3"}, "a draft's listed questions are read, struck ones skipped (%s)" % sorted(q))
        (root / "docs/proposals/active/extensions/PROPOSAL-QUALIFIED.md").write_text(QUALIFIED, encoding="utf-8")
        code, res = docket.scan(root, [])
        q = {i["id"] for i in res["questions"] if i["where"] == "PROPOSAL-QUALIFIED"}
        check(q == {"Q4", "Q6", "Q7"},
              "an 'Open, <qualifier>' heading is an open heading; 'Answered' closes (%s)" % sorted(q))
    a = docket.Item("seat", "x", "BRO-5", "see §4 and §6 of one guide", 1)
    b = docket.Item("seat", "y", "BRO-6", "see §4 and §6 of another", 2)
    check(docket.duplicates([a, b]) == [], "bare top-level sections are not a key (§4, §6)")
    c = docket.Item("backlog", "BACKLOG", "B-1", "rides `PROPOSAL-POST-0.8.3.31-A-X` · board §0.0b", 1)
    d = docket.Item("backlog", "BACKLOG", "B-2", "see `PROPOSAL-POST-0.8.3.33-K-Y` · board §0.0c", 2)
    check(docket.duplicates([c, d]) == [], "a shared stem prefix and the ledger's §0.x are not keys")
    h = docket.Item("backlog", "BACKLOG", "B-3", "board block §0d, see §0f", 1)
    i = docket.Item("backlog", "BACKLOG", "B-4", "another row of §0d, see §0f", 2)
    check(docket.duplicates([h, i]) == [], "a board's §0d / §0f are not keys")
    e = docket.Item("backlog", "BACKLOG", "B-7", "core §5.4 is_peer_id_min → delete the MAY. Adjacent impl bug → I-3", 1)
    f = docket.Item("backlog", "BACKLOG", "B-18", "rust is_peer_id_min requires 46 chars", 2, aliases=("I-3",))
    check(docket.duplicates([e, f]) == [], "a row naming the other's OLD id is already linked")
    g = docket.Item("backlog", "BACKLOG", "B-8", "core is_peer_id_min also → I-30", 3)
    check(len(docket.duplicates([g, f])) == 1, "…but I-30 is not I-3 (boundary)")


GO_HISTORY = """# TRACKER — go

## Open asks

| id | ask | state |
|---|---|---|
| A-28e-1 | revert | filed (as last rowed, L20) |
| A-28e-2 | remove at the fold | filed (as last rowed, L21) |
| A-01a-2 | inside a `..` range | filed |
| A-27k-3 | inside a `…` range | filed |
| G-20b-4 | inside a `…3` range | ⛔ owed |
| A-25a-1 | still unanswered | filed |
| GN-3 | answered in part | filed |
| A-9-1 | closed, then re-opened | filed |
| A-7-1 | a struck close is history, not a verdict | filed |

## Closed

| id | ask | state |
|---|---|---|

# History

| A-28e-1, A-28e-2 | (revert; remove at the fold) | **superseded** by A-28g-1…3 |
| A-01a-1..3, A-01d-1..3 | rulings | **answered** by `-01-e` — closed |
| A-27k-1 … A-27k-4 | builds | **answered** by go `-27-e` |
| G-20b-1…6 | (above) | ✅ **ruled** in `-20-e` §1 |
| A-25a-1 | asked | **open**, unanswered in `-25-a`…`-25-j` |
| GN-3 | asked | ⚠ ANSWERED IN PART |
| A-9-1 | asked | **withdrawn** |
| A-9-1 | asked again | **filed** |
| ~~A-7-1~~ | old | withdrawn |
"""


def closed_in_history():
    print("closed-in-history: the 12-05 migration closed only a cell's first id")
    with tempfile.TemporaryDirectory() as td:
        root = build(Path(td))
        (root / "docs/status/TRACKER-entity-core-go.md").write_text(GO_HISTORY, encoding="utf-8")
        code, res = docket.scan(root, [])
        hit = {f["id"] for f in res["findings"]
               if f["rule"] == "closed-in-history" and f["where"] == "entity-core-go"}
        for rid, why in (("A-28e-1", "the first id of a list"),
                         ("A-28e-2", "the second id of a list (A-28e's shape)"),
                         ("A-01a-2", "inside `A-01a-1..3`"),
                         ("A-27k-3", "inside `A-27k-1 … A-27k-4`"),
                         ("G-20b-4", "inside `G-20b-1…6`")):
            check(rid in hit, "closed by history: %s" % why)
        for rid, why in (("A-25a-1", "`unanswered` is not `answered`"),
                         ("GN-3", "answered in part is not closed"),
                         ("A-9-1", "the last history row wins: re-filed after a withdrawal"),
                         ("A-7-1", "a struck history row is not read")):
            check(rid not in hit, "not closed: %s" % why)
        live = {i["id"] for i in res["seats"] if i["where"] == "entity-core-go"}
        check(not (live & hit), "a row closed by history is not counted live")
        check(live == {"A-25a-1", "GN-3", "A-9-1", "A-7-1"}, "go's live asks (%s)" % sorted(live))
    check(docket.ids_in("A-01a-1..3, A-01d-1..3") ==
          ["A-01a-1", "A-01a-2", "A-01a-3", "A-01d-1", "A-01d-2", "A-01d-3"], "ids_in expands `..`")
    check(docket.ids_in("A-29l-1 / A-30b-1") == ["A-29l-1", "A-30b-1"], "ids_in reads a `/` list")
    check(docket.ids_in("A-5-9…2") == ["A-5-9"], "a backwards range is the first id alone")


def bare_open_heading():
    print("a draft whose question section is titled only \"Open\"")
    with tempfile.TemporaryDirectory() as td:
        root = build(Path(td))
        (root / "docs/proposals/active/extensions/PROPOSAL-BARE.md").write_text(
            "# PROPOSAL-BARE\n\n## 6. Open\n\n1. Secrets.\n2. Upgrade order.\n\n"
            "## 7. Opening remarks\n\n1. not a question\n", encoding="utf-8")
        code, res = docket.scan(root, [])
        got = sorted(i["id"] for i in res["questions"] if i["where"] == "PROPOSAL-BARE")
        check(got == ["#1", "#2"], "`## 6. Open` is read; `## 7. Opening remarks` is not (%s)" % got)


def stem_is_not_a_state():
    print("a status word inside a cited stem is not the row's state")
    # Arch 12-06: a row citing ROUTING-…-LANE-2-IS-DONE-… read as closed, and the gate went red
    # on an ask filed that minute. A code span is a name, never a status.
    with tempfile.TemporaryDirectory() as td:
        t = Path(td) / "TRACKER-entity-x.md"
        t.write_text("# x\n\n## Open asks\n\n| id | ask | state |\n|---|---|---|\n"
                     "| K-1 | re-measure | filed in `ROUTING-2026-12-06-f-x-LANE-2-IS-DONE-AND-CLOSED` |\n"
                     "| K-2 | rule it | DONE 12-06 |\n", encoding="utf-8")
        items, findings, _ = docket.read_tracker(t)
        closed = sorted(f["id"] for f in findings if f["rule"] == "closed-in-open")
        check(closed == ["K-2"], "DONE in a cited stem is not closed; DONE as the state is (%s)" % closed)


def _commit(repo: Path, when: str, msg: str):
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when,
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", msg], check=True, env=env)


def expired_deferral():
    print("expired-deferral: a next-cut deferral outlives the cut it waited for")
    # Arch 12-21: -C's wording rows 57-68 said *for fold at the next cut* and
    # waited through three to five cuts. Rows 57/58 were written at 08:24 on
    # 12-09 and 0.8.4.14 landed at 15:35 the same day, so a same-day cut counts.
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "entity-core-protocol"
        (repo / "specs").mkdir(parents=True)
        act = repo / "docs/proposals/active"
        act.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        spec = repo / "specs/ENTITY-CORE-PROTOCOL.md"
        spec.write_text("# core\n\n**Version**: 0.8.4.13\n", encoding="utf-8")
        prop = act / "PROPOSAL-POST-0.8.4-X-A-DRAFT.md"
        body = ("# X\n\n**Status:** DRAFT 1 — 2026-12-06.\n\n"
                "## §11 Amendment 5 — 2026-12-09: rows 57-60\n\n"
                "| kind | rows | state |\n|---|---|---|\n"
                "| wording | 57, 58 | **for fold** at the next cut |\n")
        prop.write_text(body, encoding="utf-8")
        _commit(repo, "2026-12-09T08:24:00-0600", "Am. 5")
        f, u = docket.expired_deferrals([repo])
        check(f == [] and u == [], "no cut since the deferral: no finding (%d)" % len(f))
        spec.write_text("# core\n\n**Version**: 0.8.4.14\n", encoding="utf-8")
        _commit(repo, "2026-12-09T15:35:00-0600", "fold 0.8.4.14")
        f, u = docket.expired_deferrals([repo])
        check([x["rule"] for x in f] == ["expired-deferral"] and f[0]["line"] == 9,
              "a cut the same afternoon expires it (%s)" % [x["line"] for x in f])
        check("1 core cut(s)" in f[0]["msg"] if f else False, "the cut is counted")
        prop.write_text(body + "\n## §17 Fold record — 2026-12-21, rows 57-70\n\n"
                        "- Wording rows 57, 58 were *for fold at the next cut*.\n",
                        encoding="utf-8")
        _commit(repo, "2026-12-21T18:14:00-0600", "fold record")
        f, u = docket.expired_deferrals([repo])
        check(f == [], "a fold record after it discharges it, and the record's own "
                       "mention is not a deferral (%d)" % len(f))
        prop.write_text(prop.read_text(encoding="utf-8") +
                        "\n## §18 Amendment 11 — 2026-12-22: row 71\n\n"
                        "| wording | 71 | **for fold** at the next cut |\n", encoding="utf-8")
        _commit(repo, "2026-12-22T09:00:00-0600", "Am. 11")
        f, u = docket.expired_deferrals([repo])
        check(f == [], "a deferral after the fold record waits for its own cut (%d)" % len(f))
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "not-a-repo"
        (repo / "specs").mkdir(parents=True)
        (repo / "docs/proposals/active").mkdir(parents=True)
        (repo / "specs/ENTITY-CORE-PROTOCOL.md").write_text("**Version**: 1\n", encoding="utf-8")
        f, u = docket.expired_deferrals([repo])
        check(f == [] and u == [str(repo)], "unreadable history is NOT MEASURED, never clean")


def main():
    expired_deferral()
    stem_is_not_a_state()
    replay()
    scan_fixture()
    real_run_defects()
    closed_in_history()
    bare_open_heading()
    if FAILED:
        print("docket selftest: %d FAILED" % len(FAILED))
        return 1
    print("docket selftest: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
