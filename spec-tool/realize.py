#!/usr/bin/env python3
"""realize — does every application convention say what its rules rest on, and does it exist?

    spec realize                      # reader: every convention and draft, its Realization section
    spec realize --gate               # exit 1 on a bad citation or a coverage regression
    spec realize --owed               # the documents with no Realization section, one per line
    spec realize --update-baseline    # raise the coverage floor; it never lowers

WHY THIS EXISTS

On 2026-11-10 a host spent a session designing a folder sync while
`system/revision:pull` shipped in its own kernel, and built its own device
admission beside `EXTENSION-DISCOVERY` §2. Every document that reached it
described RECORDS — the conventions are "format only" — and none named the
operations a rule rests on. Two of them said, in their tier line, *"no required
SDK surface"*, which a host reads as *nothing to look for*.

The fix in the corpus is a **Realization** section in every application
convention: each rule that names a mechanism, and the operations that
discharge it, by section. This gate is its enforcement point. Without it the
section is a reminder, and a reminder is what failed.

WHAT IT CHECKS

1. **A citation resolves.** Inside a Realization section, an operation cited as
   `` `system/revision:pull` ``, as `` `system/tree` `get` / `list` `` or as
   `` `EXTENSION-CONTENT` `ingest` `` must be an operation that
   `SDK-EXTENSION-OPERATIONS` §14.1 lists for that handler or extension. §14.1 is
   derived from the extensions' own manifests, so a miss is either a typo, an
   operation that does not exist, or a stale §14.1 — all three are defects.
   **This fires regardless of the baseline.**
2. **Coverage only rises.** The number of conventions and drafts carrying a
   Realization section is a floor kept in `.spec-realize-baseline.json`. A new
   convention without one, or an old one losing it, drops the count below the
   floor and fails the gate. The landed conventions that predate the section are
   the worklist (`--owed`), not a pass.

WHAT IT DOES NOT CHECK

That the operations named are the RIGHT ones for the rule. A citation that
resolves is evidence of attention, never that the realization is correct.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

CLEAN, VIOLATIONS, CANNOT_LOOK = 0, 1, 2

BASELINE = ".spec-realize-baseline.json"
CATALOG = Path("specs") / "sdk" / "SDK-EXTENSION-OPERATIONS.md"
SCOPES = [
    (Path("specs") / "applications", "APP-CONVENTION-*.md"),
    (Path("docs") / "proposals" / "active" / "applications", "PROPOSAL-APP-CONVENTION-*.md"),
]

_TICK = re.compile(r"`([^`]+)`")
_OP = re.compile(r"^[a-z][a-z0-9_-]*$")
_HANDLER = r"(?:system|local)/[a-z0-9/_-]+"
_COLON = re.compile(r"`(" + _HANDLER + r"):([a-z][a-z0-9_-]*)`")
_SEQ_TAIL = r"((?:\s*(?:,|/|and|,\s*and)?\s*`[a-z][a-z0-9_-]*`)+)"
_HANDLER_SEQ = re.compile(r"`(" + _HANDLER + r")`" + _SEQ_TAIL)
_SOURCE_SEQ = re.compile(r"`((?:EXTENSION-[A-Z-]+)|DOMAIN-LOCAL-FILES)`" + _SEQ_TAIL)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


# --------------------------------------------------------------------------
# 1. The catalog — §14.1, one row per handler
# --------------------------------------------------------------------------

def _norm_handler(tok: str) -> Optional[str]:
    tok = tok.strip()
    if ":" in tok:
        tok = tok.split(":", 1)[0]
    tok = re.sub(r"/(\*|<[^>]+>)$", "", tok)
    return tok if re.fullmatch(_HANDLER, tok) else None


def read_catalog(root: Path) -> Tuple[Dict[str, Set[str]], Dict[str, Set[str]]]:
    """(handler pattern -> ops, source document -> ops) from §14.1."""
    by_handler: Dict[str, Set[str]] = {}
    by_source: Dict[str, Set[str]] = {}
    p = root / CATALOG
    if not p.is_file():
        return by_handler, by_source
    inside = False
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _HEADING.match(line)
        if m:
            inside = m.group(2).strip().startswith("14.1")
            continue
        if not inside or not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() == "source":
            continue
        ops: Set[str] = set()
        for t in _TICK.findall(cells[2]):
            if ":" in t:
                t = t.split(":", 1)[1]
            if _OP.match(t):
                ops.add(t)
        for t in _TICK.findall(cells[1]):
            h = _norm_handler(t)
            if h:
                by_handler.setdefault(h, set()).update(ops)
        for t in _TICK.findall(cells[0]):
            if re.fullmatch(r"EXTENSION-[A-Z-]+|DOMAIN-LOCAL-FILES", t):
                by_source.setdefault(t, set()).update(ops)
    return by_handler, by_source


def resolve_handler(h: str, by_handler: Dict[str, Set[str]]) -> Optional[str]:
    """The longest catalog pattern that `h` is, or lies under."""
    best = None
    for pat in by_handler:
        if h == pat or h.startswith(pat + "/"):
            if best is None or len(pat) > len(best):
                best = pat
    return best


# --------------------------------------------------------------------------
# 2. The documents
# --------------------------------------------------------------------------

def realization_section(text: str) -> Optional[List[Tuple[int, str]]]:
    """(line number, line) of the Realization section, or None if absent."""
    lines = text.splitlines()
    out: Optional[List[Tuple[int, str]]] = None
    level = 0
    for i, line in enumerate(lines, 1):
        m = _HEADING.match(line)
        if m:
            if out is not None and len(m.group(1)) <= level:
                break
            if out is None and "realization" in m.group(2).lower():
                out, level = [], len(m.group(1))
                continue
        if out is not None:
            out.append((i, line))
    return out


def citations(line: str) -> List[Tuple[str, str, str]]:
    """(kind, subject, op) for every operation cited on a line."""
    found = []
    for m in _COLON.finditer(line):
        found.append(("handler", m.group(1), m.group(2)))
    for m in _HANDLER_SEQ.finditer(line):
        for op in _TICK.findall(m.group(2)):
            found.append(("handler", m.group(1), op))
    for m in _SOURCE_SEQ.finditer(line):
        for op in _TICK.findall(m.group(2)):
            found.append(("source", m.group(1), op))
    return found


def iter_docs(root: Path) -> List[Path]:
    out: List[Path] = []
    for d, glob in SCOPES:
        if (root / d).is_dir():
            out.extend(sorted((root / d).glob(glob)))
    return out


def read_baseline(root: Path) -> dict:
    p = root / BASELINE
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def scan(root: Path) -> Tuple[int, dict]:
    by_handler, by_source = read_catalog(root)
    if not by_handler:
        return CANNOT_LOOK, {"error": "no §14.1 table read from %s — without the "
                                      "catalog no citation can be checked" % (root / CATALOG)}
    docs = iter_docs(root)
    if not docs:
        return CANNOT_LOOK, {"error": "no application convention or draft under %s"
                                      % ", ".join(str(root / d) for d, _ in SCOPES)}
    results, bad = [], []
    for p in docs:
        rel = str(p.relative_to(root))
        sec = realization_section(p.read_text(encoding="utf-8", errors="replace"))
        n_cited = 0
        if sec is not None:
            for ln, line in sec:
                for kind, subj, op in citations(line):
                    n_cited += 1
                    if kind == "handler":
                        pat = resolve_handler(subj, by_handler)
                        if pat is None:
                            bad.append({"doc": rel, "line": ln, "cited": "%s:%s" % (subj, op),
                                        "why": "handler not in §14.1"})
                        elif op not in by_handler[pat]:
                            bad.append({"doc": rel, "line": ln, "cited": "%s:%s" % (subj, op),
                                        "why": "§14.1 lists no `%s` for `%s`" % (op, pat)})
                    else:
                        if subj not in by_source:
                            bad.append({"doc": rel, "line": ln, "cited": "%s %s" % (subj, op),
                                        "why": "document not in §14.1"})
                        elif op not in by_source[subj]:
                            bad.append({"doc": rel, "line": ln, "cited": "%s %s" % (subj, op),
                                        "why": "§14.1 lists no `%s` for %s" % (op, subj)})
        results.append({"doc": rel, "has_section": sec is not None, "cited": n_cited})
    covered = sum(1 for r in results if r["has_section"])
    floor = int(read_baseline(root).get("covered_floor", 0))
    res = {"root": str(root), "scanned": len(results), "covered": covered, "floor": floor,
           "regression": covered < floor, "bad_citations": bad, "documents": results}
    code = VIOLATIONS if (bad or covered < floor) else CLEAN
    return code, res


# --------------------------------------------------------------------------
# 3. Report
# --------------------------------------------------------------------------

def report(res: dict, gate: bool, owed: bool) -> None:
    if "error" in res:
        print("realize: COULD NOT LOOK — " + res["error"])
        return
    if owed:
        for r in res["documents"]:
            if not r["has_section"]:
                print(r["doc"])
        return
    for r in res["documents"]:
        mark = ("%d operation(s) cited" % r["cited"]) if r["has_section"] else "NO Realization section"
        print("  %-82s %s" % (r["doc"], mark))
    print()
    for b in res["bad_citations"]:
        print("  ERROR  %s:%d  %s — %s" % (b["doc"], b["line"], b["cited"], b["why"]))
    if res["bad_citations"]:
        print()
    print("%d of %d convention(s) and draft(s) carry a Realization section; floor %d%s."
          % (res["covered"], res["scanned"], res["floor"],
             " — ⛔ BELOW THE FLOOR" if res["regression"] else ""))
    print("a citation that resolves is evidence of ATTENTION, never that the operations named are "
          "the right ones for the rule.")
    if not gate:
        print("reader mode — exits 0. Run with --gate to enforce.")


def update_baseline(root: Path, res: dict) -> int:
    base = read_baseline(root)
    floor = int(base.get("covered_floor", 0))
    if res["covered"] < floor:
        print("refusing to lower the floor: %d covered, floor is %d. Restore the section "
              "rather than the baseline." % (res["covered"], floor), file=sys.stderr)
        return VIOLATIONS
    base["covered_floor"] = res["covered"]
    base["note"] = ("count of application conventions and drafts carrying a Realization "
                    "section (spec realize). Rises only.")
    (root / BASELINE).write_text(json.dumps(base, indent=1) + "\n", encoding="utf-8")
    print("floor raised to %d of %d." % (res["covered"], res["scanned"]))
    return CLEAN


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=None,
                    help="corpus root (default: --corpus / $SPEC_CORPUS / cwd)")
    ap.add_argument("--gate", action="store_true", help="exit non-zero on findings")
    ap.add_argument("--owed", action="store_true",
                    help="print only the documents with no Realization section")
    ap.add_argument("--update-baseline", action="store_true",
                    help="raise the coverage floor to the current count")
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
        if res["bad_citations"]:
            report(res, True, False)
            print("refusing to raise the floor over bad citations.", file=sys.stderr)
            return VIOLATIONS
        return update_baseline(root, res)
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        report(res, args.gate, args.owed)
    return code if args.gate else CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
