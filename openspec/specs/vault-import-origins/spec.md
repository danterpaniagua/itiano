# vault-import-origins Specification

## Purpose
Records where every imported KeePass entry came from, so versions of the same credential coming from several diverged KeePass files can be compared now and when a new source arrives later.

## Requirements

### Requirement: Source label and file hash
The system SHALL require a source label on every KeePass import upload, defaulting to the uploaded file name, and SHALL compute a hash of the uploaded file. The same file hash imported again for the same user MUST NOT create new origin records.

#### Scenario: Label defaults to file name
- **WHEN** a user uploads `Passwords.kdbx` without typing a label
- **THEN** the source label is "Passwords.kdbx"

#### Scenario: Blank label rejected
- **WHEN** a user clears the label and submits
- **THEN** the form is shown again with an error and nothing is parsed

#### Scenario: Same file twice
- **WHEN** a user confirms an import of a file whose hash was already imported by them
- **THEN** no additional origin records are created

### Requirement: Match classification
The system SHALL classify each incoming entry against the user's non-deleted credentials, matching first on KeePass entry UUID (against stored origin records) and otherwise on case-insensitive name, username and URL together. The preview SHALL show the match basis and whether the entry is new, identical (same fingerprint) or differing.

#### Scenario: Same UUID, different password
- **WHEN** an incoming entry has a UUID already stored in an origin record and its password fingerprint differs
- **THEN** the preview shows "same UUID" and "password differs"

#### Scenario: Fallback match
- **WHEN** an incoming entry has an unknown UUID but the same name, username and URL as an existing credential
- **THEN** the preview shows "name + username + URL" as the match basis

#### Scenario: No match
- **WHEN** an incoming entry matches nothing
- **THEN** the preview shows it as new

### Requirement: Nothing skipped silently
The system SHALL NOT skip any previewed entry on confirm. New entries SHALL become credentials. Identical entries SHALL only gain an origin record. Differing entries SHALL be added to a duplicate group for review.

#### Scenario: Differing entry kept
- **WHEN** an import is confirmed containing an entry that matches an existing credential but has a different password
- **THEN** the entry is stored as its own credential in a pending duplicate group together with the existing one

#### Scenario: Identical entry
- **WHEN** an import is confirmed containing an entry identical to an existing credential
- **THEN** no new credential is created and the existing credential gains an origin record

### Requirement: Origin records
The system SHALL store one origin record for every imported entry from every source, including identical and later rejected ones, holding the source label, file name, file hash, KeePass UUID, group path, created, modified and expiry timestamps, non-protected custom fields, and a keyed fingerprint of the password. Origin records MUST NOT hold plaintext secrets and MUST NOT be hard-deleted.

#### Scenario: Origin stored for a new entry
- **WHEN** a new entry is imported
- **THEN** its credential has one origin record with the source label, file name and KeePass metadata

#### Scenario: No plaintext in origin
- **WHEN** the stored origin record is inspected
- **THEN** it contains no plaintext password, notes or protected field values

### Requirement: Origin records survive moves and deletion
Moving a credential between containers and soft-deleting it SHALL leave its origin records unchanged. The group path stored is the one from the source file, not the credential's current container.

#### Scenario: Move keeps origin
- **WHEN** a credential with origin records is moved to another container
- **THEN** its origin records, including their group paths, are unchanged
