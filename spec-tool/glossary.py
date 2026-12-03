#!/usr/bin/env python3
"""spec glossary — read the glossary as data: what is undefined, what is divergent, where it points.

    spec glossary --glossary ../entity-system-architecture/glossary/GLOSSARY.md \
                  --landed-root ../entity-core-protocol --landed-root .
    spec glossary ... --gate            # 0 clean · 1 a Home pointer resolves to nothing · 2 could-not-look
    spec glossary ... --owed            # terms with no stated meaning, one per line
    spec glossary ... --divergent 2     # terms whose senses live in N or more documents
    spec glossary ... --term root       # one entry, every sense, with its home
    spec glossary ... --classify -      # read terms on stdin, print a verdict for each
    spec glossary ... --json

WHY THIS EXISTS

`spec coined` asks of a proposal: is this word ABSENT from the landed text? It
exists because a coined word is a claim that the landed model cannot express
something, and prose review reads a coined word as if it were the protocol's own.

This asks the other half, of the landed text itself: is this word DEFINED? The
two failures are not the same. A word absent from the corpus is a new concept
arriving unannounced. A word in 358 lines of the published surface that no
sentence ever defines is a concept nobody ever had — and a withdrawn core rule
was built on one for its entire life, with implementations returning it to
callers in refusal messages (`DESIGN-REGISTER` AP-2b, OR-19a).

Prose review cannot catch either one, because an undefined word reads exactly
like a defined one, and a word used in five senses reads exactly like a word
used in one.

WHAT IT REPORTS

The glossary is a DERIVED view: an entry points at the section that states the
rule, and that section is the authority. So every check here is correspondence
to the source, never a judgement about a definition's quality.

  owed        a sense the glossary marks ***Definition owed.*** — the home
              section uses the word and no sentence in it states the meaning.
              The remedy is a revision of the HOME, not a glossary edit.
  divergent   a term whose senses have homes in two or more DOCUMENTS. This is
              the dangerous population, not the owed one: one word, different
              referents, each document's reader silently picking one. Where two
              readings could produce different bytes at a peer boundary, the
              term is a conformance test nobody wrote.
  unresolved  a **Home:** pointer naming a section that does not exist. A
              renumber is a delivery to everyone citing the number, and nothing
              else watches this document's 1,800-odd citations.
  unverifiable  a home this tool cannot check mechanically ("TREE header",
              "GROUP Terminology note"). Reported apart from both clean and
              unresolved on purpose: a could-not-look is never a pass.

--classify composes the two gates. The verdict for a term is one of:

  absent      not in the landed text at all          → `spec coined`'s finding
  no-entry    in the landed text, not in the glossary → coverage gap, ours
  owed        an entry, no sense states a meaning     → the home owes a definition
  divergent   senses in N documents                   → arch: rename, pin, or test
  owed+divergent  both, and they are INDEPENDENT      → define it before renaming it
  defined     one stated meaning                      → nothing owed

    spec coined P.md --landed-root X --owed | spec glossary ... --classify -

EXIT CODES

0 — looked, every checkable pointer resolves. 1 — an unresolved pointer (with
--gate). 2 — could not look: the glossary or a landed root is missing, the
landed roots hold no `specs/` text, or (with --gate) a pointer cites a document
no landed root holds. A 2 is never a pass.
"""

import argparse
import collections
import json
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

CANNOT_LOOK = 2
LANDED_DIRS = ("specs", "guides")

_ENTRY = re.compile(r"^### (.+?)\s*$")
_ALSO = re.compile(r"^\*Also:\*\s*(.+?)\s*$")
_TIER = re.compile(r"\*\((?P<tier>[^)]+)\)\*")
_HOME = re.compile(r"\*\*Home:\*\*\s*(?P<refs>[^\n]*)")
_OWED = re.compile(r"Definition owed")
_SENSE_NO = re.compile(r"^(?P<n>\d+)\.\s")
# A section ref: a document label, then §N(.N)*(letter)? — or an appendix.
_REF_SEC = re.compile(r"^(?P<doc>[A-Za-z0-9\- ]+?)\s+§\s*(?P<sec>\d+(?:\.\d+)*[a-z]?(?:\.\d+)*)")
_REF_APP = re.compile(r"^(?P<doc>[A-Za-z0-9\- ]+?)\s+(?P<sec>Appendix\s+[A-Z](?:\.\d+)?)")
# A heading, in either house style: "## 4.1 Thing" or "## §4.1 Thing".
_HEADING = re.compile(r"^#{2,6}\s+§?\s*(?P<sec>\d+(?:\.\d+)*[a-z]?(?:\.\d+)*)\.?(?:\s|$)")
_HEADING_APP = re.compile(r"^#{2,6}\s+§?\s*Appendix\s+(?P<sec>[A-Z](?:\.\d+)?)")
_HEADING_APPSUB = re.compile(r"^#{2,6}\s+§?\s*(?P<sec>[A-Z]\.\d+)(?:\s|$)")


def doc_labels(path: Path) -> List[str]:
    """Every label the glossary might use for this file.

    The glossary writes the core as `core`, the type system as `NTS`, an
    extension by its bare name. A mapping keyed on the filename alone goes
    blind to all three.
    """
    stem = path.stem
    out = [stem]
    if stem == "ENTITY-CORE-PROTOCOL":
        out.append("core")
    elif stem == "ENTITY-NATIVE-TYPE-SYSTEM":
        out += ["NTS", "NATIVE-TYPE-SYSTEM"]
    elif stem == "ENTITY-CBOR-ENCODING":
        out += ["CBOR", "CBOR-ENCODING"]
    elif stem.startswith("ENTITY-CHANNEL-"):
        short = stem[len("ENTITY-"):]
        out += [short, short[len("CHANNEL-"):]]
    elif stem.startswith("EXTENSION-"):
        out.append(stem[len("EXTENSION-"):])
    elif stem.startswith("ENTITY-"):
        out.append(stem[len("ENTITY-"):])
    return out


def section_index(roots: Iterable[Path]) -> Tuple[Dict[str, set], int]:
    """label -> the set of section numbers that document actually has."""
    index: Dict[str, set] = {}
    seen = 0
    for root in roots:
        for d in LANDED_DIRS:
            base = root / d
            if not base.is_dir():
                continue
            for f in sorted(base.rglob("*.md")):
                seen += 1
                nums = set()
                for line in f.read_text(encoding="utf-8").splitlines():
                    m = _HEADING.match(line)
                    if m:
                        nums.add(m.group("sec"))
                        continue
                    m = _HEADING_APP.match(line)
                    if m:
                        nums.add("Appendix " + m.group("sec"))
                        continue
                    m = _HEADING_APPSUB.match(line)
                    if m:
                        # "### E.2" under "## Appendix E" is cited as "Appendix E.2".
                        nums.add(m.group("sec"))
                        nums.add("Appendix " + m.group("sec"))
                for label in doc_labels(f):
                    index.setdefault(label, set()).update(nums)
    return index, seen


def parse_refs(raw: str) -> List[Tuple[Optional[str], Optional[str], str]]:
    """A Home field into (doc, section, verbatim) triples.

    Refs are separated by `;` or `,`, and a bare `§N` inherits the document before
    it: the glossary writes `core §3.6; NTS §9.9`, `TREE §5.1; §5.2` and
    `core §1.2, §1.2a, §8.2`. Splitting on `;` alone read that last form as ONE
    pointer to §1.2 and dropped the rest unchecked, while the count still read as
    every pointer resolving — 2026-11-15, found by adding a section and watching
    the count not move.
    """
    out: List[Tuple[Optional[str], Optional[str], str]] = []
    last_doc = None
    for part in re.split(r"[;,]", raw):
        ref = part.strip().rstrip(".").strip()
        if not ref:
            continue
        ref = re.sub(r"\*+Definition owed\.?\*+", "", ref).strip().rstrip(".")
        if not ref:
            continue
        m = _REF_SEC.match(ref) or _REF_APP.match(ref)
        if m:
            last_doc = m.group("doc").strip()
            out.append((last_doc, m.group("sec").replace("Appendix  ", "Appendix "), ref))
            continue
        m = re.match(r"^§\s*(?P<sec>\d+(?:\.\d+)*[a-z]?)", ref)
        if m and last_doc:
            out.append((last_doc, m.group("sec"), ref))
            continue
        out.append((None, None, ref))  # "TREE header", "GROUP Terminology note"
    return out


def parse(glossary: Path) -> List[Dict]:
    """The glossary markdown into entries, each with its senses.

    Every line carrying a `**Home:**` is one sense. Counting numbered `N.`
    lines instead would miss the 1,137 entries that have a single unnumbered
    sense, and reading the numbers as a count would trust the renderer.
    """
    entries: List[Dict] = []
    cur: Optional[Dict] = None
    in_body = False
    for line in glossary.read_text(encoding="utf-8").splitlines():
        m = _ENTRY.match(line)
        if m:
            cur = {"term": m.group(1).strip().strip("`"), "aliases": [], "senses": []}
            entries.append(cur)
            in_body = True
            continue
        if not in_body or cur is None:
            continue
        m = _ALSO.match(line)
        if m:
            cur["aliases"] = [a.strip().strip("`") for a in m.group(1).split(",") if a.strip()]
            continue
        m = _HOME.search(line)
        if m:
            tier = _TIER.search(line)
            no = _SENSE_NO.match(line)
            cur["senses"].append({
                "n": int(no.group("n")) if no else 1,
                "tier": tier.group("tier") if tier else None,
                "owed": bool(_OWED.search(line)),
                "refs": [{"doc": d, "section": s, "verbatim": v}
                         for d, s, v in parse_refs(m.group("refs"))],
            })
    return entries


def analyze(entries: List[Dict], index: Dict[str, set]) -> Dict:
    unresolved: List[Dict] = []
    unverifiable: List[Dict] = []
    unreached: List[Dict] = []
    checked = 0
    for e in entries:
        docs = set()
        for s in e["senses"]:
            for r in s["refs"]:
                if r["doc"] is None or r["section"] is None:
                    unverifiable.append({"term": e["term"], "ref": r["verbatim"]})
                    continue
                docs.add(r["doc"])
                if r["doc"] not in index:
                    # Not a finding: no landed root given holds the document, so
                    # nothing was looked at. One root passed where two were owed
                    # once reported 1,159 confident "unresolved" pointers.
                    unreached.append({"term": e["term"], "ref": r["verbatim"], "doc": r["doc"]})
                    continue
                checked += 1
                if r["section"] not in index[r["doc"]]:
                    unresolved.append({"term": e["term"], "ref": r["verbatim"],
                                       "why": "no such section"})
        e["documents"] = sorted(docs)
        e["owed"] = bool(e["senses"]) and all(s["owed"] for s in e["senses"])
    senses = sum(len(e["senses"]) for e in entries)
    return {
        "entries": len(entries),
        "senses": senses,
        "owed_senses": sum(1 for e in entries for s in e["senses"] if s["owed"]),
        "owed_entries": sum(1 for e in entries if e["owed"]),
        "multi_sense_entries": sum(1 for e in entries if len(e["senses"]) > 1),
        "cross_document_entries": sum(1 for e in entries if len(e["documents"]) > 1),
        "refs_checked": checked,
        "unresolved": unresolved,
        "unverifiable": unverifiable,
        "unreached": unreached,
    }


def landed_text(roots: Iterable[Path]) -> Tuple[str, int]:
    chunks: List[str] = []
    n = 0
    for root in roots:
        for d in LANDED_DIRS:
            base = root / d
            if base.is_dir():
                for f in sorted(base.rglob("*.md")):
                    chunks.append(f.read_text(encoding="utf-8").lower())
                    n += 1
    return "\n".join(chunks), n


def classify(terms: Iterable[str], entries: List[Dict], text: str, divergent_at: int) -> List[Dict]:
    # HEAD WORDS FIRST, in a pass of their own. One pass per entry let an alias
    # shadow a real entry that sorted after it: `caller` lists *principal* among
    # its aliases, so `principal` — which has its own entry, one owed sense at core
    # §6.8 — was reported with `caller`'s three senses across ROLE and core. The
    # verdict was wrong in the direction that invents a finding.
    by_name: Dict[str, Dict] = {}
    for e in entries:
        by_name.setdefault(e["term"].lower(), e)
    for e in entries:
        for a in e["aliases"]:
            by_name.setdefault(a.lower(), e)
    out = []
    for raw in terms:
        t = raw.strip()
        if not t:
            continue
        e = by_name.get(t.lower())
        if e is None:
            verdict = "absent" if t.lower() not in text else "no-entry"
            out.append({"term": t, "verdict": verdict, "owner":
                        "proposal author" if verdict == "absent" else "glossary coverage"})
            continue
        # Owed and divergent are INDEPENDENT, and reporting only the first found the
        # worst case and labelled it the milder one: `capability` is used 52 times in
        # the live -H draft, is defined by no sentence in the core or NTS, AND has
        # senses in two documents. A verdict of "divergent" alone said rename it; the
        # honest verdict is that there is nothing yet to rename.
        divergent = len(e["documents"]) >= divergent_at
        if divergent and e["owed"]:
            verdict, owner = "owed+divergent", "the home section, then arch"
        elif divergent:
            verdict, owner = "divergent", "arch — rename, pin, or test"
        elif e["owed"]:
            verdict, owner = "owed", "the home section"
        else:
            verdict, owner = "defined", "-"
        out.append({"term": t, "verdict": verdict, "owner": owner,
                    "entry": e["term"], "senses": len(e["senses"]),
                    "documents": e["documents"]})
    return out


def _doc_label(name: str) -> str:
    """`core`, `ENTITY-CORE-PROTOCOL`, `EXTENSION-ROLE` and `ROLE` name the label refs carry."""
    n = name.strip().removesuffix(".md").upper()
    if n in ("CORE", "ENTITY-CORE-PROTOCOL"):
        return "core"
    return n.removeprefix("EXTENSION-")


def _in_section(section: Optional[str], want: str) -> bool:
    if section is None or not section.startswith(want):
        return False
    rest = section[len(want):]
    return rest == "" or not rest[0].isdigit()


def doc_view(entries: List[Dict], doc: str, section: Optional[str] = None) -> List[Dict]:
    """Every sense homed in one document (optionally one section), with what a reader of
    that document must know: is the meaning stated, and does the word mean something
    else in another document. Needs `analyze` to have run (it sets `documents`)."""
    label = _doc_label(doc)
    rows = []
    for e in entries:
        for s in e["senses"]:
            for r in s["refs"]:
                if r["doc"] != label or (section and not _in_section(r["section"], section)):
                    continue
                rows.append({"term": e["term"], "sense": s["n"], "section": r["section"],
                             "owed": s["owed"],
                             "elsewhere": [d for d in e.get("documents", []) if d != label]})
                break
    rows.sort(key=lambda r: ([int(x) if x.isdigit() else x for x in
                              re.split(r"(\d+)", r["section"] or "")], r["term"].lower()))
    return rows


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--glossary", type=Path, required=True, help="the GLOSSARY.md to read")
    ap.add_argument("--landed-root", action="append", type=Path, default=None,
                    help="a repo whose specs/ and guides/ are the landed text (repeatable; "
                         "REQUIRED — the core corpus and the extension corpus are two repos)")
    ap.add_argument("--owed", action="store_true", help="print owed terms, one per line")
    ap.add_argument("--divergent", nargs="?", type=int, const=2, default=None,
                    metavar="N", help="terms whose senses span N or more documents (default 2)")
    ap.add_argument("--term", action="append", default=None, help="dump one entry (repeatable)")
    ap.add_argument("--classify", metavar="FILE", default=None,
                    help="read terms from FILE ('-' for stdin) and print a verdict for each")
    ap.add_argument("--doc", metavar="NAME", default=None,
                    help="every sense homed in one document (core, ROLE, EXTENSION-ROLE, ...): "
                         "the words to read BEFORE working in it")
    ap.add_argument("--section", metavar="N", default=None,
                    help="with --doc: only senses homed at section N or its subsections (6.8 → 6.8, 6.8a, 6.8.1)")
    ap.add_argument("--gate", action="store_true", help="exit 1 on an unresolved Home pointer")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)

    if not args.landed_root:
        print("spec glossary: COULD NOT LOOK — pass --landed-root for every corpus the glossary "
              "cites (both the core and the extension corpus)", file=sys.stderr)
        return CANNOT_LOOK
    roots = [r.resolve() for r in args.landed_root]
    missing = [str(p) for p in [args.glossary.resolve()] + roots if not p.exists()]
    if missing:
        print("spec glossary: COULD NOT LOOK — missing: %s" % ", ".join(missing), file=sys.stderr)
        return CANNOT_LOOK

    index, files = section_index(roots)
    if not files:
        print("spec glossary: COULD NOT LOOK — no specs/ or guides/ markdown under %s"
              % ", ".join(str(r) for r in roots), file=sys.stderr)
        return CANNOT_LOOK

    entries = parse(args.glossary.resolve())
    report = analyze(entries, index)
    report["landed_files"] = files
    code = 1 if report["unresolved"] else 0
    if report["unreached"]:
        missing_docs = sorted({u["doc"] for u in report["unreached"]})
        print("spec glossary: COULD NOT LOOK — %d Home pointer(s) cite %d document(s) no landed "
              "root holds: %s. Pass --landed-root for every corpus the glossary cites; if the "
              "root is right, the name is wrong."
              % (len(report["unreached"]), len(missing_docs), ", ".join(missing_docs[:12])
                 + (" ... +%d more" % (len(missing_docs) - 12) if len(missing_docs) > 12 else "")),
              file=sys.stderr)
        code = CANNOT_LOOK

    if args.classify is not None:
        src = sys.stdin if args.classify == "-" else open(args.classify, encoding="utf-8")
        text, _ = landed_text(roots)
        rows = classify(src.read().splitlines(), entries, text, args.divergent or 2)
        if args.json:
            print(json.dumps({"classified": rows}, indent=2))
        else:
            for r in rows:
                print("%-10s %-28s %s" % (r["verdict"], r["term"], r["owner"]))
        return code if args.gate else 0

    if args.section and not args.doc:
        ap.error("--section needs --doc")
    if args.doc:
        rows = doc_view(entries, args.doc, args.section)
        if args.json:
            print(json.dumps({"doc": args.doc, "section": args.section, "senses": rows}, indent=2))
            return code if args.gate else 0
        where = args.doc + (" §" + args.section if args.section else "")
        print("%d sense(s) homed in %s — %d owed, %d of a word used in other documents too"
              % (len(rows), where, sum(r["owed"] for r in rows), sum(bool(r["elsewhere"]) for r in rows)))
        print("owed: the text never states the meaning, so do not supply one silently · "
              "also-in: the word means something else there\n")
        for r in rows:
            print("  §%-10s %-34s %-6s %s" % (r["section"], r["term"], "OWED" if r["owed"] else "",
                                             ("also-in " + ", ".join(r["elsewhere"])) if r["elsewhere"] else ""))
        if not rows:
            print("  (none — check the name: core, NTS, CBOR, or an extension such as ROLE)")
        return code if args.gate else 0

    if args.term:
        wanted = {t.lower() for t in args.term}
        for e in entries:
            if e["term"].lower() in wanted or any(a.lower() in wanted for a in e["aliases"]):
                print("%s  —  %d sense(s) across %s"
                      % (e["term"], len(e["senses"]), ", ".join(e["documents"]) or "(no document)"))
                for s in e["senses"]:
                    print("  %d. %-14s %-6s %s" % (s["n"], s["tier"] or "?",
                                                   "OWED" if s["owed"] else "",
                                                   "; ".join(r["verbatim"] for r in s["refs"])))
        return code if args.gate else 0

    if args.owed:
        for e in entries:
            if e["owed"]:
                print(e["term"])
        return code if args.gate else 0

    if args.divergent is not None:
        rows = sorted((e for e in entries if len(e["documents"]) >= args.divergent),
                      key=lambda e: (-len(e["documents"]), -len(e["senses"]), e["term"]))
        if args.json:
            print(json.dumps({"divergent": [{"term": e["term"], "senses": len(e["senses"]),
                                             "documents": e["documents"]} for e in rows]},
                             indent=2))
        else:
            print("terms whose senses live in %d or more documents: %d\n"
                  % (args.divergent, len(rows)))
            for e in rows:
                print("  %2d docs  %2d senses  %-34s %s"
                      % (len(e["documents"]), len(e["senses"]), e["term"],
                         ", ".join(e["documents"])))
        return code if args.gate else 0

    if args.json:
        print(json.dumps(report, indent=2))
        return code if args.gate else 0

    print("landed text: %d file(s)" % files)
    print("%d entries · %d senses · %d owed senses in %d wholly-owed entries"
          % (report["entries"], report["senses"], report["owed_senses"], report["owed_entries"]))
    print("%d entries have more than one sense · %d have senses in more than one DOCUMENT"
          % (report["multi_sense_entries"], report["cross_document_entries"]))
    print("%d Home pointer(s) checked — %d unresolved, %d unverifiable, %d not reached"
          % (report["refs_checked"], len(report["unresolved"]), len(report["unverifiable"]),
             len(report["unreached"])))
    for u in report["unresolved"][:40]:
        print("  UNRESOLVED  %-34s %s (%s)" % (u["term"], u["ref"], u["why"]))
    if len(report["unresolved"]) > 40:
        print("  ... +%d more (use --json)" % (len(report["unresolved"]) - 40))
    if report["unverifiable"]:
        print("\n%d home(s) this tool cannot check — a could-not-look, never a pass:"
              % len(report["unverifiable"]))
        for u in report["unverifiable"][:12]:
            print("  unverifiable  %-34s %s" % (u["term"], u["ref"]))
    return code if args.gate else 0


if __name__ == "__main__":
    sys.exit(main())
