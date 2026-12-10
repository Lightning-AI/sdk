#!/usr/bin/env bash
# Makes the release commit for a tag on top of this checkout's HEAD, with the
# tag's version written into every package, so the tag's source archives
# (GitHub's "Source code" downloads and `git archive`) carry it:
#
# - cli/Cargo.toml and cli/Cargo.lock, by stamp_cli_version.py;
# - js/package.json, by `npm version`;
# - each .git_archival.txt, written out in full for setuptools-scm, which reads
#   the root one when there is no .git. Its node is the parent commit, as a
#   commit can't name itself, and describe-name is the tag.
#
# The Go module needs no edit: Go takes its version from the go/v… tag at the
# same commit.
#
# The Release workflow (release.yml) runs this in its plan job, builds every
# package from the commit, and pushes the tags to it only after the release
# environment's approval. The commit is on no branch: the tag keeps it.
#
# Usage: release_commit.sh <tag>, such as release_commit.sh v2026.12.9-rc.4.
set -euo pipefail

tag="${1:?usage: release_commit.sh <tag>}"
cd "$(git rev-parse --show-toplevel)"

parent="$(git rev-parse HEAD)"
parent_date="$(git log -1 --format=%cI HEAD)"
if [ ! -f .git_archival.txt ]; then
  echo "error: there is no .git_archival.txt." >&2
  exit 1
fi

python3 .github/scripts/stamp_cli_version.py "$tag"
(cd js && npm version "${tag#v}" --no-git-tag-version --allow-same-version --ignore-scripts >/dev/null)
git ls-files -z -- .git_archival.txt '*/.git_archival.txt' |
  while IFS= read -r -d '' file; do
    printf 'node: %s\nnode-date: %s\ndescribe-name: %s\n' "$parent" "$parent_date" "$tag" > "$file"
  done

git commit --quiet --all --message "Release $tag"
git show --stat --format='Release commit %H, on top of %P:' HEAD
