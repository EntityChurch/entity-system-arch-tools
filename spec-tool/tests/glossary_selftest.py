#!/usr/bin/env python3
"""glossary self-test — the founding incident is a heading style.

A first harness for this check resolved the glossary's `**Home:**` pointers with
a heading pattern that matched `## 4.1 Thing` and not `## §4.1 Thing`. Both
styles are in the corpus. It reported **210 unresolved pointers**, clustered on
EXTENSION-REGISTRY, -RELAY, -DISCOVERY and -SUBSTITUTE — the four documents that
write the section sign — and every one of the 210 was the checker. The true
count was zero.

A gate that invents findings is worse than no gate: it spends a reviewer's
session proving the tool wrong, and the next real finding arrives in a report
nobody believes. So the style case is first below, and `admission` — core's
three undefined senses of one word — is the case the gate exists to show.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import glossary  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


# Two heading styles, on purpose: the core numbers plainly, the extensions use §.
CORE = """# Core
## 4.11 Pre-admission
A pre-admission refusal is the refusal of an inbound frame.
## 6.3 Scope
A peer MAY reject a capability at admission.
## 6.8 Authority selection
The authority is selected by whether the access serves a live caller's request.
## Appendix E: Vectors
### E.2 Fixture format
The fixture format is this.
"""

TREE = """# Tree
## §3.1 Keys
A trie key is a stored path.
## §8.5 Bounds
Both the request capability and max_scope must allow it.
"""

GLOSS = """# Glossary
### admission

*Also:* admit, admitted

1. *(core)* The refusal of an inbound frame before it is a request. — **Home:** core §4.11. ***Definition owed.***
2. *(core)* A capability whose scope contradicts its dimension. — **Home:** core §6.3. ***Definition owed.***

*See also:* [live](#live)

### live

*(core)* How §6.8 selects the authority. — **Home:** core §6.8. ***Definition owed.***

### trie key

*(EXTENSION-TREE)* A stored path with the prefix trimmed. — **Home:** TREE §3.1.

### bounds

1. *(core)* The ceiling. — **Home:** core §6.3.
2. *(EXTENSION-TREE)* The intersection. — **Home:** TREE §8.5.

### fixture format

*(CBOR)* The format. — **Home:** core Appendix E.2.

### inherited

*(core)* Two refs, one document named. — **Home:** core §4.11; §6.3.

### namespace note

*(EXTENSION-TREE)* Stated in the header. — **Home:** TREE header.

### renumbered

*(core)* Points at a section nobody has. — **Home:** core §99.4.
"""


def write(base: Path, rel: str, text: str) -> Path:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def run():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        landed = base / "landed"
        write(landed, "specs/ENTITY-CORE-PROTOCOL.md", CORE)
        write(landed, "specs/extensions/EXTENSION-TREE.md", TREE)
        g = write(base, "glossary/GLOSSARY.md", GLOSS)

        index, files = glossary.section_index([landed])
        entries = glossary.parse(g)
        report = glossary.analyze(entries, index)

        print("the founding incident — both heading styles resolve")
        check(files == 2, "both landed files were read")
        check("3.1" in index["TREE"], "'## §3.1' is indexed (the 210-finding bug)")
        check("4.11" in index["core"], "'## 4.11' is indexed")
        check("8.5" in index["TREE"], "'## §8.5' is indexed")

        print("document labels")
        check("core" in index, "ENTITY-CORE-PROTOCOL is labelled 'core'")
        check("TREE" in index, "EXTENSION-TREE is labelled 'TREE'")
        check("Appendix E.2" in index["core"] and "E.2" in index["core"],
              "'### E.2' under 'Appendix E' answers to both forms")

        print("pointer resolution")
        unres = [(u["term"], u["ref"]) for u in report["unresolved"]]
        check(len(unres) == 1, "exactly one unresolved pointer, not 210")
        check(unres[0][0] == "renumbered", "the renumbered section is the one flagged")
        check(not any(t == "trie key" for t, _ in unres), "a §-style home is not a finding")

        print("a could-not-look is neither a pass nor a finding")
        unver = [u["term"] for u in report["unverifiable"]]
        check(unver == ["namespace note"], "'TREE header' is unverifiable, reported apart")
        check("namespace note" not in [t for t, _ in unres],
              "an unverifiable home is NOT counted as unresolved")

        print("senses")
        by = {e["term"]: e for e in entries}
        check(report["entries"] == 8, "eight entries parsed")
        check(len(by["admission"]["senses"]) == 2, "numbered senses counted")
        check(len(by["live"]["senses"]) == 1,
              "an unnumbered single sense is a sense (1,137 of them are)")
        check(by["live"]["senses"][0]["owed"], "an owed mark on the sense line is read")
        check(by["trie key"]["senses"][0]["tier"] == "EXTENSION-TREE", "the tier is read")
        check(len(by["inherited"]["senses"][0]["refs"]) == 2
              and by["inherited"]["senses"][0]["refs"][1]["doc"] == "core",
              "'core §4.11; §6.3' — the second ref inherits the document")

        print("divergence counts DOCUMENTS, never senses")
        check(by["admission"]["documents"] == ["core"],
              "two senses in one document is not divergence")
        check(by["bounds"]["documents"] == ["TREE", "core"], "two documents is divergence")
        check(report["cross_document_entries"] == 1, "one cross-document entry")
        check(report["multi_sense_entries"] == 2, "two multi-sense entries")

        print("owed is a property of every sense, not any")
        check(by["admission"]["owed"], "all senses owed -> the entry is owed")
        check(not by["bounds"]["owed"], "no sense owed -> not owed")
        check(report["owed_senses"] == 3, "three owed senses")

        print("classify — the coined/glossary unification")
        text, _ = glossary.landed_text([landed])
        rows = {r["term"]: r for r in glossary.classify(
            ["admission", "admitted", "bounds", "trie key", "max_scope", "held group"],
            entries, text, 2)}
        check(rows["admission"]["verdict"] == "owed", "an undefined word is owed")
        check(rows["admission"]["owner"] == "the home section",
              "the remedy is a revision of the home, never a glossary edit")
        check(rows["admitted"]["verdict"] == "owed", "an alias resolves to its entry")
        # `caller` lists *principal* among its aliases, and `principal` has its own
        # entry. A single pass let the alias win because `caller` sorts first, and
        # `principal` was reported with caller's senses across two documents.
        shadow = {r["term"]: r for r in glossary.classify(["trie key"], entries + [
            {"term": "decoy", "aliases": ["trie key"], "senses": [{"owed": True}],
             "documents": ["TREE", "core"], "owed": True}], text, 2)}
        check(shadow["trie key"]["entry"] == "trie key",
              "a HEAD WORD always wins over another entry's alias, whatever the order")
        check(rows["bounds"]["verdict"] == "divergent", "senses in two documents are divergent")
        # `capability` in the live -H draft: 52 uses, defined by no sentence, senses in
        # two documents. Reporting only "divergent" said rename it, when there is
        # nothing yet to rename. The two properties are independent.
        both = {r["term"]: r for r in glossary.classify(["spread"], entries + [
            {"term": "spread", "aliases": [], "senses": [{"owed": True}, {"owed": True}],
             "documents": ["TREE", "core"], "owed": True}], text, 2)}
        check(both["spread"]["verdict"] == "owed+divergent",
              "owed and divergent are independent, and both are reported")
        check(both["spread"]["owner"] == "the home section, then arch",
              "define it before renaming it — two owners, in order")
        check(rows["trie key"]["verdict"] == "defined", "one stated meaning is defined")
        check(rows["max_scope"]["verdict"] == "no-entry",
              "in the landed text, not in the glossary -> coverage gap")
        check(rows["held group"]["verdict"] == "absent",
              "not in the landed text at all -> coined's finding")

        print("exit codes")
        argv = ["--glossary", str(g), "--landed-root", str(landed)]
        check(glossary.main(argv + ["--gate"]) == 1, "an unresolved pointer is exit 1 with --gate")
        check(glossary.main(argv) == 0, "reader mode exits 0")
        check(glossary.main(["--glossary", str(g)]) == glossary.CANNOT_LOOK,
              "no --landed-root is exit 2, never a scan of nothing")
        empty = base / "empty"
        empty.mkdir()
        check(glossary.main(["--glossary", str(g), "--landed-root", str(empty)])
              == glossary.CANNOT_LOOK, "a root with no specs/ or guides/ is exit 2")
        check(glossary.main(["--glossary", str(base / "nope.md"), "--landed-root", str(landed)])
              == glossary.CANNOT_LOOK, "a missing glossary is exit 2")

        print("a document no root holds is a could-not-look, not a finding")
        # One --landed-root passed where the glossary cites two corpora printed
        # 1,159 confident UNRESOLVED pointers: could-not-look wearing a verdict.
        g2 = write(base, "glossary/TWO-CORPORA.md", GLOSS + """
### held role

*(EXTENSION-ROLE)* In the other corpus. — **Home:** ROLE §2.
""")
        r2 = glossary.analyze(glossary.parse(g2), index)
        check([u["doc"] for u in r2["unreached"]] == ["ROLE"],
              "a pointer into an absent document is reported as not reached")
        check(not any(u["term"] == "held role" for u in r2["unresolved"]),
              "and is NOT counted as unresolved")
        check(glossary.main(["--glossary", str(g2), "--landed-root", str(landed), "--gate"])
              == glossary.CANNOT_LOOK, "with --gate, an unreached document is exit 2")


def run_refs_and_doc_view():
    # A comma list is several pointers, each checked. Splitting on `;` alone
    # read `core §1.2, §1.2a, §8.2` as one pointer and 81 went unchecked.
    refs = glossary.parse_refs("core §1.2, §1.2a, §8.2; NTS §9.9")
    check([(d, s) for d, s, _ in refs] == [("core", "1.2"), ("core", "1.2a"),
                                           ("core", "8.2"), ("NTS", "9.9")],
          "a comma list is several pointers, a bare § inherits the document")
    check([(d, s) for d, s, _ in glossary.parse_refs("CONTINUATION §3.5a, NETWORK §2")]
          == [("CONTINUATION", "3.5a"), ("NETWORK", "2")],
          "a comma list may change document")
    # --doc: the words to read before working in a document or one section.
    es = [{"term": "live", "documents": ["core", "NTS"], "senses": [
              {"n": 1, "owed": True, "refs": [{"doc": "core", "section": "6.8"}]},
              {"n": 2, "owed": False, "refs": [{"doc": "NTS", "section": "2"}]}]},
          {"term": "row", "documents": ["core"], "senses": [
              {"n": 1, "owed": False, "refs": [{"doc": "core", "section": "6.80"}]}]}]
    rows = glossary.doc_view(es, "ENTITY-CORE-PROTOCOL", "6.8")
    check([r["term"] for r in rows] == ["live"], "--section 6.8 does not match §6.80")
    check(rows and rows[0]["owed"] and rows[0]["elsewhere"] == ["NTS"],
          "a sense reports owed and the other documents the word lives in")
    check([r["term"] for r in glossary.doc_view(es, "core")] == ["live", "row"],
          "`core` and `ENTITY-CORE-PROTOCOL` name one document")


if __name__ == "__main__":
    run()
    run_refs_and_doc_view()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        sys.exit(1)
    print("\nall glossary self-tests passed")
