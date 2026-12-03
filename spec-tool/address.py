#!/usr/bin/env python3
"""address — the §11 addressing-conformance validator + worklist emitter.

`SPECIFICATION-FORMAT.md` §11 is the addressing contract: a fully-qualified
address is `DOC.md §N.M` (host + path); a bare `§N.M` is implicitly hosted by
the current document; a prose name ("V7", "core protocol") is NOT a citation and
SHOULD be given as the canonical `DOC.md`. This analyzer reports every deviation
from §11 and emits self-contained *finding packets* the downstream LLM passes
adjudicate (see DESIGN-ADDRESSING-CLEANUP-PIPELINE).

It extends what `topology` does (tokenized external citations) to the full
surface: prose nicknames, bare-§ internal validation, and the §11.2 exemption of
filesystem-artifact mentions (code blocks, `Depends:` fields, paths).

Finding classes:
  * drift          — an external citation lacking `.md` (bare `DOC`); §11.2 wants
                     the `.md` host form. Mechanical: append `.md`.
  * nickname       — a prose nickname governing a `§` (`V7 §5.2`). Mechanical
                     when it maps to a known doc whose section exists; judgment
                     for self/ambiguous nicknames.
  * bare-internal  — a bare `§N.M` that does not resolve to a host-doc section,
                     OR a `§` with a *detached* doc mention on the line (the
                     "based on V7 ... §5.2" trap). Always judgment.
  * dangling       — a citation whose target is not a file in the corpus.
                     Judgment: Forward / Stale / Leak (§11.4). A `(planned)`
                     marker exempts a Forward ref ONLY inside a non-normative
                     note or an Extension Points section — §11.4's second
                     clause, which this analyzer ignored until 2026-08-17.
  * absent-doc     — a document *named* in normative text, governing no `§`,
                     whose target exists nowhere in the namespace. Same §11.4
                     disposition as `dangling`; separate class because the
                     population is different (a phantom document, not a broken
                     citation) and because folding it in would have silently
                     quadrupled a count that status documents quote.
  * stale-section  — `DOC.md §N.M` whose doc resolves but whose section does not.
                     Judgment: redirect to an existing section.

Tier: `mechanical` (tool resolves it; LLM only spot-reviews) vs `judgment` (a
cheap batched LLM call). Findings are emitted only for *deviations* — a
conformant citation is not a finding.

    spec address [ROOT]                 # text summary of deviations by class
    spec address [ROOT] --json          # findings as JSON
    spec address [ROOT] --worklist OUT  # self-contained packets as JSONL
    spec address [ROOT] --batch-by U    # shard worklist: document|section|class|count:N
    spec address [ROOT] --gate          # exit non-zero if any deviation (the G1 gate)

ROOT defaults to the v7.0 core-protocol-domain specs tree. The analyzer is
read-only — it never edits a spec. Stdlib-only Python 3.11+.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import model as spec_model  # sibling — shared parser (iter_fences)
import config as _config

_CFG = _config.load()
REPO_ROOT = _config.REPO_ROOT

SEC_RE = re.compile(r"§(\d+(?:\.\d+)*[a-z]?)")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.*)$")
HEADNUM_RE = re.compile(r"^(\d+(?:\.\d+)*[a-z]?)\.?\s+(.*)$")
# A doc token: ALL-CAPS with at least one hyphen group, optional `.md`.
DOCTOKEN_RE = re.compile(r"([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)(\.md)?")
WORD_RE = re.compile(r"[A-Za-z]{2,}")
# words that may appear between a doc mention and its § without breaking the link
CONNECTOR_WORDS = {"md", "and", "or"}


class Finding:
    __slots__ = ("cls", "tier", "file", "line", "col", "reference", "target",
                 "sec", "edit_span", "edit_new", "note", "detached", "target_class")

    def __init__(self, cls, tier, file, line, col, reference, target, sec,
                 edit_span, edit_new, note="", detached=None, target_class=""):
        self.cls = cls
        self.tier = tier
        self.file = file
        self.line = line
        self.col = col
        self.reference = reference
        self.target = target          # resolved DOC stem, or None
        self.sec = sec                # section number cited, or None
        self.edit_span = edit_span    # [start, end] on the line, or None
        self.edit_new = edit_new      # mechanical replacement text, or None
        self.note = note
        self.detached = detached      # detached doc stem (bare-internal trap)
        self.target_class = target_class  # canonical-spec|guide|arch-doc|intent|absent


# ---- corpus model -----------------------------------------------------------
class Doc:
    def __init__(self, stem: str, path: Path):
        self.stem = stem
        self.path = path
        self.lines: List[str] = []
        self.headings: List[Tuple[int, str, str]] = []   # (line, number, title)
        self.sections: Set[str] = set()                  # numbered headings
        self.fence_lines: Set[int] = set()               # lines inside code fences


def build_doc(stem: str, path: Path, text: Optional[str] = None) -> Doc:
    """Parse one doc into a Doc (headings, numbered-section set, fenced-code
    lines). Shared by the corpus loader and the self-test."""
    d = Doc(stem, path)
    if text is None:
        text = path.read_text(encoding="utf-8")
    d.lines = text.splitlines()
    for i, ln in enumerate(d.lines):
        hm = HEAD_RE.match(ln)
        if hm:
            # Two heading styles in the corpus: `#### 3.1.1 Title` and `## §3.1.1
            # Title`. Strip a leading `§` so the §-style numbers are captured too
            # (else valid citations to those docs read as stale-section).
            htext = hm.group(2).strip().lstrip("§").lstrip()
            nm = HEADNUM_RE.match(htext)
            num = nm.group(1) if nm else ""
            title = nm.group(2) if nm else hm.group(2).strip()
            d.headings.append((i + 1, num, title))
            if num:
                d.sections.add(num)
    for _open_ln, _info, body, body_start in spec_model.iter_fences(d.lines):
        for k in range(body_start, body_start + len(body)):
            d.fence_lines.add(k)
    return d


def load_corpus(root: Path, excludes: Set[str],
                exclude_files: Optional[Set[str]] = None) -> Dict[str, Doc]:
    """The analysis set: every document whose OWN citations are graded.

    `exclude_files` matters once the analysis root widens past `specs/`. The
    published surface (`specs/` + `guides/` + the roadmaps) sits beside agent
    guidance (`AGENTS*.md`, `CLAUDE.md`, `METHODOLOGY.md`) and community-health
    files at the same root, and those are neither spec nor guide — grading their
    prose against §11 would bury the corpus findings in noise from documents the
    addressing standard does not govern.
    """
    ex_files = exclude_files or set()
    docs: Dict[str, Doc] = {}
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(root).parts
        if any(seg in excludes for seg in rel[:-1]):
            continue
        if p.name in ex_files:
            continue
        if p.stem in docs:
            continue
        docs[p.stem] = build_doc(p.stem, p)
    return docs


def enclosing_heading(doc: Doc, lineno: int) -> Optional[Tuple[int, str, str]]:
    found = None
    for h in doc.headings:
        if h[0] <= lineno:
            found = h
        else:
            break
    return found


def is_normative_body(doc: Doc, lineno: int) -> bool:
    """False for preamble (before first heading), unnumbered sections, and a
    Document History section — process material, not normative cross-refs."""
    enc = enclosing_heading(doc, lineno)
    if enc is None:
        return False
    _, num, title = enc
    if not num:
        return False
    if re.search(r"document\s+history", title, re.IGNORECASE):
        return False
    return True


# ---- per-line reference scan ------------------------------------------------
def _is_doc_token(tok: str, stems: Set[str], prefixes: Set[str],
                  families: Set[str]) -> bool:
    return (tok in stems or tok.split("-")[0] in prefixes
            or tok.split("-")[0] in families)


def scan_line(line: str, nick_re, nick_map, stems, prefixes, families):
    """Yield mention/secref events left-to-right with positions.

    Returns (events, mentions) where each event is a dict; mentions are doc/nick
    tokens, secrefs are `§` refs. The caller links each secref to its governing
    antecedent (immediate or chained) vs. detached/bare.
    """
    events = []
    doc_spans = []
    for m in DOCTOKEN_RE.finditer(line):
        tok = m.group(1)
        if _is_doc_token(tok, stems, prefixes, families):
            events.append({"k": "doc", "s": m.start(1), "e": m.end(),
                           "tok": tok, "has_md": bool(m.group(2))})
            doc_spans.append((m.start(1), m.end()))
    if nick_re is not None:
        for m in nick_re.finditer(line):
            # A nickname nested inside a doc-token span (e.g. the "V7" in
            # `ENTITY-CORE-PROTOCOL.md`) is part of a filename, not prose;
            # the citation is already canonical. Skip it.
            if any(s <= m.start() and m.end() <= e for s, e in doc_spans):
                continue
            events.append({"k": "nick", "s": m.start(), "e": m.end(),
                           "tok": m.group(0), "target": nick_map[m.group(0).lower()]})
    for m in SEC_RE.finditer(line):
        events.append({"k": "sec", "s": m.start(), "e": m.end(), "sec": m.group(1)})
    events.sort(key=lambda x: x["s"])
    return events


def _gap_is_connector(line: str, lo: int, hi: int) -> bool:
    gap = line[lo:hi]
    gap = SEC_RE.sub("", gap)                       # chained §refs don't break the link
    words = [w for w in WORD_RE.findall(gap) if w.lower() not in CONNECTOR_WORDS]
    return len(words) == 0


def analyze_doc(doc: Doc, docs: Dict[str, Doc], env: dict) -> List[Finding]:
    out: List[Finding] = []
    rel = str(doc.path.relative_to(REPO_ROOT)) if doc.path.is_relative_to(REPO_ROOT) else str(doc.path)
    for idx, line in enumerate(doc.lines):
        lineno = idx + 1
        if lineno in doc.fence_lines:
            continue
        if line.lstrip().startswith("**Depends**"):
            continue
        events = scan_line(line, env["nick_re"], env["nick_map"],
                           env["stems"], env["prefixes"], env["families"])
        if not any(e["k"] in ("sec", "doc") for e in events):
            continue
        if not is_normative_body(doc, lineno):
            continue

        governed_docs = set()   # id() of doc events consumed as a §'s antecedent
        ante = None   # last doc/nick event
        for ev in events:
            if ev["k"] in ("doc", "nick"):
                ante = ev
                continue
            # secref
            sec = ev["sec"]
            governed = ante is not None and _gap_is_connector(line, ante["e"], ev["s"])

            if governed and ante["k"] == "doc":
                governed_docs.add(id(ante))
                out.extend(_external_token(doc, rel, lineno, line, ante, sec, docs, env))
            elif governed and ante["k"] == "nick":
                out.extend(_external_nick(doc, rel, lineno, line, ante, sec, docs, env))
            else:
                # bare or detached
                if ante is not None and ante["k"] == "doc":
                    det = ante["tok"]
                elif ante is not None and ante["k"] == "nick":
                    det = ante["target"] or None
                else:
                    det = None
                out.extend(_bare_internal(doc, rel, lineno, line, ev, sec, det, docs))

        # A doc name that governs no `§` is still an address — an absent one is
        # a phantom document, and until 2026-08-17 nothing looked at it.
        for ev in events:
            if ev["k"] == "doc" and id(ev) not in governed_docs:
                out.extend(_phantom_doc(doc, rel, lineno, line, ev, docs, env))
    return out


def _path_like(line: str, ev) -> bool:
    """A token used as a filesystem artifact (§11.2 exemption): adjacent `/`."""
    s = ev["s"]
    before = line[max(0, s - 1):s]
    after = line[ev["e"]:ev["e"] + 1]
    return before == "/" or after == "/"


def _dispose_external(tgt, sec, source_class, env):
    """Target not in the analysis scope. Resolve against the wider namespace and
    apply §11.3 disposition. Returns (cls, note, target_class) or None when the
    citation is permitted (an arch/guide doc, or a normative spec citing another
    spec/guide/arch outside the analysis scope) and therefore not a finding."""
    cfg = env["cfg"]
    if tgt in env["namespace"]:
        tclass = cfg.doc_class(tgt)
        if source_class != "canonical-spec":
            return None  # arch/guide doc may cite anything real — informational
        if tclass == "intent":
            return ("leak", "normative spec cites a process artifact (§11.3)", tclass)
        return None      # normative -> spec/guide/arch outside analysis: permitted
    fam = tgt.split("-")[0]
    if fam in cfg.intent_families:
        return ("dangling", "absent intent-artifact name (likely leak)", "absent")
    return ("dangling", "target absent from corpus (forward/stale/leak)", "absent")


def _is_intent(tgt, env):
    """True if doc stem `tgt` names a process/intent artifact (§11.3) —
    proposal / exploration / review / feedback / ruling / audit."""
    cfg = env["cfg"]
    if tgt in env["namespace"] and cfg.doc_class(tgt) == "intent":
        return True
    return tgt.split("-")[0] in cfg.intent_families


_FORWARD_RE = re.compile(r"\((?:planned|forthcoming)\b")
_NOTE_TITLE_RE = re.compile(
    r"extension\s+points|informative|non-?normative|open\s+questions|"
    r"rationale|background|cross-?references", re.IGNORECASE)


def _in_note_context(doc: Doc, lineno: int, line: str) -> bool:
    """§11.4's *second* clause: a forward reference is permitted only when it is
    **confined to a non-normative note or an Extension Points section**. This
    recognizes both shelters — a blockquote note (`> …`) and an enclosing
    heading whose title marks the section informative.

    `is_normative_body` is coarser than this on purpose: it excludes preamble,
    unnumbered sections and Document History, so a numbered section's inline
    note still reaches the scan. Without this check the `(planned)` marker
    grants permission *anywhere*, which is how a `(planned)` pointer sat inside
    a MUST bullet in `EXTENSION-NETWORK` §6.5.6 and gated nothing."""
    if line.lstrip().startswith(">"):
        return True
    enc = enclosing_heading(doc, lineno)
    if enc is None:
        return False
    _, _, title = enc
    return _NOTE_TITLE_RE.search(title) is not None


def _forward_marked(line: str, after_pos: int) -> bool:
    """§11.4 Forward: a citation immediately followed by a `(planned)` /
    `(forthcoming)` marker is an author-declared forward reference to a spec
    that has not landed yet — permitted, not a dangling/leak finding. The marker
    is the conformance signal (a forthcoming sibling extension, typically backed
    by a `PROPOSAL-*`).

    The marker is necessary and NOT sufficient — see `_in_note_context` for the
    confinement half of the same rule."""
    return _FORWARD_RE.search(line[after_pos:after_pos + 48]) is not None


def _forward_permitted(doc: Doc, lineno: int, line: str, after_pos: int) -> bool:
    """§11.4 Forward, both clauses: explicitly marked AND confined."""
    return (_forward_marked(line, after_pos)
            and _in_note_context(doc, lineno, line))


def _phantom_doc(doc: Doc, rel, lineno, line, ev, docs, env) -> List[Finding]:
    """A doc token that governs no `§`, naming a document that exists **nowhere
    in the namespace**.

    Deliberately narrow. This does NOT re-litigate `drift` (a bare `DOC` that
    resolves) or `leak` (a real process artifact cited from normative text) —
    both already have rules, and firing on every bare mention of a real document
    would bury the one case that has no other detector: *normative text that
    names a document which does not exist.*

    Earned 2026-08-17. `EXTENSION-NETWORK` §6.5.3.1's `MANIFEST_GET` MUST read
    "its revocation primitive is defined in `PROPOSAL-PEER-MANIFEST-STATIC-
    HANDSHAKE`" — a proposal never written, in any repo. Two app-tier seats
    built a static publishing surface against it; one shipped a non-conformant
    `MANIFEST_GET`. `address` never saw the sentence: the scan skipped every
    line carrying no `§`."""
    tgt = ev["tok"]
    if tgt == doc.stem or tgt in docs or tgt in env["namespace"]:
        return []
    if _path_like(line, ev) and not _is_intent(tgt, env):
        return []
    # Both §11.4 shelters apply to a bare mention exactly as to a citation: a
    # Cross-references / Open-questions / Document-History section and a
    # blockquote note are where provenance and forward pointers are *allowed*
    # to name something the corpus does not hold. Measured 2026-08-17: without
    # this the rule fires 228 times, ~200 of them legitimate provenance lists —
    # and a gate that opens 228 red is a gate people learn to skip.
    if _in_note_context(doc, lineno, line):
        return []
    if not _is_intent(tgt, env) and _forward_marked(line, ev["e"]):
        return []
    note = ("absent intent-artifact name (§11.3 leak, and the target does not "
            "even exist)" if _is_intent(tgt, env)
            else "named document absent from corpus (forward/stale/leak)")
    return [Finding("absent-doc", "judgment", rel, lineno, ev["s"], tgt, tgt,
                    None, None, None, note=note, target_class="absent")]


def _external_token(doc, rel, lineno, line, ante, sec, docs, env):
    tgt = ante["tok"]
    if _path_like(line, ante) and not _is_intent(tgt, env):
        return []  # genuine filesystem artifact (§11.2). EXCEPTION: a dir-prefixed
        # process-doc citation (`explorations/EXPLORATION-…`, `reviews/RULING-…`) is
        # NOT exempt — it is a §11.3 leak the `/` prefix would otherwise swallow.
    if tgt == doc.stem:
        return []  # self-cited-by-name is rare; leave for a later pass
    if tgt not in docs:
        disp = _dispose_external(tgt, sec, env["source_class"], env)
        if disp is None:
            return []
        cls, note, tclass = disp
        if cls == "dangling" and not _is_intent(tgt, env) \
                and _forward_permitted(doc, lineno, line, ante["e"]):
            return []  # §11.4 Forward — marked `(planned)` AND confined to a note
        if cls == "dangling" and not _is_intent(tgt, env) \
                and _forward_marked(line, ante["e"]):
            note = ("forward ref marked `(planned)` but in normative text — "
                    "§11.4 permits it only in a non-normative note or an "
                    "Extension Points section")
        ref = "%s §%s" % (tgt, sec) if sec else tgt
        return [Finding(cls, "judgment", rel, lineno, ante["s"], ref, tgt, sec,
                        None, None, note=note, target_class=tclass)]
    if sec and sec not in docs[tgt].sections:
        return [Finding("stale-section", "judgment", rel, lineno, ante["s"],
                        "%s §%s" % (tgt, sec), tgt, sec, None, None,
                        note="§%s absent in %s" % (sec, tgt))]
    if not ante["has_md"]:
        return [Finding("drift", "mechanical", rel, lineno, ante["s"],
                        ante["tok"], tgt, sec, [ante["s"], ante["e"]],
                        ante["tok"] + ".md", note="bare DOC -> DOC.md (§11.2)")]
    return []  # conformant DOC.md §N.M


def _external_nick(doc, rel, lineno, line, ante, sec, docs, env):
    tgt = ante["target"]
    if not tgt:
        return [Finding("nickname", "judgment", rel, lineno, ante["s"],
                        "%s §%s" % (ante["tok"], sec), None, sec,
                        [ante["s"], ante["e"]], None,
                        note="self/ambiguous nickname — self-ref or upstream doc?")]
    if tgt not in docs:
        disp = _dispose_external(tgt, sec, env["source_class"], env)
        if disp is None:
            return []
        cls, note, tclass = disp
        return [Finding(cls, "judgment", rel, lineno, ante["s"],
                        "%s §%s" % (ante["tok"], sec), tgt, sec, None, None,
                        note=note, target_class=tclass)]
    if sec and sec not in docs[tgt].sections:
        return [Finding("stale-section", "judgment", rel, lineno, ante["s"],
                        "%s §%s" % (ante["tok"], sec), tgt, sec, None, None,
                        note="nickname -> %s.md but §%s absent" % (tgt, sec))]
    return [Finding("nickname", "mechanical", rel, lineno, ante["s"],
                    "%s §%s" % (ante["tok"], sec), tgt, sec,
                    [ante["s"], ante["e"]], tgt + ".md",
                    note="prose nickname -> canonical DOC.md (§11.2)")]


def _bare_internal(doc, rel, lineno, line, ev, sec, detached, docs):
    base = sec.split(".")[0] if sec else sec
    resolves = sec in doc.sections
    if detached:
        return [Finding("bare-internal", "judgment", rel, lineno, ev["s"],
                        "§%s" % sec, None, sec, None, None,
                        note="detached doc mention on line — self-ref or %s?" % detached,
                        detached=detached)]
    if resolves:
        return []  # conformant same-document section ref
    return [Finding("bare-internal", "judgment", rel, lineno, ev["s"],
                    "§%s" % sec, None, sec, None, None,
                    note="§%s not a section of host doc — broken self-ref or external?" % sec)]


# ---- packets ----------------------------------------------------------------
def box(lines: List[str], lineno: int, radius: int = 3) -> str:
    lo = max(0, lineno - 1 - radius)
    hi = min(len(lines), lineno + radius)
    return "\n".join(lines[lo:hi])


def packet(f: Finding, docs: Dict[str, Doc]) -> dict:
    host = Path(f.file).stem
    host_doc = docs.get(host)
    candidates = {}
    if f.target and f.target in docs:
        candidates[f.target + ".md"] = sorted(docs[f.target].sections)
    if f.detached and f.detached in docs:
        candidates[f.detached + ".md"] = sorted(docs[f.detached].sections)
    if f.cls == "bare-internal" and host_doc:
        candidates[host + ".md"] = sorted(host_doc.sections)
    mech = None
    if f.tier == "mechanical" and f.edit_span:
        mech = {"span": f.edit_span, "new": f.edit_new}
    return {
        "id": None,  # assigned at emit
        "file": f.file, "line": f.line, "col": f.col,
        "class": f.cls, "tier": f.tier,
        "reference": f.reference, "target": f.target, "sec": f.sec,
        "target_class": f.target_class, "note": f.note,
        "context": box(host_doc.lines, f.line) if host_doc else "",
        "host_sections": sorted(host_doc.sections) if host_doc else [],
        "candidates": candidates,
        "mechanical_verdict": mech,
    }


def batch_key(f: Finding, mode: str) -> str:
    if mode == "class":
        return f.cls
    if mode == "section":
        return "%s#%s" % (f.file, f.sec or "?")
    return f.file  # document (default)


# ---- run --------------------------------------------------------------------

# ---- extra namespace roots -------------------------------------------------
# `namespace` is how a citation to a document outside the analysis scope is
# resolved (`_dispose_external`). It is built from the `addressing-namespace`
# scope, which lives under ONE corpus root — and this corpus does not.
# `entity-system-architecture` cites `ENTITY-CORE-PROTOCOL` constantly, and that
# document is in the `entity-core-protocol` repo, so every such citation
# resolved to "target absent from corpus": 495 of the 574 `dangling` findings on
# the arch corpus, plus 24 `ENTITY-NATIVE-TYPE-SYSTEM` and 4
# `ENTITY-CBOR-ENCODING`. ~523 of 574 were not dangling — they were unreachable.
#
# That is could-not-look reported as a verdict, inside the analyzer built to
# catch exactly that, and it is why `address` cannot be wired into `check`: it
# would fire ~523 false errors. Same defect `standards` had before the
# proposal-citation work; same fix, applied a second time.
#
# Roots are operator-supplied — the sibling corpus is a separate checkout and
# per AGENTS-STANDARD local paths are not committed:
#
#   spec address --namespace-root ../entity-core-protocol/specs
#   SPEC_NAMESPACE_ROOTS=/path/one:/path/two spec address
NAMESPACE_ROOTS_ENV = "SPEC_NAMESPACE_ROOTS"


class CouldNotLook(Exception):
    """A configured namespace root does not exist — exit 2, never a verdict."""


def _namespace_roots(explicit) -> List[Path]:
    roots = [Path(p).expanduser() for p in (explicit or [])]
    if not roots:
        raw = os.environ.get(NAMESPACE_ROOTS_ENV, "").strip()
        if raw:
            roots = [Path(p).expanduser() for p in raw.split(os.pathsep) if p.strip()]
    for r in roots:
        if not r.exists():
            raise CouldNotLook("namespace root does not exist: %s" % r)
    return roots


def extra_namespace(roots: List[Path]) -> Set[str]:
    """Document stems reachable from operator-supplied roots."""
    out: Set[str] = set()
    for r in roots:
        out.update(p.stem for p in r.rglob("*.md"))
    return out


def citation_prefixes(stems: Set[str], namespace: Set[str]) -> Set[str]:
    """The doc-name prefixes that make a token a citation.

    Drawn from EVERY document the namespace holds, not only the analysed
    corpus's. Keyed to the analysed stems alone, grading the core corpus never
    recognised an `EXTENSION-*` token at all — so a core sentence citing a
    sibling extension that does not exist (`EXTENSION-ENCRYPTED-SESSION`, named
    as the freshness mechanism in core §1.4) printed exactly like a clean run,
    and every core citation of a real extension § was misread as a broken
    self-reference. Earned 2026-10-06.

    A prefix of one or two letters borrowed from the namespace (an exploration
    titled `A-…`) would make every ledger id (`A-0`) a citation, so borrowed
    prefixes need three letters; the analysed corpus's own are kept as-is."""
    return ({s.split("-")[0] for s in stems}
            | {s.split("-")[0] for s in namespace if len(s.split("-")[0]) >= 3})


def collect(root: Path, excludes: Set[str], extra_ns: Optional[Set[str]] = None,
            exclude_files: Optional[Set[str]] = None) -> Tuple[List[Finding], Dict[str, Doc]]:
    docs = load_corpus(root, excludes, exclude_files)
    stems = set(docs)
    families = _CFG.doc_families
    nick_map = {k.lower(): v for k, v in _CFG.nicknames.items()}
    nick_re = None
    if nick_map:
        keys = sorted(nick_map, key=len, reverse=True)
        nick_re = re.compile(r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b",
                             re.IGNORECASE)
    namespace = {p.stem for p in _CFG.scope("addressing-namespace").find_markdown()}
    if extra_ns:
        namespace = namespace | extra_ns
    prefixes = citation_prefixes(stems, namespace)
    env = {
        "nick_re": nick_re, "nick_map": nick_map, "stems": stems,
        "prefixes": prefixes, "families": families,
        "namespace": namespace, "cfg": _CFG, "source_class": "canonical-spec",
    }
    findings: List[Finding] = []
    for doc in docs.values():
        env["source_class"] = _CFG.doc_class(doc.stem)
        findings.extend(analyze_doc(doc, docs, env))
    return findings, docs


def render_text(findings: List[Finding]) -> str:
    by_cls: Dict[str, List[Finding]] = {}
    by_tier = {"mechanical": 0, "judgment": 0}
    for f in findings:
        by_cls.setdefault(f.cls, []).append(f)
        by_tier[f.tier] += 1
    out = ["spec address — §11 conformance: %d deviation(s)  "
           "(mechanical %d, judgment %d)"
           % (len(findings), by_tier["mechanical"], by_tier["judgment"]), ""]
    order = ["drift", "nickname", "bare-internal", "leak", "stale-section",
             "dangling", "absent-doc"]
    for cls in order:
        items = by_cls.get(cls, [])
        if not items:
            continue
        mech = sum(1 for x in items if x.tier == "mechanical")
        out.append("%-14s %4d   (mechanical %d, judgment %d)"
                   % (cls, len(items), mech, len(items) - mech))
        for f in items[:6]:
            out.append("    %s:%d  %s  %s" % (f.file.split("/")[-1], f.line,
                                              f.reference, "→ %s.md" % f.target
                                              if f.target else f.note[:40]))
        if len(items) > 6:
            out.append("    ... +%d more  (TRUNCATED — `--owed` prints all %d)"
                       % (len(items) - 6, len(items)))
        out.append("")
    out.append("(deviations only; a conformant citation is not a finding. "
               "--owed prints the full worklist; --worklist emits packets; "
               "--gate exits non-zero if any.)")
    return "\n".join(out)


def render_owed(findings: List[Finding]) -> str:
    """The FULL worklist, one finding per line, nothing elided.

    This exists because `render_text` prints six examples per class and then
    `... +N more` — so a reader who runs the analyzer, skims the summary and
    quotes the count has not seen the findings. Nine dangling citations to an
    unwritten bridge specification sat in the `dangling` class, reported on every
    run, below the cut, until a hand grep found them. Every other analyzer in
    this toolkit has `--owed`; this one did not, and it has the largest finding
    population of any of them.
    """
    lines: List[str] = []
    for f in sorted(findings, key=lambda x: (x.cls, x.file, x.line, x.col)):
        target = "→ %s.md" % f.target if f.target else f.note
        lines.append("%-14s %s:%d  %s  %s" % (f.cls, f.file, f.line, f.reference, target))
    lines.append("")
    lines.append("%d finding(s) — the complete set, not a sample." % len(findings))
    return "\n".join(lines)


def emit_worklist(findings, docs, out_path: Path, batch_by: Optional[str]) -> None:
    with open(out_path, "w", encoding="utf-8") as fh:
        for i, f in enumerate(sorted(findings, key=lambda x: (x.file, x.line, x.col))):
            pkt = packet(f, docs)
            pkt["id"] = "F%04d" % (i + 1)
            if batch_by:
                pkt["batch"] = batch_key(f, batch_by)
            fh.write(json.dumps(pkt) + "\n")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", type=Path, nargs="?",
                    default=_CFG.scope("addressing-analysis").root,
                    help="corpus root dir (default: the published surface — "
                         "specs/ AND guides/ plus the roadmaps)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--owed", action="store_true",
                    help="print EVERY finding, one per line. The default summary shows six "
                         "per class and elides the rest; a count read off a truncated list "
                         "is not a measurement of what is owed.")
    ap.add_argument("--worklist", type=Path, help="emit finding packets as JSONL to this path")
    ap.add_argument("--batch-by", default=None,
                    help="document|section|class|count:N (tags packets for sharding)")
    ap.add_argument("--gate", action="store_true",
                    help="exit non-zero if any §11 deviation exists")
    ap.add_argument("--exclude", action="append",
                    default=sorted(_CFG.scope("addressing-analysis").exclude_dirs))
    ap.add_argument("--exclude-file", action="append", metavar="NAME",
                    default=sorted(_CFG.scope("addressing-analysis").exclude_files),
                    help="filename to skip as an analysis SOURCE (repeatable). "
                         "Agent guidance and community-health files share the "
                         "corpus root and are not governed by §11.")
    ap.add_argument("--namespace-root", action="append", type=Path, metavar="PATH",
                    help="additional root whose documents count as resolvable citation "
                         "targets (repeatable; also $%s, %s-separated). This corpus spans "
                         "two repos; without it, every citation to a sibling-repo document "
                         "reports as dangling — which is could-not-look wearing a verdict's "
                         "clothes." % (NAMESPACE_ROOTS_ENV, os.pathsep))
    args = ap.parse_args(argv)

    if not args.root.is_dir():
        print("not a directory: %s" % args.root, file=sys.stderr)
        return 2

    try:
        ns_roots = _namespace_roots(args.namespace_root)
    except CouldNotLook as exc:
        print("could not look: %s" % exc, file=sys.stderr)
        print("  citations were NOT resolved against it — this is neither a pass nor a"
              " deviation report.", file=sys.stderr)
        return 2

    findings, docs = collect(args.root, set(args.exclude), extra_namespace(ns_roots),
                             set(args.exclude_file))

    if args.worklist:
        emit_worklist(findings, docs, args.worklist, args.batch_by)
        print("wrote %d packet(s) to %s" % (len(findings), args.worklist))
    elif args.json:
        print(json.dumps([packet(f, docs) for f in findings], indent=2))
    elif args.owed:
        print(render_owed(findings))
    else:
        print(render_text(findings))

    if args.gate:
        return 1 if findings else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
