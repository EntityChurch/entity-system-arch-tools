# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project aims to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Development lands on `dev`; `master` carries the last release.

## [0.11.0] — 2026-12-22

### Changed in ways that can break an existing caller

- **`spec docket --gate` finds an `expired-deferral`.** An active core proposal that says a row is *for fold at
  the next cut*, where the core spec's `**Version**:` header has moved since that line was written and no fold record
  follows it, is a finding: the cut it waited for happened. The line is dated by the commit that added it, so a cut
  later the same day counts. A repository whose history cannot be read is reported as not measured, never as clean.
- **`spec preflight` gates a changed application-tier draft with `spec admit --gate`.** A draft that passed
  preflight before can now fail it, when a sentence fetches, skips or obtains a hash on the condition that it
  is held and names no admission road. Only the drafts a change touches are gated.
- **`spec provenance` decides a `Spec-Change: hygiene` commit instead of reporting it.** The rule
  `hygiene-trailer-edits-normative-line` (warn) is retired and replaced by `hygiene-not-equivalent`
  (error), computed by `spec hygiene` below. A hygiene commit that removes version stamps or history now
  passes only if what it removed is recorded in the spec's provenance file at the same commit; one that
  removes or adds a rule token, a status code or pseudocode fails unless a `Hygiene-Ack: L<n>` trailer
  acknowledges the base line. A caller filtering on the old rule identifier filters on nothing.
- **`spec preflight` runs `spec pointers` from both corpus roots.** A repository whose map of section pins
  sits in the second corpus (the core's, read from the extension corpus or the other way round) was read by
  no preflight before. A change that moves a section one of those pins names now fails preflight where it
  passed.

### Added

- `spec admit [FILES] [--gate|--owed|--json]`: does an application-tier draft let possession of a hash stand
  in for the right to it? Holding a hash is not an admission: a fetch, skip or bind conditioned on what is held
  either lets a caller read what the host holds for someone else, or tells the hash's author what the reader
  holds. `held-admits` (gated) finds that condition; it clears when the sentence names an admission road, when
  the hazard is described rather than committed, or when the block carries a correction pointer or an
  `*Admission:*` disposition. `no-road` is an advisory worklist of fetches by hash in blocks that name no road;
  most of them are fine, so it is never gated. Scope is derived from each draft's `**Tier:**` header.
- `spec hygiene SPEC`: is an edit wording only? The spec is diffed word by word against a base revision;
  every removed run must be a version stamp, a section reference, or text recorded verbatim in
  `docs/provenance/<SPEC>.provenance.md` (never the spec's own file name, which every by-name resolver would
  find), and nothing may add wording to a normative line. Pass or fail, exit 0/1/2.
  `--strip-stamps` removes version stamps that stand alone in a parenthetical or bracket and nothing else;
  `--record` writes the provenance file from the diff, so nothing leaves the spec without landing there.
  **A literal is never a stamp:** anything in a `code span` (`0.0.0.0` is version-shaped) is neither stripped
  nor passed as a stamp, and removing or adding one fails like a rule token; a version on a pseudocode line is
  a stamp only in a `;` comment or a parenthetical. **A label in use is not history:** removing a finding-id-shaped
  token (`PD-2`, `CAP-7`, `F8`) that the new text still cites fails, unless every citation leaves in the same edit.

- `spec homed SPEC`: does a one-home edit keep every rule it removes? The spec's ledger
  (`docs/provenance/<SPEC>.ledger.md`, anchored to a released text by commit and sha256) has a row per
  restatement: its lines, its home, a quote the home must still carry, a verdict, and what replaces it.
  Every removed run must sit on a row; a row's lines must then read exactly its *replaced by*; its home must
  say the quote in the new text, in this document or another; only FAITHFUL, NARROWER and RULED copies may
  be replaced. `--all` checks every row against the current text. Exit 0/1/2.
- `spec provenance`: `Spec-Change: one-home` is a checked claim, not an exemption — the commit still names
  its proposal, and `spec homed` runs on it (`one-home-not-ledgered`, error).

- `spec deps --layers`: layer-direction findings (`SYSTEM-ARCHITECTURE` §2) for landed specs and for active
  proposals by their target. Only an edge to a higher layer is a finding; an edge between two L5 documents (an
  application convention and a bridge, either way) is not. Reader only, never gated.

### Fixed

- **`spec contract` no longer judges a proposal folded before the design contract was adopted.** A proposal in
  `implemented/` whose Status line is dated before 2026-11-12, and that carries no amendment dated after it, is
  history and is reported as retired. `spec preflight` gated every proposal a change touched, so a status or citation
  correction to a long-folded proposal failed on a grading it was never asked for. A proposal folded after adoption,
  an amendment written after it, and every proposal in `active/` are judged as before.

- **`spec carried` reads a backlog's `state` column, and an escaped `\|` inside a cell is not a column.** A row
  whose state was `closed` or `withdrawn` was judged as owed to the fold whenever its home's prose named it, and a cell
  holding `\|` shifted every column after it.
- `spec pointers`: a document named exactly is found in `specs/` or `guides/` before anywhere else in the
  root. A same-named file under `docs/` sorted first and a pointer's section was digested from it.

## [0.10.0] — 2026-12-03

### Changed in ways that can break an existing caller

The surface is unchanged in what it promises: the `spec` CLI, its subcommand and flag names,
the three-valued exit codes, the `--json` payloads, the rule identifiers, and the
`config.default.toml` / `.spec-baseline.json` file schemas. **No subcommand, flag or exit code
was removed or renamed. One rule identifier and one trailer value were retired** (below), and
several gates now read ground they did not read before, so a corpus that passed 0.9.0 can fail
0.10.0 with nothing about the corpus having changed. Each item says what a caller must do.

- **`spec provenance` gates every spec edit, at error.** Any `Version` move under `specs/`
  (`version-moved-without-proposal`) and any other edit to a spec, new or removed specs
  included (`spec-edit-without-proposal`), must name a proposal that is in `active/` or
  `implemented/`; `normative-edit-without-proposal` and `spec-change-trailer-unknown` went from
  warn to error. Two trailers remain: `Spec-Change: hygiene`, which is now checked
  (`hygiene-trailer-on-normative-change`, error; `hygiene-trailer-edits-normative-line`, warn),
  and a new `Spec-Change: release-cut`, which may move only the version line, to a higher
  three-component number (`release-cut-moves-more-than-the-number`, error). A held-debt baseline
  that rises must declare it with `Baseline-Seeded: <rule> <count>`
  (`baseline-grew-undeclared`, error). **Retired:** the `cohort-finding` trailer now reads as an
  unrecognised trailer (error), and the rule id `informative-doc-revision` no longer exists —
  everything under `specs/` is a spec. *A caller must:* drop `cohort-finding` from any local
  `carve_outs`, remove `informative-doc-revision` from any baseline or severity table, and run
  the gate `--since` a ref after the upgrade; history is not re-gated.
- **`spec standards` has four new rules:** `edit-residue` (error, in every scope — a regex
  backreference left in prose by a scripted edit), `peer-path-unslashed` (error — a peer-first
  path written without its leading `/`), `peer-outcome-count` and `seat-repo-ref` (warn). The
  strict scope now also reads `glossary/`, and `banked/` and `declined/` are recognised proposal
  state directories.
- **`spec coherence` has two new rules and reads both of its declared roots.**
  `unnamed-elsewhere-claim` (a deferral to "a separate spec" that names no document) and
  `lifecycle-state-in-spec` (project lifecycle stamps such as "not yet folded" in normative
  text). It previously read only the first of its two roots, so guides were never checked; it
  now reads specs, guides and `glossary/`.
- **`spec ledger` checks maps:** every document stem a map under `docs/maps/` names must
  resolve (`map-stem-dangling`, error; `map-stem-ambiguous`, warn) and every map must be indexed
  (`map-unindexed`, error).
- **`spec roster`** reports a tier claim with no citation (`tier-claim-uncited`, error), and
  reads the second copied header cell as well as the first.
- **`spec pins`** treats a bare, unbackticked hex run as a citation when it resolves to a commit
  in a searched repository.
- **`spec inbound`** reads packets from every packet home (`docs/outbox/` and its archive as
  well as `docs/status/`), reads every `To:` line of an addressee block rather than the first
  match, and discharges a packet named by full stem in the reader's own tracker.
- **`spec inbound` now scans declared repositories outside `--peers`, and reads YAML front-matter
  addressees; both move a verdict.** The scan was every repository in one directory, so a
  counterpart living under a different parent was never enumerated and the run printed exactly
  like a clean one. A new repeatable `--peer-repo PATH` adds a single repository. **A
  named repository that does not exist is reported as could-not-look on every run, and under
  `--gate` a clean result with one missing exits 2, not 0.** Separately, a packet that opens with
  YAML front matter (`to:` / `cc:` keys, flow or block lists) used to read as `unaddressed`; its
  front matter is now the addressee block. New `peer_repos` and `peer_repos_unreachable` keys in
  `--json`. No flag was removed or renamed.
- **`spec inbound` has no default peer scope; the caller names it, and that moves a verdict.**
  `--peers` no longer defaults to the corpus root's parent. The scope is `--peers DIR` and/or
  `--peer-repo PATH`, or `$SPEC_PEERS` / `$SPEC_PEER_REPOS` (`os.pathsep`-separated; a flag
  replaces its variable). With none set the run prints `no peer repositories configured` and
  scans nothing: a reader exits 0, **`--gate` exits 2**, and `--json` carries
  `"no_peers_configured": true`. *A caller must* pass `--peers ..` (or the directory holding its
  sibling repositories) where it relied on the old default.

- **`spec register` now also gates row-id uniqueness, and that moves a verdict.** The check was
  half a gate: it asked whether every design document is reachable *from* the register and never
  whether a register id is reachable *to* exactly one row. A cited id resolves to the **first**
  matching row and stops, so a duplicate resolves cleanly and silently to whichever came first —
  nothing warns and no count moves. On the architecture corpus this lands **red at 13 of 925 row
  ids**, over an enumerated worklist; that is the same posture as `pins` and `standards` and is not
  a baseline to widen. New `duplicate_ids` and `row_ids` keys in `--json`, and duplicates print
  under `--owed` too. **No subcommand, flag or exit code was removed or renamed**, and a corpus
  whose ids are unique scores exactly as it did before. The check never renumbers: which row of a
  pair keeps the id depends on what the outside citations meant, so it is a judgment call and not a
  fix a tool can apply.

### Added

- **Ten further commands**, each with its own self-test, each three-valued under `--gate`
  (0 clean · 1 findings · 2 could-not-look):
  - `preflight` — one entry point: classifies what changed in a corpus (working tree, `--base`
    ref, or one `--commit`) and runs the gates each kind of file needs.
  - `coined` — vocabulary a proposal introduces that the landed text does not have; with
    `coined-stoplist.txt` for ordinary phrases.
  - `glossary` — reads a glossary as data: undefined, divergent and unresolved terms.
  - `scenarios` — whether an authority proposal has been walked through a standing scenario set.
  - `carried` — whether every backlog row homed to a fold appears in that fold's proposal.
  - `guidance` — whether an agent-facing working tree is indexed and inside its byte caps.
  - `asks` — whether every item a status document puts to a decision-maker says why it is theirs.
  - `realize` — whether an application convention says what its rules rest on, and every
    operation it cites exists.
  - `opsync` — whether an extension's header, its manifest and the SDK catalog name the same
    operations.
  - `secmodel` — whether a core proposal touching a security property says what a model found.
- `scripts/replay-incident.sh <commit>` — runs the gates at a commit and its parent in throwaway
  worktrees and prints what changed. A local aid; nothing calls it.

- **`spec frame --core-root PATH` — is every concrete handler frame the handler that owns the
  access?** Scans the extension corpus and the core corpus together for `check_path_permission(`
  and `check_caller_path(`, each keyed at its own frame position from one table that is verified
  against the core definitions on every run. Calls are read from their match offset, so a frame
  on a continuation line is part of its call. Each site is classed definition · parameterized ·
  concrete · frameless · prose; concrete, frameless and prose calls are scored (a prose MUST naming
  the wrong frame states the defect normatively). A
  concrete frame is legal when it is `system/tree` or the declaring document's own data handler
  (one explicit table), so an owner-is-runner site is conformant by construction. Prints every
  site, then `N sites across M documents`. **Exit 2 when the core root is missing, when a keyed
  function has no definition or no call sites, or when nothing scorable was found** — a vacuous
  match is never a pass. Not part of `check`, which takes no sibling root.

## [0.9.0] — 2026-09-21

### Changed in ways that can break an existing caller

The surface this project promises to keep is the `spec` CLI — subcommand and flag names, the
three-valued exit codes (0 clean / 1 violations / 2 could-not-look), the `--json` payloads, the
rule identifiers, and the `config.default.toml` / `.spec-baseline.json` file schemas. **No
subcommand, flag or exit code was removed or renamed.** Two gate *verdicts* moved, which is how
this tool actually breaks a caller:

- **`spec ledger` can now fail a corpus it passed before.** It reads the proposal files
  themselves, beside the index that counts them, so a proposal sitting in `active/` whose own
  `Status:` says the edit already landed (`proposal-state-mismatch`) or declares itself moot
  (`proposal-moot-in-active`) is now an **error**. A third new rule,
  `proposal-undated-status`, is a warning and does not gate. The count rules are unchanged —
  this is ground the gate did not read at all before, so a corpus carrying that debt goes from
  exit 0 to exit 1 with nothing about the corpus having changed.
- **`spec standards` can now pass a corpus it failed before.** A baseline entry now follows a
  file that was renamed, instead of the old path being carried forward forever while every
  finding at the new path counts as new debt. Measured on a 40-spec corpus: the same tree and
  the same `.spec-baseline.json` went from 11 gating errors to none, with those 11 correctly
  read as already-accepted debt. The ratchet still refuses to raise any count.
- **Two summary lines changed shape**, which matters only if you parse them rather than read
  them: `ledger`'s scan line now also reports the number of active proposals, and `address`'s
  truncation footer names the flag that prints the remainder. Exit codes and `--json` output
  are unchanged in both.

### Added

- **Sixteen new commands.** Readers and gates that read a corpus against the things *outside*
  it rather than only against its own prose: `deps` (the declared dependency graph),
  `census` (the normative surface against the citations its consumers actually write),
  `vocab`, `charter`, `roster`, `sections`, `arms`, `shape`, `expiry`, `register`, `inbound`,
  `inventory`, `declare`, `disclose`, `pointers`, and `pins` (commit citations a reader of
  public `master` cannot resolve). Each ships with its own self-test.
- `--owed` on `address`, printing every finding rather than six per class and a count — a
  number read off a truncated list is not a measurement of what is owed.
- `--scope` on `standards`, and `--proposal-root` on `provenance` for a corpus whose
  proposals are filed in a different repository from the specs they fold into.

- **`spec disclose` — does a core fold say which conformance cells it crosses?** The
  enforcement point for `GUIDE-CONFORMANCE` §5.3a: a proposal folding a normative change
  into the core protocol carries a `Cell disclosure` naming the cells its deltas touch and
  each one's drive state, read from the conformance anchor's scope table and cited as
  `(repo, commit, date)`. **An undriven cell does not block a fold; an undisclosed one
  does.** Four findings: `disclosure-missing`, `disclosure-unsourced`, `disclosure-empty`,
  `disclosure-state-unknown`.

  It checks the **shape** and never the truth of a state — whether a cell disclosed
  `driven` really is verifiable only by the party that runs the checks, and the rule says so
  rather than implying otherwise.

  **Scope is two rules.** A *landed* fold is scoped by the revision it landed as
  (`--binds-from`, default `0.8.2.32`), so revisions predating the rule are out of scope by
  the rule rather than by a baseline. A *pending* fold is in scope whatever revision its
  header currently writes, because the binding line is the head of the spec and anything
  still to land lands past it — and two live core proposals name only the revision they
  *correct*, so scoping on the written number alone under-reports in the silent direction.

  Takes `--peer-root` and prints the roots it searched: the proposals for one corpus may be
  authored in the other, and a run resolving one root grades half the channel. A named root
  that does not exist is could-not-look, never a silent skip. Validated against the incident
  that motivated the rule in both directions before publishing a number.

## [0.8.1] — 2026-08-22

Seven new analyzers, a corpus-resolution fix that made the existing gates honest, and the
first release cut on this project's own version line.

**Versioning note.** `entity-system-arch-tools` tracks its own version from `0.8.1` onward.
It shares no release cadence with `entity-core-protocol`; the two lines are independent, and
matching third components between them are coincidence, not correspondence.

### Fixed

- **The gates could not reach any corpus, and did not say so.** The corpus root was derived
  from the tool's own location plus a path (`docs/architecture/v7.0-core-revision`) that
  exists in no post-split checkout, so `standards` scanned zero files and reported
  `0 error(s)` / exit 0, while `check` reported `style=fail` for a root that was absent.
  The corpus now resolves as `--corpus PATH` → `$SPEC_CORPUS` → the working directory, and
  the default scopes match the post-split layout (`specs/` at the corpus root) shared by
  `entity-core-protocol` and `entity-system-architecture`.
- **A gate that scans zero files no longer passes.** `standards` exits **2** (could not look)
  instead of 0, and `check` reports `could-not-look` distinctly from `fail` — a gate cannot
  report a result about a corpus it never opened.
- Findings print relative to the **corpus** root (`specs/extensions/X.md`) rather than to
  wherever the tool happens to be checked out.

### Added

- **`spec corpus` — a gate over test-vector artifacts** (`make corpus CORPUS=… [VENDOR=…]`).
  The other analyzers read prose; this one reads the `.diag` source and the `.cbor` build
  product implementations actually load. It exists because `test-vectors` sits in
  `exclude_dirs` for **every** prose scope (`core-specs`, `core-specs-strict`,
  `naming-surface`) — the corpus was not unlinted, it was *unreachable*, so a version-stamped
  directory name, a seven-week `SEEDS.md` gap, and a `.diag` carrying 58-byte Ed448 seeds
  beside a correct `.cbor` all sat outside the toolkit by construction. Rules:
  `corpus-version-stamp`, `corpus-name-mismatch`, `corpus-pair-incomplete`,
  `corpus-placeholder`, `corpus-fixture-width`, `corpus-pair-disagree`, plus `vendor-drift` /
  `vendor-ambiguous` / `vendor-unmatched` under `--vendor`. Declared fixture widths move from
  `agility-SEEDS.md` §2's prose into `[analyzer.corpus.fixture_widths]`, so what the gate
  enforces is the corpus's own declaration. Both checks the corpus's `SEEDS.md` already
  recorded as owed — *"worth a build-time assertion rather than a reader's diligence"* and
  *"if the two `.cbor` shas ever differ after this, that is the defect, and it is worth a
  check"* — are now the mechanism rather than a note. `--vendor` is read-only by design: a
  vendored copy lives in another team's tree, so drift there routes rather than being edited
  from here.
- `[scope.test-vector-corpus]` — the one scope that reaches into `test-vectors/`. The prose
  scopes still exclude it, and should: a `.diag` is not a spec and must not be graded as one.
- `tests/corpus_selftest.py` — 21 behavior invariants over synthetic fixtures built in a temp
  dir, including the shape that hid longest: a **correct `.cbor` beside a stale `.diag`**,
  where each member is individually plausible and only the comparison catches it.
- `--corpus PATH` on any invocation, `$SPEC_CORPUS`, and `CORPUS=` on every host-native gate
  target (previously only `check-podman` honoured a corpus).

### Notes

- `spec corpus` is **not** wired into `spec check`. `check` is the two prose gates and runs
  against every spec repo; only `entity-core-protocol` carries test-vectors, so folding it in
  would either make `check` report could-not-look on a prose repo or teach it to shrug at an
  absent scope. A gate that learns to shrug is the failure mode this toolkit was built
  against. It joins `check` when the corpus is de-versioned to one tree.
- `corpus` distinguishes **could-not-look** (corpus root absent → exit 2) from **not
  applicable** (root present, no `test-vectors/` → exit 0, stated explicitly). Collapsing
  those two is the same defect as collapsing could-not-look into fail.

## [0.8.0] — 2026-06-21

- Initial public research-preview release.
