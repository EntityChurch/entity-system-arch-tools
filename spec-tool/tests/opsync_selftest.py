#!/usr/bin/env python3
"""opsync self-test — an extension's header, its manifest and §14.1 must name the same operations.

Each fixture is a shape the 2026-11-10 hand sweep found in the live corpus: a
header naming operations no section defines (ATTESTATION's `get`/`list`), a
header missing one the manifest defines (ROLE's `unexclude`), a manifest
operation §14.1 omits, and the two non-findings that must stay quiet — RELAY's
operations named as deferred, and SUBSTITUTE's `<type>` placeholder.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import opsync  # noqa: E402

FAILURES = []


def ok(name, cond, extra=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, extra))


CATALOG = """# SDK

### 14.1 Handler operations

| Source | Handler | Operations | Classification | Manifest |
|---|---|---|---|---|
| core | `system/tree` | `get`, `put` | MUST | V7 §6.2 |
| `EXTENSION-ROLE` | `system/role` | `define`, `exclude`, `unexclude` | — | §4 |
| `EXTENSION-ATTESTATION` | `system/attestation` | `create`, `verify` | — | §6 |
| `EXTENSION-RELAY` | `system/relay` | `forward`, `poll` | Mode A deferred | §4 |
| `EXTENSION-SUBSTITUTE` | `system/substitute/sources`; `system/substitute/<type>` | `consult`; shipped as `system/substitute/http:try` | x | §3 |
| `EXTENSION-CLOCK` | `system/clock` | `now` | — | §2 |

### 14.2 What the SDK composes
"""

ROLE = """# EXTENSION-ROLE

**Owned handler ops** — handler at pattern `system/role` (§4):
- `system/role:define` · `:exclude` (§4).

**Extension points exposed:**
- none

```
system/handler := {
  pattern:    "system/role"
  operations: {
    define:     { input_type: "a", output_type: "b" }    ; per IA11
    exclude:    { input_type: "primitive/any", output_type: "c" }
    unexclude:  { input_type: "primitive/any", output_type: "d" }
  }
}
```

```
grants: [ { operations: {include: ["get", "list"]} } ]
```
"""

ATTESTATION = """# EXTENSION-ATTESTATION

**Owned handler ops** — handler at pattern `system/attestation` (§6):
- `system/attestation:create` (§6). Direct `tree:put` bypasses this handler.
- `system/attestation:verify` · `:get` · `:list` (§6).

**Extension points exposed:**
"""

RELAY = """# EXTENSION-RELAY

**Owned handler ops** — handler at pattern `system/relay` (§4):
- **v1, specified:** `system/relay:forward` · `:poll`.
- **Named for forward-compatibility, normative text DEFERRED:** `system/relay:subscribe` /
  `:unsubscribe` (Mode A).

**Extension points exposed:**
"""

SUBSTITUTE = """# EXTENSION-SUBSTITUTE

**Owned handler ops:**
- `system/substitute/sources:consult` (§3).
- **`system/substitute/<type>:try` is a CONTRACT** (§6).

**Extension points exposed:**
"""

CLOCK_MANIFEST_EXTRA = """# EXTENSION-CLOCK

**Owned handler ops:**
- `system/clock:now` (§2).

```cbor
{
  "type": "system/handler",
  "data": {
    "pattern": "system/clock",
    "operations": {
      "now":  {"input_type": "a"},
      "tick": {"input_type": "b"}
    }
  }
}
```
"""


def corpus(tmp: Path, docs: dict) -> Path:
    (tmp / "specs" / "sdk").mkdir(parents=True)
    (tmp / "specs" / "extensions").mkdir(parents=True)
    (tmp / "specs" / "sdk" / "SDK-EXTENSION-OPERATIONS.md").write_text(CATALOG)
    for name, text in docs.items():
        (tmp / "specs" / "extensions" / ("EXTENSION-%s.md" % name)).write_text(text)
    return tmp


def keys(res):
    return {(f["doc"], f["kind"], f["op"]) for f in res["findings"]}


def main() -> int:
    print("opsync self-test")
    with tempfile.TemporaryDirectory() as t:
        root = corpus(Path(t), {"ROLE": ROLE, "ATTESTATION": ATTESTATION, "RELAY": RELAY,
                                "SUBSTITUTE": SUBSTITUTE, "CLOCK": CLOCK_MANIFEST_EXTRA})
        code, res = opsync.scan(root)
        k = keys(res)
        ok("1 header missing an op §14.1 lists is a finding (ROLE unexclude)",
           ("EXTENSION-ROLE", "catalog-not-in-header", "unexclude") in k, k)
        ok("2 header naming ops §14.1 does not list is a finding (ATTESTATION get, list)",
           {("EXTENSION-ATTESTATION", "header-not-in-catalog", "get"),
            ("EXTENSION-ATTESTATION", "header-not-in-catalog", "list")} <= k, k)
        ok("3 `tree:put` in header prose is not read as an attestation op",
           ("EXTENSION-ATTESTATION", "header-not-in-catalog", "put") not in k, k)
        ok("4 ops named as DEFERRED are not claims (RELAY subscribe)",
           not any(d == "EXTENSION-RELAY" for d, _, _ in k), k)
        ok("5 a `<type>` placeholder handler is read (SUBSTITUTE try)",
           not any(d == "EXTENSION-SUBSTITUTE" for d, _, _ in k), k)
        ok("6 a manifest op §14.1 omits is a finding (CLOCK tick, JSON-form manifest)",
           ("EXTENSION-CLOCK", "manifest-not-in-catalog", "tick") in k, k)
        ok("7 a grant's operations:{include:…} is not read as a manifest",
           res["documents"][[d["doc"] for d in res["documents"]].index("EXTENSION-ROLE")]["manifest"]
           == {"system/role": ["define", "exclude", "unexclude"]}, res["documents"])
        ok("8 findings gate", code == opsync.VIOLATIONS)
        unread = [d["doc"] for d in res["documents"] if not d.get("manifest_read")]
        ok("9 a document with no parseable manifest is reported as not read",
           "EXTENSION-ATTESTATION" in unread, unread)

        # baseline: holds the current set, then never grows
        (root / opsync.BASELINE).unlink(missing_ok=True)
        ok("10 first --update-baseline records the debt", opsync.main(["--root", str(root), "--update-baseline"]) == 0)
        code2, res2 = opsync.scan(root)
        ok("11 held findings do not gate", code2 == opsync.CLEAN, res2["new"])
        (root / "specs" / "extensions" / "EXTENSION-ROLE.md").write_text(
            ROLE.replace("`system/role:define` · `:exclude`", "`system/role:define` · `:exclude` · `:unexclude` · `:bogus`"))
        code3, res3 = opsync.scan(root)
        ok("12 a new disagreement gates over a baseline", code3 == opsync.VIOLATIONS
           and ("EXTENSION-ROLE", "header-not-in-catalog", "bogus") in keys(res3), keys(res3))
        ok("13 the baseline refuses to grow", opsync.main(["--root", str(root), "--update-baseline"]) == opsync.VIOLATIONS)
        ok("14 a fixed finding is reported stale in the baseline",
           "EXTENSION-ROLE|catalog-not-in-header|unexclude" in res3["stale_held"], res3["stale_held"])

    with tempfile.TemporaryDirectory() as t:
        root = corpus(Path(t), {"ROLE": ROLE})
        (root / opsync.BASELINE).write_text(json.dumps({"held": []}))
        ok("14b an EMPTY baseline still refuses to grow",
           opsync.main(["--root", str(root), "--update-baseline"]) == opsync.VIOLATIONS)

    with tempfile.TemporaryDirectory() as t:
        code, res = opsync.scan(Path(t))
        ok("15 an empty root is COULD-NOT-LOOK, never clean", code == opsync.CANNOT_LOOK)
        (Path(t) / "specs" / "extensions").mkdir(parents=True)
        (Path(t) / "specs" / "extensions" / "EXTENSION-ROLE.md").write_text(ROLE)
        code, res = opsync.scan(Path(t))
        ok("16 no §14.1 is COULD-NOT-LOOK", code == opsync.CANNOT_LOOK, res)

    if FAILURES:
        print("opsync self-test: %d FAILED" % len(FAILURES))
        return 1
    print("opsync self-test: all passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
