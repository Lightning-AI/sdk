# Releasing Lightning SDK

Releases of the Python SDK (`lightning-sdk`), the TypeScript SDK
(`@lightningai/sdk`), the Go module and the `lightning` CLI are made only by
Lightning AI's internal release action. It tests a release before publishing it,
and a maintainer approves every release.

Don't create release tags or GitHub Releases by hand, and don't upload packages
to PyPI or npm directly. A release that doesn't come from the internal release
action isn't an official Lightning SDK release.

## Versions

Releases use calendar versions, such as `2026.12.7`. A release candidate adds
`-rc.N`, such as `2026.12.7-rc.1`, and is published as a pre-release.
