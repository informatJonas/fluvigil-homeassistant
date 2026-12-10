# One entry per API key, gauges as config subentries

Decided by: worker session, on the operator's request of 2026-12-10 (gauges sorted under the account), relayed by the lead session.

## Question
How are gauges grouped under their account?

## Decisions
- Config entry = one API key on one server; each gauge a subentry of type `gauge` (data: station id and name; subentry unique id: station id).
- Entry unique id: SHA-256 over a fixed prefix, the server URL and the key. `/me` offers no account id (`organizationId` is null for personal accounts). No random salt: the same key must give the same id. The key is a long random token and is stored in the entry anyway. The id changes when the key is replaced.
- Entry title `Fluvigil`, or `Fluvigil (host)` for another server. Never part of the key.
- One coordinator per gauge; the hourly key check is shared by the entry.
- Setup fails (and is retried) only if no gauge at all can be fetched; a single failing gauge is unavailable and the others run.
- The account dialog continues into the first gauge with `next_flow`, the documented way, instead of a second copy of the search steps.
- "Add integration" with a known key aborts and points to "Add gauge". "Add gauge" replaces the reuse of the stored key from 0.2.2.
- Reauthentication happens on the entry. A key that another entry already uses is refused.
- No reconfigure step for a gauge: nothing in it is editable.
- Adding a gauge with a rejected key starts reauthentication and aborts: a subentry flow has no reauthentication of its own and the search ignores a bad key.
- Minimum Home Assistant 2026.8.0 (`hacs.json`): the first release with `new_config_entry_id` and `async_get_device_by_identifier` in the device registry; checked in the PyPI wheels of 2026.7.0 and 2026.8.0. The tests run on 2026.11.3 only.
- Version 0.3.0. Not released and not promoted to `master` until the operator has tested it.

## Rejected
- Support from 2025.3 (first subentries): needs a second device-moving path with parameters deprecated since 2026.8, which could not be tested here. Older installations stay on 0.2.2.
- One coordinator for all gauges of an entry: one failing gauge would fail all of them.
- The key in clear or truncated as id.

## Consequences and undo
Breaking: 0.2 cannot read version 2 entries. Undo for a user: restore the backup. Undo in the repository: revert the merge.

## Sources (read 2026-12-10)
- https://contributors.home-assistant.io/core/integrations/subentries/
- https://contributors.home-assistant.io/core/integrations/config-flow/
- https://contributors.home-assistant.io/core/integrations/config-entries/
- https://contributors.home-assistant.io/blog/2025/02/16/config-subentries/
- https://contributors.home-assistant.io/blog/2026/07/21/device-registry-single-config-entry/
- Home Assistant 2026.11.3 source: `config_entries.py`, `helpers/device_registry.py`, `helpers/entity_registry.py`
- PyPI wheels `homeassistant` 2026.7.0 and 2026.8.0
- Context7 was not queried; the official developer pages and the source were read instead.
