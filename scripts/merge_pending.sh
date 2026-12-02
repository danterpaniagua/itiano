#!/usr/bin/env bash
# merge_pending.sh: merge v6.2.2 .. v6.3.1 into main, resolving only the known version-bookkeeping conflicts.
# Run from anywhere; it does not push. Edit BRANCHES to change what gets merged.
set -euo pipefail
cd "$(dirname "$0")/.."

BRANCHES=(v6.2.2 v6.2.3 v6.2.4 v6.3.0 v6.3.1)

[ "$(git branch --show-current)" = "main" ] || { echo "Not on main"; exit 1; }
# untracked files (this script itself) do not count as dirty
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "Working tree not clean"; exit 1; }
for b in "${BRANCHES[@]}"; do
  git rev-parse --verify -q "$b" >/dev/null || { echo "Missing branch $b"; exit 1; }
done

resolve_versions_md() {   # keep every row from both sides, drop duplicates
  sed -i -e '/^<<<<<<< /d' -e '/^=======$/d' -e '/^>>>>>>> /d' docs/versions.md
  awk '!seen[$0]++' docs/versions.md > docs/versions.md.tmp && mv docs/versions.md.tmp docs/versions.md
  git add docs/versions.md
}

for b in "${BRANCHES[@]}"; do
  echo "=== merging $b"
  if git merge --no-ff -m "Merge $b" "$b"; then
    continue
  fi
  # conflicts: auto-resolve only VERSION (keep main's, the highest) and docs/versions.md
  conflicted=$(git diff --name-only --diff-filter=U)
  for f in $conflicted; do
    case "$f" in
      VERSION)          git checkout --ours VERSION && git add VERSION ;;
      docs/versions.md) resolve_versions_md ;;
      *) echo "Unexpected conflict in $f; resolve it by hand, then: git commit --no-edit"; exit 1 ;;
    esac
  done
  git commit --no-edit
done

# sort the v6.x table rows by version so the order reads 6.0.0, 6.1.0, ... 6.4.0
python3 - <<'EOF'
import re
p = "docs/versions.md"
lines = open(p).read().split("\n")
start = next(i for i, l in enumerate(lines) if l.startswith("## v6.x"))
head = start + 3                       # section title, blank, header row, separator
rows = [l for l in lines[head:] if l.startswith("| v6.")]
rest = [l for l in lines[head:] if not l.startswith("| v6.")]
key = lambda l: tuple(int(x) for x in re.match(r"\| v(\d+)\.(\d+)\.(\d+)", l).groups())
open(p, "w").write("\n".join(lines[:head] + sorted(rows, key=key) + rest))
EOF
if ! git diff --quiet docs/versions.md; then
  git add docs/versions.md
  git commit -m "docs: ordena el indice de versiones v6.x"
fi

echo "VERSION is now: $(cat VERSION)"
git log --oneline -8
echo "Done. Next: run the full test suite on main, then push yourself."
