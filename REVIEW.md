# Review priorities

Review SDK changes for public behavior and ownership of code in the package.

- For additions under `python/lightning_sdk/lightning_cloud/`, verify they come from the vendored Cloud package. A vendored header alone does not make SDK-owned code external; place SDK-owned authentication, CLI, and API logic elsewhere under `python/lightning_sdk/`.
- For edits to vendored files, check that the change is intentional, carries the `vendoring` label, and accounts for what the next vendoring update would overwrite.
- Keep generated Cloud API calls behind `lightning_sdk.api`, and check public Python APIs against the name-based conventions in `CONTRIBUTING.md`.

## Tests

- For a bug fix, look for a test that fails without the fix and passes with it.
- Prefer focused tests for the changed behavior. Check installed CLI entry points on the affected operating systems when startup or packaging changes.

Use `CONTRIBUTING.md` for development and PR requirements. Apply each check where it is relevant to the change.
