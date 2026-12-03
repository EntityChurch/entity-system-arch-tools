#!/usr/bin/env python3
"""spec frame — is every concrete handler frame the handler that OWNS the access?

    spec frame --core-root PATH          # 0 clean · 1 violations · 2 could-not-look
    spec frame --core-root PATH --json

WHAT THIS GATES

`ENTITY-CORE-PROTOCOL` §6.3, *the handler frame* `[MUST]`: the `handler_pattern`
argument of a path check is **the handler that OWNS the operation being
authorized, never the handler performing the check** — and it is REQUIRED, with
no permissive default. Every place the corpus WRITES such a check with a
concrete frame is therefore either conformant or a defect, and this gate says
which, per site.

WHY IT IS NOT A GREP

The first enforcement point proposed for the rule was
`grep -rn "check_path_permission(" specs guides | grep -v "system/tree"`, and it
failed three independent ways:

1. **It was per-line over a construct that WRAPS.** A call whose frame sits on
   the continuation line matches with no frame on the matched line, so it fires
   forever, including after the site is fixed. This gate reads each call from
   its match OFFSET in the whole file, so continuation lines are part of the
   call, and recovers the line number from that offset.
2. **It read one tree.** The function definitions live in the core corpus and
   the call sites in the extension corpus. This gate scans BOTH, and refuses to
   run (exit 2) when the second root is not given or not reachable.
3. **It hard-coded `system/tree` as the only legal frame**, which the rule
   denies: where the owning handler IS the running handler the frame is that
   handler's own pattern (`EXTENSION-CONTENT`'s `get` passes `system/content`).
   Here the legal set is `{system/tree} ∪ {the declaring document's own data
   handler}`, from one explicit table (`OWN_DATA_HANDLER`), so that site is
   conformant by construction rather than by exemption.

KEYING

Both path-check functions are keyed, each at its own frame position
(`FRAME_POSITION`), so renaming one does not silence the gate. The table is
checked against the core definitions on every run: the parameter at each
position MUST be named `handler_pattern`, and a keyed function with no
definition in the core corpus is could-not-look — a rename there is exactly the
case in which the old grep went vacuously clean.

CLASSES

* ``definition``   — the pseudocode signature. Not scored.
* ``parameterized``— the frame is an identifier or expression. Not scored.
* ``concrete``     — the frame is a quoted literal. **Scored.**
* ``frameless``    — fewer arguments than the frame position. **Scored**: an
                     absent frame is the §6.3 fail-closed defect, and a call
                     site that cannot name its frame is a defect at that site.
* ``prose``        — the call written in running text (a MUST sentence, a
                     quotation). **Reported, not scored**; its frame is still
                     read and an advisory verdict is printed beside it.
* ``unparsed``     — no closing parenthesis could be found. **Scored**: a site
                     the gate cannot read is never silently a pass.

OUTPUT

The surface, never a count alone: one row per site — document, section, line,
function, frame, class, verdict — then ``N sites across M documents``.

Stdlib-only Python 3.11+.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import config as _config

# function -> 0-based index of its handler-frame parameter, per the core §6.3
# definitions:
#   check_path_permission(operation, path, authority, handler_pattern, local_peer_id)
#   check_caller_path(operation, path, principal_capability, ceiling, handler_pattern, local_peer_id)
# Verified against the definitions on every run (`verify_positions`).
FRAME_POSITION: Dict[str, int] = {
    "check_path_permission": 3,
    "check_caller_path": 4,
}
FRAME_PARAM = "handler_pattern"

# The one frame every handler may pass for a tree access: the tree handler
# owns tree data, whoever reaches it.
TREE_FRAME = "system/tree"

# Document stem -> the handler namespace that OWNS the data that document's own
# handler serves (owner == runner). A concrete frame is legal iff it is
# TREE_FRAME or this document's entry. A document NOT in this table may pass
# only TREE_FRAME; anything else is a finding, never a skip. Add a row only
# when a document's handler genuinely owns the data its check touches — e.g.
# query, compute, history, subscription and transaction read or write TREE data
# and are deliberately absent.
OWN_DATA_HANDLER: Dict[str, str] = {
    "EXTENSION-TREE": "system/tree",
    "EXTENSION-CONTENT": "system/content",
}

ARCH_DIRS = ("specs", "guides")
CORE_DIRS = ("specs", "guides")

# `name(` with the parenthesis IMMEDIATELY after the name. A prose reference
# such as "check_path_permission (§6.3)" is a mention, not a call.
CALL_RE = re.compile(r"\b(%s)\(" % "|".join(sorted(FRAME_POSITION)))
FENCE_RE = re.compile(r"^\s*(?:>\s*)*(```|~~~)")
HEADING_RE = re.compile(r"^\s*(?:>\s*)*(#{1,6})\s+(.*?)\s*#*\s*$")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
LITERAL_RE = re.compile(r'^"([^"]*)"$|^\'([^\']*)\'$')
# a newline plus any blockquote marker / indentation that continues a wrapped call
CONT_RE = re.compile(r"\n[ \t]*(?:>[ \t]*)*")

MAX_CALL_CHARS = 2000

SCORED = ("concrete", "frameless", "unparsed")


class CouldNotLook(Exception):
    pass


class Site:
    def __init__(self, corpus: str, doc: str, section: str, line: int,
                 func: str, args: Optional[List[str]], cls: str):
        self.corpus, self.doc, self.section, self.line = corpus, doc, section, line
        self.func, self.args, self.cls = func, args, cls
        self.frame = ""
        self.verdict = ""

    def as_dict(self) -> dict:
        return {"corpus": self.corpus, "doc": self.doc, "section": self.section,
                "line": self.line, "function": self.func, "frame": self.frame,
                "class": self.cls, "verdict": self.verdict}


# ------------------------------------------------------------------ parsing

def _line_maps(text: str):
    """Per line (1-indexed): inside-a-fence flag and nearest heading so far."""
    in_fence = False
    fenced: List[bool] = [False]
    heading: List[str] = [""]
    current = ""
    for raw in text.splitlines():
        if FENCE_RE.match(raw):
            fenced.append(True)          # a fence line is block, not prose
            heading.append(current)
            in_fence = not in_fence
            continue
        if not in_fence:
            h = HEADING_RE.match(raw)
            if h:
                current = h.group(2)
        fenced.append(in_fence)
        heading.append(current)
    return fenced, heading


def _split_args(text: str, start: int) -> Tuple[Optional[List[str]], int]:
    """Arguments of the call whose '(' ends at `start`; None if unterminated.

    Returns (args, index just past the closing paren)."""
    depth = 0
    quote = ""
    args: List[str] = []
    cur: List[str] = []
    i = start
    end = min(len(text), start + MAX_CALL_CHARS)
    while i < end:
        c = text[i]
        if quote:
            cur.append(c)
            if c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
            cur.append(c)
        elif c in "([{":
            depth += 1
            cur.append(c)
        elif c in ")]}":
            if depth == 0:
                if c != ")":
                    return None, i
                a = CONT_RE.sub(" ", "".join(cur)).strip()
                if a or args:
                    args.append(a)
                return args, i + 1
            depth -= 1
            cur.append(c)
        elif c == "," and depth == 0:
            args.append(CONT_RE.sub(" ", "".join(cur)).strip())
            cur = []
        elif c == "`" and depth == 0:
            return None, i            # inline code closed before the call did
        else:
            cur.append(c)
        i += 1
    return None, i


def scan_text(text: str, doc: str, corpus: str) -> List[Site]:
    fenced, heading = _line_maps(text)
    sites: List[Site] = []
    for m in CALL_RE.finditer(text):
        func = m.group(1)
        line = text.count("\n", 0, m.start()) + 1
        in_block = fenced[line] if line < len(fenced) else False
        section = heading[line] if line < len(heading) else ""
        args, after = _split_args(text, m.end())
        if args is None:
            sites.append(Site(corpus, doc, section, line, func, None, "unparsed"))
            continue
        if not in_block:
            cls = "prose"
        else:
            line_start = text.rfind("\n", 0, m.start()) + 1
            lead = text[line_start:m.start()]
            tail = text[after:after + 40].lstrip(" \t")
            if (lead.strip() == "" and tail.startswith(":")
                    and all(IDENT_RE.match(a) for a in args)):
                cls = "definition"
            elif len(args) <= FRAME_POSITION[func]:
                cls = "frameless"
            elif LITERAL_RE.match(args[FRAME_POSITION[func]]):
                cls = "concrete"
            else:
                cls = "parameterized"
        sites.append(Site(corpus, doc, section, line, func, args, cls))
    return sites


# ------------------------------------------------------------------ scoring

def legal_frames(doc_stem: str) -> set:
    legal = {TREE_FRAME}
    own = OWN_DATA_HANDLER.get(doc_stem)
    if own:
        legal.add(own)
    return legal


def score(site: Site) -> None:
    stem = Path(site.doc).stem
    pos = FRAME_POSITION[site.func]
    if site.cls == "unparsed":
        site.frame = "?"
        site.verdict = "VIOLATION: call could not be parsed"
        return
    if site.cls == "definition":
        site.frame = site.args[pos] if len(site.args) > pos else "?"
        site.verdict = "not scored (definition)"
        return
    if len(site.args) <= pos:
        site.frame = "(absent)"
        if site.cls == "prose":
            site.verdict = "reported (advisory: frame absent)"
        else:
            site.verdict = "VIOLATION: frame absent (fail-closed, §6.3)"
        return
    raw = site.args[pos]
    lit = LITERAL_RE.match(raw)
    site.frame = (lit.group(1) if lit.group(1) is not None else lit.group(2)) if lit else raw
    if site.cls == "parameterized":
        site.verdict = "not scored (parameterized)"
        return
    legal = legal_frames(stem)
    ok = bool(lit) and site.frame in legal
    if site.cls == "prose":
        if not lit:
            site.verdict = "reported (frame not a literal)"
        else:
            # Scored, per the proposal's §6.1: a prose MUST naming the wrong
            # frame is a normative statement of the defect, not commentary.
            site.verdict = "ok (prose)" if ok else \
                "VIOLATION: prose names frame %r, not in %s" % (site.frame, sorted(legal))
        return
    if ok:
        site.verdict = ("ok (owner == runner)" if site.frame != TREE_FRAME
                        else "ok")
    else:
        site.verdict = "VIOLATION: frame %r not in %s" % (site.frame, sorted(legal))


# ------------------------------------------------------------------ roots

def _docs(root: Path, dirs) -> List[Path]:
    out: List[Path] = []
    for d in dirs:
        base = root / d
        if base.is_dir():
            out.extend(sorted(base.rglob("*.md")))
    return out


def collect(arch_root: Path, core_root: Optional[Path]) -> Tuple[List[Site], List[str]]:
    """Scan both corpora. Raises CouldNotLook on any unreachable root."""
    if core_root is None:
        raise CouldNotLook("no --core-root given: the definitions live in the "
                           "core corpus and the call sites in the extension "
                           "corpus, and a one-tree run grades half the rule")
    arch_root, core_root = arch_root.resolve(), core_root.resolve()
    if not core_root.is_dir():
        raise CouldNotLook("--core-root %s is not a directory" % core_root)
    if arch_root == core_root:
        raise CouldNotLook("the corpus root and --core-root are the same tree "
                           "(%s); name the extension corpus as the corpus and "
                           "the core corpus as --core-root" % core_root)
    sites: List[Site] = []
    for label, root, dirs in (("arch", arch_root, ARCH_DIRS),
                              ("core", core_root, CORE_DIRS)):
        files = _docs(root, dirs)
        if not files:
            raise CouldNotLook("%s corpus %s has no markdown under %s"
                               % (label, root, "/".join(dirs)))
        for p in files:
            text = p.read_text(encoding="utf-8", errors="ignore")
            sites.extend(scan_text(text, str(p.relative_to(root)), label))
    for s in sites:
        score(s)
    return sites, verify_positions(sites)


def verify_positions(sites: List[Site]) -> List[str]:
    """The vacuous-match guards. Returns could-not-look reasons (empty = ok).

    * every keyed function has a definition in the CORE corpus;
    * each definition names `handler_pattern` at the position FRAME_POSITION
      claims;
    * every keyed function has at least one non-definition occurrence;
    * the scan found at least one scored site."""
    reasons: List[str] = []
    for func, pos in FRAME_POSITION.items():
        defs = [s for s in sites if s.func == func and s.cls == "definition"
                and s.corpus == "core"]
        if not defs:
            reasons.append("no definition of %s() in the core corpus — renamed? "
                           "the frame-position table cannot be verified" % func)
        for d in defs:
            if len(d.args) <= pos or d.args[pos] != FRAME_PARAM:
                reasons.append("%s:%d defines %s(%s); FRAME_POSITION says %r is "
                               "at index %d" % (d.doc, d.line, func,
                                                ", ".join(d.args), FRAME_PARAM, pos))
        uses = [s for s in sites if s.func == func and s.cls != "definition"]
        if not uses:
            reasons.append("zero call sites of %s() in either corpus — a "
                           "vacuous match, not a clean one" % func)
    if not any(s.cls in SCORED for s in sites):
        reasons.append("zero scored call sites across both corpora — a vacuous "
                       "match, not a clean one")
    return reasons


# ------------------------------------------------------------------ report

def run(arch_root: Path, core_root: Optional[Path], as_json: bool = False) -> int:
    try:
        sites, reasons = collect(arch_root, core_root)
    except CouldNotLook as e:
        print("could not look: %s" % e, file=sys.stderr)
        return 2

    violations = [s for s in sites if s.verdict.startswith("VIOLATION")]
    docs = sorted({(s.corpus, s.doc) for s in sites})
    call_sites = [s for s in sites if s.cls in SCORED]
    call_docs = sorted({s.doc for s in call_sites})
    rc = 2 if reasons else (1 if violations else 0)

    if as_json:
        print(json.dumps({
            "summary": {"sites": len(sites), "documents": len(docs),
                        "scored_sites": len(call_sites),
                        "scored_documents": len(call_docs),
                        "violations": len(violations),
                        "could_not_look": reasons},
            "frame_position": FRAME_POSITION,
            "own_data_handler": OWN_DATA_HANDLER,
            "sites": [s.as_dict() for s in sites],
        }, indent=2))
        return rc

    for corpus, doc in docs:
        rows = [s for s in sites if s.corpus == corpus and s.doc == doc]
        print("\n%s  [%s]" % (doc, corpus))
        print("  %5s  %-22s %-16s %-14s %-32s %s"
              % ("line", "function", "frame", "class", "verdict", "section"))
        for s in rows:
            print("  %5d  %-22s %-16s %-14s %-32s %s"
                  % (s.line, s.func, s.frame[:16], s.cls, s.verdict,
                     s.section[:60]))
    by_class: Dict[str, int] = {}
    for s in sites:
        by_class[s.cls] = by_class.get(s.cls, 0) + 1
    print("\n%d sites across %d documents (%s)"
          % (len(sites), len(docs),
             ", ".join("%s %d" % kv for kv in sorted(by_class.items()))))
    print("scored: %d pseudocode call sites across %d documents; %d violation(s)"
          % (len(call_sites), len(call_docs), len(violations)))
    print("legal frame = %s ∪ the document's own data handler %s"
          % (TREE_FRAME, OWN_DATA_HANDLER))
    if reasons:
        print("\n✗ COULD NOT LOOK — this is not a pass:")
        for r in reasons:
            print("  - %s" % r)
    elif violations:
        print("\n✗ %d site(s) pass a frame that is not the owning handler:"
              % len(violations))
        for s in violations:
            print("  %s:%d  %s  %s" % (s.doc, s.line, s.func, s.verdict))
    else:
        print("\n✓ every concrete frame is the handler that owns the access")
    return rc


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path,
                    help="the extension corpus (default: --corpus / "
                         "$SPEC_CORPUS / cwd)")
    ap.add_argument("--core-root", type=Path,
                    help="the core corpus (entity-core-protocol). REQUIRED: "
                         "without it the run exits 2")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)
    return run(args.root or _config.corpus_root(), args.core_root, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
