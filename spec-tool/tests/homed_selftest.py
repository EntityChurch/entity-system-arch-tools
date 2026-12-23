#!/usr/bin/env python3
"""homed_selftest — invariant checks for `spec homed` (arch B-425 (a)).

The negative cases carry the weight: each is a way a one-home edit can lose a
rule while looking like a reference, and each must fail.

    python3 spec-tool/tests/homed_selftest.py   # exits non-zero on failure

Stdlib-only.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import homed  # noqa: E402

FAILURES = []


def ok(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, detail))


ANCHOR = """# DOC

**Version**: 0.8.4

## 1. Rules

### 1.1 Frames

A peer MUST answer a refused frame with a coded response.

### 1.2 Sessions

A session ends with CLOSE.

## 2. Conformance

- A refused frame: a peer MUST answer it with a coded response, never a bare close.
- Sessions end with CLOSE.
"""
# anchor L17 restates §1.1 (L9); L18 restates §1.2 (L13)

LEDGER = """# DOC — one-home ledger

**Anchor:** `{commit}` (sha256 `{sha}`)

| lines | home | home says | verdict | replaced by |
|---|---|---|---|---|
| L17 | §1.1 | "A peer MUST answer a refused frame with a coded response." | FAITHFUL | how a refused frame is answered: §1.1 |
| L18 | §1.2 | "A session ends with CLOSE." | {v18} | §1.2 |
"""

REF17 = "- how a refused frame is answered: §1.1"


def led(v18="NARROWER", commit="abc1234", sha=None):
    return homed.parse_ledger(LEDGER.format(commit=commit, v18=v18,
                                            sha=sha or hashlib.sha256(ANCHOR.encode()).hexdigest()))


def errs(rep):
    return rep.errors


L = ANCHOR.split("\n")


def edit(text, n, new):
    ls = text.split("\n")
    ls[n - 1] = new
    return "\n".join(ls)


print("the ledger")
lg = led()
ok("two rows parse", len(lg.rows) == 2 and not lg.errors, lg.errors)
ok("a single home and quote parse as lists", lg.rows[0].homes == [(None, "1.1")] and len(lg.rows[0].says) == 1)
bad = homed.parse_ledger("| lines | home | home says | verdict | replaced by |\n|---|---|---|---|---|\n"
                         "| L5 | §1.1 | \"x\" | PROBABLY | y |\n| 5 | §1.1 | \"x\" | FAITHFUL | y |\n"
                         "| L5 | 1.1 | \"x\" | FAITHFUL | y |\n| L5 | §1.1 | \"\" | FAITHFUL | y |\n")
ok("an unknown verdict, a bad line, a bad home and an empty quote are each an error",
   len(bad.errors) == 4 and not bad.rows, bad.errors)
ok("a quote with no words is not a quote", homed._quotes('"a b" "**"') == ["a b"] and homed._quotes('"**"') == [],
   (homed._quotes('"a b" "**"'), homed._quotes('"**"')))
ok("a cross-document home parses", homed.HOME_RE.match("ENTITY-CBOR-ENCODING §4.3") is not None)

print("a restatement becomes a reference")
NEW = edit(ANCHOR, 17, REF17)
rep = homed.check(ANCHOR, ANCHOR, NEW, lg, "DOC", {})
ok("ledgered, home still says it, replacement declared: clean", not errs(rep) and rep.touched,
   errs(rep))

print("negative cases")
NEW = edit(ANCHOR, 17, "")
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 9, "A peer MUST answer it."), lg, "DOC", {})
ok("removing text no row covers fails (the home itself, here)",
   any("no ledger row" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(edit(ANCHOR, 17, REF17), 9, "A peer MUST answer it."),
                  lg, "DOC", {})
ok("a home edited in the same commit so it no longer says it fails",
   any("no longer says" in e for e in errs(rep)), errs(rep))
G = edit(edit(ANCHOR, 17, REF17), 7, "### 1.9 Frames")
rep = homed.check(ANCHOR, ANCHOR, G, lg, "DOC", {})
ok("a home section that is gone fails", any("does not exist" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 17, "- see §1.1 for frames and also timeouts"),
                  lg, "DOC", {})
ok("added text the row does not declare fails", any("replaced by" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 17, "- how a refused frame is answered: §1.1; it MUST"),
                  lg, "DOC", {})
ok("a replacement that keeps the copy's MUST fails (difflib reads that MUST as retained)",
   any("read exactly" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 18, "- §1.2 MUST"), lg, "DOC", {})
ok("an added rule token fails", any("rule token" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 17, "- **how a refused frame is answered:** §1.1."), lg, "DOC", {})
ok("emphasis and punctuation around the declared words are not a difference", not errs(rep), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 18, "- §1.2"), led(v18="CONTRADICTS"), "DOC", {})
ok("a CONTRADICTS copy cannot be replaced", any("CONTRADICTS" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 18, "- §1.2"), led(v18="RULED"), "DOC", {})
ok("...a RULED one can", not errs(rep), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, edit(ANCHOR, 13, "A session ends."), lg, "DOC", {})
ok("removing words from a home with no row fails", any("no ledger row" in e for e in errs(rep)),
   errs(rep))

print("every obligation a copy loses is quoted from a home")
# Core 0.8.4 L529 restates two rules of §4.0, one a MUST NOT; a ledger quoting only the first
# passed the first version of this check (dry run, 2026-12-06).
TWO = ANCHOR.replace("A session ends with CLOSE.", "A session ends with CLOSE. Text mode MUST NOT be used.")
TWO_LED = homed.parse_ledger("**Anchor:** `a` (sha256 `x`)\n\n| lines | home | home says | verdict | replaced by |\n"
                             "|---|---|---|---|---|\n| L18 | §1.2 | \"A session ends with CLOSE.\" | FAITHFUL | §1.2 |\n")
T18 = TWO.replace("- Sessions end with CLOSE.", "- Sessions end with CLOSE; text mode MUST NOT be used.")
rep = homed.check(T18, T18, edit(T18, 18, "- §1.2"), TWO_LED, "DOC", {})
ok("a removed MUST NOT with no MUST quoted from a home fails",
   any("MUST" in e and "quote" in e for e in errs(rep)), errs(rep))
BOTH = homed.parse_ledger("**Anchor:** `a` (sha256 `x`)\n\n| lines | home | home says | verdict | replaced by |\n"
                          "|---|---|---|---|---|\n| L18 | §1.2 | \"A session ends with CLOSE.\" \"Text mode MUST "
                          "NOT be used.\" | FAITHFUL | §1.2 |\n")
ok("a cell holds several quotes", len(BOTH.rows) == 1 and len(BOTH.rows[0].says) == 2, BOTH.errors)
rep = homed.check(T18, T18, edit(T18, 18, "- §1.2"), BOTH, "DOC", {})
ok("...and quoting both, it is clean", not errs(rep), errs(rep))
MULTI = homed.parse_ledger("**Anchor:** `a` (sha256 `x`)\n\n| lines | home | home says | verdict | replaced by |\n"
                           "|---|---|---|---|---|\n| L17–L18 | §1.1; §1.2 | \"A peer MUST answer a refused frame "
                           "with a coded response.\" \"A session ends with CLOSE.\" | FAITHFUL | §1.1 and §1.2 govern. |\n")
ok("a row may name several homes", len(MULTI.rows) == 1 and MULTI.rows[0].homes == [(None, "1.1"), (None, "1.2")],
   (MULTI.errors, [r.homes for r in MULTI.rows]))
rep = homed.check(ANCHOR, ANCHOR, edit(edit(ANCHOR, 17, "- §1.1 and §1.2 govern."), 18, ""), MULTI, "DOC", {})
ok("...each quote is found in one of them", not errs(rep), errs(rep))

print("a home some earlier row relies on")
# Lane 3a, §5: core L2426 is quoted as the home of L1961's row and is itself on keystone's
# restatement list. Replacing it later touched only its own row, so L1961's row lost its home
# unseen. Every row's home is checked on every edit.
BOTHROWS = homed.parse_ledger(LEDGER.format(commit="a", v18="NARROWER", sha="x"))
AFTER17 = edit(ANCHOR, 17, REF17)
rep = homed.check(ANCHOR, AFTER17, edit(AFTER17, 9, "A peer answers it."), homed.parse_ledger(
    LEDGER.format(commit="a", v18="NARROWER", sha="x") + "| L9 | §1.1 | \"A peer\" | FAITHFUL | A peer answers it. |\n"),
    "DOC", {})
ok("editing a home an untouched row quotes fails", any("L17" in e and "no longer says" in e for e in errs(rep)),
   errs(rep))

LVL = homed.parse_ledger("**Anchor:** `a` (sha256 `x`)\n\n| lines | home | home says | verdict | replaced by |\n"
                        "|---|---|---|---|---|\n| L18 | §1.2 | \"A session ends with CLOSE.\" \"Text mode is MUST-level "
                        "forbidden.\" | FAITHFUL | §1.2 |\n")
T18L = T18.replace("A session ends with CLOSE. Text mode MUST NOT be used.",
                   "A session ends with CLOSE. Text mode is MUST-level forbidden.")
rep = homed.check(T18L, T18L, edit(T18L, 18, "- §1.2"), LVL, "DOC", {})
ok("a home's 'MUST-level' is a quoted MUST (core §5.1 L2473)", not errs(rep), errs(rep))

print("coordinates: the anchor, not the base")
BASE = ANCHOR.replace("## 2. Conformance", "## 2. Conformance (normative)")
NEW = edit(BASE, 17, REF17)
rep = homed.check(ANCHOR, BASE, NEW, lg, "DOC", {})
ok("a base edited in place since the anchor still maps", not errs(rep), errs(rep))
BASE2 = ANCHOR.replace("## 1. Rules\n", "## 1. Rules\n\nAn added paragraph.\n")
NEW2 = BASE2.replace("- A refused frame: a peer MUST answer it with a coded response, never a bare close.",
                     REF17)
rep = homed.check(ANCHOR, BASE2, NEW2, lg, "DOC", {})
ok("...and one with lines inserted above the unit", not errs(rep), errs(rep))

print("a home in another document")
CBOR = "# CBOR\n\n## 4. Hashing\n\n### 4.3 Codes\n\nCode 0x00 is SHA-256.\n"
XLED = homed.parse_ledger("**Anchor:** `a` (sha256 `%s`)\n\n| lines | home | home says | verdict | replaced by |\n"
                          "|---|---|---|---|---|\n| L13 | CBOR §4.3 | \"Code 0x00 is SHA-256.\" | FAITHFUL | "
                          "CBOR §4.3 |\n" % hashlib.sha256(ANCHOR.encode()).hexdigest())
ok("CBOR is not a document name, so that home does not parse", not XLED.rows and XLED.errors)
XLED = homed.parse_ledger(XLED_T := ("**Anchor:** `a` (sha256 `%s`)\n\n| lines | home | home says | verdict | "
                          "replaced by |\n|---|---|---|---|---|\n| L13 | ENTITY-CBOR-ENCODING §4.3 | \"Code "
                          "0x00 is SHA-256.\" | FAITHFUL | ENTITY-CBOR-ENCODING §4.3 |\n"
                          % hashlib.sha256(ANCHOR.encode()).hexdigest()))
N13 = edit(ANCHOR, 13, "ENTITY-CBOR-ENCODING §4.3")
rep = homed.check(ANCHOR, ANCHOR, N13, XLED, "DOC", {"ENTITY-CBOR-ENCODING": CBOR})
ok("a home in another document is read there", not errs(rep), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, N13, XLED, "DOC", {"ENTITY-CBOR-ENCODING": CBOR.replace("SHA-256", "BLAKE3")})
ok("...and fails when that document does not say it", any("no longer says" in e for e in errs(rep)), errs(rep))
rep = homed.check(ANCHOR, ANCHOR, N13, XLED, "DOC", {})
ok("...and a document not found is could-not-look, never clean",
   any("could not look" in e for e in errs(rep)), errs(rep))

print("CLI and provenance, in a git tree")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    def run(*a, **kw):
        return subprocess.run(a, cwd=root, capture_output=True, text=True, **kw)
    run("git", "init", "-q", "-b", "main")
    run("git", "config", "user.email", "t@t")
    run("git", "config", "user.name", "t")
    (root / "specs").mkdir()
    spec = root / "specs" / "DOC.md"
    spec.write_text(ANCHOR, encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "anchor")
    anchor = run("git", "rev-parse", "--short", "HEAD").stdout.strip()
    (root / "docs" / "provenance").mkdir(parents=True)
    lpath = root / "docs" / "provenance" / "DOC.ledger.md"
    lpath.write_text(LEDGER.format(commit=anchor, v18="NARROWER",
                                   sha=hashlib.sha256(ANCHOR.encode()).hexdigest()), encoding="utf-8")
    cli = [sys.executable, str(Path(homed.__file__)), str(spec), "--json"]
    spec.write_text(edit(ANCHOR, 17, REF17), encoding="utf-8")
    r = subprocess.run(cli, capture_output=True, text=True)
    d = json.loads(r.stdout) if r.stdout.strip() else {}
    ok("CLI: a ledgered edit exits 0", r.returncode == 0 and d.get("clean"), r.stdout[-300:] + r.stderr)
    spec.write_text(edit(edit(ANCHOR, 17, REF17), 18, ""), encoding="utf-8")
    spec.write_text(edit(ANCHOR, 17, ""), encoding="utf-8")
    spec.write_text(edit(edit(ANCHOR, 17, REF17), 13, "A session."), encoding="utf-8")
    r = subprocess.run(cli, capture_output=True, text=True)
    ok("CLI: an unledgered removal exits 1", r.returncode == 1, r.stdout[-300:])
    lpath.write_text(LEDGER.format(commit=anchor, v18="NARROWER", sha="00" * 32), encoding="utf-8")
    r = subprocess.run(cli, capture_output=True, text=True)
    ok("CLI: an anchor whose text does not match its sha256 is could-not-look (2)",
       r.returncode == 2, r.stderr)
    lpath.unlink()
    r = subprocess.run(cli, capture_output=True, text=True)
    ok("CLI: no ledger for a changed spec is could-not-look (2)", r.returncode == 2, r.stderr)

    # provenance: Spec-Change: one-home is a checked claim, not an exemption
    import provenance
    lpath.write_text(LEDGER.format(commit=anchor, v18="NARROWER",
                                   sha=hashlib.sha256(ANCHOR.encode()).hexdigest()), encoding="utf-8")
    spec.write_text(edit(ANCHOR, 17, REF17), encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "one home\n\nPer PROPOSAL-FIXTURE.\n\nSpec-Change: one-home")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    ok("provenance: a ledgered one-home commit has no problems",
       homed.commit_problems(root, sha, "specs/DOC.md") == [],
       homed.commit_problems(root, sha, "specs/DOC.md"))
    stems = {"PROPOSAL-FIXTURE"}
    f = provenance.analyze_commit(root, sha, stems)
    ok("provenance: ...and the gate passes it, the trailer recognised", f == [],
       [(x.rule, x.text[:120]) for x in f])
    spec.write_text(edit(edit(ANCHOR, 17, REF17), 13, "A session."), encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "one home 2\n\nPer PROPOSAL-FIXTURE.\n\nSpec-Change: one-home")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    f = provenance.analyze_commit(root, sha, stems)
    ok("provenance: an unledgered removal under one-home is one-home-not-ledgered",
       [x.rule for x in f] == ["one-home-not-ledgered"], [(x.rule, x.text[:120]) for x in f])
    spec.write_text(edit(ANCHOR, 18, "- §1.2"), encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "no proposal\n\nSpec-Change: one-home")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    f = provenance.analyze_commit(root, sha, stems)
    ok("provenance: one-home exempts nothing — with no proposal it is an unauthorized edit",
       f and f[0].rule in ("spec-edit-without-proposal", "normative-edit-without-proposal"),
       [(x.rule, x.text[:120]) for x in f])

if FAILURES:
    print("\nhomed self-test: %d FAILED" % len(FAILURES))
    sys.exit(1)
print("\nhomed self-test: all invariants hold")
