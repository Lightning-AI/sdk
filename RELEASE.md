# Releasing Lightning SDK

Lightning SDK releases are published automatically from GitHub Releases.

## Before tagging

Every release candidate must undergo automated internal integration testing
before a release tag is created. Do not create or push the tag until that
testing has completed successfully.

## Tag format

Tags use calendar versions with a `v` prefix:

- The first release on a given day is `vYYYY.MM.DD`.
- The second release that day is `vYYYY.MM.DD.post0`.
- Further releases increment the suffix sequentially: `.post1`, `.post2`, and
  so on.

## Publish the release

After automated internal integration testing succeeds:

1. Create the release tag.
1. Create and publish a GitHub Release for that tag.
1. Monitor the GitHub Actions runs until the publishing workflows complete.

Publishing the GitHub Release triggers the existing automation:

- [`.github/workflows/release.yaml`](.github/workflows/release.yaml) builds the
  Python distribution and publishes `lightning-sdk` to PyPI.
- [`.github/workflows/release-npm.yaml`](.github/workflows/release-npm.yaml)
  builds the TypeScript distribution and publishes `@lightningai/sdk` to npm.
- [`.github/workflows/release-go.yaml`](.github/workflows/release-go.yaml) tags
  the Go module in `go/` as `go/v0.YYYYMMDD.N` at the same commit, so `go get`
  can install the release. `vYYYY.MM.DD` becomes patch 0 and `.postN` becomes
  patch N+1; see
  [`.github/scripts/go_release_tag.py`](.github/scripts/go_release_tag.py).

The GitHub Release is the publishing mechanism; normal releases do not require
manual uploads to PyPI or npm, or manual Go tags.

## Release candidates of the generated SDK (`release/generated`)

`release/generated` holds the SDKs and CLI generated in
[gridai/grid](https://github.com/gridai/grid) (`sdk/generated`), copied in over
`python/`, `go/` and `js/`, with the CLI crate in `cli/`. It only publishes
release candidates; `main` keeps the handwritten SDK and its releases.

1. Vendor: copy grid's `sdk/generated/{python,go,typescript,rust-cli}` to
   `python/`, `go/`, `js/` and `cli/` with `rsync -a --delete --exclude
   node_modules`, excluding grid's `dist-workspace.toml` from `cli/`, and open a
   pull request into `release/generated` naming the grid commit. The root
   `dist-workspace.toml` stays: it pins current runners, makes releases start
   from "Run workflow" and allows the hand edits to `release.yml`.
2. After internal integration testing, run the **Release** workflow
   (`release.yml`) from the Actions tab on `release/generated`, with the tag to
   create, such as `v2026.12.7-rc.3` (the version with no leading zeros). The
   tag `dry-run` builds everything as `0.0.0-dev` and pushes and publishes
   nothing, which checks a change to the builds.

The run starts with the release commit (`.github/scripts/release_commit.sh`):
one commit on top of the dispatched `release/generated` head with the tag's
version written into `cli/Cargo.toml`, `cli/Cargo.lock` and `js/package.json`,
and into every `.git_archival.txt`, which setuptools-scm reads when there is no
`.git`. The commit goes on no branch. Every job builds from it, passed between
jobs as a git bundle (`.github/actions/checkout-release-commit`): the CLI for
every target, the Python wheel and the npm tarball
(`.github/workflows/build-packages.yml`). Then four jobs wait for one approval of
the `release` environment:

- `host`: pushes the tag to the release commit, then creates the GitHub
  Release, marked as a pre-release for a candidate, with every build attached;
- `publish-pypi`: `lightning-sdk` to PyPI, as a pre-release for a candidate;
- `publish-npm`: `@lightningai/sdk` to npm, under `next` for a candidate;
- `push-go-tag`: the Go module as `go/v0.YYYYMMDD.0-rc.N`, at the same commit.

Nothing is visible before the approval, not even the tags, so a rejected run
leaves nothing behind and `lightning.ai/cli/install.sh` never sees a release
without its assets. The run fails before building if either tag already exists.
PyPI's and npm's trusted publishers name `release.yml` and the `release`
environment.

Because the tag is on the release commit, GitHub's "Source code" archives of the
tag carry the versions and build as the release with no `.git`. On the branch,
`.git_archival.txt` holds `$Format` placeholders that `git archive` fills in
(`export-subst` in `.gitattributes`) with the commit and its date. They name no
tag, so an archive's contents never change for a commit, and setuptools-scm
builds an archive of any other commit as version `0.0`.

`release.yml` is dist's generated workflow with hand edits, marked
`Hand edit`: the release commit in `plan` and its checkout in each build, the
tag push and the `release` environment on `host`, and the three publish jobs
(`allow-dirty = ["ci"]` in `dist-workspace.toml`). Re-running `dist generate`
drops them; apply them again.

`lightning.ai/cli/install.sh` follows the latest full release, so install a
candidate's CLI from `lightning.ai/cli/<version>/install.sh`.
