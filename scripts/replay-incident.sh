#!/bin/bash
# replay-incident.sh <commit>: run from a corpus repo root. Runs the existing gates at <commit>^ and <commit>
# in throwaway worktrees and prints what changed. Local only: nothing calls it. Uses TODAY's tools.
# CORE names the core corpus checkout (default: a sibling `entity-core-protocol`). The worktrees go under
# ${XDG_CACHE_HOME:-~/.cache}/scratch, never /tmp: on many Linux systems /tmp is RAM.
set -u
[ $# -eq 1 ] || { echo "usage: $0 <commit>" >&2; exit 2; }
ARCH=$(git rev-parse --show-toplevel) || exit 2
AT=$(cd "$(dirname "$0")/.." && pwd)/spec-tool/cli.py; CORE=${CORE:-$ARCH/../entity-core-protocol}
[ -d "$CORE" ] || { echo "could not look: core corpus not found at $CORE (set CORE=)" >&2; exit 2; }
c=$1; W=${XDG_CACHE_HOME:-$HOME/.cache}/scratch/replay-$c; rm -rf "$W"; mkdir -p "$W"
for side in parent commit; do
  ref=$c; [ $side = parent ] && ref=$c^
  git -C $ARCH worktree add -q --detach $W/$side $ref 2>/dev/null
done
files=$(git -C $ARCH show --name-only --format= $c | grep '^docs/proposals/active/.*\.md$')
for side in parent commit; do
  d=$W/$side; cd $d
  echo "--- $side ($(git rev-parse --short HEAD))"
  python3 $AT check >/dev/null 2>&1; echo "check: exit $?"
  python3 $AT standards --scope published-narrative >/dev/null 2>&1; echo "standards(published): exit $?"
  python3 $AT realize --gate >/dev/null 2>&1; echo "realize --gate: exit $?"
  G=""; [ -f glossary/GLOSSARY.md ] && G="--glossary glossary/GLOSSARY.md"
  for f in $files; do [ -f $f ] || continue
    python3 $AT coined $f --landed-root $CORE --landed-root . $G --owed 2>/dev/null | sort > $W/$side.$(basename $f).owed
  done
  [ -n "$G" ] && printf 'device\nown device\nown_device\nperson act\nthe person\n' | python3 $AT glossary $G --landed-root $CORE --landed-root . --classify - 2>/dev/null | sed 's/^/glossary: /'
done
for f in $files; do b=$(basename $f)
  [ -f $W/commit.$b.owed ] || continue
  new=$(comm -13 $W/parent.$b.owed $W/commit.$b.owed 2>/dev/null | tr '\n' ',' )
  echo "coined NEW in $b: ${new:-none}"
done
for side in parent commit; do git -C $ARCH worktree remove --force $W/$side; done
rm -rf "$W"   # the per-side .owed lists are intermediates; the report is stdout
