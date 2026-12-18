# Proposal

## Why

Two or more diverged KeePass files are being merged into the vault, and the owner does not yet know which credentials, existing or imported, are valid. Today nothing in the vault says whether a credential has been checked, and an identical match is absorbed silently without any effect. The single free-text source label also cannot describe an entry that comes from more than one place, and it is not filterable.

This change is the "service wide" part of the owner's tagging improvement request (the vault import front end). The "app wide" part (all of Itiano) is a separate backlog item: `.claude/deferred_tagging_improvements.md`.

## What Changes

- Add a review state to every credential: `pending` or `valid`. A data migration sets every current credential to pending once, so all of them show a pending-review icon and can be filtered, until they are confirmed.
- Credentials created by hand are valid. Credentials created by an import entry that matched nothing start pending, since nothing has confirmed them yet.
- Confirm by agreement: when an import entry matches an existing credential with the same password, the credential becomes valid at once and gains an origin record. Its data is never edited.
- A match with a different password keeps today's rule: a new candidate in a pending duplicate group. Choosing the winner makes it valid; "none is right" leaves every candidate pending. A credential that belongs to a pending group is not cleared by an identical entry.
- Record who validated and when: every time a credential becomes valid, save the user who did it and the timestamp on the credential, and show them on the detail page. For an import, the user is the one who ran it.
- Confirm by hand: a "Mark valid" action on the detail page and the list row, and in bulk on the existing multi-select. Each change is written to the changelog.
- Replace the "Source label" field on the import page with "Source Tag": a multiselect of the source tags created by earlier imports, where new ones can also be created. At least one is required.
- Store each source tag as a flat tag named `vault_import:<TAG>`. The system adds the prefix. Every credential an import creates gets all the selected source tags; existing credentials keep their tags.
- The credential form rejects tags that start with `vault_import:`, so source tags cannot be forged or removed by hand.
- Save import metadata on the import record: the source tag names, file name, file hash (already stored, unique per user and hash), file format, file size, number of entries, and how many were created, identical or sent to review. The file itself is never stored.
- Reject a file at upload, before parsing, when its hash was already imported by the user, with a message that names the earlier import.
- Update the import preview to show the source tags and how many entries will be created, confirm existing credentials, or go to review.
- Update the vault docs section, `.claude/feature_vault.md` and `docs/versions.md`.

Out of scope: any change to the `Tag` model, a shared tag model across apps (see `.claude/deferred_tagging_improvements.md`), tag changes in the tickets app, merging fields between candidates, editing a credential's data from an import, a "review all matches" mode, new import formats, changing which credentials count as a match, and an automatic "mark all that every file agrees on" action.

## Capabilities

### New Capabilities
- `vault-import-source-tags`: the Source Tag multiselect on import, the reserved `vault_import:` prefix, the tags an import applies, the credential form rule that blocks the prefix, the import metadata kept on the import record, and the already-uploaded file check.
- `vault-credential-review-state`: the pending and valid state of a credential, how it is set, how an import entry or a person clears it, its icon, filter and bulk action.

### Modified Capabilities
- `vault-import-origins`: the source label requirement becomes source tags (file name and hash unchanged, duplicate file rejected at upload), and an identical match now also clears the pending state.
- `vault-duplicate-review`: resolving a group sets the review state of its candidates.
- `vault-credentials`: the "KeePass import preview" requirement shows the source tags and the three outcomes.

## Impact

- Code: `vault/models.py` (`Credential.review_state`, `validated_by` and `validated_at`, new `ImportSource` fields), two migrations in `vault/migrations/`, `vault/origins.py` (state set and cleared on import), `vault/review.py` (winner becomes valid), `vault/views.py` and `vault/urls.py` (import, mark valid, list filter), `vault/forms.py` (reserved prefix), `vault/tags.py` (new), templates for import, preview, list, detail and docs.
- Data: three new fields on `Credential` (state, validator, timestamp) plus a data migration that sets every current credential to pending. This touches the whole `vault_credential` collection once: check its row count before running in production. New `ImportSource` fields have defaults.
- Security: no new secrets are handled. Source tag names are visible wherever the tagged credential is visible, like any other tag.
- Docs: `vault/templates/vault/docs.html`, `.claude/feature_vault.md`, `docs/versions.md`, and mockups `docs/mockup/mockup_vault_import_source_tags.html` and `docs/mockup/mockup_vault_pending_review_clear_options.html`.
