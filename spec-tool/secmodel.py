#!/usr/bin/env python3
"""secmodel — does a core proposal that touches a security property say what a model found?

    spec secmodel --proposal-root ../entity-core-protocol          # reader, exits 0
    spec secmodel --proposal-root … --gate                         # 0 clean · 1 findings · 2 could-not-look
    spec secmodel --proposal-root … PROPOSAL.md [PROPOSAL.md …]    # just these files
    spec secmodel --proposal-root … --json

WHAT IT ASKS, AND WHY

`-39-B`'s B2 is the founding case. The draft's constant (`L + 2S`) passed review and was routed for build; a model
checker then broke it at a second restart, and the constant that holds (`3S`, then `(1 + ρ)(L + 3S)` from the ceiling
ever declared) came from the model, not from review. A security property is a claim about every trace, and prose
review reads a few. So a core proposal that touches one says, in a header line, what a model found or why there is no
model:

    **Model:** formalization `OnceCeilingApalache` — `ConstInitOK` inductive, `ConstInitFast` violated (control) …
    **Model:** none — text only; no row's mechanism changes

**"Touches a security property" is derived from the landed core text, never from a hand list.** The rows of
`ENTITY-CORE-PROTOCOL` §1.12's table are parsed: their ids (`P-1` … `P-n`) and the sections in each row's *mechanism*
column. A proposal touches row P-k when its `Requirement`, `Layer`, `Proposes` or `Rests on` header cites `P-k`,
`§1.12`, or a section in P-k's mechanism column, `§N` matching `§N` and `§N.x`, never `§N0`. A section
qualified by another document's name (`ENTITY-CHANNEL-PLAIN` §5) is that document's and is not counted. When the core adds a
row, this follows it.

WHAT IT DOES NOT DECIDE

**Whether a finding blocks a fold is the operator's call and is not settled here** (2026-11-28: a hard block, an
advisory, or a block after an interval with no model contact were all named and none chosen). So `preflight` prints
this **advisory, never gated**, and each finding carries its age, the days since the proposal's Status date, which
is the input an interval rule would need. `--gate` exists so a caller can choose to enforce it; nothing calls it with
`--gate` today.

A `**Model:** none — …` line is a disposition, and it satisfies the check: the instrument asks that the question was
answered, not that a model exists. An `Origin` line that names a model verdict is reported as `origin-only`: the
evidence is there, the header that makes it findable is not.
"""

import argparse
import datetime as _dt
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

CANNOT_LOOK = 2
FIELDS = ("Requirement", "Layer", "Proposes", "Rests on")
FIELD_RE = re.compile(r"^\*\*([A-Za-z][A-Za-z ]*?):\*\*\s*(.*)$")
ROW_RE = re.compile(r"^\|\s*(P-\d+)\s*\|(.*)\|\s*$")
SEC_RE = re.compile(r"§(\d+(?:\.\d+)*[a-z]?)")
# `ENTITY-CHANNEL-PLAIN` §5, EXTENSION-NETWORK §6.6: another document's section, never the core's. The core's own
# name is not foreign: `ENTITY-CORE-PROTOCOL` §5.2 IS §5.2. Reading it as foreign hid core `-P` (an edit to §5.2,
# P-6's mechanism) from this check, 2026-12-14.
FOREIGN_RE = re.compile(r"`?(?<![A-Za-z0-9-])(?!ENTITY-CORE-PROTOCOL\b)[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?:\.md)?`?\s*§\d+(?:\.\d+)*[a-z]?")
PROP_RE = re.compile(r"\bP-(\d+)\b")
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
VERDICT_RE = re.compile(r"\b(model|checker|TLC|Apalache|Tamarin|ProVerif|Lean)\b.*\b(holds?|violated|inductive|proved|falsified)\b",
                        re.I)


def security_rows(spec: Path) -> Dict[str, Set[str]]:
    """§1.12's table: row id -> the sections its mechanism column cites."""
    rows: Dict[str, Set[str]] = {}
    in_112 = False
    for line in spec.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("### "):
            in_112 = line.startswith("### 1.12")
            continue
        if line.startswith("## ") and in_112:
            break
        if not in_112:
            continue
        m = ROW_RE.match(line)
        if not m:
            continue
        cells = [c.strip() for c in m.group(2).split("|")]
        mechanism = cells[-1] if cells else ""
        rows[m.group(1)] = set(SEC_RE.findall(mechanism))
    return rows


def header(text: str) -> Dict[str, str]:
    """The `**Field:** value` header, a field running until the next field, a blank line or `---`."""
    out: Dict[str, str] = {}
    cur: Optional[str] = None
    for line in text.splitlines()[:80]:
        if line.strip() in ("", "---"):
            if out:
                cur = None
                if line.strip() == "---":
                    break
            continue
        m = FIELD_RE.match(line)
        if m:
            cur = m.group(1).strip()
            out[cur] = m.group(2)
        elif cur:
            out[cur] += " " + line.strip()
    return out


def covers(cited: str, mechanism: str) -> bool:
    """Citing `§5.1` or `§5.1.2` touches mechanism `§5.1`; `§5.10` does not, and neither does a bare `§5`."""
    return cited == mechanism or cited.startswith(mechanism + ".")


def touches(fields: Dict[str, str], rows: Dict[str, Set[str]]) -> List[Tuple[str, str]]:
    text = FOREIGN_RE.sub(" ", " ".join(fields.get(f, "") for f in FIELDS))
    cited = set(SEC_RE.findall(text))
    hits: List[Tuple[str, str]] = []
    named = {"P-" + n for n in PROP_RE.findall(text)}
    for pid in sorted(rows, key=lambda p: int(p[2:])):
        if pid in named:
            hits.append((pid, pid))
            continue
        via = sorted(c for c in cited for m in rows[pid] if covers(c, m))
        if via:
            hits.append((pid, "§" + via[0]))
    if "1.12" in cited and not hits:
        hits.append(("§1.12", "§1.12"))
    return hits


def judge(path: Path, rows: Dict[str, Set[str]], today: _dt.date) -> Dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    fields = header(text)
    hits = touches(fields, rows)
    model = fields.get("Model", "").strip()
    status = fields.get("Status", "")
    d = DATE_RE.search(status)
    age = (today - _dt.date.fromisoformat(d.group(1))).days if d else None
    if not hits:
        state = "untouched"
    elif model.lower().startswith("none"):
        state = "declared-none" if len(model) > len("none") + 3 else "MISSING"
    elif model:
        state = "named"
    elif VERDICT_RE.search(fields.get("Origin", "")):
        state = "origin-only"
    else:
        state = "MISSING"
    return {"proposal": path.name, "state": state, "touches": hits, "model": model, "age_days": age}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="spec secmodel", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("files", nargs="*", help="proposal files (default: every active proposal)")
    ap.add_argument("--proposal-root", required=True, help="the core repo (entity-core-protocol)")
    ap.add_argument("--spec", help="the core spec (default: <proposal-root>/specs/ENTITY-CORE-PROTOCOL.md)")
    ap.add_argument("--today", help="YYYY-MM-DD, for ages (default: today)")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    root = Path(a.proposal_root).resolve()
    spec = Path(a.spec).resolve() if a.spec else root / "specs" / "ENTITY-CORE-PROTOCOL.md"
    if not spec.is_file():
        print("spec secmodel: COULD NOT LOOK — no core spec at %s" % spec)
        return CANNOT_LOOK
    rows = security_rows(spec)
    if not rows:
        print("spec secmodel: COULD NOT LOOK — §1.12's table parsed to no rows in %s; the check would pass everything"
              % spec)
        return CANNOT_LOOK
    if a.files:
        files = [Path(f).resolve() for f in a.files]
    else:
        active = root / "docs" / "proposals" / "active"
        if not active.is_dir():
            print("spec secmodel: COULD NOT LOOK — no %s" % active)
            return CANNOT_LOOK
        files = sorted(active.glob("PROPOSAL-*.md"))
    today = _dt.date.fromisoformat(a.today) if a.today else _dt.date.today()
    results = [judge(f, rows, today) for f in files if f.is_file()]

    if a.json:
        print(json.dumps({"rows": {k: sorted(v) for k, v in rows.items()}, "proposals": results}, indent=2))
    else:
        print("spec secmodel — %d proposal(s) against %d security row(s) of §1.12 (%s)"
              % (len(results), len(rows), spec.name))
        for r in results:
            if r["state"] == "untouched":
                continue
            t = ", ".join("%s via %s" % (p, v) if p != v else p for p, v in r["touches"][:4])
            if len(r["touches"]) > 4:
                t += " …"
            age = "" if r["age_days"] is None else "  (%dd)" % r["age_days"]
            print("  %-13s %s%s\n                touches %s" % (r["state"], r["proposal"][:90], age, t))
        missing = [r for r in results if r["state"] == "MISSING"]
        print("%d touch a security row · %d named · %d declared none · %d origin-only · %d MISSING"
              % (sum(r["state"] != "untouched" for r in results), sum(r["state"] == "named" for r in results),
                 sum(r["state"] == "declared-none" for r in results),
                 sum(r["state"] == "origin-only" for r in results), len(missing)))
        print("a **Model:** line is evidence the question was ANSWERED, never that the model checks the right thing.")
        if not a.gate:
            print("reader mode — exits 0. Whether this blocks a fold is the operator's call; --gate enforces it.")
    if a.gate and any(r["state"] == "MISSING" for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
