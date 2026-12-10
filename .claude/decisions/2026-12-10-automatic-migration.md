# Existing entries are merged automatically

Decided by: worker session.

## Question
Is a safe automatic merge across config entries possible, or does the user have to be guided with a repair issue?

## Decision
Automatic, in `async_setup`, the pattern Home Assistant core uses for the same change (`anthropic`, `openai_conversation`): add the subentry to the first enabled entry of a key, move entities first and then the device to it, remove the emptied entry. Not in `async_migrate_entry`, which runs per entry and too late for a merge.
- Entities and devices are moved, never recreated: ids, unique ids, identifiers, names and areas stay.
- A disabled gauge merged into an enabled entry stays disabled (device disabled by the user).
- A rerun after an interruption reuses an existing subentry and entry.

## Rejected
Repair issue asking the user to remove and add gauges: loses entity customisations and device ids.

## Consequences
Per-entry system options of merged entries are lost. A failure leaves unconverted entries that do not load; restore the backup.

## Verification
- `tests/homeassistant/test_migration.py`.
- Real Home Assistant 2026.11.3 instance against a local stand-in service: three gauges set up with the code of tag v0.2.2, then upgraded. Entity ids, unique ids, registry ids, device ids, names and values identical in three upgrades and three further restarts.
- One earlier run showed new registry and device ids. The 0.2.2 instance had been stopped seconds after setup. Most likely Home Assistant had stored the entries but not yet its delayed registries, so the upgrade registered the sensors anew: their creation time was that of the upgrade start and nothing was listed as deleted. A control restart of 0.2.2 after waiting, and all later upgrades, were identical.

## Sources (read 2026-12-10)
- Home Assistant 2026.11.3 source: `components/anthropic/__init__.py`
- https://contributors.home-assistant.io/blog/2026/07/21/device-registry-single-config-entry/
