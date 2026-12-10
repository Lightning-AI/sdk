<div align="center">

# Lightning SDK

**Build, automate, and deploy on Lightning AI from Python, TypeScript, Go, and the command line.**

______________________________________________________________________

<p align="center">
  <a href="#quick-start">Quick start</a> •
  <a href="#packages">Packages</a> •
  <a href="#agent-skills">Agent skills</a> •
  <a href="https://lightning.ai/docs/platform/developers/reference">Reference</a>
</p>

[![PyPI](https://img.shields.io/pypi/v/lightning-sdk.svg)](https://pypi.org/project/lightning-sdk/)
[![npm](https://img.shields.io/npm/v/@lightningai/sdk.svg)](https://www.npmjs.com/package/@lightningai/sdk)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

</div>

# Why Lightning SDK?

Lightning SDK is the programmatic interface to [Lightning AI](https://lightning.ai).
Use it when scripts, notebooks, services, or CI jobs need to create compute, run
work, inspect state, stream logs, move files, or clean up resources without
clicking through the UI.

The Python, TypeScript, and Go SDKs and the `lightning` CLI cover the same
platform: Studios, Jobs, Deployments, Sandboxes, teamspaces, secrets, and more.
They are generated from one definition of the Lightning AI API, so a call is
named and behaves the same way in each of them.

# Quick start

Install the CLI and sign in once. The SDKs use the same login:

```bash
curl -LsSf https://lightning.ai/cli/install.sh | sh
lightning login
```

Then install the SDK for your language:

```bash
pip install lightning-sdk
npm install @lightningai/sdk
go get github.com/lightning-ai/sdk/go
```

Start a Studio, run a command on it, and stop it:

```python
from lightning_sdk import Machine, Studio

studio = Studio.create("my-studio", teamspace="owner/teamspace")
studio.start(Machine.CPU)
print(studio.run("python --version"))
studio.stop()
```

The same from the command line:

```bash
lightning studio start my-studio --create --machine CPU
lightning studio run my-studio 'python --version'
lightning studio stop my-studio
```

Each package's README has examples in its own language, and the
[reference](https://lightning.ai/docs/platform/developers/reference) describes
every class, method, and command.

# Packages

| Package        | Path                 | Install                                                  |
| -------------- | -------------------- | -------------------------------------------------------- |
| Python SDK     | [`python/`](python/) | `pip install lightning-sdk`                              |
| TypeScript SDK | [`js/`](js/)         | `npm install @lightningai/sdk`                           |
| Go SDK         | [`go/`](go/)         | `go get github.com/lightning-ai/sdk/go`                  |
| CLI            | [`cli/`](cli/)       | `curl -LsSf https://lightning.ai/cli/install.sh \| sh`   |

# Agent skills

Lightning AI distributes [official skills](https://github.com/Lightning-AI/skills)
to help coding agents use the platform. Install them with `npx skills`:

```bash
npx skills add Lightning-AI/skills
```

# Contributing

The code in `python/`, `go/`, `js/`, and `cli/` is generated, so pull requests
that edit it directly can't be merged as they are. Please
[open an issue](https://github.com/Lightning-AI/sdk/issues) for a bug or a
feature request, and we'll make the change where the code is generated.

# License

Apache-2.0. See [`LICENSE`](LICENSE). Releases are described in
[`RELEASE.md`](RELEASE.md).
