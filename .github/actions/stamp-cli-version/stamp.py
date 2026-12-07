"""Write the release tag's version into the CLI crate in this checkout.

The crate's version appears in cli/Cargo.toml, in cli/Cargo.lock's entry for
the crate, and in the user agent in cli/src/runtime/telemetry.rs. Each must
hold the current version exactly once, or the stamp fails rather than release
a binary that reports two versions.
"""

import os
import re
import sys
from pathlib import Path

SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?")


def main() -> int:
    tag = os.environ.get("TAG", "")
    if os.environ.get("REF_TYPE") != "tag" or not tag.startswith("v"):
        print(f"Not a v* tag ({tag!r}); the CLI keeps its committed version.")
        return 0
    version = tag[1:]
    if not SEMVER.fullmatch(version):
        print(f"::error::{tag} is not v followed by a semantic version, such as v2026.12.7-rc.1.")
        return 1

    cargo = Path("cli/Cargo.toml")
    package = re.search(r'^\[package\]\n(?:[^\[].*\n)*?version = "([^"]+)"$', cargo.read_text(), re.M)
    if package is None:
        print("::error::cli/Cargo.toml has no [package] version.")
        return 1
    current = package.group(1)
    if current == version:
        print(f"The CLI is already at {version}.")
        return 0

    edits = {
        cargo: (f'name = "lightning-cli"\nversion = "{current}"', f'name = "lightning-cli"\nversion = "{version}"'),
        Path("cli/Cargo.lock"): (f'name = "lightning-cli"\nversion = "{current}"', f'name = "lightning-cli"\nversion = "{version}"'),
        Path("cli/src/runtime/telemetry.rs"): (f'"lightning-cli/{current} ', f'"lightning-cli/{version} '),
    }
    for path, (old, new) in edits.items():
        text = path.read_text()
        if text.count(old) != 1:
            print(f"::error::{path} should hold {old!r} once, found {text.count(old)}.")
            return 1
        path.write_text(text.replace(old, new))
    print(f"Stamped the CLI {current} -> {version}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
