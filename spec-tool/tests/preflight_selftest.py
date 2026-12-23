#!/usr/bin/env python3
"""preflight self-test. The two cases are the 11-20 and 11-25 device incidents' shapes: a MUST whose
subject wrapped onto the next line, and a new field inside a type block."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import preflight  # noqa: E402

FAILED = []


def check(cond, msg):
    print("  %s %s" % ("ok  " if cond else "FAIL", msg))
    if not cond:
        FAILED.append(msg)


DOC = """# Proposal

- **An id is adopted only from the person's own peers `[MUST]`.** A copy keeps its id when the
  host made a decision admitting that peer as their device.
- A plain bullet with no rule in it.

```
decision-request := {
  outcome:    "ignore" | "track",
  own_device: <primitive/bool>?
}
```
"""

print("classify")
check(preflight.classify("specs/extensions/X.md") == "spec", "specs/ is spec")
check(preflight.classify("docs/proposals/active/x/P.md") == "proposal", "docs/proposals/ is proposal")
check(preflight.classify("docs/research/explorations/E.md") == "exploration", "explorations publish")
check(preflight.classify("docs/research/reviews/R.md") == "internal", "other research is internal")
check(preflight.classify("docs/outbox/ROUTING-x.md") == "packet", "outbox is packet")

# packet header: the header is everything above the first `## `, not 12 lines
_long = "# t\n\n**To:** `a`\n**From:** `b`\n" + "".join("**cc:** `c%d`\n" % i for i in range(6)) + \
        "**Re:** x\n(y)\n(z)\n(w)\n**Tip:** here\n\n## The ask\n**Tip:** not this one\n"
check(preflight.packet_header_missing(_long) == [], "a Tip on line 15 of a long header is read")
_noTip = "# t\n\n**To:** `a`\n**From:** `b`\n\n## The ask\n**Tip:** quoted in the body\n"
check(preflight.packet_header_missing(_noTip) == ["**Tip:**"], "a Tip inside a section is not the header's")

check(preflight.classify(".release-removals") == "published", "the release-removals list is held to the published bar")
check(preflight.classify(".spec-pointer-map.json") == "internal", "the pointer map is internal")
check(preflight.classify("weird/place.md") == "unclassified", "an unknown path is unclassified, not skipped")
check(preflight.classify("ROADMAP-X.md", {"ROADMAP-X.md"}) == "published", "a declared doc is published whatever its name")
check(preflight.classify("ROADMAP-X.md", {"OTHER.md"}) == "unclassified", "an undeclared unknown stays unclassified")
check(preflight.classify("specs/a/README.md", {"specs/a/README.md"}) == "spec", "the prefix table wins over the declaration")

print("pointers gate")
check(preflight.needs_pointers({"spec": ["specs/ENTITY-CORE-PROTOCOL.md"]}), "a spec edit runs pointers")
check(preflight.needs_pointers({"guide": ["guides/G.md"]}), "a guide edit runs pointers")
check(not preflight.needs_pointers({"internal": ["docs/status/X.md"]}), "an internal edit does not")
_runs = preflight.pointer_runs(Path("/a"), Path("/c"))
check([r[2] for r in _runs] == [Path("/a"), Path("/c")], "pointers runs from BOTH roots: each corpus keeps its own map")
check(_runs[0][1][-2:] == ["/c", "--gate"] and _runs[1][1][-2:] == ["/a", "--gate"],
      "each run reaches the other corpus, gated (the core's 41 pins were read by no gate)")

print("tracking gates")
import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as td:
    r = Path(td)
    check(preflight.tracking_gates(["docs/status/X.md"], r) == [], "no INDEX, no backlog: neither gate (could not look is not a commit's fault)")
    (r / "docs/status").mkdir(parents=True)
    (r / "docs/status/INDEX.md").write_text("x")
    check(preflight.tracking_gates(["docs/status/HANDOFF-x.md"], r) == ["guidance"], "a dated doc runs guidance (the 68-unlisted incident)")
    check(preflight.tracking_gates(["AGENTS.md"], r) == ["guidance"], "a tier-0 edit runs guidance (its byte cap)")
    check(preflight.tracking_gates(["specs/X.md"], r) == [], "a spec edit runs neither")
    (r / "docs/status/BACKLOG.md").write_text("x")
    check(preflight.tracking_gates(["docs/status/TRACKER-entity-x.md"], r) == ["guidance", "docket"], "a tracker edit runs both")
    check(preflight.tracking_gates(["docs/agents/GATES.md"], r) == ["guidance"], "docs/agents runs guidance only")
print("blocks")
lines = DOC.splitlines()
bl = preflight.blocks(lines)
rule = [b for b in bl if not b[2] and "MUST" in " ".join(lines[b[0] - 1:b[1]])]
check(len(rule) == 1 and "device" in " ".join(lines[rule[0][0] - 1:rule[0][1]]),
      "a wrapped MUST is one block, and its subject is in it")
fields = [lines[b[0] - 1] for b in bl if b[2] and preflight._FIELD.match(lines[b[0] - 1])]
check(any("own_device" in f for f in fields), "a field in a type block is found")

print("added line numbers")
diff = "+++ b/p.md\n@@ -3,0 +4,2 @@\n+a\n+b\n"
check(preflight.added_line_numbers(diff) == {"p.md": {4, 5}}, "hunk headers give the new file's lines")

print("untracked files")
import subprocess, tempfile
with tempfile.TemporaryDirectory() as d:
    r = Path(d)
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    (r / "a.md").write_text("x\n")
    subprocess.run(["git", "-C", str(r), "add", "a.md"], check=True)
    subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a"], check=True)
    (r / "new.md").write_text("# P\n\n- A peer **MUST** refuse it.\n")
    names, diff = preflight.changed(r, None, None)
    check("new.md" in names, "an untracked file is listed")
    check(preflight.added_line_numbers(diff).get("new.md") == {1, 2, 3},
          "an untracked file's lines are all added (a new proposal's MUST reaches the rule list)")

print("guide version")
G1 = "# GUIDE-X\n\n**Version**: 1.0\n**Status**: Active\n\n---\n\n## 1. Body\n\nText.\n"
G2 = G1.replace("Text.", "Text, changed.")
G3 = G2.replace("1.0", "1.1")
check(preflight.header_version(G1) == "1.0", "the header's version is read")
check(preflight.header_version("# G\n\n## 1.\n\n**Version**: 9\n") is None,
      "a version below the first section is history, not the header")
check(preflight.guide_version_finding(None, G1) is None, "a new guide with a version passes")
check(preflight.guide_version_finding(None, "# G\n\nText.\n") == "no **Version** header",
      "a new guide with no version fails")
check(preflight.guide_version_finding(G1, G2) == "text changed, version still 1.0",
      "a changed guide whose version did not move fails")
check(preflight.guide_version_finding(G1, G3) is None, "a changed guide that moved its version passes")
check(preflight.guide_version_finding(G1, G1) is None, "an unchanged guide passes")
check(preflight.guide_version_finding(G1, None) is None, "a removed guide is not this rule's")

print("changelog on a spec version move")
S1 = "# EXT\n\n**Version**: 3.17\n\n## 1. Body\n\nText.\n"
S2 = S1.replace("3.17", "3.18")
S3 = S1.replace("Text.", "Text, reworded.")
check(preflight.changelog_finding(S1, S2, False) == "version 3.17 -> 3.18, CHANGELOG.md unchanged",
      "a spec whose version moved, with no changelog change, fails (the HOST-FILESYSTEM 0.4 case)")
check(preflight.changelog_finding(S1, S2, True) is None, "a version move with a changelog change passes")
check(preflight.changelog_finding(S1, S3, False) is None, "a reworded spec whose version stayed is not this rule's")
check(preflight.changelog_finding(None, S1, False) == "version (new) -> 3.17, CHANGELOG.md unchanged",
      "a new spec needs its changelog line")
check(preflight.changelog_finding(S1, None, False) is None, "a removed spec is not this rule's")

print("roster copies of a moved version")
check(preflight.version_moved(S1, S2), "a version that moved is a move")
check(not preflight.version_moved(S1, S3), "a reworded spec is not a move")
check(preflight.version_moved(None, S1), "a new spec with a version is a move")
check(not preflight.version_moved(S1, None), "a removed spec is not a move")
F = {"ROADMAP-EXTENSIONS.md": [
        {"rule": "roster-version-drift", "line": 52,
         "text": "`EXTENSION-REVISION` roster says v3.20; the spec header says v4.0"},
        {"rule": "roster-version-drift", "line": 57,
         "text": "`EXTENSION-QUERY` roster says v1.12; the spec header says v1.13"}],
     "specs/SYSTEM-ARCHITECTURE.md": [
        {"rule": "roster-version-drift", "line": 451,
         "text": "`EXTENSION-REVISION` roster says v3.18; the spec header says v4.0"},
        {"rule": "roster-other", "line": 9, "text": "`EXTENSION-REVISION` something else"}]}
check(len(preflight.roster_drift_for(F, "EXTENSION-REVISION")) == 2,
      "every copy of the moved spec is reported, in every roster document, and only drift")
check(preflight.roster_drift_for(F, "EXTENSION-TREE") == [],
      "drift of another spec is not this spec's (the gate does not go red on debt nobody touched)")
check(preflight.roster_drift_for(F, "EXTENSION-REVISION")[0].startswith("ROADMAP-EXTENSIONS.md:52 "),
      "a finding names its document and line")

if FAILED:
    print("\n%d FAILED" % len(FAILED))
    sys.exit(1)
print("\nall preflight self-tests passed")
