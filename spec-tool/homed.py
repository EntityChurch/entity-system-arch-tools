#!/usr/bin/env python3
"""homed — does a one-home edit keep every rule it removes? Pass or fail, never "reported".

    spec homed SPEC.md [--base REF] [--ledger FILE] [--all] [--json]

Why it exists. The one-home rewrite replaces a restatement with a reference to
the rule's home (`PROPOSAL-EVERY-NORMATIVE-RULE-HAS-ONE-HOME-AND-EVERY-OTHER-
MENTION-IS-A-REFERENCE`; core `PROPOSAL-POST-0.8.4-B-…` §3). Removing a copy is
safe only if the home still says what the copy said; replacing it is safe only
if the replacement adds nothing normative. A reviewer cannot hold 147 of those
at once (arch backlog B-425 (a)), so each one is written down — the **ledger** —
and this module checks the edit against it.

**The ledger** is `docs/provenance/<SPEC>.ledger.md` beside the spec, internal
like the provenance file. It names its anchor — the released text whose line
numbers it uses, by commit and sha256 — and has one table row per unit:

    **Anchor:** `8deb9c3` (sha256 `79f84bb1…`)

    | lines | home | home says | verdict | replaced by |
    |---|---|---|---|---|
    | L174–L175 | §1.2a | "the quote from the home that carries the rule" | FAITHFUL | §1.2a governs. |

**The check**, for an edit (base → new):

- **Nothing leaves without a row.** Every removed run of words sits on anchor
  lines a row covers. Lines are mapped from the base back to the anchor, so the
  ledger keeps the anchor's numbers however many commits come between.
- **The home still says it.** Every row quotes its home, and the quote is in
  the home section of the NEW text — for every row, not only those the edit
  touches: a home an earlier row relies on cannot be edited away — the same document or
  another one (`ENTITY-CBOR-ENCODING §4.3`). A home edited in the same commit
  is read as it ends up.
- **The replacement is declared and adds no rule.** A row's lines, after the
  edit, read exactly its *replaced by* (word for word; emphasis and punctuation
  aside) — a unit is replaced whole and in place. That is what catches a copy
  that keeps its MUST: difflib aligns the old MUST with the new one, so no
  run-level check sees it. Added text on no row fails, and an added rule token
  or status code fails wherever it is: a reference adds nothing normative.
- **The verdict is a closed vocabulary.** FAITHFUL and NARROWER may be
  replaced (a narrower copy's home is a superset); RULED marks a disagreeing
  copy after its ruling. BROADER, CONTRADICTS and WRONG-HOME fail: replacing
  one would pick a winner silently. Any other word fails.

`--all` checks every row against the current text: its home exists and still
says it, and its verdict may be replaced.

Stdlib-only Python 3.11+. Exit **0** clean, **1** findings, **2** could-not-look
(no git, unresolvable base, no ledger where one is needed, an anchor whose text
does not match its sha256).
"""

import argparse
import difflib
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import config as _config
import hygiene
import pointers

_CFG = _config.load()
_AN = _CFG.analyzer("homed")
REPLACEABLE: Set[str] = set(_AN.get("replaceable", ["FAITHFUL", "NARROWER", "RULED"]))
VERDICTS: Set[str] = {"FAITHFUL", "NARROWER", "RULED", "BROADER", "CONTRADICTS", "WRONG-HOME"}

LINES_RE = re.compile(r"^L(\d+)(?:\s*[–-]\s*L?(\d+))?$")
HOME_RE = re.compile(r"^(?:`?(?P<doc>[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)+)(?:\.md)?`?\s+)?§(?P<sec>\d+(?:\.\d+)*[a-z]?)$")
ANCHOR_RE = re.compile(r"\*\*Anchor:\*\*\s*`([0-9a-f]{7,40})`\s*\(sha256\s*`?([0-9a-f]{8,64})")
CELL_SPLIT = re.compile(r"(?<!\\)\|")


def words(s: str) -> str:
    """The words of `s` and its § signs, without markdown or punctuation: `**x**` and `x.` are `x`."""
    return " ".join(t for t in hygiene.TOKEN_RE.findall(s) if not hygiene.is_punct(t) or t == "§")


class Row:
    """`homes`: [(document or None for this one, section)]; `says`: quotes, each to be found
    in one of the homes."""
    __slots__ = ("lo", "hi", "homes", "says", "verdict", "replaced", "at")

    def __init__(self, lo, hi, homes, says, verdict, replaced, at):
        self.lo, self.hi, self.homes = lo, hi, homes
        self.says, self.verdict, self.replaced, self.at = says, verdict, replaced, at

    def label(self) -> str:
        return "L%d" % self.lo if self.lo == self.hi else "L%d–L%d" % (self.lo, self.hi)


class Ledger:
    def __init__(self):
        self.anchor: Optional[str] = None
        self.anchor_sha: Optional[str] = None
        self.rows: List[Row] = []
        self.errors: List[str] = []

    def row_for(self, anchor_line: int) -> Optional[Row]:
        for r in self.rows:
            if r.lo <= anchor_line <= r.hi:
                return r
        return None


QUOTE_RE = re.compile(r'"([^"]+)"|“([^”]+)”')


def _quotes(cell: str) -> List[str]:
    if re.fullmatch(r'["“”\s]*', cell):
        return []
    found = [a or b for a, b in QUOTE_RE.findall(cell)]
    # A quote with no words — `"**"`, left by an inner quotation mark — is found in any span and
    # so verifies nothing; it is dropped, and a cell left with none is an error.
    out = [q.strip() for q in found if words(q)]
    return out or ([cell.strip()] if not found and words(cell) else [])


def _unquote(s: str) -> str:
    s = s.strip()
    for a, b in (('"', '"'), ("“", "”")):
        if len(s) >= 2 and s.startswith(a) and s.endswith(b):
            return s[1:-1].strip()
    return s


def parse_ledger(text: str) -> Ledger:
    led = Ledger()
    m = ANCHOR_RE.search(text)
    if m:
        led.anchor, led.anchor_sha = m.group(1), m.group(2)
    for n, ln in enumerate(text.split("\n"), 1):
        if not ln.lstrip().startswith("|"):
            continue
        cells = [c.strip().replace("\\|", "|") for c in CELL_SPLIT.split(ln.strip())[1:-1]]
        if not cells or cells[0].lower() == "lines" or set("".join(cells)) <= set("-: "):
            continue
        if len(cells) != 5:
            led.errors.append("ledger line %d: %d cells, a row has 5 (lines | home | home says | "
                              "verdict | replaced by)" % (n, len(cells)))
            continue
        lines, home, says, verdict, replaced = cells
        lm = LINES_RE.match(lines)
        hms = [HOME_RE.match(h.strip()) for h in home.split(";")]
        if not lm:
            led.errors.append("ledger line %d: lines %r is not L<n> or L<n>–L<m>" % (n, lines))
            continue
        if not all(hms):
            led.errors.append("ledger line %d: home %r is not §<n> or <DOCUMENT> §<n>, separated by ;"
                              % (n, home))
            continue
        if verdict not in VERDICTS:
            led.errors.append("ledger line %d: verdict %r is not one of %s — an unknown word is an "
                              "error, never a default" % (n, verdict, sorted(VERDICTS)))
            continue
        says = _quotes(says)
        if not says:
            led.errors.append("ledger line %d: no quote from the home — the check needs what the "
                              "home says to find it there" % n)
            continue
        lo = int(lm.group(1))
        hi = int(lm.group(2) or lo)
        replaced = "" if replaced in ("", "—", "-") else _unquote(replaced)
        led.rows.append(Row(lo, hi, [(m.group("doc"), m.group("sec")) for m in hms], says, verdict,
                            replaced, n))
    return led


def base_to_anchor(anchor: List[str], base: List[str]) -> Dict[int, int]:
    """0-based base line → 0-based anchor line, where the line is the same line:
    unchanged, or edited in place inside a block that kept its line count."""
    out: Dict[int, int] = {}
    if len(anchor) == len(base):
        # The one-home contract: a unit is replaced in place and the line count is kept, so
        # line i is line i. Alignment would pair an emptied line with some other empty line.
        return {i: i for i in range(len(base))}
    sm = difflib.SequenceMatcher(None, anchor, base, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            for k in range(j2 - j1):
                out[j1 + k] = i1 + k
    return out


class Report:
    def __init__(self):
        self.errors: List[str] = []
        self.touched: List[Row] = []
        self.removed = 0
        self.added = 0

    def as_dict(self) -> Dict:
        return {"clean": not self.errors, "errors": self.errors, "removed_runs": self.removed,
                "added_runs": self.added, "rows_touched": [r.label() for r in self.touched]}


def _home_problems(row: Row, own: str, texts: Dict[str, Optional[str]]) -> List[str]:
    out, spans = [], []
    for doc, sec in row.homes:
        doc = doc or own
        text = texts.get(doc)
        if text is None:
            out.append("row %s: its home document %s is not found — could not look" % (row.label(), doc))
            continue
        span = pointers.section_span(text, sec)
        if span is None:
            out.append("row %s: home %s §%s does not exist in the new text" % (row.label(), doc, sec))
            continue
        spans.append(words("\n".join(span)))
    if out:
        return out
    homes = "; ".join("%s§%s" % (d + " " if d else "", s) for d, s in row.homes)
    for q in row.says:
        if not any(words(q) in sp for sp in spans):
            out.append("row %s: %s no longer says %r — the copy cannot go while its home does not "
                       "carry it" % (row.label(), homes, q[:120]))
    return out


def check(anchor: str, base: str, new: str, led: Ledger, own: str,
          texts: Dict[str, Optional[str]]) -> Report:
    """`texts` maps a document stem to its NEW text, for homes in other documents."""
    rep = Report()
    texts = dict(texts)
    texts[own] = new
    A, B = hygiene.Doc(base), hygiene.Doc(new)
    amap = base_to_anchor(anchor.split("\n"), A.lines)
    touched: Dict[int, Row] = {}
    removed_rules: Dict[int, Dict[str, int]] = {}

    def rows_on(base_lines) -> List[Row]:
        out = []
        for bl in sorted(set(base_lines)):
            al = amap.get(bl)
            r = led.row_for(al + 1) if al is not None else None
            if r is not None and r not in out:
                out.append(r)
        return out

    if len(A.lines) == len(B.lines):
        b2n = {i: i for i in range(len(A.lines))}
        pairs = [(A.tokens(i, i + 1), B.tokens(i, i + 1), [i])
                 for i in range(len(A.lines)) if A.lines[i] != B.lines[i]]
    else:
        b2n, pairs = {}, []
        lsm = difflib.SequenceMatcher(None, A.lines, B.lines, autojunk=False)
        for op, i1, i2, j1, j2 in lsm.get_opcodes():
            if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
                for k in range(i2 - i1):
                    b2n[i1 + k] = j1 + k
            if op == "equal":
                continue
            if i2 - i1 == j2 - j1:
                pairs += [(A.tokens(i1 + k, i1 + k + 1), B.tokens(j1 + k, j1 + k + 1), [i1 + k])
                          for k in range(i2 - i1)]
            else:
                pairs.append((A.tokens(i1, i2), B.tokens(j1, j2), list(range(i1, i2))))
    for ta, tb, blines in pairs:
        for gone, came, _pa, _pb in hygiene._diff_runs(ta, tb):
            gw = [t for t in gone if not hygiene.is_punct(t.text)]
            if gw:
                rep.removed += 1
                for t in gw:
                    al = amap.get(t.line)
                    r = led.row_for(al + 1) if al is not None else None
                    if r is None:
                        where = ("anchor L%d" % (al + 1)) if al is not None else "no anchor line"
                        rep.errors.append("removed text at base L%d (%s) has no ledger row: %r"
                                          % (t.line + 1, where,
                                             A.text[gone[0].start:gone[-1].end][:120]))
                        break
                    touched[id(r)] = r
                    if t.text in hygiene.RULE_TOKENS:
                        d = removed_rules.setdefault(id(r), {})
                        d[t.text] = d.get(t.text, 0) + 1
            cw = [t for t in came if not hygiene.is_punct(t.text)]
            if not cw:
                continue
            rep.added += 1
            added = B.text[came[0].start:came[-1].end]
            if any(t.text in hygiene.RULE_TOKENS for t in cw) or any(
                    hygiene.STATUS_RE.match(t.text) for t in cw):
                rep.errors.append("adds a rule token or status code at new L%d: %r — a reference "
                                  "adds nothing normative" % (came[0].line + 1, added[:120]))
                continue
            cands = rows_on(blines)
            if not cands:
                rep.errors.append("added text at new L%d is on no ledger row: %r"
                                  % (came[0].line + 1, added[:120]))
            elif not any(words(added) in words(r.replaced) for r in cands):
                rep.errors.append("added text at new L%d is not in row %s's *replaced by*: %r"
                                  % (came[0].line + 1, cands[0].label(), added[:120]))
    rep.touched = sorted(touched.values(), key=lambda r: r.lo)
    # A replaced unit reads exactly its *replaced by*. The run checks above cannot see a
    # rule token the replacement keeps: difflib aligns the copy's MUST with the new one.
    from_anchor = {a: b for b, a in amap.items()}
    for r in rep.touched:
        nl = [b2n.get(from_anchor.get(al - 1, -1)) for al in range(r.lo, r.hi + 1)]
        if any(n is None for n in nl):
            rep.errors.append("row %s: its lines cannot be placed in the new text — a unit is "
                              "replaced in place, its line count kept" % r.label())
            continue
        now = "\n".join(B.lines[n] for n in nl)
        if words(now) != words(r.replaced):
            rep.errors.append("row %s's lines must read exactly its *replaced by* %r, and read %r"
                              % (r.label(), r.replaced[:80], now.strip()[:120]))
    for r in rep.touched:
        if r.verdict not in REPLACEABLE:
            rep.errors.append("row %s is %s: a copy that disagrees with its home is ruled before it "
                              "is replaced (mark it RULED, naming the ruling)" % (r.label(), r.verdict))
        rep.errors.extend(_home_problems(r, own, texts))
        lost = removed_rules.get(id(r), {})
        quoted: Dict[str, int] = {}
        for q in r.says:
            for t in hygiene.TOKEN_RE.findall(q):
                # A home that says "MUST-level" asserts MUST: one token to the tokenizer, a MUST
                # in meaning. Generous on the home's side only; a removal counts exact tokens.
                t = t.split("-")[0]
                if t in hygiene.RULE_TOKENS:
                    quoted[t] = quoted.get(t, 0) + 1
        short = ["%s ×%d (quoted ×%d)" % (k, v, quoted.get(k, 0)) for k, v in sorted(lost.items())
                 if quoted.get(k, 0) < v]
        if short:
            rep.errors.append("row %s removes %s: every obligation a copy loses is matched by a quote "
                              "from its home that still states it" % (r.label(), ", ".join(short)))
    # A home an earlier row relies on must keep saying it: a later edit — replacing that home as a
    # copy of something else, say — touches only its own row, and would orphan this one unseen.
    seen = {id(r) for r in rep.touched}
    for r in led.rows:
        if id(r) not in seen:
            rep.errors.extend("%s (an untouched row: this edit moved its home)" % p
                              for p in _home_problems(r, own, texts))
    return rep


def check_all(new: str, led: Ledger, own: str, texts: Dict[str, Optional[str]]) -> Report:
    rep = Report()
    texts = dict(texts)
    texts[own] = new
    for r in led.rows:
        if r.verdict not in REPLACEABLE:
            rep.errors.append("row %s is %s, which may not be replaced" % (r.label(), r.verdict))
        rep.errors.extend(_home_problems(r, own, texts))
    rep.touched = list(led.rows)
    return rep


# --- git, and the one entry point provenance uses -------------------------

def _git(root: Path, *args: str) -> Optional[str]:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def ledger_rel(spec_rel: str) -> str:
    return "%s/%s.ledger.md" % (hygiene.PROVENANCE_DIR, Path(spec_rel).stem)


def _texts_at(root: Path, rev: Optional[str]) -> Dict[str, Optional[str]]:
    """Every spec's text at `rev` (None: the working tree), by stem."""
    out: Dict[str, Optional[str]] = {}
    if rev is None:
        for p in sorted((root / "specs").rglob("*.md")):
            out.setdefault(p.stem, p.read_text(encoding="utf-8"))
        return out
    for rel in (_git(root, "ls-tree", "-r", "--name-only", rev, "specs") or "").split():
        if rel.endswith(".md"):
            out.setdefault(Path(rel).stem, _git(root, "show", "%s:%s" % (rev, rel)))
    return out


def anchor_text(root: Path, spec_rel: str, led: Ledger) -> Tuple[Optional[str], Optional[str]]:
    """(text, why-not). The anchor's text, verified against the sha256 the ledger names."""
    if not led.anchor:
        return None, "the ledger names no anchor (**Anchor:** `<commit>` (sha256 `<hex>`))"
    text = _git(root, "show", "%s:%s" % (led.anchor, spec_rel))
    if text is None:
        return None, "anchor %s has no %s" % (led.anchor, spec_rel)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if not digest.startswith(led.anchor_sha or "-"):
        return None, ("anchor %s's %s digests %s…, not the ledger's %s…"
                      % (led.anchor, spec_rel, digest[:12], (led.anchor_sha or "")[:12]))
    return text, None


def commit_problems(root: Path, sha: str, spec_rel: str) -> List[str]:
    """The findings for `spec_rel` in commit `sha` against its parent, or a
    single could-not-look finding. For `provenance`'s `Spec-Change: one-home`."""
    base = _git(root, "show", "%s^:%s" % (sha, spec_rel))
    new = _git(root, "show", "%s:%s" % (sha, spec_rel))
    if base is None or new is None:
        return []
    ltext = _git(root, "show", "%s:%s" % (sha, ledger_rel(spec_rel)))
    if ltext is None:
        return ["could not look: no ledger %s at %s" % (ledger_rel(spec_rel), sha)]
    led = parse_ledger(ltext)
    anchor, why = anchor_text(root, spec_rel, led)
    if anchor is None:
        return ["could not look: " + why]
    rep = check(anchor, base, new, led, Path(spec_rel).stem, _texts_at(root, sha))
    return led.errors + rep.errors


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="spec homed", description=__doc__.split("\n\n")[0])
    ap.add_argument("spec", help="the spec file, in a git work tree")
    ap.add_argument("--base", default="HEAD", help="the revision to compare against (default HEAD)")
    ap.add_argument("--ledger", help="the ledger (default <repo>/%s/<SPEC>.ledger.md)"
                    % hygiene.PROVENANCE_DIR)
    ap.add_argument("--all", action="store_true", help="check every row against the current text")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    spec = Path(a.spec).resolve()
    if not spec.is_file():
        print("spec homed: could not look — no file %s" % spec, file=sys.stderr)
        return 2
    root_s = _git(spec.parent, "rev-parse", "--show-toplevel")
    if not root_s:
        print("spec homed: could not look — %s is not in a git work tree" % spec, file=sys.stderr)
        return 2
    root = Path(root_s.strip())
    rel = spec.relative_to(root).as_posix()
    new = spec.read_text(encoding="utf-8")
    base = _git(root, "show", "%s:%s" % (a.base, rel))
    if base is None:
        print("spec homed: could not look — %s has no %s at %s" % (root, rel, a.base), file=sys.stderr)
        return 2
    lpath = Path(a.ledger).resolve() if a.ledger else root / ledger_rel(rel)
    if not lpath.is_file():
        if base == new and not a.all:
            print("spec homed — %s: no change, and no ledger needed" % rel)
            return 0
        print("spec homed: could not look — no ledger at %s" % lpath, file=sys.stderr)
        return 2
    led = parse_ledger(lpath.read_text(encoding="utf-8"))
    texts = _texts_at(root, None)
    if a.all:
        rep = check_all(new, led, spec.stem, texts)
    else:
        anchor, why = anchor_text(root, rel, led)
        if anchor is None:
            print("spec homed: could not look — %s" % why, file=sys.stderr)
            return 2
        rep = check(anchor, base, new, led, spec.stem, texts)
    errors = led.errors + rep.errors
    if a.json:
        d = rep.as_dict()
        d.update({"spec": rel, "ledger": str(lpath), "rows": len(led.rows), "errors": errors,
                  "clean": not errors})
        print(json.dumps(d, indent=2))
    else:
        print("spec homed — %s against %s, ledger %d row(s)" % (rel, "every row" if a.all else a.base,
                                                               len(led.rows)))
        if not a.all:
            print("  removed runs %d · added runs %d · rows touched %d"
                  % (rep.removed, rep.added, len(rep.touched)))
        for e in errors:
            print("  ERROR    %s" % e)
        print("  %s" % ("CLEAN — every removal is ledgered and its home still says it" if not errors
                        else "NOT CLEAN — %d finding(s)" % len(errors)))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
