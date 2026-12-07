#!/usr/bin/env bash
# Builds source.tar.gz for a release tag from this checkout, with the tag's
# version written in, unlike `git archive`, which only has the committed
# placeholders. Writes source.tar.gz and source.tar.gz.sha256 to the given
# output directory.
#
# - cli/Cargo.toml and cli/Cargo.lock: stamped by .github/actions/stamp-cli-version.
# - js/package.json: the version written with `npm version`.
# - Python: a .git_archival.txt naming the tag at the root, which setuptools-scm
#   reads when there is no .git, so a build from the tarball gets the version.
#
# Go reads its version from build info, which a tarball can't carry, so a Go
# build from it reports 0.0.0-dev.
#
# Usage: source_tarball.sh <tag> <output dir>
set -euo pipefail

tag="$1"
out="$2"
version="${tag#v}"
root="$(git rev-parse --show-toplevel)"
cd "$root"

REF_TYPE=tag TAG="$tag" python3 .github/actions/stamp-cli-version/stamp.py
(cd js && npm version "$version" --no-git-tag-version --allow-same-version >/dev/null)
printf 'node: %s\nnode-date: %s\ndescribe-name: %s\n' \
  "$(git rev-parse HEAD)" "$(git log -1 --format=%cI HEAD)" "$tag" > .git_archival.txt

mkdir -p "$out"
{ git ls-files; echo .git_archival.txt; } | sort -u | python3 -c '
import sys, tarfile
out, prefix = sys.argv[1], sys.argv[2]
with tarfile.open(out, "w:gz") as tar:
    for path in sys.stdin.read().split("\n"):
        if path:
            tar.add(path, arcname=f"{prefix}/{path}", recursive=False)
' "$out/source.tar.gz" "sdk-${version}"
(cd "$out" && python3 -c '
import hashlib, sys
digest = hashlib.sha256(open("source.tar.gz", "rb").read()).hexdigest()
open("source.tar.gz.sha256", "w").write(f"{digest}  source.tar.gz\n")
')
echo "Built $out/source.tar.gz for $version"
