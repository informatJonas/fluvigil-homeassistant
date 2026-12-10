# Reuse the API key for further gauges

Decided by: worker session, on the operator's request of 2026-12-10 not to type the key again for each gauge.

## Decision
- With an existing entry the dialog reuses key and URL of the first entry, verifies them once and goes to the station search.
- The key form returns only when the stored key is rejected; unreachable or rate limited aborts with that reason.
- Each entry keeps its own copy of the key. A replaced key (reauth or the rejected-key form) is written to all entries on the same URL that held the old key, and they reload.
- `async_step_reauth` is added: without it a stored, revoked key could not be replaced at all.

## Rejected
- Reading the key from the first entry at runtime: removing that entry would break the others, and it needs a migration.
- Updating every entry regardless of its key: would overwrite a second account.
- Options flow to switch accounts: not asked for; remove the entries and add them again.
- One account entry with gauges as subentries: needs a migration and a newer minimum version than hacs.json declares.

## Consequences and undo
Entry data format is unchanged, so reverting the commit is enough.

## Also decided
- The issue is on GitHub in English: the repository lives there, not on Forgejo.
- The API rename of the station search parameter `q` to `query` is a separate issue; `q` remains valid.

## Sources (read 2026-12-10)
- https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/
- https://contributors.home-assistant.io/core/integrations/config-flow/
- Home Assistant 2026.10.4 source, `homeassistant/config_entries.py`: `_async_current_entries`, `_abort_reauth_flows` (a reload closes sibling reauth flows)
- Context7 was not available in the session.
