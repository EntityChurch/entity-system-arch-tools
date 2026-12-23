#!/usr/bin/env python3
"""hygiene_selftest — invariant checks for `spec hygiene` (arch B-437).

The negative cases carry the weight: each is a way a history cleanup can move a
rule while looking like wording, and each must fail. The founding shape is core
`0.8.4` L2264, which a classifier filed as history and which carries *MUST NOT
emit* for retired codes.

    python3 spec-tool/tests/hygiene_selftest.py   # exits non-zero on failure

Stdlib-only.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hygiene  # noqa: E402

FAILURES = []


def ok(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, detail))


BASE = """# DOC

**Version**: 0.8.4

## 1. Body

A peer MUST refuse it (0.8.3.27). The bound is 64 (§4.10, 0.8.3.24).

*(0.8.2.29 — this block previously read "A peer MUST NOT accept it"; narrowed.)*

A retired code `invalid_nonce` is never emitted; a peer MUST NOT emit it (0.8.2.25).

See §4a for the TTL rule [0.8.2.21].

```
  if depth > 64: return DENY     ; 400 invalid_request (0.8.3.24)
```

| code | status |
|---|---|
| `bad_thing` | 403 (v7.71) |

The `pre-v7.65` chains remain verifiable.
"""


def errs(rep):
    return [w for _, w in rep.errors]


print("strip-stamps")
S = hygiene.strip_stamps(BASE)
ok("a lone parenthetical stamp goes", "refuse it." in S)
ok("a stamp beside a reference leaves the reference", "(§4.10)" in S)
ok("a bracketed stamp goes", "TTL rule." in S)
ok("a stamp in a pseudocode comment goes", "400 invalid_request\n" in S)
ok("a stamp in a table cell goes", "| 403 |" in S)
ok("a version that is part of a sentence stays", "`pre-v7.65` chains" in S)
ok("the version header stays", "**Version**: 0.8.4" in S)
ok("[MUST] and other brackets are untouched",
   hygiene.strip_stamps("x `[MUST]` y [link](a)") == "x `[MUST]` y [link](a)")
ok("a mixed parenthetical keeps its words",
   hygiene.strip_stamps("(v7.76; NOT re-sampled)") == "(NOT re-sampled)")

print("stamps")
rep = hygiene.compare(BASE, S, "")
ok("stripped stamps are all classed as stamps, nothing moved", rep.moved == [] and len(rep.stamps) == 6,
   "moved %d stamps %d" % (len(rep.moved), len(rep.stamps)))
ok("unrecorded stamps fail", rep.errors and all("not recorded" in w for w in errs(rep)))
rec = hygiene.record(BASE, rep, "DOC", "abc123", "")
rep2 = hygiene.compare(BASE, S, rec)
ok("recorded, they pass", not rep2.errors, errs(rep2))
ok("record keys each stamp by its section", "### 1. Body" in rec and "`0.8.3.27`" in rec)
ok("record is internal and says so", "never published" in rec)
again = hygiene.record(BASE, rep, "DOC", "abc123", rec)
ok("re-recording the same base replaces its block", again.count("hygiene-record base=abc123") == 1)

print("history moved out")
HIST = '*(0.8.2.29 — this block previously read "A peer MUST NOT accept it"; narrowed.)*\n\n'
NEW = S.replace(HIST, "")
rep = hygiene.compare(S, NEW, "")
ok("a history passage not in the provenance file fails", any("provenance" in w for w in errs(rep)))
ok("its quoted MUST NOT is not read as a rule", not any("rule token" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(S, NEW, hygiene.record(S, rep, "DOC", "b", ""))
ok("recorded verbatim, it passes", not rep.errors, errs(rep))

print("a rule is never hygiene")
RULE = "; a peer MUST NOT emit it"
rep = hygiene.compare(S, S.replace(RULE, ""), "")
ok("removing an unquoted MUST NOT fails", any("rule token" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(S, S.replace(RULE, ""), hygiene.record(S, rep, "DOC", "c", ""))
ok("...even when recorded in the provenance file", any("rule token" in w for w in errs(rep)))
line = S.split("\n").index(next(l for l in S.split("\n") if RULE in l)) + 1
rec = hygiene.record(S, hygiene.compare(S, S.replace(RULE, ""), "", {line}), "DOC", "c", "")
rep = hygiene.compare(S, S.replace(RULE, ""), rec, {line})
ok("an acknowledged removal passes, recorded, and is listed", not rep.errors and rep.acked,
   errs(rep))
rep = hygiene.compare(S, S.replace("depth > 64", "depth > 32"), "")
ok("a changed pseudocode value fails", any("pseudocode" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(S, S.replace("| 403 |", "| 401 |"), "")
ok("a changed status code fails", any("status code" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(S, S.replace("MUST refuse it", "MUST quietly refuse it"), "")
ok("wording added to a MUST line fails", any("adds wording" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(S, S.replace("The bound is", "The bound SHOULD be"), "")
ok("a rule token added anywhere fails", any("adds a rule token" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(S, S.replace("The `pre-v7.65` chains remain verifiable.",
                                   "The chains remain verifiable."), "")
ok("an old-format version in a sentence is not a stamp", rep.errors and not rep.stamps, errs(rep))

print("a literal is never a stamp")
# The founding case: the first live strip on core `0.8.4` took `0.0.0.0` out of
# L1917's rule on unspecified addresses as a "stamp", and the check passed it.
ADDR = "An unspecified address (`0.0.0.0`, `::`) is never published.\n"
ok("strip leaves a version-shaped literal in a code span",
   hygiene.strip_stamps(ADDR) == ADDR, hygiene.strip_stamps(ADDR))
for gone, why in (("`0.0.0.0`, ", "a version-shaped literal"), (", `::`", "a punctuation-only literal")):
    NEW = ADDR.replace(gone, "")
    rep = hygiene.compare(ADDR, NEW, "")
    ok("removing %s fails" % why, any("literal" in w for w in errs(rep)) and not rep.stamps,
       (errs(rep), rep.stamps))
    rep = hygiene.compare(ADDR, NEW, hygiene.record(ADDR, rep, "DOC", "d", ""))
    ok("...even when recorded (%s)" % why, any("literal" in w for w in errs(rep)), errs(rep))
rep = hygiene.compare(ADDR, ADDR.replace("`0.0.0.0`, ", ""),
                      hygiene.record(ADDR, hygiene.compare(ADDR, ADDR.replace("`0.0.0.0`, ", ""), "", {1}),
                                     "DOC", "d", ""), {1})
ok("an acknowledged literal removal passes and is listed", not rep.errors and rep.acked, errs(rep))
# A stamp set in code (core `0.8.4` L351, L359, L361, L5101) is a stamp, removed whole: stripping
# inside the backticks left an empty span, "reason ``.".
SPAN = "scoped for exactly that reason `[0.8.2.19]`. Call `f(0.8.3)` and `x[1.2.3]` here.\n"
ST = hygiene.strip_stamps(SPAN)
ok("a code span that is only a bracketed stamp goes whole", ST.startswith("scoped for exactly that reason. "), ST)
ok("a stamp-shaped match inside a larger code span stays", "`f(0.8.3)` and `x[1.2.3]`" in ST, ST)
rep = hygiene.compare(SPAN, ST, "")
ok("...and the whole-span stamp is a stamp, not a literal",
   rep.stamps == [(0, "0.8.2.19")] and all("not recorded" in w for w in errs(rep)), (errs(rep), rep.stamps))
CODE = "```\n  if version == 0.8.3: return DENY   ; since (0.8.3.2)\n```\n"
rep = hygiene.compare(CODE, CODE.replace(" == 0.8.3", " =="), "")
ok("a version removed from pseudocode itself is not a stamp",
   any("pseudocode" in w for w in errs(rep)) and not rep.stamps, (errs(rep), rep.stamps))
rep = hygiene.compare(CODE, hygiene.strip_stamps(CODE), "")
ok("...while one in its comment is", rep.stamps and all("not recorded" in w for w in errs(rep)),
   (errs(rep), rep.stamps))

# A parenthetical that opens on the line above (core 0.8.4 L4813–L4814, a decision tree).
TREE = "```\n  |    (§4.0's malformed message:\n  |    no byte, 0.8.3.42)\n  |   x = y\n```\n"
rep = hygiene.compare(TREE, TREE.replace("no byte, 0.8.3.42)", "no byte)"), "")
ok("a stamp closing a parenthetical opened on the line above is a stamp",
   rep.stamps and all("not recorded" in w for w in errs(rep)), (errs(rep), rep.stamps))
rep = hygiene.compare(TREE, TREE.replace("  |   x = y", "  |   x ="), "")
ok("...and code after a parenthetical is still code", any("pseudocode" in w for w in errs(rep)), errs(rep))

print("a label in use is not history")
# Core 0.8.4 L336 labelled §1.4's enforcement-point block `PD-2`, and L3625, L4541, L5690 and
# L5720 cite the block by that name. Lane 2.2 removed the label with its stamp as a finding id;
# the uses stayed, naming nothing.
LAB = ("**The enforcement point (normative, 0.8.2.17 — PD-2).** A peer MUST check it.\n\n"
       "The arm (PD-2) calls this directly.\n")
NOLAB = LAB.replace(", 0.8.2.17 — PD-2", "")
rec = hygiene.record(LAB, hygiene.compare(LAB, NOLAB, ""), "DOC", "f", "")
rep = hygiene.compare(LAB, NOLAB, rec)
ok("removing a label the text still cites fails, even recorded",
   any("still cited" in w and "PD-2" in w for w in errs(rep)), errs(rep))
BOTH = NOLAB.replace(" (PD-2)", "")
rep = hygiene.compare(LAB, BOTH, hygiene.record(LAB, hygiene.compare(LAB, BOTH, ""), "DOC", "f", ""))
ok("...removing it with every citation passes", not rep.errors, errs(rep))
rep = hygiene.compare(LAB, NOLAB, rec, {1})
ok("...an acknowledged one passes and is listed", not rep.errors and rep.acked, errs(rep))
for name in ("SHA256", "X25519", "RFC"):
    ok("%s is not a label" % name, not hygiene.LABEL_RE.match(name))
for name in ("PD-2", "CAP-6a", "F8", "R11", "CSF-95"):
    ok("%s is a label" % name, bool(hygiene.LABEL_RE.match(name)))

print("an acknowledgement names its spec")
# Core 0bec09d acknowledged NTS L419 and CBOR L192 in one commit; unscoped, each line number
# waived the same line in the other document too.
MSG = ("x\n\nHygiene-Ack: L419 L1466 — ENTITY-NATIVE-TYPE-SYSTEM: history\n"
       "Hygiene-Ack: L192 — ENTITY-CBOR-ENCODING: history\nHygiene-Ack: L7 — both\n")
ok("a scoped line applies to its spec", hygiene.acks_from_message(MSG, "ENTITY-NATIVE-TYPE-SYSTEM") == {419, 1466, 7},
   hygiene.acks_from_message(MSG, "ENTITY-NATIVE-TYPE-SYSTEM"))
ok("...and not to another", hygiene.acks_from_message(MSG, "ENTITY-CBOR-ENCODING") == {192, 7},
   hygiene.acks_from_message(MSG, "ENTITY-CBOR-ENCODING"))
ok("an unscoped line applies to every spec", 7 in hygiene.acks_from_message(MSG, "ENTITY-CORE-PROTOCOL"))
ok("with no spec named, every line counts (the old reading)", hygiene.acks_from_message(MSG) == {419, 1466, 192, 7})

print("references")
rep = hygiene.compare(S, S.replace("See §4a for", "See §4.10 for"), "")
ok("a repaired section reference passes and is listed",
   not rep.errors and rep.refs and rep.refs[0][1] == "4a", (errs(rep), rep.refs))
rep = hygiene.compare(S, S.replace("bound is 64", "bound is 32"), "")
ok("a bare number is not a reference", rep.errors and not rep.refs, (errs(rep), rep.refs))
# A finding id is history, never a document name: `(normative — 0.8.1, CAP-6)` loses `CAP-6`
# with its stamp, and classed a reference it would leave without reaching the provenance file.
FID = "**Expiry (normative, CAP-6; see ENTITY-CORE-PROTOCOL §5.5).** A peer MUST refuse it.\n"
FN = FID.replace(", CAP-6", "")
rep = hygiene.compare(FID, FN, "")
ok("a removed finding id is not a reference", not rep.refs and any("provenance" in w for w in errs(rep)),
   (errs(rep), rep.refs))
rep = hygiene.compare(FID, FN, hygiene.record(FID, rep, "DOC", "e", ""))
ok("...it is recorded, and then passes", not rep.errors and rep.moved, errs(rep))
rep = hygiene.compare(FID, FID.replace("see ENTITY-CORE-PROTOCOL §5.5", "see §5.5"), "")
ok("...while a document name still is one", rep.refs and not rep.errors, (errs(rep), rep.refs))
for name in ("CAP-6a", "PR-3", "B-427", "CSF-95", "A-06c-3"):
    ok("%s is not a document name" % name, not hygiene.DOC_RE.match(name))
for name in ("ENTITY-CORE-PROTOCOL", "EXTENSION-TREE.md", "ENTITY-CHANNEL-TLS13", "GUIDE-CONFORMANCE"):
    ok("%s is a document name" % name, bool(hygiene.DOC_RE.match(name)))

print("CLI, in a git tree")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    def run(*a):
        return subprocess.run(a, cwd=root, capture_output=True, text=True)
    run("git", "init", "-q", "-b", "main")
    run("git", "config", "user.email", "t@t")
    run("git", "config", "user.name", "t")
    (root / "specs").mkdir()
    spec = root / "specs" / "DOC.md"
    spec.write_text(BASE, encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "init")
    cli = [sys.executable, str(Path(hygiene.__file__)), str(spec)]
    r = subprocess.run(cli + ["--strip-stamps", "--json"], capture_output=True, text=True)
    ok("strip without record exits 1", r.returncode == 1, r.stderr)
    r = subprocess.run(cli + ["--record", "--json"], capture_output=True, text=True)
    d = json.loads(r.stdout) if r.stdout.strip() else {}
    ok("record then check exits 0", r.returncode == 0 and d.get("equivalent"), r.stdout[-400:])
    ok("the provenance file lands beside specs/, under a stem that is not the spec's",
       (root / "docs" / "provenance" / "DOC.provenance.md").is_file()
       and not (root / "docs" / "provenance" / "DOC.md").exists())
    r = subprocess.run([sys.executable, str(Path(hygiene.__file__)), str(spec), "--base", "nope"],
                       capture_output=True, text=True)
    ok("an unresolvable base is could-not-look (2)", r.returncode == 2, r.stderr)

if FAILURES:
    print("\nhygiene self-test: %d FAILED" % len(FAILURES))
    sys.exit(1)
print("\nhygiene self-test: all invariants hold")
