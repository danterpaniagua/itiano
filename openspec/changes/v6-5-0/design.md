# Design

## Context

The vault is one Django app (`vault/`) on MongoDB. Import (`vault/importer.py`, `import_credentials` / `import_confirm` in `vault/views.py`) parses `.kdbx` or KeePassX `.xml` into name, URL, username, password, notes and tags, stashes the parsed entries encrypted in the session, and on confirm creates personal password credentials, skipping any whose name already exists. UUID, group path and timestamps are read by neither parser. Secrets are Fernet ciphertext (container key, team key or owner key). Credentials are soft-deleted with a version snapshot on every save (`vault/signals.py`), and a container change on edit re-encrypts the secrets. The UI mockup was approved: `docs/mockup/mockup_vault_dedup_migration.html`. See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- Compare any number of KeePass sources against what is stored now and against sources that arrive later.
- Keep every version's metadata even when the version is rejected.
- Keep plaintext secrets out of new storage and out of every page.

**Non-Goals:**
- Merging fields between candidates, or auto-resolving differing duplicates.
- Matching across different users' vaults (matching stays within the importing user's own credentials).
- Any change to key management or the container encryption model.

## Decisions

**D1. Three new models, one new nullable field.**
`ImportSource(user, label, file_name, file_hash, imported_at)` with a unique `(user, file_hash)`. `CredentialOrigin(credential, source, kdbx_uuid, group_path, created_at_src, modified_at_src, expiry_src, extra (JSON, non-protected custom fields), fingerprint, verdict)` where `verdict` is `pending`, `selected` or `rejected`. `DuplicateGroup(owner, state, resolved_by, resolved_at)` with `state` in `pending`, `resolved`, `none_right`, and a nullable `Credential.duplicate_group` FK with `SET_NULL`. Origin rows reference credentials with `PROTECT`, so nothing cascades away.
Alternative: store origin data as a JSON blob on `Credential`. Rejected: loser credentials are soft-deleted, and a blob would be hidden with them or lost on re-pointing.

**D2. Fingerprint, not password, for comparison.**
`fingerprint = HMAC-SHA256(derived_key, password)` where `derived_key` is derived from `SECRET_KEY` with a fixed domain label, hex encoded; empty password gives an empty fingerprint. Computed at parse time while the plaintext is already in memory. Review compares fingerprints and shows only "same / different".
Alternative: decrypt each candidate's stored password on demand. Rejected: needs a key for every candidate's container and puts plaintext in the review request path.

**D3. Match order: UUID first, then name + username + URL.**
UUID is compared with `kdbx_uuid` on origin records of the user's non-deleted credentials. A rejected version is still recognised on re-import because its origin record was re-pointed to the winner, which is not deleted. The fallback compares lowercased, trimmed name, username and URL against the user's non-deleted credentials. A UUID hit wins over the fallback.

**D4. Classification and confirm outcome.**

| Match | Fingerprint | Outcome on confirm |
|---|---|---|
| none | - | new credential + origin |
| hit | equal | origin added to the existing credential, `verdict=pending` until the group resolves, no new credential |
| hit | different | new credential, put in (or added to) the pending `DuplicateGroup` of the hit, origin added |

A group is created at the first differing hit and also takes the existing credential as a member.
Memory (the "resolutions are remembered" requirement): a hit inside a resolved group whose fingerprint equals a known origin's fingerprint gets that origin's verdict and creates nothing. An unseen fingerprint creates a candidate and sets the group back to `pending`.

**D5. Resolution.**
Choosing a winner runs in one transaction: each loser is soft-deleted through the normal save path with `_changed_by` set, so the existing "deleted" snapshot is written. Loser origins are re-pointed to the winner. Origins whose fingerprint equals the winner's get `selected`, all others `rejected`. The group becomes `resolved`, and the winner keeps its `duplicate_group` so its Migration tab still lists every version. "None is right" sets all verdicts to `rejected` and the state to `none_right`; reopening sets verdicts and state back to `pending`.

**D6. The Migration tab reads through the group.**
For a credential in a group the tab lists all origins of the group; otherwise its own origins. No tab without origins. Never rendered: ciphertext, plaintext, fingerprint.

**D7. Bulk move reuses the edit path's re-encryption.**
One POST endpoint takes selected ids and a destination, loops, checks edit permission per credential (credentials the user cannot see are ignored and never named), and moves each one in its own transaction. Re-encryption decrypts each secret under the credential's current routing and encrypts it under the new one with the same crypto helpers the edit form uses (`decrypt_for_credential` / `encrypt_for_credential`, and the notes variants for shared notes), in a small `vault/moves.py`. The edit form's own code is left untouched, so there is no refactor. The save carries an extra changelog entry (`moved from X to Y`) because the version snapshot has no container column. Skipped credentials come back in a message.

**D8. Drag and drop is progressive enhancement.**
HTML5 drag and drop on the existing list and sidebar, desktop only, with a generated drag image showing the count. The checkbox plus "Move to..." dialog is the primary flow and the only one on touch. Dropping on the current container is rejected client-side and server-side.

**D9. Type icons.**
One template include maps `credential_type` to an icon class and colour, used by the list, cards and detail header. Confirm during implementation that the icon font is already loaded by the base template; if not, add it there.

**D10. Score with zxcvbn, stored as three small fields.**
`Credential` gains `password_score` (nullable integer 0-4), `below_policy` (boolean, default false) and `renew_by` (nullable datetime). The score is computed in the server-side form save and in the import path, from the plaintext that is already in memory for encryption, so no extra decrypt. The password is cut to its first 100 characters before scoring (zxcvbn cost grows with length). Only the three fields are stored; nothing is logged. SSH keys and certificates are skipped, and a blank password on edit leaves all three untouched.
Alternative: score on read by decrypting. Rejected: needs the key for every credential on every list view and puts plaintext in the read path.

**D11. Policy as app settings, evaluated at save time.**
A small `vault/policy.py` reads five `AppSetting` keys (min length, min uppercase, min numbers, min special, renewal days) with the defaults 8, 1, 1, 1, 30, clamping or falling back on invalid stored values, the same pattern as the clipboard timeout. `check(password)` returns pass or fail; `renew_by(now)` returns now plus the period or none. A staff-only settings page at `/settings/vault/password-policy/` sits next to the clipboard setting. Changing the policy does not rescore anything; it applies the next time a password is saved.

**D12. Warn-only, red when overdue.**
Below policy sets the flag and `renew_by`; a compliant password clears both. "Red" is computed at render time (`renew_by` earlier than now), so no job is needed. The list filter `score=past` and the red styling use the same comparison.

**D13. Live meter is a hint, the server decides.**
The form loads the zxcvbn browser library (CDN, like Bootstrap) and the current policy as JSON, shows the meter and a rule checklist, and states the deadline. The password never leaves the browser for this. A small score difference between the browser and the Python implementation is accepted, because the stored value is always the server's.

**D15. Rescore on demand, per user.**
A POST endpoint (`/vault/rescore/`) loops over the visible credentials the user may edit, of the scored types. Each secret is decrypted with the same crypto routing as copy, scored and checked in memory, then written with a queryset `update()` of the three fields: it is not a user edit, so no changelog entry and no `updated_at` change. A flagged credential keeps its `renew_by`; one newly flagged gets now plus the period; one now compliant is cleared. Failures to decrypt are counted and reported. Staff changing the policy does not trigger it: each user runs it for their own credentials. The key derivation is expensive (PBKDF2 per `get_user_fernet` call), so the loop reuses one Fernet per boundary within the request.
Alternative: store length and character-class counts at save time so a policy change re-evaluates instantly. Rejected: it leaves facts about every password in the database in plaintext.

**D14. Small list fixes recorded with the change.**
The copy bug was an ObjectId rendered unquoted inside an `onclick` (invalid JavaScript, so every click threw). Ids passed to inline handlers are now quoted strings. Username and URL copy buttons use `data-copy-text` and a plain copy; one shared include renders all buttons for table rows and mobile cards. Only the grip handle is `draggable`. The sidebar is `position: sticky` from the medium breakpoint up. `credential_create` accepts `?container=<id>`, honoured only for containers the user may write to.

## Risks / Trade-offs

- [Rotating `SECRET_KEY` invalidates every stored fingerprint, so identical entries would read as differing] -> Document it in the vault docs; a re-import recomputes fingerprints for entries it sees. No rotation tooling in this change.
- [Same password across entries is detectable from equal fingerprints by anyone with database access] -> Accepted: the same party can already decrypt personal keys given `SECRET_KEY`. The fingerprint is never exposed in the UI or logs.
- [Name + username + URL fallback can group two genuinely different credentials] -> Nothing is deleted without an explicit choice, and "none is right" keeps all of them.
- [The import preview now holds more fields in the encrypted session stash] -> Same encryption as today; non-secret metadata only is added.
- [A bulk move partly fails mid-loop] -> Each credential is moved atomically on its own and the result message lists skipped ones; there is no all-or-nothing guarantee across credentials.
- [Migrations] -> Only new collections and one nullable field on `Credential`; no default, no type change, no index on existing large data beyond the new collections. The row count of `vault_credential` does not matter here.
- [`zxcvbn` is slow on very long input] -> truncate to 100 characters before scoring.
- [The browser and Python zxcvbn can disagree by a point] -> the meter is labelled as a hint and the server score is the stored one.
- [A new dependency needs an image rebuild] -> `zxcvbn` is added to `requirements.txt`; the task list includes the rebuild.
- [Existing credentials stay unscored, so the "Unscored" filter is large at first] -> accepted; rescoring would need decrypting every password. They score as their password is changed or re-imported.
- [Rescoring a large vault is slow because of the key derivation] -> reuse one Fernet per boundary in the loop; if it is still slow for big vaults, the action can be chunked later (not needed for the current vault size).
- [Three more fields on `Credential`] -> nullable or defaulted, no data rewrite, no index; MongoDB adds them without locking.

## Migration Plan

Add the models and the nullable field in one new migration file, and the score fields (`password_score`, `below_policy`, `renew_by`) in a second one. Existing credentials get no origin rows and no Migration tab. Rollback is dropping the new collections and the field; no existing data is rewritten. The previous import behavior is replaced rather than kept behind a flag.
