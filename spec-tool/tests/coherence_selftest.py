#!/usr/bin/env python3
"""coherence_selftest — invariant checks for the two internal-consistency rules.

Both rules were derived from defects that had already shipped, so the fixtures
here are those defects reduced to their smallest reproducing form, plus the
correct shapes that must stay quiet. **The negative cases carry the weight.** A
rule that only fires on the defect it was written for is indistinguishable from
a rule that fires on everything; the false-positive fixtures are the teeth.

    python3 spec-tool/tests/coherence_selftest.py   # exits non-zero on failure

Stdlib-only. Beside parity.sh, address_selftest, standards_selftest.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coherence  # noqa: E402

FAILURES = []
RAN = []


def run(text, defs=None):
    """Findings for `text`, with the corpus definition set defaults to empty."""
    return coherence.analyze(text, defs or set())


def case(name, text, rule, want, defs=None):
    RAN.append(name)
    got = len([f for f in run(text, defs) if f.rule == rule])
    if got != want:
        FAILURES.append("%s: want %d, got %d" % (name, want, got))
        print("  FAIL %s (want %d, got %d)" % (name, want, got))
    else:
        print("  ok   %s" % name)


# --------------------------------------------------------------------------
# rule 1 — undefined-wire-referent
#
# The shipped defect: EXTENSION-CONTINUATION §3.6 Step 4 assigned an EXECUTE
# field from a helper defined nowhere in the corpus. Each implementation
# improvised the token; the improvisations agreed same-implementation and
# disagreed across the wire.
# --------------------------------------------------------------------------
print("undefined-wire-referent")

CONTINUATION_STEP4 = """
```
execute_dispatch(continuation, raw_result):
  if continuation.data.deliver_to != null:
    execute.deliver_to = continuation.data.deliver_to
    execute.deliver_token = generate_internal_deliver_token(continuation.data.deliver_to)
```
"""

case("continuation_step4_as_shipped", CONTINUATION_STEP4,
     "undefined-wire-referent", 1)

case("silent_once_the_helper_is_defined", CONTINUATION_STEP4,
     "undefined-wire-referent", 0, defs={"generate_internal_deliver_token"})

# A bare local is exposition, not a contract. Without this distinction the rule
# reports ~200 pseudocode helpers and gets switched off inside a week.
case("bare_local_is_not_a_field", """
```
  value = navigate(raw_result, transform.extract)
  mapped = shallow_merge(a, b)
```
""", "undefined-wire-referent", 0)

# Prose outside a fence is not pseudocode.
case("prose_is_not_pseudocode",
     "The handler calls foo.bar = make_something(x) when it feels like it.",
     "undefined-wire-referent", 0)

# A commented-out line is not an assignment.
case("comment_line_ignored", """
```
  ; execute.deliver_token = generate_internal_deliver_token(x)
```
""", "undefined-wire-referent", 0)


# --------------------------------------------------------------------------
# rule 2 — enum-value-not-declared
#
# The shipped defect: EXTENSION-REGISTRY §6a.9 declared two status values and
# §6a.9.3 — written to fix an earlier instance of exactly this — returned a
# third from `deny-request`.
# --------------------------------------------------------------------------
print("enum-value-not-declared")

REGISTRY_AS_SHIPPED = """
```
type: "system/registry/register-result"
data: {
  status:        "bound" | "pending_review",
  binding_hash?: <system/hash>,
  pending_hash?: <system/hash>
}
```

| Operation | Input | Output | Effect |
|---|---|---|---|
| `deny-request` | `{pending_hash, reason?}` | `system/registry/register-result` `{status: "denied"}` | writes a new body |
"""

case("registry_denied_as_shipped", REGISTRY_AS_SHIPPED,
     "enum-value-not-declared", 1)

case("silent_once_declared",
     REGISTRY_AS_SHIPPED.replace('"bound" | "pending_review"',
                                 '"bound" | "pending_review" | "denied"'),
     "enum-value-not-declared", 0)

# --- the false positives that must stay dead ------------------------------
# (a) Two result types in one spec, each with its own `status` vocabulary, both
#     correct. A field-keyed version of this rule reported this pair on its
#     first run against EXTENSION-RELAY.
case("two_types_one_field_name_is_not_a_defect", """
```
type: "system/relay/forward-result"
data: {
  status: "forwarded" | "queued-fallback" | "rejected"
}
```

```
type: "system/relay/put-result"
data: {
  status:    "stored",
  entry_hash: <system/hash>
}
```
""", "enum-value-not-declared", 0)

# (b) A table row that names one type and then describes a *different* entity's
#     state later in the same row. This is REGISTRY's own `approve-request` row,
#     which is correct: `register-result` carries `"bound"`, and the
#     `"approved"` forty characters along belongs to the pending-binding.
case("prose_window_does_not_bind_a_distant_value", """
```
type: "system/registry/register-result"
data: {
  status: "bound" | "pending_review" | "denied"
}
```

| `approve-request` | `{pending_hash}` | `system/registry/register-result` `{status: "bound", binding_hash}` | issues the binding, writes a new body `status: "approved"` carrying `binding_hash`, repoints |
""", "enum-value-not-declared", 0)

# (c) Free-form fields are not vocabularies. `name`, `type`, `path` and friends
#     take arbitrary values; enumerating one at one site says nothing.
case("denylisted_field_is_not_a_vocabulary", """
```
type: "system/thing"
data: {
  name: "alpha" | "beta"
}
```
The entity is stored with `system/thing` `{name: "gamma"}`.
""", "enum-value-not-declared", 0)

# (d) A single-valued literal is a constant, not an enumeration to violate.
case("single_value_is_not_an_enumeration", """
```
type: "system/thing"
data: {
  status: "only"
}
```
`system/thing` `{status: "other"}`
""", "enum-value-not-declared", 0)


# --------------------------------------------------------------------------
# rule 3 — unnamed-elsewhere-claim
#
# The shipped defect: EXTENSION-SIGNALING §1.1 scoped out "the browser leg" as
# "a separate spec" while §6.5 of the same document defined that schema. A
# consumer who stopped at the scope section reported the browser leg as
# unspecified. SYSTEM-DATA-EXCHANGE §4 was the same claim with no document and
# no normative text behind it at all.
# --------------------------------------------------------------------------
print("unnamed-elsewhere-claim")

case("signaling_scope_as_shipped", """
It does **not** cover:

- **The browser leg** — WebRTC's SDP/ICE schema over this carrier is a separate spec; browsers reach the carrier through the wrapped surface (§2.2).
""", "unnamed-elsewhere-claim", 1)

# The DATA-EXCHANGE §4 defect was BOTH shapes at once: its lifecycle half
# ("not yet folded") is rule 4's, and the deferral half is this one. The
# deferral half is kept here in the phrasing the rule targets, because the
# unfollowable claim is the part an outside reader cannot act on.
case("data_exchange_section_4_deferral_half", """
## 4. Open

The five further layers are specified in another specification; none is here.
""", "unnamed-elsewhere-claim", 1)

# (a) The followable form — the two bullets that sat directly above the defect
# in that same out-of-scope list, and were correct the whole time.
case("deferral_naming_its_document_is_quiet", """
- **Reachability facts** — observed-address reflection and candidate *gathering* are `EXTENSION-NETWORK.md` §6.7; exchanging one is a separate spec.
""", "unnamed-elsewhere-claim", 0)

# (b) A bare section number is NOT a document. This is the shape the rule
# exists to reject, so it must not be rescued by the `§` alone.
case("bare_section_number_is_not_a_document", """
- **The punch** — the dance and its timing is specified elsewhere, at §7.
""", "unnamed-elsewhere-claim", 1)

# (c) Saying plainly that nothing specifies it is the other honest form.
case("plain_absence_is_quiet", """
These five layers are design work in progress: no normative text specifies
them, here or in any other document.
""", "unnamed-elsewhere-claim", 0)

# (d) Pseudocode is not prose: a fenced block is exposition of an algorithm.
case("fenced_block_is_not_a_deferral", """
```
accumulate(xs):
  # an error accumulator is not yet folded away
  return fold(xs, 0)
```
""", "unnamed-elsewhere-claim", 0)

# (e) The computational fold in prose must stay quiet too — EXTENSION-COMPUTE
# says "fold" about values 27 times and means something else entirely.
case("compute_fold_in_prose_is_quiet", """
`fold` binds the accumulator into the next invocation. A value folded into the
accumulator is passed onward as an ordinary bound value.
""", "unnamed-elsewhere-claim", 0)


# --------------------------------------------------------------------------
# rule 4 — lifecycle-state-in-spec
#
# Shipped in four documents: a §4 heading reading "specified, not yet folded",
# three SIGNALING section headings stamped `[… folded 2026-08-04]`, and two
# NETWORK amendment banners saying "ratified but not folded". A reader outside
# this project does not know what "folded" means and reads the sentence as a
# rule; the claim then outlives its truth, because nothing re-reads a spec when
# the lifecycle state it asserts moves.
# --------------------------------------------------------------------------
print("lifecycle-state-in-spec")

case("signaling_heading_stamp_as_shipped",
     "## 6.5 WebRTC substrate coordination `[the browser leg — folded 2026-08-02]`",
     "lifecycle-state-in-spec", 1)

case("network_amendment_banner_as_shipped",
     "> **Amendment 12.** Amendment 12 remains **ratified but not folded** as a whole.",
     "lifecycle-state-in-spec", 1)

case("data_exchange_heading_as_shipped",
     "## 4. Open — specified, not yet folded",
     "lifecycle-state-in-spec", 1)

case("style_doc_as_shipped",
     "The **rule is normative** (ratified + folded in the v7.77 fold; the split above).",
     "lifecycle-state-in-spec", 1)

# (a) THE MEASURED FALSE POSITIVE: `fold` is a COMPUTE primitive. The corpus
# discusses it 27 times and means an accumulator, not a lifecycle.
case("compute_fold_is_not_a_lifecycle", """
`fold` binds the accumulator into the next invocation. An error accumulator is
not yet folded into the result, and a closure that ignores it recovers.
""", "lifecycle-state-in-spec", 0)

# (b) THE SECOND MEASURED FALSE POSITIVE: "still owed" is protocol semantics in
# EXTENSION-NETWORK §5.4's pseudocode, about an escalation, not about a fold.
case("owed_escalation_is_not_a_lifecycle", """
```
    ; end the failure episode — the escalation is still owed. See §5.4a.
```
""", "lifecycle-state-in-spec", 0)

# (c) A version alone is not lifecycle state. "normative since v7.77" is how
# the corrected text reads, and it must be quiet.
case("version_without_the_fold_word_is_quiet",
     "The **rule is normative** as of v7.77; the split above.",
     "lifecycle-state-in-spec", 0)

# (d) A fold stamp inside a fenced block is the same defect, not an exemption.
case("stamp_in_a_fenced_block_still_fires", """
```
system/signaling/webrtc  ; folded 2026-08-02
```
""", "lifecycle-state-in-spec", 1)


# --------------------------------------------------------------------------
# The gate contract: scanning nothing is not passing.
# --------------------------------------------------------------------------
print("gate contract")
rc = coherence.run_check([Path("/nonexistent-corpus-root")], as_json=False)
if rc != 2:
    FAILURES.append("empty_corpus_must_exit_2: got %d" % rc)
    print("  FAIL empty_corpus_must_exit_2 (got %d)" % rc)
else:
    print("  ok   empty_corpus_must_exit_2")


if FAILURES:
    print("\n%d failure(s):" % len(FAILURES))
    for f in FAILURES:
        print("  - %s" % f)
    sys.exit(1)
# Counted, never carried: this line read "12/12" while 19 cases ran, which is
# the standing-count shape the corpus rules against.
print("\n%d/%d invariants pass (+1 gate contract)" % (len(RAN), len(RAN)))
