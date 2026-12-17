# Proposal

## Why

Many credentials belong to accounts protected by two-factor authentication, often by more than one method (an SMS number, an authenticator app, a backup address). Today that lives in people's heads or in free-text notes. A credential should record its 2FA methods, each with a name, a description and a value, so whoever needs to sign in knows what to expect. The value (for example a phone number) is personal data and must be protected like a secret.

## What Changes

- Let a password credential have any number of 2FA entries (up to 10), each with a name, a description and a value.
- Store each value encrypted with the same boundary routing as the credential's other secrets (container key, else legacy team key, else the owner's key). Values are never rendered in a page or logged, and are copied only through a button, the way the password is. Name and description are plain text.
- Reorganize the password credential form into three sections: (1) name, username and password; (2) the credential's own URL, clearly marked optional; (3) the 2FA entries. The 2FA entries have no URL of their own.
- Edit the entries in the credential form as a repeating group with an add button, a blank value keeping the stored one, and a remove choice per entry.
- Show the entries on the detail page (name, description, a copy button per value) and a "2FA" indicator with the entry count in the list and mobile cards.
- Make sure every value survives everything that re-encrypts secrets: edits that change the container, bulk moves, and team or container key rotation.
- Record changes to 2FA entries in the credential's change history without exposing any value.
- Add the docs, a `docs/versions.md` row and the `VERSION` bump to 6.6.0.

Out of scope: TOTP codes or any authenticator secret, SMS or any verification, recovery-code management, other credential types than password, searching by 2FA name or value, importing 2FA entries from KeePass, reordering entries.

## Capabilities

### New Capabilities
- `vault-two-factor-fields`: the per-credential list of 2FA entries (name, description, encrypted copy-only value): editing, display, clearing, re-encryption and change history.

### Modified Capabilities
- `vault-credentials`: the "Copy secret" requirement gains a slot that copies the value of one 2FA entry of a password credential, and the password form is grouped into name/username/password, optional URL and 2FA sections.

## Impact

- Code: a new `CredentialTwoFactor` model in `vault/models.py`; `vault/forms.py` (inline formset, encryption, boundary re-encryption); `vault/moves.py` and `vault/crypto.py` (bulk move and both key rotations must also cover these rows); `vault/signals.py` (change-history entry); `vault/views.py` (copy slot, detail and list data); templates for the form, list, mobile cards and detail page; docs.
- Data: one new collection and one migration; no rewrite of existing rows.
- Security: the values are personal data held under the existing encryption model; no new key handling.
- Ordering: `v6-5-0` is archived before this change, because both touch `vault-credentials` (different requirements).
- Docs: `vault/templates/vault/docs.html`, `.claude/feature_vault.md`, `docs/versions.md`, `VERSION`, and a mockup under `docs/mockup/`.
