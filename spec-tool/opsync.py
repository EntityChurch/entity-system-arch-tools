#!/usr/bin/env python3
"""opsync — does an extension's header, its manifest and the SDK catalog name the same operations?

    spec opsync                       # reader: per extension, the three lists and where they differ
    spec opsync --gate                # exit 1 on a disagreement the baseline does not hold
    spec opsync --owed                # the disagreements, one per line
    spec opsync --update-baseline     # shrink the held debt to what is still true; it never grows

WHY THIS EXISTS

Each extension states its operations three times: the **manifest** (the handler's
`operations` map, the authority), the header's **Owned handler ops** line (the §3.3
dependency contract, which an implementer reads first), and its row in
`SDK-EXTENSION-OPERATIONS` §14.1 (which `spec realize` checks every application
citation against). Only the first is authority; the other two are restatements,
and nothing compared them. On 2026-11-10 a hand sweep found a dozen headers that
disagreed with their own manifests — operations named that no section defines
(`attestation:get`, `quorum:register`), operations defined and not named
(`role:unexclude`, `compute:uninstall`), a header saying *two* where fifteen are
defined — and the §14.1 table, rebuilt from the manifests that same day, already
missing two of REGISTRY's. `realize` grades citations against §14.1; this grades
§14.1, and the header, against each other and against the manifest.

WHAT IT CHECKS, per `specs/extensions/EXTENSION-*.md`

1. **Header vs §14.1.** An operation named in colon form in the header
   (`system/x:op`, or a `:op` continuation) that §14.1's rows for that extension do
   not list, and an operation §14.1 lists that the header does not name. A bare
   backticked word in the header counts as naming an operation only when it is one
   §14.1 lists — a bare word is too often a field or a cap to be read as a claim.
2. **Manifest vs §14.1**, where the document carries a parseable manifest — a
   fenced block with `pattern` and an `operations` map. An operation the manifest
   defines and §14.1 omits is a finding; so is one §14.1 lists for a handler whose
   manifest was read and does not define it. **A document with no parseable
   manifest is reported as such**, never as agreeing.

WHAT IT DOES NOT CHECK

Operations defined only in prose or in a table (REGISTRY's backends) are not read
as a manifest; for those documents check 2 does not run, and the report says so.
It does not check input and output types.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import realize

CLEAN, VIOLATIONS, CANNOT_LOOK = 0, 1, 2

BASELINE = ".spec-opsync-baseline.json"
EXT_DIR = Path("specs") / "extensions"

_TICK = re.compile(r"`([^`]+)`")
_OP = re.compile(r"^[a-z][a-z0-9_-]*$")
_COLON_FORM = re.compile(r"^(?:(?:system|local)/[a-z0-9/_*<>-]+)?:([a-z][a-z0-9_-]*)(?:\(.*)?$")
_FIELD = re.compile(r"^\*\*[^*]+\*\*")
_FENCE = re.compile(r"^\s*```")
_OPS_OPEN = re.compile(r"""^\s*"?operations"?\s*:\s*\{\s*(.*)$""")
_OP_KEY = re.compile(r"""^\s*"?([a-z][a-z0-9_-]*)"?\s*:\s*\{""")
_PATTERN = re.compile(r"""^\s*"?pattern"?\s*:\s*"([^"]+)\"""")


# --------------------------------------------------------------------------
# 1. The three lists
# --------------------------------------------------------------------------

def header_ops(text: str) -> Tuple[Optional[Set[str]], Set[str]]:
    """(colon-form ops, bare ops) in the Owned handler ops block; None if absent."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(r"\*\*Owned handler ops\b", l)), None)
    if start is None:
        return None, set()
    colon: Set[str] = set()
    bare: Set[str] = set()
    bullets: List[str] = []
    for i in range(start, len(lines)):
        line = lines[i]
        if i > start and (_FIELD.match(line) or line.startswith("#") or line.strip() == "---"):
            break
        if i == start or line.lstrip().startswith("- ") or not bullets:
            bullets.append(line)
        else:
            bullets[-1] += " " + line
    for b in bullets:
        # An operation the header names as DEFERRED is a name reserved, not a claim
        # that it is defined — EXTENSION-RELAY names Mode A/C operations that way.
        if re.search(r"\bdeferred\b", b, re.I):
            continue
        for t in _TICK.findall(b):
            t = t.strip()
            m = _COLON_FORM.match(t)
            if m:
                colon.add(m.group(1))
            elif _OP.match(t):
                bare.add(t)
    return colon, bare


def manifest_ops(text: str) -> Dict[str, Set[str]]:
    """handler pattern -> ops, from every fenced block carrying `pattern` and an
    `operations` map. A grant's `operations: {include: [...]}` is not a manifest."""
    out: Dict[str, Set[str]] = {}
    block: Optional[List[str]] = None
    for line in text.splitlines():
        if _FENCE.match(line):
            if block is None:
                block = []
            else:
                _read_block(block, out)
                block = None
            continue
        if block is not None:
            block.append(line)
    return out


def _read_block(block: List[str], out: Dict[str, Set[str]]) -> None:
    pattern = None
    for line in block:
        m = _PATTERN.match(line)
        if m:
            pattern = m.group(1)
            break
    if pattern is None:
        return
    pattern = re.sub(r"/\*$", "", pattern)
    for i, line in enumerate(block):
        m = _OPS_OPEN.match(line)
        if not m or m.group(1).lstrip().startswith(("include", "exclude", "[")):
            continue
        depth = 1
        ops: Set[str] = set()
        rest = m.group(1)
        # one-line form: operations: { a: {...}, b: {...} }
        if rest.strip():
            for k in re.findall(r"""(?:^|,|\{)\s*"?([a-z][a-z0-9_-]*)"?\s*:\s*\{""", "{" + rest):
                ops.add(k)
            depth += rest.count("{") - rest.count("}")
        for line2 in block[i + 1:]:
            if depth <= 0:
                break
            if depth == 1:
                k = _OP_KEY.match(line2)
                if k:
                    ops.add(k.group(1))
            code = line2.split(";", 1)[0]
            depth += code.count("{") - code.count("}")
        if ops:
            out.setdefault(pattern, set()).update(ops)


# --------------------------------------------------------------------------
# 2. Compare
# --------------------------------------------------------------------------

def catalog_rows(root: Path) -> Dict[str, Tuple[Set[str], Set[str]]]:
    """source document -> (ops, handler patterns) from §14.1."""
    rows: Dict[str, Tuple[Set[str], Set[str]]] = {}
    p = root / realize.CATALOG
    if not p.is_file():
        return rows
    inside = False
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = realize._HEADING.match(line)
        if m:
            inside = m.group(2).strip().startswith("14.1")
            continue
        if not inside or not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() == "source":
            continue
        srcs = [t for t in _TICK.findall(cells[0]) if re.fullmatch(r"EXTENSION-[A-Z-]+", t)]
        if not srcs:
            continue
        ops: Set[str] = set()
        for t in _TICK.findall(cells[2]):
            if ":" in t:
                t = t.split(":", 1)[1]
            if _OP.match(t):
                ops.add(t)
        pats = {h for h in (realize._norm_handler(t) for t in _TICK.findall(cells[1])) if h}
        for s in srcs:
            o, h = rows.setdefault(s, (set(), set()))
            o.update(ops)
            h.update(pats)
    return rows


def scan(root: Path) -> Tuple[int, dict]:
    d = root / EXT_DIR
    docs = sorted(d.glob("EXTENSION-*.md")) if d.is_dir() else []
    if not docs:
        return CANNOT_LOOK, {"error": "no EXTENSION-*.md under %s" % d}
    rows = catalog_rows(root)
    if not rows:
        return CANNOT_LOOK, {"error": "no §14.1 row read from %s" % (root / realize.CATALOG)}
    held = set(read_baseline(root).get("held", []))
    findings: List[dict] = []
    per_doc: List[dict] = []
    for p in docs:
        name = p.stem
        text = p.read_text(encoding="utf-8", errors="replace")
        colon, bare = header_ops(text)
        man = manifest_ops(text)
        cat_ops, cat_pats = rows.get(name, (None, set()))
        entry = {"doc": name, "header": None if colon is None else sorted(colon | bare),
                 "manifest": {k: sorted(v) for k, v in man.items()},
                 "catalog": None if cat_ops is None else sorted(cat_ops)}
        per_doc.append(entry)

        def add(kind: str, op: str, why: str) -> None:
            key = "%s|%s|%s" % (name, kind, op)
            findings.append({"doc": name, "kind": kind, "op": op, "why": why,
                             "key": key, "held": key in held})

        if cat_ops is None:
            if colon:
                add("no-catalog-row", "*", "header names operations; §14.1 has no row for it")
            continue
        if colon is None:
            if cat_ops:
                add("no-header-field", "*", "§14.1 lists operations; the header has no Owned handler ops")
            continue
        named = colon | (bare & cat_ops)
        for op in sorted(colon - cat_ops):
            add("header-not-in-catalog", op, "the header names `%s`; §14.1 does not list it" % op)
        for op in sorted(cat_ops - named):
            add("catalog-not-in-header", op, "§14.1 lists `%s`; the header does not name it" % op)
        mine = {pat: ops for pat, ops in man.items()
                if any(pat == h or pat.startswith(h + "/") or h.startswith(pat + "/") for h in cat_pats)}
        entry["manifest_read"] = bool(mine)
        if mine:
            defined = set().union(*mine.values())
            for op in sorted(defined - cat_ops):
                add("manifest-not-in-catalog", op, "the manifest defines `%s`; §14.1 does not list it" % op)
    new = [f for f in findings if not f["held"]]
    stale = sorted(held - {f["key"] for f in findings})
    res = {"root": str(root), "scanned": len(docs), "findings": findings, "new": len(new),
           "stale_held": stale, "documents": per_doc}
    return (VIOLATIONS if new else CLEAN), res


def read_baseline(root: Path) -> dict:
    p = root / BASELINE
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# --------------------------------------------------------------------------
# 3. Report
# --------------------------------------------------------------------------

def report(res: dict, gate: bool, owed: bool) -> None:
    if "error" in res:
        print("opsync: COULD NOT LOOK — " + res["error"])
        return
    if owed:
        for f in res["findings"]:
            print("%s  %s  %s%s" % (f["doc"], f["kind"], f["op"], "  (held)" if f["held"] else ""))
        return
    unread = [d["doc"] for d in res["documents"] if d.get("catalog") is not None
              and d.get("header") is not None and not d.get("manifest_read")]
    for f in res["findings"]:
        print("  %s  %-26s %-24s %s" % ("held " if f["held"] else "ERROR", f["doc"], f["kind"], f["why"]))
    if res["findings"]:
        print()
    print("%d extension(s) scanned — %d disagreement(s), %d new beyond the baseline."
          % (res["scanned"], len(res["findings"]), res["new"]))
    if unread:
        print("manifest NOT READ (check 2 did not run) for %d: %s" % (len(unread), ", ".join(unread)))
    if res["stale_held"]:
        print("the baseline holds %d finding(s) that no longer occur — run --update-baseline to drop them."
              % len(res["stale_held"]))
    if not gate:
        print("reader mode — exits 0. Run with --gate to enforce.")


def update_baseline(root: Path, res: dict) -> int:
    base = read_baseline(root)
    exists = "held" in base
    held = set(base.get("held", []))
    current = {f["key"] for f in res["findings"]}
    if exists and current - held:
        print("refusing to grow the baseline: %d finding(s) are new. Fix them; the baseline only shrinks."
              % len(current - held), file=sys.stderr)
        return VIOLATIONS
    # The first run records the debt as found; every later run only drops what is fixed.
    base["held"] = sorted(current & held) if exists else sorted(current)
    base["note"] = ("known header / §14.1 / manifest disagreements (spec opsync). "
                    "Shrinks only; a new disagreement gates.")
    (root / BASELINE).write_text(json.dumps(base, indent=1) + "\n", encoding="utf-8")
    print("baseline holds %d finding(s)." % len(base["held"]))
    return CLEAN


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=None,
                    help="corpus root (default: --corpus / $SPEC_CORPUS / cwd)")
    ap.add_argument("--gate", action="store_true", help="exit non-zero on new findings")
    ap.add_argument("--owed", action="store_true", help="print the findings, one per line")
    ap.add_argument("--update-baseline", action="store_true",
                    help="drop held findings that no longer occur (never adds, once a baseline exists)")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)
    root = args.root
    if root is None:
        try:
            import config as _config
            root = _config.corpus_root()
        except Exception:  # noqa: BLE001
            root = Path.cwd()
    root = Path(root)
    code, res = scan(root)
    if code == CANNOT_LOOK:
        report(res, args.gate, args.owed)
        return CANNOT_LOOK
    if args.update_baseline:
        return update_baseline(root, res)
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        report(res, args.gate, args.owed)
    return code if args.gate else CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
