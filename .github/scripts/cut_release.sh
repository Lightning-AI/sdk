#!/usr/bin/env bash
# Makes the release commit for a tag and tags it, pushing nothing. Pushing the
# tag starts the release (RELEASE.md).
#
# The release commit sits on top of origin/release/generated and is on no
# branch: the tag is what keeps it. It writes the tag's version into every
# package, so the tag's source archives (GitHub's "Source code" downloads and
# `git archive`) carry it:
#
# - cli/Cargo.toml and cli/Cargo.lock, by .github/actions/stamp-cli-version;
# - js/package.json, by `npm version`;
# - each .git_archival.txt, written out in full for setuptools-scm, which reads
#   the root one when there is no .git. Its node is the parent commit, as a
#   commit can't name itself, and describe-name is the tag.
#
# The Go module needs no edit: Go takes its version from the go/v… tag, which
# release-go.yaml creates at the same commit.
#
# Usage: cut_release.sh <tag> [<base>], such as cut_release.sh v2026.12.9-rc.4.
# <base> defaults to origin/release/generated.
set -euo pipefail

tag="${1:?usage: cut_release.sh <tag> [<base>]}"
base="${2:-origin/release/generated}"
case "$tag" in
  v*) ;;
  *) echo "error: $tag is not a v<version> tag, such as v2026.12.9-rc.4." >&2; exit 1 ;;
esac
command -v npm >/dev/null || { echo "error: npm is needed to write js/package.json." >&2; exit 1; }

cd "$(git rev-parse --show-toplevel)"
git fetch --quiet origin
if git rev-parse -q --verify "refs/tags/$tag" >/dev/null || [ -n "$(git ls-remote --tags origin "refs/tags/$tag")" ]; then
  echo "error: the tag $tag already exists." >&2
  exit 1
fi

# Work in a throwaway worktree, so this checkout is left as it is.
work="$(mktemp -d)"
git worktree add --quiet --detach "$work" "$base"
trap 'git worktree remove --force "$work"' EXIT
cd "$work"

parent="$(git rev-parse HEAD)"
parent_date="$(git log -1 --format=%cI HEAD)"
if [ ! -f .git_archival.txt ]; then
  echo "error: $base has no .git_archival.txt." >&2
  exit 1
fi

REF_TYPE=tag TAG="$tag" python3 .github/actions/stamp-cli-version/stamp.py
(cd js && npm version "${tag#v}" --no-git-tag-version --allow-same-version --ignore-scripts >/dev/null)
git ls-files -z -- .git_archival.txt '*/.git_archival.txt' |
  while IFS= read -r -d '' file; do
    printf 'node: %s\nnode-date: %s\ndescribe-name: %s\n' "$parent" "$parent_date" "$tag" > "$file"
  done

git commit --quiet --all --message "Release $tag"
git tag "$tag" HEAD
commit="$(git rev-parse HEAD)"

cat <<EOF

Tagged $tag at $commit, on top of $base ($parent):
$(git show --stat --format= HEAD)

Pushing the tag starts the release:

  git push origin refs/tags/$tag

To discard it instead: git tag -d $tag
EOF
