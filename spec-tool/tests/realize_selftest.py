#!/usr/bin/env python3
"""realize self-test — a Realization citation must resolve in §14.1, and coverage only rises.

The first live run caught a real defect: a draft cited `system/tree` `list`, and
the core has no `list` operation — a listing is `get` on a path ending `/`.
Assertion 2 is that case.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import realize  # noqa: E402

FAILURES = []


def ok(name, cond, extra=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, extra))


CATALOG = """# SDK

## 14. The Full SDK Surface

### 14.1 Handler operations

| Source | Handler | Operations | Classification | Manifest |
|---|---|---|---|---|
| core | `system/tree` | `get`, `put` | MUST | V7 §6.2 |
| `EXTENSION-REVISION` | `system/revision` | **core:** `fetch`, `merge` · **convenience:** `pull` | x | §4.1 |
| `EXTENSION-SUBSTITUTE` | `system/substitute/sources`; `system/substitute/<type>` | `consult`; shipped as `system/substitute/http:try` | x | §3 |

### 14.2 What the SDK composes

| SDK surface | Composed from | This doc |
|---|---|---|
| `watch` | `system/subscription` `subscribe` | §3 |
"""

GOOD = """# PROPOSAL — X

## §2a Realization — what each rule rests on

| rule | rests on |
|---|---|
| R1 | `system/revision:pull` · `system/tree` `get` / `put` · `EXTENSION-REVISION` `fetch` · `system/substitute/http:try` |

## §3 Later

`system/tree` `list` outside the section is not checked.
"""

BAD = """# PROPOSAL — Y

## §2a Realization

| F-5 | `system/tree` `list` · `system/nonesuch:go` · `EXTENSION-REVISION` `teleport` |
"""

NONE = "# PROPOSAL — Z\n\nNo section.\n"


def build(docs, catalog=CATALOG, floor=None):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    if catalog is not None:
        (root / "specs" / "sdk").mkdir(parents=True)
        (root / "specs" / "sdk" / "SDK-EXTENSION-OPERATIONS.md").write_text(catalog)
    d = root / "docs" / "proposals" / "active" / "applications"
    d.mkdir(parents=True)
    for name, text in docs.items():
        (d / name).write_text(text)
    if floor is not None:
        (root / realize.BASELINE).write_text(json.dumps({"covered_floor": floor}))
    return root, tmp


def main() -> int:
    print("realize self-test")

    root, tmp = build({"PROPOSAL-APP-CONVENTION-X.md": GOOD})
    code, res = realize.scan(root)
    ok("every citation form resolves against §14.1 (colon, handler+ops, source+op, <type>)",
       code == realize.CLEAN and not res["bad_citations"] and res["documents"][0]["cited"] == 5,
       res)
    tmp.cleanup()

    root, tmp = build({"PROPOSAL-APP-CONVENTION-Y.md": BAD})
    code, res = realize.scan(root)
    cited = sorted(b["cited"] for b in res["bad_citations"])
    ok("an operation the handler does not have is a finding (`system/tree` `list`)",
       "system/tree:list" in cited, cited)
    ok("an unknown handler is a finding", "system/nonesuch:go" in cited, cited)
    ok("an operation the source document does not have is a finding",
       "EXTENSION-REVISION teleport" in cited, cited)
    ok("a bad citation fails the gate whatever the floor", code == realize.VIOLATIONS, code)
    tmp.cleanup()

    root, tmp = build({"PROPOSAL-APP-CONVENTION-X.md": GOOD,
                       "PROPOSAL-APP-CONVENTION-Z.md": NONE}, floor=2)
    code, res = realize.scan(root)
    ok("coverage below the floor is a regression", code == realize.VIOLATIONS and res["regression"],
       res)
    ok("refusing to lower the floor", realize.update_baseline(root, res) == realize.VIOLATIONS)
    tmp.cleanup()

    root, tmp = build({"PROPOSAL-APP-CONVENTION-X.md": GOOD,
                       "PROPOSAL-APP-CONVENTION-Z.md": NONE}, floor=1)
    code, res = realize.scan(root)
    ok("a document without a section at the floor is the worklist, not a failure",
       code == realize.CLEAN and [d["doc"] for d in res["documents"] if not d["has_section"]]
       == ["docs/proposals/active/applications/PROPOSAL-APP-CONVENTION-Z.md"], res)
    tmp.cleanup()

    root, tmp = build({"PROPOSAL-APP-CONVENTION-X.md": GOOD}, catalog=None)
    code, _res = realize.scan(root)
    ok("no catalog is COULD-NOT-LOOK (2), never a clean 0", code == realize.CANNOT_LOOK, code)
    tmp.cleanup()

    print()
    if FAILURES:
        print("FAILED: %s" % ", ".join(FAILURES))
        return 1
    print("realize self-test: all assertions pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
