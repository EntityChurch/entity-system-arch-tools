#!/usr/bin/env python3
"""scenarios self-test — the founding incident is a fixture.

`-H` DRAFT 3 changed every authority road in the core and carried no scenario walk.
The first walk of the standing set found that its delegated administrator could
not be built. A gate that reports such a proposal clean has failed at its one job.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import scenarios  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


SET = """# set
### S1 — Local administration
### S2 — Remote operator
### S3 — An old case *retired* (merged into S2)
### S4 — Delegated administrator
"""

UNWALKED = """# PROPOSAL — authority
**Layer:** core, §5.5, §6.2
## §4 Edits
H2 the store.
"""

WALKED = """# PROPOSAL — authority
**Layer:** core, §6.2 (`revoke`)
## §9 Scenario walk
| id | verdict |
|---|---|
| S1 | holds |
| **S2** | holds, H2 (b) |
| S4 | fails → fix in H4 |
## §10 Next
| S9 | holds |
"""

PARTIAL = """# PROPOSAL — authority
**Scenario set:** authority
## Scenario walk
| S1 | holds |
| S2 | see above |
| S7 | holds |
"""

OUT = """# PROPOSAL — a merge rule
**Layer:** `EXTENSION-REVISION` §5.1
"""


def write(base: Path, rel: str, text: str) -> Path:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def run():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        s = write(base, "SET.md", SET)
        unwalked = write(base, "p/PROPOSAL-UNWALKED.md", UNWALKED)
        walked = write(base, "p/PROPOSAL-WALKED.md", WALKED)
        partial = write(base, "p/PROPOSAL-PARTIAL.md", PARTIAL)
        out = write(base, "p/PROPOSAL-OUT.md", OUT)

        print("set")
        check(scenarios.load_set(s) == ["S1", "S2", "S4"], "a retired heading is not owed")

        print("founding incident")
        code, res = scenarios.scan([unwalked], s)
        check(code == 1, "an authority proposal with no walk is a finding")
        check(res[0]["findings"][0]["why"] == "no 'Scenario walk' section", "says why")

        print("walked")
        code, res = scenarios.scan([walked], s)
        check(code == 0, "every live id with a verdict is clean: %r" % res)
        check(all(f["id"] != "S9" for f in res[0]["findings"]), "a row after the section ends is not read")

        print("partial")
        code, res = scenarios.scan([partial], s)
        why = {f["id"]: f["why"] for f in res[0]["findings"]}
        check(code == 1, "partial walk is a finding")
        check(why.get("S4") == "not walked", "a missing id is named")
        check("no verdict" in why.get("S2", ""), "a row with no verdict is named")
        check("not in the set" in why.get("S7", ""), "an unknown id is named")
        check("S1" not in why, "a walked id is not reported")

        print("scope")
        code, res = scenarios.scan([out], s)
        check(code == 0 and not res[0]["in_scope"], "a non-authority proposal is out of scope, reported as such")

        print("could not look")
        code, _ = scenarios.scan([walked], base / "missing.md")
        check(code == scenarios.CANNOT_LOOK, "a missing set is could-not-look")
        empty = write(base, "EMPTY.md", "# nothing\n")
        code, _ = scenarios.scan([walked], empty)
        check(code == scenarios.CANNOT_LOOK, "a set with no scenarios is could-not-look")
        code, _ = scenarios.scan([], s)
        check(code == scenarios.CANNOT_LOOK, "no proposals is could-not-look")
        rc = scenarios.main(["--all", str(base / "nowhere"), "--set", str(s), "--gate"])
        check(rc == scenarios.CANNOT_LOOK, "--all over an empty root is could-not-look")

        print("closed proposals")
        root = base / "corpus"
        write(root, "active/PROPOSAL-LIVE.md", WALKED)
        write(root, "declined/PROPOSAL-GONE.md", UNWALKED)
        write(root, "implemented/PROPOSAL-DONE.md", UNWALKED)
        rc = scenarios.main(["--all", str(root), "--set", str(s), "--gate"])
        check(rc == 0, "--all skips declined and implemented proposals")
        write(root, "active/PROPOSAL-OWED.md", UNWALKED)
        rc = scenarios.main(["--all", str(root), "--set", str(s), "--gate"])
        check(rc == 1, "--all still finds an unwalked active proposal")

    if FAILED:
        print("scenarios selftest: %d FAILED" % len(FAILED))
        sys.exit(1)
    print("scenarios selftest: all passed")


if __name__ == "__main__":
    run()
