#!/usr/bin/env python3
"""admit self-test — possession of a hash is never the admission (arch B-545).

Assertions 1–3 are the three incidents, in the words the drafts used. The first live run on 2026-12-11 found four:
the download draft's step 3, whose Amendment 1 correction never got a pointer beside it, and three sentences of the
follow draft's Route B, which skip what the reader holds in a walk of a trie a remote wrote — the unruled third road.
"""

from __future__ import annotations

import io
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import admit  # noqa: E402

FAILURES = []


def ok(name, cond, extra=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, extra))


def rules(text):
    return [f["rule"] for f in admit.judge(text)]


# 1–3: the three roads, as first written.
ok("1 a bound bundle fetched from any holder is held-admits",
   rules("- **[MUST]** A runner fetches a bound mount's bundle like any input, by content from any holder.\n")
   == ["held-admits"])
ok("2 an update that skips what is held is held-admits",
   rules("3. **Taking the update fetches the new release's closure, minus what is held.**\n") == ["held-admits"])
ok("3 a rebuild input fetched from the person's own store is held-admits",
   rules("The rebuild fetches each input hash from the person's own store.\n") == ["held-admits"])
ok("4 a walk that skips nodes already in the store is held-admits",
   rules("Unchanged subtrees are already in the reader's content store and are skipped by the walk.\n")
   == ["held-admits"])
ok("5 fetch only what is not held is held-admits", rules("Walk from the root; fetch only nodes not held.\n")
   == ["held-admits"])

# 6–11: every way a sentence or block clears.
ok("6 the corrected rule, road named in the sentence, is clean",
   rules("Taking the update fetches the new release's closure, minus what the device holds as a member of a closure "
         "it has already obtained by a release's road.\n") == [])
ok("7 the hazard described rather than committed is clean",
   rules("A closure fetch that skips what the store holds is a confirmation oracle.\n") == [])
ok("8 the defect quoted is clean",
   rules('The draft said *"fetches the new release\'s closure, minus what is held"*, and that was wrong.\n') == [])
ok("9 a correction pointer in the block clears it",
   rules("- A runner fetches a bound bundle by content from any holder. *Corrected by Amendment 6 (17.3).*\n") == [])
ok("10 an *Admission:* disposition clears it",
   rules("Fetch only nodes not held. *Admission:* open; the walk's skip is the core line's question.\n") == [])
ok("11 a code fence is not prose", rules("```\nfetch only nodes not held\n```\n") == [])

# 12–13: no-road is advisory.
ok("12 a fetch by hash with no road is no-road", rules("A stack is fetched by hash like any other.\n") == ["no-road"])
ok("13 a fetch by hash with a road in the block is clean",
   rules("A stack is fetched by hash, a member of the closure obtained by the release's road.\n") == [])

# 14–17: scope and exit codes.
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    ok("14 an empty corpus could not look", admit.scan(root, [])[0] == admit.CANNOT_LOOK)
    ok("15 a named file that is missing could not look",
       admit.scan(root, [root / "nope.md"])[0] == admit.CANNOT_LOOK)
    (root / "docs/proposals/active/applications").mkdir(parents=True)
    (root / "docs/proposals/active/extensions").mkdir(parents=True)
    (root / "docs/proposals/active/applications/PROPOSAL-A.md").write_text(
        "# A\n\n**Tier:** applications\n\nA stack is fetched by hash like any other.\n")
    (root / "docs/proposals/active/extensions/PROPOSAL-HOST.md").write_text(
        "# H\n\n**Tier:** extra extensions, the host kind.\n\nfetch only nodes not held.\n")
    (root / "docs/proposals/active/extensions/PROPOSAL-CORE-EXT.md").write_text(
        "# C\n\n**Tier:** extension\n\nfetch only nodes not held.\n")
    code, res = admit.scan(root, [])
    docs = sorted(r["doc"] for r in res["documents"])
    ok("16 scope: applications/ and a host-kind Tier in, a plain extension out",
       docs == ["docs/proposals/active/applications/PROPOSAL-A.md",
                "docs/proposals/active/extensions/PROPOSAL-HOST.md"], str(docs))
    ok("17 a held-admits finding is a violation; no-road alone is not", code == admit.VIOLATIONS
       and admit.scan(root, [root / "docs/proposals/active/applications/PROPOSAL-A.md"])[0] == admit.CLEAN)
    with redirect_stdout(io.StringIO()):
        g = admit.main(["--root", str(root), "--gate"])
        r = admit.main(["--root", str(root)])
    ok("18 --gate exits 1 on held-admits, reader mode exits 0", g == 1 and r == 0, "gate=%s reader=%s" % (g, r))

if FAILURES:
    print("admit self-test: %d FAILED" % len(FAILURES))
    sys.exit(1)
print("admit self-test: all passed")
