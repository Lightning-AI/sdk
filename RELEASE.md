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
   node_modules`, move `cli/dist-workspace.toml` to the root, and open a pull
   request into `release/generated` naming the grid commit. Keep the root
   `dist-workspace.toml` rather than grid's copy in `cli/`: it pins current
   runners and allows the hand edits to `release.yml`.
2. After internal integration testing, cut the release commit and its tag
   `v<version>`, such as `v2026.12.7-rc.1` (no leading zeros):

   ```bash
   .github/scripts/cut_release.sh v2026.12.7-rc.1
   ```

   It commits the version on top of `origin/release/generated` and tags that
   commit, pushing nothing. The commit is on no branch; the tag keeps it.
3. Check the commit it prints, then push the tag with the command it prints,
   `git push origin refs/tags/v<version>`. To start over instead, delete the
   local tag with `git tag -d`.

The release commit has the tag's version written into `cli/Cargo.toml`,
`cli/Cargo.lock` and `js/package.json`, and into every `.git_archival.txt`,
which setuptools-scm reads when there is no `.git`. So GitHub's "Source code"
archives of the tag build as the release, with no `.git`. On the branch,
`.git_archival.txt` holds `$Format` placeholders that `git archive` fills in
(`export-subst` in `.gitattributes`) with the commit and its date. They name no
tag, so an archive's contents never change for a commit, and setuptools-scm
builds an archive of any other commit as version `0.0`.

The tag push publishes:

- the CLI binaries and installers, and the GitHub Release, marked as a
  pre-release, by dist (`.github/workflows/release.yml`);
- `lightning-sdk` to PyPI as a pre-release (`2026.12.7rc1`), which pip installs
  only with `--pre` or an exact version;
- `@lightningai/sdk` to npm under the `next` dist-tag;
- the Go module as `go/v0.YYYYMMDD.0-rc.N`, a tag at the release commit.

Each workflow still writes the tag's version in its own checkout
(`.github/actions/stamp-cli-version`, and `npm version` before packing), which
does nothing on a release commit that already has it.

`lightning.ai/cli/install.sh` follows the latest full release, so install a
candidate's CLI from `lightning.ai/cli/<version>/install.sh`.
