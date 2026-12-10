# Releasing Lightning SDK

Releases of the Python SDK (`lightning-sdk`), the TypeScript SDK
(`@lightningai/sdk`), the Go module and the `lightning` CLI are made only by
Lightning AI's maintainers, with this repository's Release workflow. It builds
every package from one commit, and publishes nothing until another maintainer
approves the release.

Don't create release tags or GitHub Releases by hand, and don't upload packages
to PyPI or npm directly. A release that doesn't come from the Release workflow
isn't an official Lightning SDK release.

## Versions

Releases use calendar versions, such as `2026.12.7`. A release candidate adds
`-rc.N`, such as `2026.12.7-rc.1`, and is published as a pre-release.
