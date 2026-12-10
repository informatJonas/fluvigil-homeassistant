# Reuse the API key for further gauges

Decided by: worker and lead session, on the operator's request of 2026-12-10 not to type the key again for each gauge.

## Decision
- With an existing entry the dialog reuses key and URL of the first entry, verifies them once and goes to the station search.
- The key form returns only when the stored key is rejected; unreachable or rate limited aborts with that reason.
- A replacement typed there is handed to the gauges that used the old key through `async_replace_api_key`, only if the server URL is unchanged.
- The release is 0.2.2, not 0.1.2 as first asked: 0.2.1 was already published.

## History
A first version was built on a `develop` that was behind the released `master` and duplicated the re-authentication that 0.2.0 already ships. It was replaced: `develop` was brought to the released state, and only the dialog change was added.

## Rejected
- Reading the key from the first entry at runtime: removing that entry would break the others.
- Options flow to switch accounts: not asked for; remove the entries and add them again.

## Consequences and undo
Entry data format is unchanged, so reverting the commit is enough.

## Also decided
- The issue is on GitHub in English: the repository lives there.
- The API rename of the station search parameter `q` to `query` is a separate issue; `q` remains valid.

## Sources (read 2026-12-10)
- https://contributors.home-assistant.io/core/integrations/config-flow/
- https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/
- `custom_components/fluvigil/reauth.py`, release v0.2.1
- Home Assistant source, `ConfigFlow._async_current_entries`
- Context7 was not available in the session.
