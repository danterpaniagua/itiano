# Spec Delta

## Purpose

Lets a user label each KeePass import with one or more source tags chosen from earlier imports or created on the spot, stored as reserved tags that identify where a credential came from, and keeps the non-secret facts about each imported file.

## ADDED Requirements

### Requirement: Source Tag selection
The system SHALL show a "Source Tag" multiselect on the import page, in place of a free-text source label. It SHALL list the source tags created by earlier imports, shown without the reserved prefix, and SHALL let the user create new ones. At least one source tag MUST be selected before a file is parsed.

#### Scenario: Pick existing tags
- **WHEN** earlier imports created the source tags `fileA` and `fileB` and the user opens the import page
- **THEN** both are offered in the multiselect and the user can select both

#### Scenario: Create a new tag
- **WHEN** the user types `fileC`, which does not exist yet, and submits with a file
- **THEN** `fileC` is accepted as a new source tag

#### Scenario: No tag selected
- **WHEN** the user submits a file with no source tag
- **THEN** the form is shown again with "At least one source tag is required." and nothing is parsed

### Requirement: Reserved prefix
The system SHALL store each source tag as a tag named `vault_import:` followed by the name the user gave. The prefix SHALL be added by the system and MUST NOT be needed in what the user types. A typed name that already starts with the prefix SHALL NOT get it twice, and an empty name MUST be rejected.

#### Scenario: Prefix added
- **WHEN** the user creates the source tag `fileC`
- **THEN** a tag named `vault_import:fileC` exists and the picker shows it as `fileC`

#### Scenario: Prefix typed by the user
- **WHEN** the user types `vault_import:fileC`
- **THEN** the stored tag is `vault_import:fileC`, not `vault_import:vault_import:fileC`

#### Scenario: Name too long
- **WHEN** the name plus the prefix exceeds the tag name limit
- **THEN** the form is shown again with an error that names the limit

### Requirement: Tags applied by an import
The system SHALL give every credential that an import creates all the selected source tags, in addition to the tags already carried by the imported entry. Credentials that already existed MUST keep their tags unchanged.

#### Scenario: Two tags on a new credential
- **WHEN** an import with the source tags `fileA` and `fileB` creates a credential
- **THEN** that credential has `vault_import:fileA` and `vault_import:fileB`

#### Scenario: Existing credential untouched
- **WHEN** an imported entry matches an existing credential
- **THEN** the existing credential's tags are unchanged

### Requirement: Source tags kept in import metadata
The system SHALL save the selected source tag names on the import record, together with the uploaded file name and file hash, whether or not the import created any credential. Imports made before this change SHALL show no tag list and keep their stored label.

#### Scenario: Tags saved on the import
- **WHEN** a user confirms an import with the source tags `fileA` and `fileB`
- **THEN** the import record holds `fileA` and `fileB`, the file name and the file hash

#### Scenario: No credential created
- **WHEN** every entry of an import ends as an origin record only
- **THEN** the import record still holds the selected source tags

#### Scenario: Older import
- **WHEN** a credential's Migration tab shows an import made before this change
- **THEN** it shows the stored label and no tag list

### Requirement: File data kept in import metadata
The system SHALL also save on the import record the file format, the file size in bytes, the number of entries in the file, and the number of entries created, identical and sent to review. The uploaded file itself, its master password and any secret MUST NOT be stored.

#### Scenario: Counts saved
- **WHEN** a user confirms an import of a 212-entry `.kdbx` file where 150 entries match nothing, 40 are identical to existing credentials and 22 differ
- **THEN** the import record holds format `kdbx`, the file size, 212 entries, 150 new, 40 identical and 22 review

#### Scenario: No file kept
- **WHEN** an import is confirmed
- **THEN** no copy of the uploaded file and no master password is stored

### Requirement: Source tags are not user-editable
The system SHALL reject, on the credential create and edit form, any tag that starts with `vault_import:`, so a source tag cannot be added by hand. Saving an edit MUST keep the source tags the credential already has.

#### Scenario: Typed on the form
- **WHEN** a user saves a credential with the tag `vault_import:fileA` typed into the tags field
- **THEN** the form is shown again with an error that the prefix is reserved

#### Scenario: Edit keeps source tags
- **WHEN** a user edits an imported credential and saves other tags
- **THEN** its `vault_import:` tags are still on the credential
