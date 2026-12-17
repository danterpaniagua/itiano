# Design

## Context

Secret fields are listed by hand in several places: the edit form (`CredentialForm`, which re-encrypts on a container, visibility or team change), the bulk-move helper (`vault/moves.py`), both key-rotation functions in `vault/crypto.py`, the change-history signal and the copy endpoint's slot table (`vault/views.py`). 2FA values are encrypted rows hanging off a credential, so each of those paths must also walk the credential's 2FA rows, or the values become unreadable after the matching operation. Encryption routing is `encrypt_for_credential` / `decrypt_for_credential` (container key, else legacy team key, else owner key). See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- Store any number of 2FA entries per credential, each value an ordinary secret under the credential's boundary.
- Make it impossible to forget the entries in a re-encryption path, by testing every path.

**Non-Goals:**
- Generating codes, verifying values, or storing an authenticator secret.
- A generic registry of secret fields for the whole app (a refactor outside this change): the lists are extended, not restructured.

## Decisions

**D1. A separate model, not columns on `Credential`.**
`CredentialTwoFactor(credential, name, description, encrypted_value, created_at)` with an FK to `Credential` (`PROTECT`, in line with "credentials are never hard-deleted") and a limit of 10 per credential enforced in the form. Entries do not carry their own version history; the credential's change history records that they changed.
Alternative: a JSON list on `Credential`. Rejected: values must be encrypted individually, copied by id, and re-encrypted and rotated like any secret, which is simpler with rows.

**D2. Every re-encryption path walks the rows.**
- Form boundary change: decrypt each entry's value under the old boundary, re-encrypt under the new one, in the same place the credential's own secrets are handled.
- `vault/moves.py`: after the credential's own fields, re-encrypt every entry's value with the new routing.
- `crypto.rotate_team_key` and `crypto.rotate_container_key`: also re-encrypt the 2FA rows of the credentials they rotate (including soft-deleted ones, like the rest).
Each path gets a test that round-trips every value.

**D3. Form as an inline formset.**
A Django inline formset of `CredentialTwoFactor` with fields name, description, value (a non-re-rendering input) and a delete flag, plus an add-row control driven by the formset's management form. A blank value on an existing entry keeps the stored ciphertext; a typed value replaces it. A name is required when a value is typed or already stored. At most 10 forms (`max_num`). Mobile first: each entry is a stacked card in the form; only shown for password credentials.

**D4. Change history.**
Entries are written in the same save as the credential. When any entry is added, removed or changed (name, description or value), the credential's version snapshot for that save carries the extra label "2FA changed" through the existing `_extra_changes` mechanism. No value, name or description is put in the label. A save that changes only 2FA entries still creates a version.

**D5. Copy slot per entry.**
`credential_copy` accepts `field=2fa:<id>`: it looks the entry up by id restricted to the credential from the URL, 403 if missing, empty or foreign, then decrypts with `decrypt_for_credential` like the password. The detail view builds rows (name, description, entry id) and never passes a value to the template.

**D6. Display.**
Detail page: a "Two-factor" card with one row per entry, name and description in plain text and a copy button per value. List and mobile cards: only a "2FA n" indicator, computed from a single count query per page rather than per credential; no names, descriptions or values and no copy button in the list.

**D7. Form sections.**
For password credentials the form is grouped with section headings: (1) name, username, password; (2) URL, labelled optional (the model field is already blank-able, so no data change); (3) 2FA entries. Today the URL sits between the container selector and the username, so the URL block moves below the password. Type, sharing (visibility, team, container), tags, expiry and notes keep their current place relative to the sections and are covered by the approved mockup. The type-driven show/hide script keeps working because the field wrappers keep their ids.

**D8. Imports, rescoring and search leave entries alone.**
KeePass import never creates them; rescoring only touches score fields; list search ignores them.

## Risks / Trade-offs

- [A missed rotation or move path orphans the values] -> D2 lists every path and each has a test.
- [The list shows a count for every credential] -> one grouped count query for the visible credentials, not one per row.
- [A person types a secret into the description] -> it is plain text by design; the form says so in helper text.
- [Values are personal data] -> encrypted at rest, never rendered or logged; change history records the event only.
- [A formset with a never-re-rendered password-style field is easy to break on validation errors] -> tests cover a rejected submission keeping the stored values.

## Migration Plan

One migration creates the new collection. Existing credentials have no entries. Rollback is dropping the collection. `v6-5-0` must be archived first because both changes edit `vault-credentials` specs (different requirements).
