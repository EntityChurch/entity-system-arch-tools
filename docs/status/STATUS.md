# entity-system-arch-tools — status

_Updated: 2026-12-22 · this release: **0.11.0**_

## What this is

`spec`, a single stdlib-only Python 3.11+ CLI that reads, analyzes and gates an Entity specification corpus. One
functional core (`spec-tool/model.py`: a node tree, typed blocks, references and section attribution) parses each
specification once, and every subcommand reads that one model. It carries no corpus of its own: you point it at one
(`--corpus PATH`, `$SPEC_CORPUS`, or the working directory), so the tool and the specifications it checks are
versioned independently. It runs through `make` and `podman`, or directly under `python3`, with no third-party
dependencies.

**What this repository promises to keep** is the CLI: subcommand names and flags, the exit codes, the `--json`
payloads, the rule identifiers, and the `config.default.toml` and `.spec-baseline.json` schemas. A gate's verdict on
an unchanged corpus is part of that promise, so a new rule that fails a tree which passed before is a breaking change
even when no flag moved.

## This release: 0.11.0

**It contains changes that can break an existing caller**, each of the kind above: a gate that now fails a corpus it
passed. `CHANGELOG.md` lists them:

- `spec docket --gate` reports a deferral whose awaited cut has happened.
- `spec preflight` gates a changed application-tier draft with `spec admit`, and runs `spec pointers` from both
  corpus roots.
- `spec provenance` decides a wording-only commit through `spec hygiene` rather than warning on it; the old rule
  identifier is retired.

It adds `spec admit`, `spec hygiene` and `spec homed`, among others.

## Where it stands

There are **46 subcommands**: readers, which always exit 0, and gates. `spec --help` lists every one. **A gate exits
`0` when clean, `1` on violations, and `2` when it could not look** (no corpus, a bad root, a sibling repository it
needs and cannot reach). A `2` checked nothing and is never a pass. Several gates read two corpora, the extension
corpus and the core's; pass the root each asks for.

`make test` runs the analyzers' self-tests and a parity oracle (`make parity`), which compares the CLI's output
on a fixture corpus with frozen recorded output.

## Where to look

`README.md` (what it does and how to run it) · `spec-tool/README.md` (the toolkit in detail) · `CHANGELOG.md` (what
changed in each release, and what breaks) · `spec --help` (every subcommand).
