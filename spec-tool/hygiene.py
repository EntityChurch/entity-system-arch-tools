#!/usr/bin/env python3
"""hygiene — is a `Spec-Change: hygiene` edit wording only? Pass or fail, never "reported".

    spec hygiene SPEC.md [--base REF] [--provenance FILE] [--ack N[,N…]]
                 [--strip-stamps] [--record] [--json]

Why it exists. A `hygiene` commit claims it moves no rule. Until this module,
`provenance` checked that claim two ways: the MUST **count** must not change
(error), and a line carrying MUST/SHOULD/MAY that was rewritten is **reported**
for a reviewer (warn). The first misses a rule swapped for another; the second
cannot scale. The core text at `0.8.4` carries 1,071 version tokens, most of
them on MUST lines, and stripping them would produce hundreds of reports that
bury the one that matters (arch `PLAN-2026-12-06-b`, backlog B-437).

**The check.** The base text and the edited text are diffed word by word. Every
removed run of words is exactly one of:

- **a stamp** — version tokens (`0.8.3.27`, `v7.75`) and punctuation only.
  Passes if the token is recorded in the provenance file.
- **a reference** — section numbers and document names around a `§`. Passes,
  and is listed for a reviewer: a repaired reference is the edit's purpose.
- **moved** — anything else. Passes only if the removed text appears verbatim
  in the provenance file. **Nothing leaves the spec without landing there.**

A removed run **fails** outright, wherever it landed, if it carries a rule
token (MUST, SHALL, SHOULD, MAY, REQUIRED, RECOMMENDED, OPTIONAL) outside
quotation marks, a status code (`403`), any word of pseudocode, or anything in
a `code span`. **A literal is never a stamp**, however version-shaped: the first
live strip on core `0.8.4` took `0.0.0.0` out of L1917's rule on unspecified
addresses and this check passed it. A version on a pseudocode line is a stamp
only in a `;` comment or a parenthetical. History in
this corpus mixes with live rules — keystone's review classed a unit at core
`0.8.4` L2264 as history and it carries *MUST NOT emit* for retired codes — so
moving history out is checked sentence by sentence, never trusted by block.

Every added run of words is punctuation, a reference (listed), or wording; added
wording fails on a normative line (a rule token, a table row, pseudocode) and is
listed elsewhere. A rule token added anywhere fails.

**Acknowledgements are explicit and visible.** `--ack 2264` (or a commit trailer
`Hygiene-Ack: L2264 L4362 — why`) waives the rule-token, status-code and
pseudocode failures for removed text that starts on that base line — for
history that quotes the text it replaced. An acknowledged run must still be in
the provenance file, and it is printed in every report.

**`--strip-stamps`** rewrites SPEC.md, removing version stamps that stand alone
in a parenthetical or bracket — `(0.8.3.27)`, `[0.8.2.21]`, `(§6.1, 0.8.3.6)` →
`(§6.1)` — and nothing else. A version that is part of a sentence (*"pre-v7.65
chains remain verifiable"*) is a rule about an old format, not a stamp, and is
left for a ruling.

**`--record`** writes the provenance file from the diff: each stamp under its
section with the sentence it sat on, each moved passage verbatim. Re-running it
replaces the block it wrote for the same base, so it is safe to repeat. The
provenance file is internal and never published; its default home is
`docs/provenance/<SPEC>.provenance.md` beside the repo's `specs/`. **Never the
spec's own file name:** a homonym is found by every resolver that looks a
document up by name — `pointers` digested §1.4 of the provenance file instead of
the core's, because `docs/` sorts before `specs/`.

Stdlib-only Python 3.11+. Exit **0** equivalent, **1** not equivalent, **2**
could-not-look (no git, unresolvable base, missing file).
"""

import argparse
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import config as _config

_CFG = _config.load()
_AN = _CFG.analyzer("hygiene")
PROVENANCE_DIR: str = _AN.get("provenance_dir", "docs/provenance")

# A version stamp: a core revision (`0.8.3.27`, `0.8.1`) or a v-prefixed
# revision of the pre-split line (`v7.75`). Bare two-component numbers are never
# stamps here: they are section numbers.
VERSION = r"(?:v\d+\.\d+(?:\.\d+)*|\d+\.\d+\.\d+(?:\.\d+)?)"
VERSION_RE = re.compile(r"^%s$" % VERSION)    # bare: a version in a code span is a literal
# ...except a code span that is nothing but a bracketed stamp, `[0.8.2.19]`: removed whole.
SPAN_STAMP_RE = re.compile(r"^[\[(]%s[\])]$" % VERSION)
SPAN_RE = re.compile(r"`[^`\n]*`")

RULE_TOKENS = {"MUST", "SHALL", "SHOULD", "MAY", "REQUIRED", "RECOMMENDED", "OPTIONAL"}
STATUS_RE = re.compile(r"^[1-5]\d\d$")
# A document name's last component starts with a letter; a finding id's does not (`CAP-6`, `PR-3`,
# `CSF-95`). A finding id is history: classed a reference, it would leave unrecorded.
DOC_RE = re.compile(r"^[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)*-[A-Z][A-Z0-9]*(?:\.md)?$")
# A label: a finding id or a short tag (`PD-2`, `CAP-6a`, `F8`, `R11`). History when it stands
# alone; a NAME when the text cites it elsewhere, and then removing it leaves the citations naming
# nothing (core 0.8.4 L336's `PD-2`, cited by four lines, left with its stamp in lane 2.2).
LABEL_RE = re.compile(r"^(?:[A-Z][A-Z0-9]*-\d+[a-z]?|[A-Z]{1,2}\d{1,2}[a-z]?)$")
SECNUM_RE = re.compile(r"^\d+(?:\.\d+)*[a-z]?$")
TOKEN_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-/]*[A-Za-z0-9_]|[A-Za-z0-9_]|\S")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$")
FENCE_RE = re.compile(r"^\s*```")
HYGIENE_ACK_RE = re.compile(r"^Hygiene-Ack:\s*(.*)$", re.MULTILINE)
BLOCK_OPEN = "<!-- hygiene-record base=%s -->"
BLOCK_RE = r"<!-- hygiene-record base=%s -->.*?<!-- /hygiene-record -->\n?"


class Tok:
    __slots__ = ("text", "start", "end", "line")

    def __init__(self, text: str, start: int, end: int, line: int):
        self.text, self.start, self.end, self.line = text, start, end, line


class Doc:
    """A text, its tokens, and what each line is."""

    def __init__(self, text: str):
        self.text = text
        self.lines = text.split("\n")
        self.offsets: List[int] = []
        pos = 0
        for ln in self.lines:
            self.offsets.append(pos)
            pos += len(ln) + 1
        self.kind: List[str] = []       # code | table | heading | prose
        self.section: List[str] = []
        fence, sec = False, "(preamble)"
        for ln in self.lines:
            if FENCE_RE.match(ln):
                self.kind.append("code")
                fence = not fence
            elif fence:
                self.kind.append("code")
            elif HEADING_RE.match(ln):
                sec = HEADING_RE.match(ln).group(1).strip()
                self.kind.append("heading")
            elif ln.lstrip().startswith("|"):
                self.kind.append("table")
            else:
                self.kind.append("prose")
            self.section.append(sec)

    def tokens(self, lo: int, hi: int) -> List[Tok]:
        out = []
        for i in range(lo, hi):
            base = self.offsets[i]
            for m in TOKEN_RE.finditer(self.lines[i]):
                out.append(Tok(m.group(0), base + m.start(), base + m.end(), i))
        return out

    def normative(self, i: int) -> bool:
        if self.kind[i] in ("code", "table"):
            return True
        return any(t in RULE_TOKENS for t in re.findall(r"[A-Z]+", self.lines[i]))

    def in_span(self, tok: Tok) -> bool:
        """Is `tok` inside a `code span` that is a literal? A span that is nothing but a
        bracketed stamp is a stamp, not a literal."""
        if tok.text == "`":
            return False
        col = tok.start - self.offsets[tok.line]
        for m in SPAN_RE.finditer(self.lines[tok.line]):
            if m.start() < col < m.end():
                return not SPAN_STAMP_RE.match(m.group(0)[1:-1])
        return False

    def annotation(self, tok: Tok) -> bool:
        """On a pseudocode line: is `tok` in a `;` comment or a parenthetical, not the code?"""
        before = self.text[self.offsets[tok.line]:tok.start]
        after = self.lines[tok.line][tok.end - self.offsets[tok.line]:]
        return (";" in before or before.count("(") > before.count(")")
                or before.count("[") > before.count("]")
                # a parenthetical opened on a line above and closed on this one
                or after.count(")") > after.count("("))

    def quoted(self, tok: Tok) -> bool:
        """Is `tok` inside quotation marks on its own line?"""
        before = self.text[self.offsets[tok.line]:tok.start]
        return before.count('"') % 2 == 1 or before.count("“") > before.count("”")


def is_punct(t: str) -> bool:
    return len(t) == 1 and not t.isalnum() and t != "_"


def is_version(t: str) -> bool:
    return bool(VERSION_RE.match(t))


def ref_like(run: Sequence[Tok], prev: Optional[Tok]) -> bool:
    """Section numbers and document names, anchored on a `§`."""
    words = [t.text for t in run if not is_punct(t.text) or t.text == "§"]
    if not words:
        return False
    if not all(w == "§" or SECNUM_RE.match(w) or DOC_RE.match(w) or is_version(w)
               for w in words):
        return False
    return "§" in words or any(DOC_RE.match(w) for w in words) or (
        prev is not None and prev.text == "§")


def norm(s: str) -> str:
    return " ".join(m.group(0) for m in TOKEN_RE.finditer(s))


class Report:
    def __init__(self):
        self.stamps: List[Tuple[int, str]] = []          # (base line, token)
        self.moved: List[Tuple[int, int, str]] = []      # (line, end line, verbatim)
        self.refs: List[Tuple[int, str, str]] = []       # (line, removed, added)
        self.wording: List[Tuple[int, str]] = []         # (new line, added)
        self.acked: List[Tuple[int, str]] = []
        self.errors: List[Tuple[int, str]] = []
        self.labels: List[Tuple[int, str]] = []         # (base line, label) removed

    def as_dict(self) -> Dict:
        return {"equivalent": not self.errors,
                "errors": [{"line": n + 1, "what": w} for n, w in self.errors],
                "stamps": len(self.stamps), "moved": len(self.moved),
                "references": [{"line": n + 1, "removed": a, "added": b} for n, a, b in self.refs],
                "wording": [{"new_line": n + 1, "added": w} for n, w in self.wording],
                "acknowledged": [{"line": n + 1, "text": w} for n, w in self.acked]}


def _diff_runs(a: List[Tok], b: List[Tok]):
    sm = difflib.SequenceMatcher(None, [t.text for t in a], [t.text for t in b], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal":
            yield a[i1:i2], b[j1:j2], (a[i1 - 1] if i1 else None), (b[j1 - 1] if j1 else None)


def compare(old: str, new: str, provenance: str = "", acks: Optional[Set[int]] = None) -> Report:
    """`acks` holds 1-based base line numbers."""
    acks = acks or set()
    A, B = Doc(old), Doc(new)
    prov = norm(provenance)
    rep = Report()
    lsm = difflib.SequenceMatcher(None, A.lines, B.lines, autojunk=False)
    for op, i1, i2, j1, j2 in lsm.get_opcodes():
        if op == "equal":
            continue
        if i2 - i1 == j2 - j1:                       # line for line: diff each pair
            pairs = [(A.tokens(i1 + k, i1 + k + 1), B.tokens(j1 + k, j1 + k + 1))
                     for k in range(i2 - i1)]
        else:
            pairs = [(A.tokens(i1, i2), B.tokens(j1, j2))]
        for ta, tb in pairs:
            for gone, came, pa, pb in _diff_runs(ta, tb):
                if gone:
                    _removed(A, gone, pa, came, prov, acks, rep)
                if came:
                    _added(B, came, pb, gone, rep)
    cited: Dict[str, int] = {}
    for i in range(len(B.lines)):
        for t in B.tokens(i, i + 1):
            if LABEL_RE.match(t.text):
                cited.setdefault(t.text, i)
    for line, label in rep.labels:
        if label in cited:
            if line + 1 in acks:
                rep.acked.append((line, "label %s, still cited at new L%d" % (label, cited[label] + 1)))
            else:
                rep.errors.append((line, "removes the label `%s`, still cited at new L%d: a name in "
                                   "use is not history — keep it, or remove every citation in the "
                                   "same edit" % (label, cited[label] + 1)))
    return rep


def _removed(A: Doc, run: List[Tok], prev: Optional[Tok], came: List[Tok], prov: str,
             acks: Set[int], rep: Report) -> None:
    line = run[0].line
    verbatim = A.text[run[0].start:run[-1].end]
    words = [t for t in run if not is_punct(t.text)]
    rep.labels.extend((t.line, t.text) for t in words if LABEL_RE.match(t.text))
    literal = [t for t in run if A.in_span(t)]
    if not words and not literal:                # punctuation only
        return
    if words and not literal and all(
            is_version(t.text) and (A.kind[t.line] != "code" or A.annotation(t)) for t in words):
        for t in words:
            rep.stamps.append((t.line, t.text))
            if t.text not in prov:
                rep.errors.append((t.line, "stamp `%s` removed and not recorded in the "
                                   "provenance file (run --record)" % t.text))
        return
    if ref_like(run, prev):
        rep.refs.append((line, verbatim, " ".join(t.text for t in came)))
        return
    hard = []
    rule = [t.text for t in run if t.text in RULE_TOKENS and not A.quoted(t)]
    if rule:
        hard.append("removes rule token %s" % "/".join(sorted(set(rule))))
    if any(STATUS_RE.match(t.text) for t in run):
        hard.append("removes a status code")
    if literal:
        hard.append("removes a literal (`code span`)")
    if any(A.kind[t.line] == "code" and not is_punct(t.text)
           and not (is_version(t.text) and A.annotation(t)) for t in run):
        hard.append("changes pseudocode")
    if hard:
        if line + 1 in acks:
            rep.acked.append((line, verbatim[:160]))
        else:
            rep.errors.append((line, "%s: %r — not hygiene; acknowledge only if it quotes "
                               "superseded text" % ("; ".join(hard), verbatim[:160])))
            return
    rep.moved.append((line, run[-1].line, verbatim))
    if norm(verbatim) not in prov:
        rep.errors.append((line, "removed text is not in the provenance file (run --record): "
                           "%r" % verbatim[:160]))


def _added(B: Doc, run: List[Tok], prev: Optional[Tok], gone: List[Tok], rep: Report) -> None:
    if all(is_punct(t.text) for t in run):
        return
    if ref_like(run, prev):
        if not gone:
            rep.refs.append((run[0].line, "", " ".join(t.text for t in run)))
        return
    added = B.text[run[0].start:run[-1].end]
    if any(B.in_span(t) for t in run):
        rep.errors.append((run[0].line, "adds a literal (`code span`): %r" % added[:160]))
    elif any(t.text in RULE_TOKENS for t in run):
        rep.errors.append((run[0].line, "adds a rule token: %r" % added[:160]))
    elif any(B.normative(t.line) for t in run):
        rep.errors.append((run[0].line, "adds wording to a normative line: %r" % added[:160]))
    else:
        rep.wording.append((run[0].line, added[:160]))


# --- --strip-stamps ---------------------------------------------------------

_PAREN_RE = re.compile(r"(\s?)\(([^()\n]*)\)")
_BRACKET_RE = re.compile(r"\s?\[%s\](?!\()" % VERSION)
_SEP_RE = re.compile(r"(\s*[;,]\s*)")


def _strip_group(m: "re.Match") -> str:
    space, content = m.group(1), m.group(2)
    parts = _SEP_RE.split(content)
    items = parts[0::2]
    seps = parts[1::2]
    keep = [k for k, it in enumerate(items) if not VERSION_RE.match(it.strip())]
    if len(keep) == len(items):
        return m.group(0)
    if not keep:
        return ""
    out = items[keep[0]]
    for prev, k in zip(keep, keep[1:]):
        out += seps[prev] + items[k] if prev < len(seps) else items[k]
    return "%s(%s)" % (space, out.strip())


_SPAN_STAMP_SUB = re.compile(r"\s?`[\[(]%s[\])]`" % VERSION)


def _outside_spans(fn):
    """Apply a substitution only where its match does not start inside a code span."""
    def sub(m: "re.Match") -> str:
        return m.group(0) if m.string[:m.start()].count("`") % 2 else fn(m)
    return sub


def strip_stamps(text: str) -> str:
    """Remove version stamps that stand alone in a parenthetical or a bracket, or that
    are the whole of a code span (`[0.8.2.19]`). Nothing inside any other span."""
    out = []
    for ln in text.split("\n"):
        if re.match(r"^\*\*Version\*\*", ln):
            out.append(ln)
            continue
        ln = _SPAN_STAMP_SUB.sub(_outside_spans(lambda m: ""), ln)
        ln = _BRACKET_RE.sub(_outside_spans(lambda m: ""), ln)
        ln = _PAREN_RE.sub(_outside_spans(_strip_group), ln)
        out.append(ln)
    return "\n".join(out)


# --- --record ---------------------------------------------------------------

def record(old: str, rep: Report, doc_name: str, base: str, existing: str) -> str:
    A = Doc(old)
    by_sec: Dict[str, List[str]] = {}
    order: List[str] = []

    def put(line: int, entry: str):
        sec = A.section[line]
        if sec not in by_sec:
            by_sec[sec] = []
            order.append(sec)
        by_sec[sec].append(entry)

    for line, tok in rep.stamps:
        ctx = A.lines[line].strip()
        put(line, "- L%d `%s` — on: %s" % (line + 1, tok, ctx[:200] + ("…" if len(ctx) > 200 else "")))
    for line, end, verbatim in rep.moved:
        span = "L%d" % (line + 1) if end == line else "L%d–L%d" % (line + 1, end + 1)
        body = verbatim.replace("\n", "\n  ")
        put(line, "- %s moved:\n\n  %s\n" % (span, body))
    block = [BLOCK_OPEN % base, ""]
    for sec in sorted(order, key=lambda s: min(i for i, x in enumerate(A.section) if x == s)):
        block += ["### %s" % sec, ""] + by_sec[sec] + [""]
    block.append("<!-- /hygiene-record -->")
    text = "\n".join(block) + "\n"
    if not existing.strip():
        existing = ("# %s — provenance\n\n**Internal; never published.** The history `%s` used to "
                    "carry in its own text: version stamps and the passages that recorded what a rule "
                    "read before. Moved out so the normative text reads clean, and kept here so the "
                    "trail stays one file away. Written by `spec hygiene --record` from the diff that "
                    "removed each entry; line numbers are the base revision's.\n\n"
                    % (doc_name, doc_name))
    pat = re.compile(BLOCK_RE % re.escape(base), re.S)
    if pat.search(existing):
        return pat.sub(lambda _m: text, existing)
    return existing.rstrip("\n") + "\n\n" + text


# --- CLI --------------------------------------------------------------------

def _git(root: Path, *args: str) -> Optional[str]:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def acks_from(spec: str) -> Set[int]:
    return {int(n) for n in re.findall(r"L?(\d+)", spec or "")}


def acks_from_message(msg: str, spec: Optional[str] = None) -> Set[int]:
    """Base line numbers acknowledged for `spec` (a document stem). A `Hygiene-Ack` line that
    names a document applies to the documents it names; one that names none applies to all.
    Unscoped, a commit touching two specs waived each line number in both (core 0bec09d)."""
    out: Set[int] = set()
    for m in HYGIENE_ACK_RE.finditer(msg or ""):
        named = {w[:-3] if w.endswith(".md") else w
                 for w in re.findall(r"[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)+(?:\.md)?", m.group(1))
                 if DOC_RE.match(w)}
        if spec is not None and named and spec not in named:
            continue
        out |= {int(n) for n in re.findall(r"\bL(\d+)\b", m.group(1))}
    return out


def provenance_rel(spec_rel: str) -> str:
    """`docs/provenance/<SPEC>.provenance.md` — a stem no resolver mistakes for the spec."""
    return "%s/%s.provenance.md" % (PROVENANCE_DIR, Path(spec_rel).stem)


def provenance_path(root: Path, spec_rel: str) -> Path:
    return root / provenance_rel(spec_rel)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="spec hygiene", description=__doc__.split("\n\n")[0])
    ap.add_argument("spec", help="the spec file, in a git work tree")
    ap.add_argument("--base", default="HEAD", help="the revision to compare against (default HEAD)")
    ap.add_argument("--provenance", help="provenance file (default <repo>/%s/<SPEC>.provenance.md)" % PROVENANCE_DIR)
    ap.add_argument("--ack", default="", help="base line numbers whose removal is acknowledged")
    ap.add_argument("--strip-stamps", action="store_true", help="rewrite SPEC removing version stamps")
    ap.add_argument("--record", action="store_true", help="write the provenance file from the diff")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    spec = Path(a.spec).resolve()
    if not spec.is_file():
        print("spec hygiene: could not look — no file %s" % spec, file=sys.stderr)
        return 2
    root_s = _git(spec.parent, "rev-parse", "--show-toplevel")
    if not root_s:
        print("spec hygiene: could not look — %s is not in a git work tree" % spec, file=sys.stderr)
        return 2
    root = Path(root_s.strip())
    rel = spec.relative_to(root).as_posix()
    base_sha = (_git(root, "rev-parse", "--short=12", a.base) or "").strip()
    old = _git(root, "show", "%s:%s" % (a.base, rel))
    if not base_sha or old is None:
        print("spec hygiene: could not look — %s has no %s at %s" % (root, rel, a.base), file=sys.stderr)
        return 2

    if a.strip_stamps:
        spec.write_text(strip_stamps(spec.read_text(encoding="utf-8")), encoding="utf-8")
    new = spec.read_text(encoding="utf-8")
    ppath = Path(a.provenance).resolve() if a.provenance else provenance_path(root, rel)
    prov = ppath.read_text(encoding="utf-8") if ppath.is_file() else ""

    acks = acks_from(a.ack)
    rep = compare(old, new, prov, acks)
    if a.record:
        prov = record(old, rep, spec.stem, base_sha, prov)
        ppath.parent.mkdir(parents=True, exist_ok=True)
        ppath.write_text(prov, encoding="utf-8")
        rep = compare(old, new, prov, acks)

    if a.json:
        d = rep.as_dict()
        d.update({"spec": rel, "base": base_sha, "provenance": str(ppath)})
        print(json.dumps(d, indent=2))
    else:
        print("spec hygiene — %s against %s" % (rel, base_sha))
        print("  stamps removed %d · passages moved %d · references repaired %d · wording added %d"
              " · acknowledged %d" % (len(rep.stamps), len(rep.moved), len(rep.refs),
                                      len(rep.wording), len(rep.acked)))
        for n, x, y in rep.refs:
            print("  ref      L%-5d %r -> %r" % (n + 1, x[:70], y[:70]))
        for n, w in rep.wording:
            print("  wording  new L%-5d %r" % (n + 1, w[:100]))
        for n, w in rep.acked:
            print("  ACK      L%-5d %r" % (n + 1, w[:100]))
        for n, w in rep.errors:
            print("  ERROR    L%-5d %s" % (n + 1, w))
        print("  %s" % ("EQUIVALENT — no rule moved" if not rep.errors
                        else "NOT EQUIVALENT — %d finding(s)" % len(rep.errors)))
    return 0 if not rep.errors else 1


if __name__ == "__main__":
    sys.exit(main())
