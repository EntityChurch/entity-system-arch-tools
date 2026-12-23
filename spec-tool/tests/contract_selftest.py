#!/usr/bin/env python3
"""contract self-test.

The founding case is `-I`: a core proposal with no grading, whose rule no counterparty could observe. Each finding is
a fixture, as are the dispositions that must pass (`n/a — <why>` for a proposal that adds no peer rule; a break named
by an Overturns line), a retired proposal (not judged), and both could-not-look paths.
"""

import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import contract  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print("  FAIL %s" % msg)
    else:
        print("  ok   %s" % msg)


def proposal(d: Path, name: str, fields: str, status: str = "DRAFT 1 — 2026-12-09.") -> Path:
    p = d / "docs" / "proposals" / "active" / ("PROPOSAL-%s.md" % name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# PROPOSAL — %s\n\n**Status:** %s\n%s\n\n---\n\n## §0\n\n**Counterparty:** body, not header\n"
                 % (name, status, fields), encoding="utf-8")
    return p


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = contract.main(list(args))
    return rc, out.getvalue()


def findings(p: Path):
    return contract.judge(p)["findings"]


GOOD_CT = "**Contract:** DC-10 holds — a remote caller receives the code · DC-13 holds — every peer answers it"

with tempfile.TemporaryDirectory() as t:
    d = Path(t)
    print("the founding case: -I, no grading at all")
    i = proposal(d, "I", "**Requirement:** a dispatch under the mark begins no session")
    f = findings(i)
    check(any("Counterparty" in x for x in f), "no Counterparty line is a finding")
    check(any("Contract" in x for x in f), "no Contract line is a finding")
    check(not any("body, not header" in x for x in f), "a field below --- is not the header")

    print("local-only")
    lo = proposal(d, "LO", "**Counterparty:** none — the field is never on the wire\n" + GOOD_CT)
    check(any(x.startswith("local-only") for x in findings(lo)), "Counterparty: none is local-only")

    print("graded and observable")
    ok = proposal(d, "OK", "**Counterparty:** the caller receives 400 unsupported_key_type\n" + GOOD_CT)
    check(findings(ok) == [], "a graded proposal with an observable effect passes")

    print("the two questions -I never asked")
    un = proposal(d, "UN", "**Counterparty:** the caller receives a code\n**Contract:** every principle holds")
    f = findings(un)
    check(any("DC-10" in x and "DC-13" in x for x in f), "a Contract line naming neither DC-10 nor DC-13 is unnamed")
    half = proposal(d, "HALF", "**Counterparty:** the caller receives a code\n**Contract:** DC-10 holds — x")
    check(any("DC-13" in x and "DC-10" not in x for x in findings(half)), "naming one of the two is still unnamed")
    dc100 = proposal(d, "DC100", "**Counterparty:** a code\n**Contract:** DC-100 holds · DC-130 holds")
    check(any("DC-10" in x for x in findings(dc100)), "DC-100 is not DC-10")

    print("a proposal that adds no peer rule")
    na = proposal(d, "NA", "**Counterparty:** n/a — removes a rule; no peer is asked to build anything\n"
                           "**Contract:** every principle holds; restores DC-10")
    check(findings(na) == [], "n/a with a reason passes, and needs no DC-10/DC-13 naming")
    nab = proposal(d, "NAB", "**Counterparty:** n/a\n**Contract:** holds")
    check(any("without a reason" in x for x in findings(nab)), "a bare n/a is a finding")

    print("a break")
    br = proposal(d, "BR", "**Counterparty:** a code\n**Contract:** DC-10 holds · DC-13 breaks — adds a mint")
    check(any(x.startswith("breaks") for x in findings(br)), "a break with no Overturns line is a finding")
    bro = proposal(d, "BRO", "**Counterparty:** a code\n**Contract:** DC-10 holds · DC-13 breaks — adds a mint\n"
                             "**Overturns:** DC-13, deliberately: the mint is the point")
    check(findings(bro) == [], "a break named by Overturns passes")

    print("a multi-line field")
    ml = proposal(d, "ML", "**Counterparty:** the caller\nreceives a code\n**Contract:** DC-10 holds —\nx · DC-13 holds")
    check(findings(ml) == [], "a field continues onto the next line")

    print("retired")
    rt = proposal(d, "RT", "**Requirement:** x", status="⛔ **REMOVED at 0.8.4.15 by -O.** Was: IMPLEMENTED.")
    check(contract.judge(rt)["state"] == "retired" and findings(rt) == [], "a REMOVED proposal is not judged")

    print("folded before the contract was adopted")
    imp = d / "docs" / "proposals" / "implemented"
    imp.mkdir(parents=True, exist_ok=True)
    old = imp / "PROPOSAL-OLD.md"
    old.write_text("# PROPOSAL — OLD\n\n**Status:** **FOLDED 2026-10-16 as 0.8.3.27.**\n\n---\n", encoding="utf-8")
    check(contract.judge(old)["state"] == "retired", "a proposal folded before 2026-11-12 is history, not judged")
    amended = imp / "PROPOSAL-OLD-AMENDED.md"
    amended.write_text("# PROPOSAL — OLD\n\n**Status:** **FOLDED 2026-10-16 as 0.8.3.27.**\n\n---\n\n"
                       "## §9 Amendment 1 — 2026-12-12\n\nA new rule.\n", encoding="utf-8")
    check(contract.judge(amended)["state"] == "FINDINGS", "an amendment written after adoption is still judged")
    late = imp / "PROPOSAL-LATE.md"
    late.write_text("# PROPOSAL — LATE\n\n**Status:** **FOLDED 2026-11-20 as 0.8.3.40.**\n\n---\n", encoding="utf-8")
    check(contract.judge(late)["state"] == "FINDINGS", "a proposal folded after adoption is still judged")
    early_active = proposal(d, "EARLY", "", status="DRAFT 2 — 2026-10-22, banked and returned.")
    check(contract.judge(early_active)["state"] == "FINDINGS", "an early date in active/ is still judged")

    print("is this core at all? (AP-25 q1, from LANDED_FROM)")
    new_status = "DRAFT 1 — 2026-12-11."
    nl = proposal(d, "NL", "**Counterparty:** a code\n" + GOOD_CT, status=new_status)
    check(any(x.startswith("no-landed") for x in findings(nl)), "a proposal dated from LANDED_FROM with no Landed line")
    check(findings(ok) == [], "a proposal dated before LANDED_FROM is not re-judged")
    lu = proposal(d, "LU", "**Counterparty:** a code\n" + GOOD_CT + "\n**Landed:** the core says nothing",
                  status=new_status)
    check(any(x.startswith("uncited") for x in findings(lu)), "a Landed line citing no § is uncited")
    lc = proposal(d, "LC", "**Counterparty:** a code\n" + GOOD_CT +
                  "\n**Landed:** §6.8 states the reach of a namespace grant, read whole; silent on X", status=new_status)
    check(findings(lc) == [], "a cited Landed line passes")
    ln = proposal(d, "LN", "**Counterparty:** n/a — editorial move\n**Contract:** holds\n**Landed:** n/a — a move only",
                  status=new_status)
    check(findings(ln) == [], "Landed n/a with a reason passes")

    def amended(name, body):
        p = proposal(d, name, "**Counterparty:** a code\n" + GOOD_CT)
        p.write_text(p.read_text(encoding="utf-8") + body, encoding="utf-8")
        return p

    old = amended("AO", "\n## §9 Amendment 8 — 2026-12-10: before the date\n\ntext\n")
    check(findings(old) == [], "an amendment dated before LANDED_FROM is not re-judged")
    am = amended("AM", "\n## §9 Amendment 9 — 2026-12-11: a new rule\n\n### §9.1 x\n\ntext\n"
                       "\n## §10 Amendment 10 — 2026-12-12: cited\n\n**Landed:** §6.2 decides it; this is wording\n")
    f = findings(am)
    check(len(f) == 1 and f[0].startswith("no-landed") and "Amendment 9" in f[0],
          "an uncited new amendment is a finding, its cited sibling is not, and a ### subheading does not end it")
    an = amended("AN", "\n## §9 Amendment 9 — 2026-12-11: x\n\ntext\n\n## §10 Next\n\n**Landed:** §1 belongs to §10\n")
    check(any("Amendment 9" in x for x in findings(an)), "a Landed line in the NEXT section does not answer for this one")

    print("main")
    rc, out = run("--proposal-root", str(d), str(i), str(ok))
    check(rc == 0, "reader mode exits 0 with findings")
    rc, out = run("--proposal-root", str(d), "--gate", str(i), str(ok))
    check(rc == 1 and "PROPOSAL-I.md" in out and "PROPOSAL-OK.md" not in out, "--gate exits 1 and names only the bad one")
    rc, out = run("--proposal-root", str(d), "--gate", str(ok))
    check(rc == 0, "--gate exits 0 when clean")

    print("could not look")
    rc, out = run("--proposal-root", str(d / "nowhere"), "--gate")
    check(rc == 2 and "COULD NOT LOOK" in out, "no active/ directory is could-not-look")
    empty = d / "empty"
    (empty / "docs" / "proposals" / "active").mkdir(parents=True)
    rc, out = run("--proposal-root", str(empty), "--gate")
    check(rc == 2, "an active/ with no proposal is could-not-look, never a pass")
    rc, out = run("--proposal-root", str(d), "--gate", str(d / "missing.md"))
    check(rc == 2, "a named file that does not exist is could-not-look")

print("\ncontract selftest: %s" % ("FAILED (%d)" % len(FAILED) if FAILED else "ok"))
sys.exit(1 if FAILED else 0)
