# Proposal

## Why

Two or more diverged KeePass files are being merged into the vault, and the owner cannot yet tell which version of a credential is valid. Today an incoming entry that matches an existing credential with the same password is absorbed silently as an origin record, so it never reaches review, and the import cannot be told to put everything in front of a person. The single free-text source label also cannot describe an entry that comes from more than one place, and it is not filterable.

This change is the "service wide" part of the owner's tagging improvement request (the vault import front end). The "app wide" part (all of Itiano) is a separate backlog item: `.claude/deferred_tagging_improvements.md`.

## What Changes

- Add a "Review all matches" switch to the KeePass import. When on, every entry that matches an existing credential (UUID first, then name + username + URL) becomes a new candidate in a pending duplicate group together with the existing credential, even if the password is the same. Review shows "same" or "different" as today, and the winner is chosen as today.
- The switch is on by default. When off, the current rules apply (identical entries only gain an origin record).
- Existing credentials are never edited by an import. Entries with no match are still created as new credentials, and decisions already made in a resolved group are still remembered.
- Replace the "Source label" field on the import page with "Source Tag": a multiselect of the source tags created by earlier imports, where new ones can also be created. At least one is required.
- Store each source tag as a flat tag named `vault_import:<TAG>`. The system adds the prefix, so users select and type the name without it. Every credential an import creates gets all the selected source tags.
- The credential form rejects tags that start with `vault_import:`, so source tags cannot be forged or removed by hand.
- The source file name and file hash are already stored per import (unique per user and hash). They stay as they are, and the preview and Migration tab keep showing them.
- Update the import preview to show how many entries will go to review, and which source tags will be applied.
- Update the vault docs section, `.claude/feature_vault.md` and `docs/versions.md`.

Out of scope: any change to the `Tag` model or a migration, a shared tag model across apps (see `.claude/deferred_tagging_improvements.md`), tag changes in the tickets app, merging fields between candidates, editing existing credentials from an import, new import formats, and changing which credentials count as a match.

## Capabilities

### New Capabilities
- `vault-import-source-tags`: the Source Tag multiselect on import, the reserved `vault_import:` prefix, what tags an import applies, and the credential form rule that blocks the prefix.

### Modified Capabilities
- `vault-import-origins`: the source label requirement becomes source tags (file name and hash unchanged), and the "Nothing skipped silently" requirement gains the review-all-matches mode.
- `vault-duplicate-review`: a group can hold candidates with the same password, and remembered decisions still apply.
- `vault-credentials`: the "KeePass import preview" requirement shows the review count and the source tags, and the tag input rejects the reserved prefix.

Dependency: `vault-import-origins` and `vault-duplicate-review` are created by change `v6-5-0`, which is implemented but not archived. `v6-5-0` must be archived (or its specs synced) before this change's modified deltas can be archived.

## Impact

- Code: `vault/origins.py` (`classify` and `apply_entry` get the review-all mode), `vault/views.py` (`import_credentials`, `import_confirm`), `vault/forms.py` (reserved prefix check in tag input), `vault/templates/vault/import_form.html`, `import_preview.html`, and a small tag helper for the prefix.
- Data: no migration. Source tags are rows in the existing `Tag` collection. `ImportSource.label` is kept as a column and is filled with the selected tag names, so the Migration tab and review screen keep working.
- Security: no new secrets are handled. Source tag names are visible wherever the tagged credential is visible, like any other tag.
- Docs: `vault/templates/vault/docs.html`, `.claude/feature_vault.md`, `docs/versions.md`, and an ASCII preview of the import page and preview step, to be approved before any template change.
