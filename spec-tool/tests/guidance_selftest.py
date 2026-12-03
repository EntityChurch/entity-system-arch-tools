#!/usr/bin/env python3
"""guidance self-test — replayed against the incident that motivated it.

**The standing rule in this toolkit: a new gate is validated against its founding
incident, in BOTH directions, before its first number is published.** Three gates
here reported a confident clean `0` on the very incident they were built for
(`expiry` on the publication-gate rows, `census` on bare-path inference, `pins` on
its composition filter), and each was caught only by replaying it.

The incident: `AGENTS.md` at **138,626 bytes** against a 30,720-byte cap, 41 days
over, cut once to 62,763 and doubled back. Fixture sizes below are the real ones.

Two calibrations are asserted because both are easy to get wrong in the silent
direction:

* **Bytes, not code points.** This corpus is dense with multi-byte characters
  (⛔ ⭐ ⚠ — §). A `len(read_text())` count of the real file reads roughly 8%
  UNDER its true size, which for a cap check is the wrong direction — it would
  score a file clean that a loader truncates.
* **An absent tier-0 file is COULD-NOT-LOOK, never a pass.** An absent
  `AGENTS.md` is not a small one, and zero bytes is exactly what a naive
  implementation scores it.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guidance  # noqa: E402

FAILURES = []


def ok(name, cond, extra=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, extra))


def tree(tmp: Path, sizes: dict, tag: str) -> Path:
    """`{filename: byte_size}` -> a root holding files of exactly those sizes."""
    root = tmp / tag
    root.mkdir(parents=True, exist_ok=True)
    for name, n in sizes.items():
        (root / name).write_bytes(b"x" * n)
    return root


def main() -> int:
    print("guidance self-test")
    CAP = guidance.CAPS["AGENTS.md"]
    SCAP = guidance.CAPS["AGENTS-STANDARD.md"]

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # ---- THE FOUNDING INCIDENT, at its real size --------------------
        code, res = guidance.measure(tree(tmp, {
            "AGENTS.md": 138626, "AGENTS-STANDARD.md": 24062}, "incident"))
        ok("THE FOUNDING INCIDENT: 138,626 bytes is an ERROR",
           code == guidance.VIOLATIONS
           and [r["file"] for r in res["errors"]] == ["AGENTS.md"],
           (code, res.get("errors")))
        ok("...and the overage is reported, not just the verdict",
           res["errors"][0]["over"] == 138626 - CAP, res["errors"][0])

        # The partial cut that actually happened, and did NOT fix it. This is
        # the assertion that makes "cut to the cap, not partway" checkable.
        code, res = guidance.measure(tree(tmp, {
            "AGENTS.md": 62763}, "partial-cut"))
        ok("the historical PARTIAL cut (62,763) still gates",
           code == guidance.VIOLATIONS, (code, res.get("errors")))

        # ---- the other direction: the pass condition --------------------
        # Without this the rule could be "always fire" and every assertion
        # above would still pass.
        code, res = guidance.measure(tree(tmp, {
            "AGENTS.md": 8076, "AGENTS-STANDARD.md": 12000}, "small"))
        ok("a file well inside its cap is CLEAN and not even a warning",
           code == guidance.CLEAN and not res["errors"] and not res["warns"],
           (code, res["errors"], res["warns"]))

        # ---- the boundary, both sides, exactly --------------------------
        code, res = guidance.measure(tree(tmp, {"AGENTS.md": CAP}, "at-cap"))
        ok("exactly AT the cap is inside it — the standard says <=",
           code == guidance.CLEAN and not res["errors"], (code, res["errors"]))
        code, res = guidance.measure(tree(tmp, {"AGENTS.md": CAP + 1}, "over-1"))
        ok("one byte over the cap gates",
           code == guidance.VIOLATIONS, (code, res.get("errors")))

        # ---- the warn band NEVER gates ---------------------------------
        code, res = guidance.measure(tree(tmp, {
            "AGENTS.md": int(CAP * 0.95)}, "warn"))
        ok("95% of cap WARNS",
           [r["file"] for r in res["warns"]] == ["AGENTS.md"], res["warns"])
        ok("...and a warning NEVER gates",
           code == guidance.CLEAN, code)
        # Just below the band is silent, or the band means nothing.
        code, res = guidance.measure(tree(tmp, {
            "AGENTS.md": int(CAP * 0.85)}, "quiet"))
        ok("85% of cap is silent — the band has a lower edge too",
           not res["warns"] and not res["errors"], (res["warns"], res["errors"]))

        # ---- BYTES, not code points ------------------------------------
        # The real failure mode: this corpus is full of multi-byte characters,
        # so a code-point count reads UNDER the true size and scores a file
        # clean that a loader truncates. Built to be over cap in bytes and
        # under it in code points.
        root = tmp / "multibyte"
        root.mkdir(parents=True, exist_ok=True)
        # `⛔` is 3 bytes, 1 code point. Enough of them to straddle the cap.
        n = (CAP // 3) + 200
        (root / "AGENTS.md").write_text("⛔" * n, encoding="utf-8")
        raw = (root / "AGENTS.md").stat().st_size
        points = len((root / "AGENTS.md").read_text(encoding="utf-8"))
        code, res = guidance.measure(root)
        ok("the fixture really does straddle the cap (bytes over, points under)",
           raw > CAP and points < CAP, (raw, points, CAP))
        ok("BYTES decide, not code points — the silent-clean direction",
           code == guidance.VIOLATIONS, (code, raw, points))

        # ---- an ABSENT tier-0 file is COULD-NOT-LOOK, never a pass ------
        code, res = guidance.measure(tmp / "does-not-exist")
        ok("a root with no tier-0 file at all is COULD-NOT-LOOK",
           code == guidance.CANNOT_LOOK and "error" in res, (code, res))
        # But a repo that legitimately does not COMMIT the shared overlay is
        # not broken — one present file is a measurable tree, and the absence
        # is reported rather than scored.
        code, res = guidance.measure(tree(tmp, {"AGENTS.md": 1000}, "solo"))
        ok("one present file is measurable; the other is REPORTED as absent",
           code == guidance.CLEAN and res["absent"] == ["AGENTS-STANDARD.md"],
           (code, res.get("absent")))

        # ------------------------------------------------------------------
        # AN INDEX ENUMERATES ITS DIRECTORY `[2026-09-27]`
        #
        # Founding measurement: `docs/status/` held 120 files and no index, and
        # the session that found it had been hunting for the newest handoff with
        # `ls -t` — mtime, a property of the checkout and not of the document.
        # ------------------------------------------------------------------
        root = tmp / "idx"
        (root / "docs" / "status").mkdir(parents=True, exist_ok=True)
        (root / "AGENTS.md").write_bytes(b"x" * 1000)
        st = root / "docs" / "status"
        for n in ("HANDOFF-2026-09-01-a.md", "STATUS-2026-09-02-b.md"):
            (st / n).write_text("# x\n", encoding="utf-8")
        (st / "INDEX.md").write_text(
            "# index\n\n- `HANDOFF-2026-09-01-a.md` — a\n"
            "- `STATUS-2026-09-02-b.md` — b\n", encoding="utf-8")
        code, res = guidance.measure(root)
        ok("a complete INDEX is CLEAN — the pass condition",
           code == guidance.CLEAN and not res["index_errors"],
           (code, res.get("index_errors")))
        ok("...and it was actually READ, not skipped",
           [r["files"] for r in res["indexes"] if r["dir"] == "docs/status"] == [2],
           res.get("indexes"))

        (st / "BEARINGS-2026-09-03-c.md").write_text("# y\n", encoding="utf-8")
        code, res = guidance.measure(root)
        ok("THE FOUNDING INCIDENT: a file the INDEX omits is an ERROR and gates",
           code == guidance.VIOLATIONS
           and res["index_errors"][0]["missing"] == ["BEARINGS-2026-09-03-c.md"],
           (code, res.get("index_errors")))

        # No dangling rule, and that is a decision rather than an omission: every
        # such finding on the first live run was FALSE, because an index
        # legitimately backticks documents it is not listing.
        (st / "BEARINGS-2026-09-03-c.md").unlink()
        (st / "INDEX.md").write_text(
            "# index\n\nSee `AGENTS.md` and `docs/agents/GATES.md` for the rules.\n\n"
            "- `HANDOFF-2026-09-01-a.md` — a\n- `STATUS-2026-09-02-b.md` — b\n",
            encoding="utf-8")
        code, res = guidance.measure(root)
        ok("a backticked file that is NOT in this directory is not a finding",
           code == guidance.CLEAN and not res["index_errors"],
           (code, res.get("index_errors")))

        # An archive index is a RETENTION RECORD, not an enumeration. Requiring
        # it to list 85 filenames would replace a better document with a
        # directory listing — so it is out of scope, and asserted out.
        arc = root / "docs" / "archive" / "status"
        arc.mkdir(parents=True, exist_ok=True)
        for i in range(5):
            (arc / ("HANDOFF-2026-07-0%d.md" % i)).write_text("# z\n",
                                                             encoding="utf-8")
        (arc / "INDEX.md").write_text(
            "# archived\n\nThe retention criterion for each pass is stated here.\n",
            encoding="utf-8")
        code, res = guidance.measure(root)
        ok("an ARCHIVE index is out of scope — it is a retention record",
           code == guidance.CLEAN
           and not any(r["dir"].startswith("docs/archive")
                       for r in res["indexes"]),
           (code, [r["dir"] for r in res.get("indexes", [])]))

        # A directory with no index is reported, never scored — most have none.
        (st / "INDEX.md").unlink()
        code, res = guidance.measure(root)
        ok("a directory with NO index is reported, not scored",
           code == guidance.CLEAN and res["index_absent"] == ["docs/status"],
           (code, res.get("index_absent")))

        # ------------------------------------------------------------------
        # A DOCUMENT THAT DECLARES AN INTERNAL INDEX MUST INDEX ITS OWN SECTIONS
        # `[2026-09-27]`
        #
        # The reconciled ledger's board opened with "Read this first and nothing
        # else … THIS BOARD IS THE INDEX" and "~70 dated sections". Measured: 123
        # sections, 31 cited. A reader who did exactly what the document said
        # missed 92 of them.
        # ------------------------------------------------------------------
        root = tmp / "docidx"
        (root / "docs").mkdir(parents=True, exist_ok=True)
        (root / "AGENTS.md").write_bytes(b"x" * 1000)
        led = root / "docs" / "COHORT-OPEN-ITEMS.md"
        led.write_text(
            "# L\n\n## §0.0a BOARD\n\nsee `§0a` and `§0b` below\n\n"
            "## §0a first\n\nx\n\n## §0b second\n\ny\n", encoding="utf-8")
        code, res = guidance.measure(root)
        ok("a complete in-document index is CLEAN — the pass condition",
           code == guidance.CLEAN and not res["doc_index_errors"],
           (code, res.get("doc_index_errors")))
        ok("...and the sections were actually COUNTED, not skipped",
           [r["sections"] for r in res["doc_indexes"]] == [2],
           res.get("doc_indexes"))

        led.write_text(
            "# L\n\n## §0.0a BOARD\n\nsee `§0a` below\n\n"
            "## §0a first\n\nx\n\n## §0b second\n\ny\n", encoding="utf-8")
        code, res = guidance.measure(root)
        ok("THE FOUNDING INCIDENT: a section the board omits gates",
           code == guidance.VIOLATIONS
           and res["doc_index_errors"][0]["missing"] == ["§0b"],
           (code, res.get("doc_index_errors")))

        # A citation MID-SENTENCE counts. The board legitimately cites a section
        # in prose rather than in a table row, and requiring a row would file
        # findings against correct text.
        led.write_text(
            "# L\n\n## §0.0a BOARD\n\nThe app tier is closed, see §0b, and\n"
            "`§0a` is the other one.\n\n## §0a first\n\nx\n\n## §0b second\n",
            encoding="utf-8")
        code, res = guidance.measure(root)
        ok("a section cited MID-SENTENCE is indexed — no table row required",
           code == guidance.CLEAN and not res["doc_index_errors"],
           (code, res.get("doc_index_errors")))

        # The index region ends at the first non-prefix section, so a later
        # section mentioning a third one does NOT count as indexing it: an
        # evidence section citing a sibling is not the board doing its job.
        led.write_text(
            "# L\n\n## §0.0a BOARD\n\n`§0a`\n\n## §0a first\n\nsee `§0b`\n\n"
            "## §0b second\n", encoding="utf-8")
        code, res = guidance.measure(root)
        ok("a citation from a BODY section does not count as indexed",
           code == guidance.VIOLATIONS
           and res["doc_index_errors"][0]["missing"] == ["§0b"],
           (code, res.get("doc_index_errors")))

        # A repo with no such document is simply not checked.
        led.unlink()
        code, res = guidance.measure(root)
        ok("a tree with no indexed document is CLEAN, not could-not-look",
           code == guidance.CLEAN and res["doc_indexes"] == [],
           (code, res.get("doc_indexes")))

        # ---- the standard's OWN file is capped too, and differently -----
        code, res = guidance.measure(tree(tmp, {
            "AGENTS.md": 1000, "AGENTS-STANDARD.md": SCAP + 1}, "std-over"))
        ok("AGENTS-STANDARD.md has its own smaller cap and it gates",
           code == guidance.VIOLATIONS
           and [r["file"] for r in res["errors"]] == ["AGENTS-STANDARD.md"],
           (code, res.get("errors")))
        ok("...and the two caps are not the same number",
           CAP != SCAP, (CAP, SCAP))

    print()
    if FAILURES:
        print("%d FAILURE(S): %s" % (len(FAILURES), ", ".join(FAILURES)))
        return 1
    print("guidance self-test: all assertions passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
