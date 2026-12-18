# Proposal

## Why

Four people each keep a diverged copy of the same KeePass database and need to merge them into the vault. Today's import cannot do that: it matches only on name, silently skips every match (so a coworker's changed password or URL is lost without notice), and keeps no record of where an entry came from. The vault also gives no visual cue for credential type, and moving credentials between containers works only one at a time through the edit form.

## What Changes

- Show a distinct icon per credential type (password, SSH key, certificate, API key, secret) in the list, cards and detail page.
- Add multi-select to the vault list with a bulk "Move to..." action (mobile and desktop) and drag and drop onto the sidebar containers (desktop only). The destination may not be the credentials' current container, credentials the user cannot edit are skipped and reported, and moving never touches origin metadata.
- Extend KeePass import: a required source label (defaults to the file name), a hash of the uploaded file, KeePass entry UUID, group path and timestamps captured per entry, and a preview that shows how each entry matched (same UUID, or name + username + URL) and what will happen to it. Nothing is skipped silently any more.
- Persist one origin record per imported entry (all sources, including identical and rejected ones), holding non-secret KeePass metadata and a keyed fingerprint of the password. No plaintext secrets and no fingerprints are ever shown.
- Add a vault-wide duplicate review screen. Candidates in a group are shown side by side with a same/different password indicator. The user either picks the right version (the others are soft-deleted with a changelog entry and their origin records move to the winner) or marks "none is right" (all kept, group flagged with an icon). Pending groups show their own icon. Resolutions are remembered so importing the same source again does not bring a rejected version back.
- Add a Migration tab on the credential detail page, shown only for credentials that have origin records: source, file name, metadata, a check on the selected version and a cross on each rejected one (all crosses when none is right), no mark while pending.
- Score every password credential with zxcvbn (0 to 4) on the server before it is stored, on create, on edit when a new password is typed, and on import. Only the integer score is stored, never anything derived from the password beyond that. A badge shows it in the list and on the detail page, a live meter shows a hint under the password field, and the list can be filtered by score.
- Add a configurable password policy for staff in the vault settings (defaults: 8 characters, 1 uppercase, 1 number, 1 special character) and a renewal period in days. The policy is warn-only: a password below it is still saved, flagged, and given a renewal deadline; once the deadline passes the credential is shown in red.
- Add a "Rescore my credentials" action so each user can score credentials created before this feature, or re-check them after staff change the policy, by decrypting their own secrets on the server in memory.
- Small vault list fixes found while testing: the copy-credential click did nothing (ObjectId unquoted in the click handler), plus copy buttons for username and URL, a grip handle as the only draggable part of a row so text stays selectable, a sticky container sidebar on desktop, and "New" creating the credential in the folder being viewed.
- Add the new screens to the vault docs section, update `.claude/feature_vault.md` and add the version to `docs/versions.md`.

Out of scope: CSV or other import formats, importing non-password entry types from KeePass, KeePass attachments and protected custom fields, drag and drop on touch devices, un-deleting a rejected version from the UI, auto-resolving differing duplicates, blocking a weak password, rescoring other users' credentials or an automatic rescore when the policy changes, scoring SSH keys and certificates, and any change to the encryption model.

## Capabilities

### New Capabilities
- `vault-import-origins`: source label, file hash and per-entry origin records created by KeePass import, plus the matching rules that classify each incoming entry as new, identical or differing.
- `vault-duplicate-review`: duplicate groups, the review screen, winner or "none is right" resolution, soft delete of losers, and remembered resolutions across re-imports.
- `password-strength-policy`: the zxcvbn score computed before storing, the staff-configurable policy and renewal period, the warn-only flag and deadline, the red state once the deadline has passed, and rescoring a user's own credentials on demand.

### Modified Capabilities
- `vault-credentials`: type icons in list and detail; bulk move with drag and drop (grip handle only); Migration tab on the detail page; copy buttons for username, credential and URL; sticky sidebar; New credential in the current folder; score badge, live meter and score filter; the "List filtering" requirement gains a score filter; the "KeePass import preview" requirement changes (source label required, duplicates are no longer skipped silently).

## Impact

- Code: `vault/models.py` (new `ImportSource` and `CredentialOrigin` models, a duplicate group marker on `Credential`), `vault/importer.py` (UUID, group path, timestamps, non-protected metadata), `vault/views.py` and `vault/urls.py` (import changes, bulk move endpoint, duplicate review views), `vault/crypto.py` (keyed fingerprint helper), `vault/templates/vault/` (list, detail, import forms, new review template, docs).
- Data: new MongoDB collections plus one nullable field on `Credential`; no rewrite of existing rows. Credentials imported before this change have no origin records and show no Migration tab.
- Code (score and policy): new `vault/policy.py`, `Credential` fields for score, below-policy flag and renewal date, `CredentialForm` and `_create_credential` compute them, a staff settings view in `settings_hub`, `zxcvbn` in `requirements.txt` (image rebuild needed).
- Data (score and policy): three more fields on `Credential` (nullable score, boolean flag, nullable renewal date); existing credentials stay unscored.
- Security: the fingerprint key derives from `SECRET_KEY`. Bulk move reuses the existing re-encryption on boundary change, so no new key handling.
- Docs: `vault/templates/vault/docs.html`, `.claude/feature_vault.md`, `docs/versions.md`, and the mockups `docs/mockup/mockup_vault_dedup_migration.html`, `docs/mockup/mockup_vault_list_copy_buttons.html` and `docs/mockup/mockup_vault_password_score.html`.
