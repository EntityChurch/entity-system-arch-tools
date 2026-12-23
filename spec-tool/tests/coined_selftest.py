#!/usr/bin/env python3
"""coined self-test — the founding incident is a fixture.

The session proposal's revisions 4–10 coined *the held group*, *the chosen set*,
*a chosen party* and *the clock seam*, each four or more times, and no review saw
that the core had never had those words. The first case below is that text's
shape; a gate that reports it clean has failed at the one job it was built for.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coined  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


LANDED = """# Core
A capability token is verified by the granter's peer. The floor grants read access.
A revocation marker is written by revoke. A policy entry names a grantee.
A group of keys signs. The code is checked.
"""

COINED = """# Proposal
The held group bounds a withdrawal. Only the held group may sign. A chosen set is kept.
The held group is local. The chosen set grows. A chosen set is read from keys.
Charge the held group. The chosen set decides. The capability token is verified.
```
held group held group held group held group held group
```
The `clock seam` is code. The `clock seam` is code. The `clock seam` is code. The `clock seam` is code.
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
        write(landed, "specs/CORE.md", LANDED)
        prop = write(base, "p/PROPOSAL.md", COINED)

        print("founding incident")
        code, res = coined.scan([prop], [landed])
        terms = [u["term"] for u in res["proposals"][0]["undeclared"]]
        check(code == 1, "coined terms are a finding (exit 1)")
        check("held group" in terms, "'held group' flagged")
        check("chosen set" in terms, "'chosen set' flagged")
        check("capability token" not in terms, "a landed phrase is not flagged")
        check("clock seam" not in terms, "inline code is not prose")
        check(res["proposals"][0]["undeclared"][0]["count"] == 4,
              "fenced code is not counted (held group: 4, not 9)")

        print("declaration")
        declared = write(base, "p/DECLARED.md", COINED.replace(
            "# Proposal\n",
            "# Proposal\n**Term:** held group — a group this peer binds\n"
            "**Term:** chosen set — the keys a root grants\n"))
        code, res = coined.scan([declared], [landed])
        # G-1: a declaration adopts nothing. Until 2026-11-14 this case asserted
        # exit 0, which is how -H DRAFT 5 declared four new concepts to go green.
        check(code == 1, "declared terms still fail the gate: awaiting acceptance (exit 1)")
        check(not res["proposals"][0]["undeclared"], "nothing undeclared")
        check({d["term"] for d in res["proposals"][0]["declared"]} == {"held group", "chosen set"},
              "...each is reported as awaiting, apart from the undeclared")
        check(set(res["proposals"][0]["declared_terms"]) == {"held group", "chosen set"},
              "one term per line, the term before the dash")
        listed = write(base, "p/LISTED.md", COINED.replace(
            "# Proposal\n",
            "# Proposal\n**Term:** held group, chosen set — two terms on one line\n"))
        code, res = coined.scan([listed], [landed])
        check(code == 1 and not res["proposals"][0]["undeclared"],
              "a comma-separated Term line declares each term (awaiting, exit 1)")
        check(set(res["proposals"][0]["declared_terms"]) == {"held group", "chosen set"},
              "the list is split, never stored as one term")
        partial = write(base, "p/PARTIAL.md", COINED.replace(
            "# Proposal\n", "# Proposal\n**Term:** held\n"))
        code, _ = coined.scan([partial], [landed])
        check(code == 1, "a declaration matches exactly: 'held' does not cover 'held group'")
        swallow = write(base, "p/SWALLOW.md", COINED.replace(
            "# Proposal\n", "# Proposal\n**Term:** placeholder\n"))
        code, res = coined.scan([swallow], [landed])
        check(code == 1 and "held group" in [u["term"] for u in res["proposals"][0]["undeclared"]],
              "a Term line followed by prose declares nothing in that prose")
        article = write(base, "p/ARTICLE.md",
            "# Proposal\n**Term:** runs a session — a transport a session runs over\n"
            + "A profile that runs a session is live. " * 4)
        code, res = coined.scan([article], [landed])
        undeclared = [u["term"] for u in res["proposals"][0]["undeclared"]]
        check("runs session" not in undeclared
              and "runs session" in [d["term"] for d in res["proposals"][0]["declared"]],
              "a declaration is tokenized like the prose: 'runs a session' declares 'runs session'")
        phrase = write(base, "p/PHRASE.md",
            "# Proposal\n**Term:** the counted next step — a next step that counts\n"
            + "A link has a counted next step. " * 4)
        code, res = coined.scan([phrase], [landed])
        check("counted next" not in [u["term"] for u in res["proposals"][0]["undeclared"]]
              and "counted next" in [d["term"] for d in res["proposals"][0]["declared"]],
              "a declared phrase declares its grams: 'the counted next step' covers 'counted next'")
        short = write(base, "p/SHORT.md",
            "# Proposal\n**Term:** held group — a group this peer binds\n"
            + "The held group sign set is kept. " * 4)
        code, res = coined.scan([short], [landed])
        check("group sign" in [u["term"] for u in res["proposals"][0]["undeclared"]],
              "a two-word declaration declares only itself, never a gram beside it")
        print("the defined set: glossary and stoplist")
        gloss = write(base, "g/GLOSSARY.md",
            "# Glossary\n\n### held group\n\n*Also:* chosen set, clock seam\n\nA group.\n")
        code, res = coined.scan([prop], [landed], glossaries=[gloss], stop=set())
        check(code == 0 and not res["proposals"][0]["undeclared"],
              "a glossary head word and an Also alias are defined (exit 0)")
        code, res = coined.scan([declared], [landed], glossaries=[gloss], stop=set())
        check(code == 0 and not res["proposals"][0]["declared"],
              "once its entry lands, a declared term is no longer awaiting")
        code, _ = coined.scan([prop], [landed], glossaries=[base / "g/NOPE.md"])
        check(code == coined.CANNOT_LOOK, "a missing glossary is could-not-look (2)")
        code, res = coined.scan([prop], [landed], stop={"held group"})
        terms = [u["term"] for u in res["proposals"][0]["undeclared"]]
        check("held group" not in terms and "chosen set" in terms,
              "a stoplist phrase is defined, and only that phrase")
        check(coined.STOPLIST.exists(), "the reviewed stoplist ships beside the tool")

        code, res = coined.scan([prop], [landed], stop=set())
        terms = [u["term"] for u in res["proposals"][0]["undeclared"]]
        check("held" not in terms and "group" not in terms,
              "a word seen only inside a coined phrase is reported as the phrase")

        print("a declared term the landed text already has (keep DRAFT Am. 5, 12-19)")
        redef = write(base, "p/REDEFINE.md", """# Proposal
**Terms:** hold — a pass that stores another peer's copy
**Terms:** frobnicate — a word nobody has
The keeper may hold a copy. A hold is cheap.
""")
        write(landed, "guides/GUIDE.md", "A peer may hold a copy of anything.\n")
        code, res = coined.scan([redef], [landed])
        r = res["proposals"][0]["redefines"]
        check(code == 1, "a declaration of a landed word fails the gate")
        check([x["term"] for x in r] == ["hold"],
              "the landed word is reported, the new word is not")
        code, res = coined.scan([redef], [landed], stop=set(),
                                glossaries=[write(base, "g/GLOSSARY.md", "### hold\n")])
        check([x["term"] for x in res["proposals"][0]["redefines"]] == ["hold"],
              "a glossary entry for a landed word does not excuse a second sense of it")
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            coined.main([str(redef), "--landed-root", str(landed), "--owed"])
        check("REDEFINES hold" in buf.getvalue().splitlines(),
              "--owed prints a redefinition, so preflight can list it")
        (landed / "guides/GUIDE.md").unlink()

        print("threshold")
        code, _ = coined.scan([prop], [landed], minimum=5)
        check(code == 0, "below --min is not a candidate")

        print("could not look")
        code, _ = coined.scan([base / "missing.md"], [landed])
        check(code == coined.CANNOT_LOOK, "a missing proposal is exit 2")
        code, _ = coined.scan([prop], [base / "nowhere"])
        check(code == coined.CANNOT_LOOK, "a missing landed root is exit 2")
        empty = base / "empty"
        empty.mkdir()
        code, _ = coined.scan([prop], [empty])
        check(code == coined.CANNOT_LOOK, "a root with no specs/ or guides/ is exit 2")
        check(coined.main([str(prop)]) == coined.CANNOT_LOOK,
              "no --landed-root is exit 2, never a scan of nothing")


if __name__ == "__main__":
    run()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        sys.exit(1)
    print("\nall coined self-tests passed")
