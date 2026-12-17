# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
