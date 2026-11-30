# vault-credentials Specification

## Purpose
Credential vault for storing typed secrets (password, SSH key, certificate, API key, secret) with encrypted secret fields, per-credential notes, soft deletion and a change history. All routes require login.

## Requirements

### Requirement: Credential visibility
The system SHALL list at `/vault/` only non-deleted credentials the user owns, that are team-visible to a team the user belongs to, or that sit in a container granted (any level) to a team the user belongs to.

#### Scenario: Owner sees own credential
- **WHEN** a user opens `/vault/`
- **THEN** their own non-deleted credentials are listed

#### Scenario: Unrelated user does not see it
- **WHEN** a user with no ownership, team or container grant opens `/vault/`
- **THEN** the credential is not listed

### Requirement: List filtering
The system SHALL filter the list by `?q=` (case-insensitive match on name, username or url), `?tag=` and `?container=<id>` or `?container=none`, and these filters SHALL combine. A non-ObjectId container value SHALL be ignored.

#### Scenario: Search by username
- **WHEN** a user requests `/vault/?q=admin`
- **THEN** only visible credentials whose name, username or url contain "admin" are listed

#### Scenario: Notes and secrets not searched
- **WHEN** the search text only appears in notes or a secret
- **THEN** the credential is not matched

### Requirement: Create credential
The system SHALL allow any logged-in user to create a credential at `/vault/new/`, owned by that user, with its secret fields encrypted before storage.

#### Scenario: Create password credential
- **WHEN** a user submits a valid form with a password
- **THEN** the credential is stored with an encrypted password and the user is redirected to `/vault/`

### Requirement: Edit permission
The system SHALL allow editing at `/vault/<pk>/edit/` only to the owner or to a member of a team with a `read_write` grant on the credential's container; others MUST receive 403, and soft-deleted or missing credentials MUST return 404.

#### Scenario: Read-only member cannot edit
- **WHEN** a member of a team with only `read` access requests the edit page
- **THEN** the response is 403

#### Scenario: Read-write member can edit
- **WHEN** a member of a team with `read_write` access requests the edit page
- **THEN** the edit form is shown

### Requirement: Soft delete
The system SHALL handle `POST /vault/<pk>/delete/` by setting `is_deleted=True` and never removing the row. Deletion SHALL require the same permission as editing, and the deleted credential SHALL disappear from the list and return 404 on detail, edit, copy and delete.

#### Scenario: Delete hides but keeps
- **WHEN** an owner deletes a credential
- **THEN** the credential is flagged deleted, no longer listed, and its row and versions still exist

#### Scenario: Delete requires POST
- **WHEN** a GET is sent to the delete URL
- **THEN** the request is rejected as method not allowed

### Requirement: Change history
The system SHALL record a version snapshot on every credential save, with a comma-separated list of changed fields, the user who changed it, and "created" for the first version. Deletion and restoration SHALL be recorded as "deleted" and "restored", and notes-sharing toggles as "notes shared" or "notes unshared". Snapshots SHALL store ciphertext as-is.

#### Scenario: Soft delete is logged
- **WHEN** a credential is soft-deleted
- **THEN** a new version is stored whose changed fields include "deleted"

### Requirement: Credential detail page
The system SHALL show a read-only page at `/vault/<pk>/` to users who may access the credential (403 otherwise; 404 if deleted or missing), with an edit action only for users who may edit. Secret values, masked values and ciphertext MUST NOT be rendered; the page SHALL offer copy actions only for non-empty secret fields.

#### Scenario: Page omits secrets
- **WHEN** a user opens a credential detail page
- **THEN** the HTML contains neither the plaintext secret nor its ciphertext

#### Scenario: Empty secret has no copy action
- **WHEN** a credential's secret field is empty
- **THEN** no copy button is shown for it

### Requirement: Copy secret
The system SHALL return a decrypted secret as JSON from `POST /vault/<pk>/copy/` to users who may access the credential, with `Cache-Control: no-store`. The `field` parameter selects the slot: `key` for all types (password, private key as appropriate to the type) and `secret` for API keys only (the passphrase field). An unknown slot or empty field MUST yield 403.

#### Scenario: Copy API secret
- **WHEN** an authorized user posts `field=secret` for an API key credential
- **THEN** the JSON response contains the decrypted secret and is not cacheable

#### Scenario: Invalid slot
- **WHEN** `field=secret` is posted for a password credential
- **THEN** the response is 403

### Requirement: Secret encryption routing
The system SHALL encrypt a credential's secret fields under its container key if it has a container, otherwise under its legacy team key if visibility is team with a team, otherwise under the owner's personal key, and MUST use this routing for both reading and writing secrets regardless of who the acting user is.

#### Scenario: Owner of container credential
- **WHEN** the owner copies a secret of a credential stored in a container
- **THEN** it is decrypted with the container key and succeeds

### Requirement: Re-encryption on boundary change
When a submission changes a credential's container, visibility or team, the system SHALL re-encrypt every secret field not given a new value in that submission, so the new audience can decrypt it.

#### Scenario: Move to a container without retyping
- **WHEN** an owner moves a credential into a container and leaves secret fields blank
- **THEN** a container member can copy the original secret

### Requirement: Independent notes encryption
The system SHALL store notes encrypted, owner-key only by default. When `notes_shared` is true and the credential is in a container, notes SHALL be encrypted under the container key. Only the owner SHALL be able to read notes while unshared or toggle `notes_shared`; toggling or changing container SHALL re-encrypt the notes. For a legacy team credential without container, `notes_shared` SHALL have no effect on encryption.

#### Scenario: Non-owner cannot toggle sharing
- **WHEN** a non-owner read-write member submits `notes_shared=on`
- **THEN** the stored `notes_shared` value is unchanged

### Requirement: Personal key
The system SHALL give each user a personal data key, created on first use and wrapped by a key derived from the application secret and a per-user salt.

#### Scenario: First use
- **WHEN** a user's personal key is first needed
- **THEN** it is generated and stored wrapped, and later calls decrypt the same key

### Requirement: KeePass import preview
The system SHALL accept a `.kdbx` (with password) or `.xml` (KeePassX) upload at `/vault/import/`, show a preview of entries marking those whose name duplicates one of the user's non-deleted credentials, and reject other file types with an error. Posting `/vault/import/confirm/` without a pending preview SHALL redirect to the import page.

#### Scenario: Unsupported file
- **WHEN** a `.csv` file is uploaded
- **THEN** the form is shown with "Unsupported file type. Use .kdbx or .xml."

#### Scenario: Confirm without preview
- **WHEN** import confirm is posted with no pending preview
- **THEN** the user is redirected to the import page
