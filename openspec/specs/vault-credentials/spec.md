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
The system SHALL filter the list by `?q=` (case-insensitive match on name, username or url), `?tag=`, `?container=<id>` or `?container=none`, and `?score=` (weak, fair, strong, unscored or past), and these filters SHALL combine. A non-ObjectId container value SHALL be ignored.

#### Scenario: Search by username
- **WHEN** a user requests `/vault/?q=admin`
- **THEN** only visible credentials whose name, username or url contain "admin" are listed

#### Scenario: Notes and secrets not searched
- **WHEN** the search text only appears in notes or a secret
- **THEN** the credential is not matched

#### Scenario: Score combines with search
- **WHEN** a user requests `/vault/?q=db&score=weak`
- **THEN** only weak credentials matching "db" are listed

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
The system SHALL accept a `.kdbx` (with password) or `.xml` (KeePassX) upload at `/vault/import/` together with a required source label, show a preview of every entry with its match basis and outcome (new, identical or differing, as defined by the import origins rules), and reject other file types with an error. Posting `/vault/import/confirm/` without a pending preview SHALL redirect to the import page.

#### Scenario: Unsupported file
- **WHEN** a `.csv` file is uploaded
- **THEN** the form is shown with "Unsupported file type. Use .kdbx or .xml."

#### Scenario: Confirm without preview
- **WHEN** import confirm is posted with no pending preview
- **THEN** the user is redirected to the import page

#### Scenario: Preview shows outcome
- **WHEN** a valid file with a new, an identical and a differing entry is uploaded with a label
- **THEN** the preview lists all three entries with their match basis and outcome, and none is marked as skipped

### Requirement: Credential type icons
The system SHALL show a distinct icon for each credential type (password, SSH key, certificate, API key, secret) in the vault list, in list cards on mobile, and in the detail page header.

#### Scenario: Icon per type
- **WHEN** the list shows an SSH key and a password credential
- **THEN** each row shows its own type icon

### Requirement: Bulk selection and move
The system SHALL let a user select several credentials in `/vault/` and move them to another container (or to no container) with a "Move to..." action that works on mobile and desktop. The current container of the selected credentials MUST NOT be offered as a destination. Each move SHALL re-encrypt secrets as on a container change and SHALL be recorded in the changelog.

#### Scenario: Move several
- **WHEN** a user selects three credentials and moves them to another container
- **THEN** all three are in the destination and each has a changelog entry

#### Scenario: Current container not allowed
- **WHEN** the user opens the destination chooser for credentials that sit in "Databases"
- **THEN** "Databases" is shown as not selectable

### Requirement: Bulk move permissions and report
The system SHALL move only credentials the user may edit, and SHALL skip and list the others in a message after the move. A move request MUST use POST, and a destination the user cannot write to MUST be rejected for the whole request.

#### Scenario: Partial move
- **WHEN** a user moves four credentials and cannot edit one of them
- **THEN** three are moved and the message names the one that was skipped

#### Scenario: Destination without write access
- **WHEN** the destination container is read-only for the user
- **THEN** nothing is moved and an error is shown

### Requirement: Drag and drop move
The system SHALL let a desktop user drag the selected credentials (or the single one grabbed, added to the selection) by a grip handle onto a container in the sidebar, under the same rules as the bulk move. The drag image SHALL show how many are being moved, and dropping on the current container MUST be rejected. Touch devices SHALL use the checkbox and "Move to..." flow.

#### Scenario: Drag count
- **WHEN** a user drags three selected credentials
- **THEN** the drag image shows a count of 3

#### Scenario: Drop on current container
- **WHEN** the credentials are dropped on the container they already sit in
- **THEN** nothing is moved and the drop is shown as rejected

### Requirement: Drag handle only
Only the grip handle of a credential row SHALL be draggable, so the text of a row stays selectable and its buttons stay clickable.

#### Scenario: Selecting text in a row
- **WHEN** a user drags the mouse across a credential's username in the list
- **THEN** the text is selected and no move starts

### Requirement: Migration tab content
The credential detail page SHALL show a Migration tab only when the credential or its duplicate group has origin records. It SHALL list each origin with source label, file name, group path, modified time, import time and whether its password is the same as or different from the selected version. A credential in a duplicate group SHALL show all origins of the group. Secrets and fingerprints MUST NOT be rendered.

#### Scenario: No origins
- **WHEN** a credential was created by hand
- **THEN** the page has no Migration tab

#### Scenario: Group origins shown
- **WHEN** a credential belongs to a group with three origins
- **THEN** its tab lists all three

### Requirement: Migration tab verdict marks
The Migration tab SHALL mark the selected origin with a check and each rejected origin with a cross. A pending origin SHALL carry no mark. When the group is none-right, every origin SHALL carry a cross.

#### Scenario: Winner marked
- **WHEN** a group was resolved choosing one of three origins
- **THEN** the winner's tab shows one check and two crosses

#### Scenario: None right
- **WHEN** a group is none-right
- **THEN** the tab shows a cross on all three origins

#### Scenario: Pending
- **WHEN** a group is pending
- **THEN** no origin carries a mark

### Requirement: List copy buttons
The system SHALL show on each credential in the list a copy button for the credential's secret and, when set, for its username and its URL. Username and URL SHALL be copied as plain text and never cleared from the clipboard. The secret button SHALL copy the decrypted secret and keep the clipboard-clear timeout. Credentials identified by an ObjectId MUST be passed to the click handler as a string.

#### Scenario: Copy username
- **WHEN** a user presses the username button of a credential
- **THEN** the username is on the clipboard

#### Scenario: Empty field has no button
- **WHEN** a credential has no URL
- **THEN** no URL copy button is shown

#### Scenario: Copy credential
- **WHEN** a user presses the credential button
- **THEN** the decrypted secret is on the clipboard and is cleared after the configured time

### Requirement: Sticky container sidebar
On desktop the container sidebar SHALL stay in view while the credential list scrolls, and scroll on its own when taller than the window. On mobile it SHALL stack above the list unchanged.

#### Scenario: Scrolling a long list
- **WHEN** a desktop user scrolls down a long list
- **THEN** the container sidebar stays visible

### Requirement: New credential in the current folder
The "New" action SHALL preselect the container being viewed when the user may write to it, and the user SHALL return to that container after saving. In the all-credentials or personal views, or for a container the user cannot write to, no container SHALL be preselected.

#### Scenario: Inside a folder
- **WHEN** a user viewing the "Databases" container presses New
- **THEN** the form opens with "Databases" selected and saving returns to that container

#### Scenario: Read-only folder
- **WHEN** the viewed container is read-only for the user
- **THEN** no container is preselected

### Requirement: Score badge on list and detail
The list (table and mobile card) and the detail page SHALL show the credential's score as a labelled badge, or "Unscored" when it has none, plus the renewal date when the credential is below the policy.

#### Scenario: Badge in the list
- **WHEN** a credential has score 1
- **THEN** its row and card show a "Weak" badge

### Requirement: Live strength meter
The create and edit form SHALL show a strength meter and the policy rules met while the password is typed, computed in the browser as a hint, and SHALL say that a password below the policy is saved but must be renewed by the computed date. The stored score MUST be the one computed by the server.

#### Scenario: Typing a weak password
- **WHEN** a user types "abc" in the password field
- **THEN** the meter shows a low score and the form says it is below the policy

### Requirement: Filter by score
The list SHALL accept `?score=` with the values weak (0-1), fair (2), strong (3-4), unscored and past (renewal date passed), combining with the other filters.

#### Scenario: Weak only
- **WHEN** a user requests `/vault/?score=weak`
- **THEN** only credentials with score 0 or 1 are listed

#### Scenario: Past renewal
- **WHEN** a user requests `/vault/?score=past`
- **THEN** only credentials whose renewal date has passed are listed
