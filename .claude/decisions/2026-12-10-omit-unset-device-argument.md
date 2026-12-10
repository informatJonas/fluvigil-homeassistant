# Omit the "not set" argument instead of importing a sentinel

Decided by: worker session, 2026-12-10.

## Question
Home Assistant 2026.12 deprecates `homeassistant.helpers.typing.UNDEFINED` (removal in 2027.12) and
names `Undefined` as the replacement. How does the integration stop using the old name?

## Decision
`migration.py` passes `disabled_by` to `async_update_device` only when a disabled gauge has to stay
disabled, and imports no sentinel at all.

## Reasons
- `Undefined` does not exist before 2026.12, `hacs.json` promises 2026.8.0.
- Leaving the argument out takes the parameter default, which is the same sentinel on every version.

## Rejected
- `from homeassistant.helpers.typing import Undefined`: import error on 2026.8 to 2026.11.
- `try`/`except ImportError` over both names: more code for the same call.
- Raising the minimum version to 2026.12: forces an upgrade for a one-line change.
- A new test: both branches of the argument are already covered by `tests/homeassistant/test_migration.py`.
  The pinned test version (2026.11.3) does not warn, so the warning was checked by hand.

## Consequences and undo
No change in behaviour. Revert the commit.

## Verification
`pytest-homeassistant==2026.12.1`, `tests/homeassistant/test_migration.py` with `--log-cli-level=WARNING`:
the old code logs "The deprecated alias UNDEFINED was used from fluvigil", the new code does not.
`./run-tests.sh` passes on 2026.11.3 and 2026.12.1.

## Sources (read 2026-12-10)
- https://github.com/home-assistant/core/blob/2026.11.3/homeassistant/helpers/typing.py
- https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/helpers/typing.py
- `homeassistant/helpers/device_registry.py`, `async_update_device`, release 2026.11.3
