# vault-duplicate-review Specification

## Purpose
Lets a user review groups of duplicated vault credentials produced by importing diverged KeePass files, choose the right version, or flag a group where none is right, without ever hard-deleting a credential.

## Requirements

### Requirement: Duplicate groups
The system SHALL group credentials that the import classified as differing versions of one entry. A group SHALL be in one of three states: pending, resolved, or none-right. Credentials in a pending or none-right group SHALL show a distinct icon (hourglass for pending, warning for none-right) in the vault list and detail page.

#### Scenario: Pending icon
- **WHEN** a credential belongs to a pending group
- **THEN** the list and detail page show the pending icon

#### Scenario: Resolved group has no icon
- **WHEN** a group is resolved
- **THEN** its remaining credential shows no duplicate icon

### Requirement: Review screen
The system SHALL provide a duplicate review screen listing the user's groups filterable by state, showing each candidate side by side with its source label, file name, modified time, username and URL, and whether its password is the same as or different from the other candidates. Secrets and fingerprints MUST NOT be rendered. The vault list SHALL show a link with the count of pending groups when there are any.

#### Scenario: Password indicator only
- **WHEN** a user opens a group with two different passwords
- **THEN** the candidates show "different" and no password value or fingerprint appears in the page

#### Scenario: Pending count link
- **WHEN** the user has 2 pending groups
- **THEN** the vault list shows a link labelled with 2 that opens the review screen

### Requirement: Resolve by choosing a winner
The system SHALL let a user who may edit every credential in the group select one candidate as the right one. The other candidates SHALL be soft-deleted with a "deleted" changelog entry, their origin records SHALL be re-pointed to the winner, and the group SHALL become resolved. No credential row MUST be removed.

#### Scenario: Winner chosen
- **WHEN** a user selects one of three candidates and confirms
- **THEN** the other two are flagged deleted with a changelog entry, their origin records belong to the winner, and the group is resolved

#### Scenario: No permission on a candidate
- **WHEN** the user cannot edit one of the candidates
- **THEN** the group cannot be resolved and the screen says which candidate blocks it

### Requirement: Resolve as none is right
The system SHALL let the user mark a group as none-right. All candidates SHALL be kept, the group SHALL become none-right, every origin record in it SHALL be shown as rejected, and the user SHALL be able to reopen the group later.

#### Scenario: None is right
- **WHEN** a user marks a three-candidate group as none-right
- **THEN** all three credentials remain, each shows the warning icon, and their Migration tabs show three crosses

#### Scenario: Reopen
- **WHEN** the user reopens a none-right group
- **THEN** the group becomes pending again

### Requirement: Resolutions are remembered
The system SHALL remember which origin record was selected or rejected. Importing a source again MUST NOT recreate a rejected version as a new credential or reopen a resolved group, unless the incoming entry has a password fingerprint that no origin record in the group has.

#### Scenario: Re-import of a rejected source
- **WHEN** a file containing an entry already rejected in a resolved group is imported again
- **THEN** no new credential is created and the group stays resolved

#### Scenario: New version appears
- **WHEN** an imported entry in a resolved group carries a fingerprint not seen before
- **THEN** it is added to the group as a new candidate and the group becomes pending

### Requirement: Review permissions and audit
Review actions SHALL require login and be limited to the credentials the user may edit. Each resolution SHALL be recorded in the changelog of every affected credential, and review actions MUST use POST.

#### Scenario: GET rejected
- **WHEN** a GET is sent to a resolve endpoint
- **THEN** the request is rejected as method not allowed
