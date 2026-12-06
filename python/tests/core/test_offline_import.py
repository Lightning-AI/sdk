"""Imports and informational commands do not need the version-check network call."""

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("entrypoint", ["entrypoint", "legacy.entrypoint"])
def test_import_and_cli_information_commands_are_offline(tmp_path, entrypoint):
    script = f"""
import sys, types
pinned = types.ModuleType("lightning_sdk.__version__")
pinned.__version__ = "1.0.0"
sys.modules["lightning_sdk.__version__"] = pinned
import requests
calls = []
def forbid_network(*args, **kwargs):
    calls.append(args)
    raise AssertionError("Unexpected version-check request")
requests.get = forbid_network
import lightning_sdk
from click.testing import CliRunner
from lightning_sdk.cli.{entrypoint} import main_cli
for args in (["--help"], ["--version"], [next(iter(main_cli.commands)), "--help"]):
    result = CliRunner().invoke(main_cli, args)
    assert result.exit_code == 0, (args, result.output, result.exception)
assert not calls, calls
from lightning_sdk.helpers import VersionChecker
checks = []
VersionChecker.check_and_prompt_upgrade = lambda self, version: checks.append(version)
@main_cli.command("offline-regression-command")
def noop():
    return "done"
result = CliRunner().invoke(main_cli, ["offline-regression-command"])
assert result.exit_code == 0, (result.output, result.exception)
assert checks == ["1.0.0"], checks
"""
    env = {k: v for k, v in os.environ.items() if k != "LIGHTNING_DISABLE_VERSION_CHECK"}
    env["HOME"] = str(tmp_path)
    result = subprocess.run([sys.executable, "-c", script], env=env, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
