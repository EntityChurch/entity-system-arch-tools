#!/usr/bin/env python3
"""secmodel self-test.

The first live run counted `ENTITY-CHANNEL-PLAIN` §5 as the core's §5 and reported `-39-B` touching P-6 through it.
That case is a fixture, as are the boundary cases the section matcher can get wrong (`§5.10` is not `§5.1`; a bare
chapter cite matches no row) and both could-not-look paths: a check whose security table parsed to nothing would pass
every proposal.
"""

import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import secmodel  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


SPEC = """# Core

### 1.11 Before

| id | property | against | mechanism |
|---|---|---|---|
| P-99 | not in 1.12 | A1 | §9.9 |

### 1.12 Threat model and security properties

| id | property | against | mechanism |
|---|---|---|---|
| P-1 | sessions | A2 | §4.0 (C-0), §4.6 |
| P-6 | chains | A2 | §5.1, §5.2 |
| P-11 | once | A2 | §4.2b |

## 2. Types
"""


def proposal(d: Path, name: str, fields: str) -> Path:
    p = d / "docs" / "proposals" / "active" / ("PROPOSAL-%s.md" % name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# PROPOSAL — %s\n\n**Status:** DRAFT 1 — 2026-11-20. For build.\n%s\n\n---\n\n## §0\n\nbody §5.1\n"
                 % (name, fields), encoding="utf-8")
    return p


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = secmodel.main(list(args))
    return code, out.getvalue()


def main():
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        (root / "specs").mkdir()
        (root / "specs" / "ENTITY-CORE-PROTOCOL.md").write_text(SPEC, encoding="utf-8")
        rows = secmodel.security_rows(root / "specs" / "ENTITY-CORE-PROTOCOL.md")
        check(set(rows) == {"P-1", "P-6", "P-11"}, "only §1.12's rows are read, not a table in another section")
        check(rows["P-1"] == {"4.0", "4.6"}, "a mechanism cell's sections are parsed")

        today = __import__("datetime").date(2026, 11, 28)

        def state(name, fields):
            return secmodel.judge(proposal(root, name, fields), rows, today)

        r = state("NAMED", "**Layer:** §5.1\n**Model:** formalization `RevokeChain` — holds")
        check(r["state"] == "named", "a **Model:** line naming a result is named")
        check(r["age_days"] == 8, "age is counted from the Status date")
        check(state("NONE-REASON", "**Layer:** §5.1\n**Model:** none — text only")["state"] == "declared-none",
              "`none` with a reason is a disposition")
        check(state("NONE-BARE", "**Layer:** §5.1\n**Model:** none")["state"] == "MISSING",
              "a bare `none` gives no reason and is not a disposition")
        check(state("ORIGIN", "**Layer:** §4.2b\n**Origin:** a model checker found it violated")["state"]
              == "origin-only", "an Origin line with a model verdict is origin-only")
        check(state("MISS", "**Rests on:** §4.6 (the proof)")["state"] == "MISSING",
              "a Rests-on cite of a mechanism section with no Model line is MISSING")
        check(state("BYID", "**Requirement:** keep P-11 true")["touches"][0][0] == "P-11",
              "a row cited by id is touched")
        check(state("FOREIGN", "**Layer:** `ENTITY-CHANNEL-PLAIN` §5.1 · EXTENSION-NETWORK §4.6")["state"]
              == "untouched", "a section qualified by another document's name is not the core's (the founding case)")
        check(state("CORE-NAMED", "**Proposes:** one edit to `ENTITY-CORE-PROTOCOL` §5.1.2")["touches"][0]
              == ("P-6", "§5.1.2"), "the core's own name qualifying a section is the core's section (core -P, 12-14)")
        check(state("CORE-NAMED-MD", "**Layer:** ENTITY-CORE-PROTOCOL.md §5.1")["touches"][0][0] == "P-6",
              "the core's file name qualifying a section is the core's section")
        check(state("TEN", "**Layer:** §5.10")["state"] == "untouched", "§5.10 does not touch §5.1")
        check(state("CHILD", "**Layer:** §5.1.2")["touches"][0] == ("P-6", "§5.1.2"), "§5.1.2 touches §5.1")
        check(state("BARE", "**Layer:** §5")["state"] == "untouched", "a bare chapter cite touches no row")
        check(state("BODY", "**Layer:** §2.1")["state"] == "untouched", "a section cited only in the body is not read")

        code, out = run("--proposal-root", str(root), "--today", "2026-11-28")
        check(code == 0 and "reader mode" in out, "reader mode exits 0 with findings present")
        code, _ = run("--proposal-root", str(root), "--today", "2026-11-28", "--gate")
        check(code == 1, "--gate exits 1 when any proposal is MISSING")
        only = root / "docs" / "proposals" / "active" / "PROPOSAL-NAMED.md"
        code, _ = run("--proposal-root", str(root), "--gate", str(only))
        check(code == 0, "--gate on a named file alone exits 0")

    with tempfile.TemporaryDirectory() as t:
        code, out = run("--proposal-root", t)
        check(code == 2 and "COULD NOT LOOK" in out, "no core spec is could-not-look")
        (Path(t) / "specs").mkdir()
        (Path(t) / "specs" / "ENTITY-CORE-PROTOCOL.md").write_text("# Core\n\n### 1.12 x\n\nno table\n", encoding="utf-8")
        code, out = run("--proposal-root", t)
        check(code == 2 and "no rows" in out, "a §1.12 that parses to no rows is could-not-look, never a pass")

    print("secmodel selftest: %s" % ("FAILED %d" % len(FAILED) if FAILED else "ok"))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
