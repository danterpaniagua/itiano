# Tasks

Tests are written with each group and run when the user asks (inside Docker, per `.claude/commands/local-dev.md`).

## 1. Model and migration

- [x] 1.1 Add `CredentialTwoFactor` (credential FK with `PROTECT`, name, description, encrypted value, created_at) with one migration; verify `makemigrations --check` is clean and the migration only creates the collection.

## 2. Form, encryption and re-encryption

- [x] 2.1 Add the inline formset to the credential form for password credentials only (name required, description optional, value never re-rendered, remove flag, at most 10, blank value keeps the stored one), encrypting values with `encrypt_for_credential`; verify tests for save of two entries, blank keeps, replace, remove, missing name, more than 10, other types showing none, and a rejected submission keeping the stored values.
- [x] 2.2 Re-encrypt every entry's value in the form's boundary-change path; verify a test that edits a credential with two entries into a container, leaving values blank, and a container member copies both originals.
- [x] 2.3 Re-encrypt the entries in `vault/moves.py` and in both rotations in `vault/crypto.py` (team and container, soft-deleted credentials included); verify tests that a bulk move, a team key rotation and a container key rotation leave every value copyable.
- [x] 2.4 Add the "2FA changed" label to the change history through `_extra_changes` whenever an entry is added, removed or changed, with no name, description or value in the text; verify tests for each kind of change and that a 2FA-only save still creates a version.

## 3. Copy slot and display

- [x] 3.1 Get your approval of an ASCII preview or HTML mockup (form entries as stacked cards with add and remove, detail "Two-factor" card with a copy button per value, "2FA n" indicator in the list and mobile cards) before building any layout; approved by the user on 2026-12-17 (with the optional URL moved to the credential's own section and no URL on 2FA entries).
- [x] 3.1b Regroup the password form into the sections name/username/password, optional URL, and 2FA (URL moved below the password, labelled optional, field wrapper ids kept so the type switch still works), mobile first; the same order applies to the other credential types (same fields, only the URL position and section headings change); verify tests that the sections render in that order and that a password credential saves with an empty URL.
- [x] 3.2 Add the `2fa:<id>` slot to `credential_copy`, restricted to entries of the credential in the URL; verify tests for copying each entry, 403 for another credential's entry, a missing entry and other types, and a non-cacheable response.
- [x] 3.3 Build the detail "Two-factor" card (name, description, copy button, never a value) and the "2FA n" list and card indicator using one grouped count query; verify tests that the HTML never contains a value or ciphertext, that names and descriptions are not shown in the list, and check at mobile width.
- [x] 3.4 Confirm KeePass import creates no entries and that list search ignores 2FA names and descriptions; verify tests for both.

## 4. Delivery

- [x] 4.1 Document the 2FA entries in `vault/templates/vault/docs.html` and `.claude/feature_vault.md` (name, description, encrypted copy-only value, up to 10, no TOTP, how to remove); verify both describe them.
- [x] 4.2 Add the v6.6.0 row to `docs/versions.md` and bump `VERSION` to 6.6.0; verify the index row and file content.
- [x] 4.3 Run `openspec validate v6-6-0 --strict`; verify it passes.

## Workflow follow-up

- Archive `v6-5-0` first, then this change, after the user approves the delivered branch.
