#!/usr/bin/env python3
"""frame_selftest — invariant checks for the handler-frame gate.

**The founding incident first, in all three of its failure directions.** The
grep this gate replaces (a) never saw a frame on a continuation line, (b) read
one tree while the definitions lived in the other, and (c) accused
`EXTENSION-CONTENT`'s conformant `system/content` frame forever. Each is
replayed here, and so is every SILENCE the gate is allowed: a definition and a
parameterized call are not scored, and a corpus in which a keyed function has
vanished is could-not-look, never clean — a rename is exactly the input on
which the old grep went vacuously green.

    python3 spec-tool/tests/frame_selftest.py   # exits non-zero on failure

Stdlib-only.
"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frame  # noqa: E402

FAILURES = []


def ok(label, cond):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILURES.append(label)


CORE = """# ENTITY-CORE-PROTOCOL

## 6.3 System Tree Handler

```
check_path_permission(operation, path, authority, handler_pattern, local_peer_id):
  return DENY

check_caller_path(operation, path, principal_capability, ceiling, handler_pattern, local_peer_id):
  if check_path_permission(operation, path, principal_capability, handler_pattern, local_peer_id) != ALLOW:
    return DENY
  return check_path_permission(operation, path, ceiling, handler_pattern, local_peer_id)
```

The subscribe handler MUST verify `check_path_permission("get", p, cap, "system/tree", local_peer_id)`.
"""

QUERY_WRAPPED = """# EXTENSION-QUERY

## 5.2 find

```
    if not check_caller_path("get", candidate.path, ctx.capability, ctx.serve_bound,
                             "system/tree", ctx.local_peer_id): continue
```
"""

QUERY_WRAPPED_WRONG = QUERY_WRAPPED.replace('"system/tree"', '"system/query"')

CONTENT = """# EXTENSION-CONTENT

## 6.4 Namespace Scoping

```
  if not check_caller_path("get", uri, capability, ctx.serve_bound, "system/content", local_peer_id):
    return error(403, "capability_denied")
```
"""

HISTORY_WRONG = """# EXTENSION-HISTORY

## 4.2 Dual

```
  if not check_caller_path(op, p, capability, ceiling, "system/history", local_peer_id):
    return DENY
```
"""

FRAMELESS = """# EXTENSION-COMPUTE

## 3.3 Install

```
  if not check_path_permission("get", path, ctx.caller_capability):
    return error(403, "permission_denied")
```
"""

MENTION = """# EXTENSION-TREE

## 11

Path checks use `check_caller_path` (§6.3).

```
  ; check_path_permission (§6.3) — an exclude within one grant
```
"""


def make(arch_docs, core_text=CORE):
    base = Path(tempfile.mkdtemp())
    arch, core = base / "arch", base / "core"
    (arch / "specs" / "extensions").mkdir(parents=True)
    (core / "specs").mkdir(parents=True)
    for name, text in arch_docs.items():
        (arch / "specs" / "extensions" / (name + ".md")).write_text(text, encoding="utf-8")
    if core_text is not None:
        (core / "specs" / "ENTITY-CORE-PROTOCOL.md").write_text(core_text, encoding="utf-8")
    return arch, core


def run(arch, core):
    """frame.run with its report swallowed — only the exit code is asserted."""
    with contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        return frame.run(arch, core)


def sites_of(arch, core):
    sites, reasons = frame.collect(arch, core)
    return sites, reasons


print("-- the frame-position table matches the definitions --")
ok("FRAME_POSITION is one table naming both keyed functions",
   set(frame.FRAME_POSITION) == {"check_path_permission", "check_caller_path"})
arch, core = make({"EXTENSION-QUERY": QUERY_WRAPPED, "EXTENSION-CONTENT": CONTENT})
sites, reasons = sites_of(arch, core)
ok("definitions verify against FRAME_POSITION (no could-not-look reasons)", reasons == [])

print("\n-- (a) a wrapped call: frame on the continuation line --")
q = [s for s in sites if s.doc.endswith("EXTENSION-QUERY.md")]
ok("the wrapped call is found", len(q) == 1)
ok("it is classed concrete", q and q[0].cls == "concrete")
ok("its frame is read from the continuation line", q and q[0].frame == "system/tree")
ok("its line is the line the call STARTS on", q and q[0].line == 6)
ok("and it is scored conformant", q and q[0].verdict == "ok")
ok("its section is recovered", q and q[0].section == "5.2 find")

print("\n-- (b) owner == runner: EXTENSION-CONTENT passing system/content --")
c = [s for s in sites if s.doc.endswith("EXTENSION-CONTENT.md")]
ok("CONTENT's call is concrete", c and c[0].cls == "concrete")
ok("and conformant by construction", c and c[0].verdict.startswith("ok"))
ok("exit 0 on a clean two-tree corpus", run(arch, core) == 0)

print("\n-- (c) a concrete wrong frame is flagged --")
arch2, core2 = make({"EXTENSION-QUERY": QUERY_WRAPPED_WRONG, "EXTENSION-CONTENT": CONTENT})
s2, _ = sites_of(arch2, core2)
bad = [s for s in s2 if s.verdict.startswith("VIOLATION")]
ok("the running handler's own pattern (system/query) is a violation",
   len(bad) == 1 and bad[0].frame == "system/query")
ok("exit 1", run(arch2, core2) == 1)
arch3, core3 = make({"EXTENSION-HISTORY": HISTORY_WRONG, "EXTENSION-CONTENT": CONTENT})
s3, _ = sites_of(arch3, core3)
ok("an UNMAPPED document passing a non-tree frame is a finding, not a skip",
   any(s.verdict.startswith("VIOLATION") and s.frame == "system/history" for s in s3))
ok("owner == runner does not leak across documents: system/content elsewhere is flagged",
   not frame.legal_frames("EXTENSION-QUERY") >= {"system/content"})

print("\n-- (d) a parameterized call is not scored / (e) nor is a definition --")
cs = [s for s in sites if s.corpus == "core"]
defs = [s for s in cs if s.cls == "definition"]
params = [s for s in cs if s.cls == "parameterized"]
ok("both core definitions are classed definition", len(defs) == 2)
ok("no definition is scored", all(s.verdict.startswith("not scored") for s in defs))
ok("the two internal calls are parameterized", len(params) == 2)
ok("no parameterized call is scored", all(s.verdict.startswith("not scored") for s in params))
prose = [s for s in cs if s.cls == "prose"]
ok("a call written in prose is classed prose and scored (proposal §6.1)",
   len(prose) == 1 and prose[0].verdict == "ok (prose)")

print("\n-- a prose MUST naming the wrong frame is a violation --")
PROSE_WRONG = """# EXTENSION-HISTORY

## 4.2 Dual

The handler MUST call `check_caller_path("get", path, ctx.caller_capability, ctx.serve_bound, "system/history", local_peer_id)` first.
"""
arch_pw, core_pw = make({"EXTENSION-HISTORY": PROSE_WRONG, "EXTENSION-CONTENT": CONTENT})
s_pw, _ = sites_of(arch_pw, core_pw)
pw = [s for s in s_pw if s.cls == "prose" and s.corpus != "core"]
ok("the wrong-frame prose sentence is found as prose", len(pw) == 1)
ok("and it is a VIOLATION, not advisory",
   len(pw) == 1 and pw[0].verdict.startswith("VIOLATION"))

print("\n-- a frameless call is the fail-closed defect --")
arch4, core4 = make({"EXTENSION-COMPUTE": FRAMELESS, "EXTENSION-CONTENT": CONTENT})
s4, _ = sites_of(arch4, core4)
fl = [s for s in s4 if s.cls == "frameless"]
ok("a 3-argument call is classed frameless", len(fl) == 1)
ok("and is a violation", fl and fl[0].verdict.startswith("VIOLATION"))

print("\n-- a mention is not a call --")
arch5, core5 = make({"EXTENSION-TREE": MENTION, "EXTENSION-CONTENT": CONTENT})
s5, _ = sites_of(arch5, core5)
ok("`name (§6.3)` and a bare backticked name produce no site",
   not [s for s in s5 if s.doc.endswith("EXTENSION-TREE.md")])

print("\n-- (f) VACUOUS-MATCH guard --")
arch6, core6 = make({"EXTENSION-NONE": "# X\n\n## 1\n\nNothing here.\n"},
                    core_text="# CORE\n\n## 6.3\n\nNo pseudocode.\n")
_s6, r6 = sites_of(arch6, core6)
ok("zero keyed sites yields could-not-look reasons", len(r6) >= 1)
ok("zero keyed sites exits 2, never 0", run(arch6, core6) == 2)
renamed = CORE.replace("check_caller_path(", "check_principal_path(")
arch7, core7 = make({"EXTENSION-QUERY": QUERY_WRAPPED.replace(
    "check_caller_path(", "check_principal_path("), "EXTENSION-CONTENT": CONTENT.replace(
    "check_caller_path(", "check_principal_path(")}, core_text=renamed)
_s7, r7 = sites_of(arch7, core7)
ok("renaming ONE keyed function is named, not silenced",
   any("check_caller_path" in r for r in r7))
ok("and exits 2", run(arch7, core7) == 2)
shifted = CORE.replace(
    "check_path_permission(operation, path, authority, handler_pattern, local_peer_id):",
    "check_path_permission(operation, handler_pattern, path, authority, local_peer_id):")
arch8, core8 = make({"EXTENSION-QUERY": QUERY_WRAPPED, "EXTENSION-CONTENT": CONTENT},
                    core_text=shifted)
_s8, r8 = sites_of(arch8, core8)
ok("a definition whose frame moved position contradicts FRAME_POSITION -> reason",
   any("FRAME_POSITION" in r for r in r8))

print("\n-- (g) missing / unreachable sibling root --")
ok("no --core-root exits 2", run(arch, None) == 2)
ok("a --core-root that does not exist exits 2",
   run(arch, arch.parent / "does-not-exist") == 2)
ok("the same tree as both roots exits 2", run(core, core) == 2)
ok("a core root with no markdown exits 2",
   run(arch, Path(tempfile.mkdtemp())) == 2)
with contextlib.redirect_stderr(io.StringIO()):
    rc_main = frame.main(["--root", str(arch)])
ok("main() without --core-root exits 2", rc_main == 2)

print("\n%d check(s) failed" % len(FAILURES) if FAILURES
      else "\nall checks passed")
sys.exit(1 if FAILURES else 0)
