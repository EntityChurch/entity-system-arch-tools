#!/usr/bin/env python3
"""asks self-test — the founding incident is a fixture.

HANDOFF-2026-11-16-f §3 put two design calls before the operator (*"H4 and H8 …
Keep or drop?"*) beside one that was theirs (*"Whether items 2 and 3 land before
the release"*). A gate that passes the first has failed at its one job.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import asks  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


FOUNDING = """# HANDOFF

## §3 For the operator

- **H4 and H8** reverse deliberate 0.8.3.26 rulings. Keep or drop?
- **Whether items 2 and 3 land before the release.** That is your triage. [release]

## §4 Measured today

- go is clean.
"""

TABLE = """# BEARINGS

## For the operator

| item | question |
|---|---|
| G-3 | report every red gate? |
| order | which lands first [priority] |

## Next
| a | b |
|---|---|
| x | not addressed |
"""

INLINE = """# PLAN

The release call is the operator's decision. [release]
Whether H9 survives is the operator's decision.
> Whether H4 survives was the operator's decision (quoted history).
~~Held for the operator~~ — withdrawn.
Brought to the operator 2026-11-14; not ruled.
"""

BOLD = """# HANDOFF

**⛔ For the operator: before or after the release?**
- ship it first? [priority]
- is DC-6 right?

- an ordinary list after a blank line.
"""


def run():
    print("founding incident")
    got = asks.scan_text(FOUNDING)
    check(len(got) == 1 and "H4 and H8" in got[0]["text"],
          "the untagged design call is the finding, the tagged release call is not")
    check(all("go is clean" not in g["text"] for g in got), "a later section is not addressed")

    print("tables")
    got = asks.scan_text(TABLE)
    check([g["text"][:6] for g in got] == ["| G-3 "],
          "an untagged row is found; the header, the separator and a tagged row are not")

    print("inline")
    got = [g["text"] for g in asks.scan_text(INLINE)]
    check(any("H9" in t for t in got), "an inline 'operator's decision' with no tag is found")
    check(any("Brought to the operator" in t for t in got), "'brought to the operator' is found")
    check(not any("release call" in t for t in got), "a tagged inline call is not")
    check(not any("quoted history" in t for t in got), "a blockquote is history, not read")
    check(not any("withdrawn" in t for t in got), "struck-through text is not read")

    print("bold lead line")
    got = [g["text"] for g in asks.scan_text(BOLD)]
    check(got == ["- is DC-6 right?"], "a bold 'For the operator' line opens a block until a blank line")

    print("a title is not a section")
    got = asks.scan_text("# HANDOFF — the glossary, for the operator to review\n\n- a measured count.\n")
    check(got == [], "a level-1 title saying 'for the operator' addresses nothing below it")

    print("an item is its lead line and its continuation lines")
    # HANDOFF-2026-11-20-a §4: the tag opened the bullet, and the wrapped line
    # carrying "The operator decides" was read as an untagged item of its own.
    wrapped = ("## §4 Open\n\n"
               "- `[priority]` **Folding the removal ahead of the proposal.** It only frees peers.\n"
               "  A partial fold gets no marker. The operator decides. Arch recommends it.\n"
               "- **H4** reverses a ruling. The operator decides,\n"
               "  and no tag is anywhere in this item.\n")
    got = [g["line"] for g in asks.scan_text(wrapped)]
    check(got == [5], "a tag on the lead line covers its continuation; an untagged wrapped item is reported once")

    print("a tag in the cited item's one home counts")
    # HANDOFF-2026-12-10-f (immutable) said B-522 was "the operator's call" with
    # no tag; the remedy is the tag on B-522's backlog row, never an edit there.
    cites = ("## §2 Open\n\n"
             "- **B-522**: working it opens a track, which is the operator's call.\n"
             "- **B-900**: the operator's call, and nothing tags it anywhere.\n")
    got = [g["line"] for g in asks.scan_text(cites, {"B-522"})]
    check(got == [4], "an item citing a tagged backlog row is covered; one citing an untagged row is not")
    check([g["line"] for g in asks.scan_text(cites)] == [3, 4],
          "with no backlog read, both are findings")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        st = root / "docs" / "status"
        st.mkdir(parents=True)
        (st / "BACKLOG.md").write_text(
            "| **B-522** | defect | `[track]` x | open | arch | - | - |\n"
            "| **B-900** | defect | ~~`[track]`~~ y | open | arch | - | - |\n", encoding="utf-8")
        check(asks.backlog_tags(root) == {"B-522"}, "a struck-through tag is not a tag")
        (st / "HANDOFF-2026-12-10-f-x.md").write_text(cites, encoding="utf-8")
        check(asks.main(["--root", str(root), "--gate"]) == 1, "the untagged one still gates")

    print("files and could-not-look")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        st = root / "docs" / "status"
        st.mkdir(parents=True)
        (st / "HANDOFF-2026-11-10-a-old.md").write_text(FOUNDING, encoding="utf-8")
        (st / "HANDOFF-2026-11-20-a-new.md").write_text(FOUNDING, encoding="utf-8")
        (st / "TRACKER-x.md").write_text(FOUNDING, encoding="utf-8")
        check([p.name for p in asks.dated_files(st, "2026-11-17")] == ["HANDOFF-2026-11-20-a-new.md"],
              "only dated documents on or after --since are read; a tracker is not dated")
        check(asks.main(["--root", str(root), "--gate"]) == 1, "an untagged item gates (exit 1)")
        check(asks.main(["--root", str(root)]) == 0, "reader mode exits 0")
        check(asks.main(["--root", str(root / "nowhere"), "--gate"]) == asks.CANNOT_LOOK,
              "no status directory is could-not-look (2)")
        check(asks.main([str(root / "nope.md"), "--gate"]) == asks.CANNOT_LOOK,
              "a missing named file is could-not-look (2)")

    if FAILED:
        print("asks selftest: %d FAILED" % len(FAILED))
        sys.exit(1)
    print("asks self-test: all invariants hold")


if __name__ == "__main__":
    run()
