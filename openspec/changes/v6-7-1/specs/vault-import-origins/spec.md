# Spec Delta

## MODIFIED Requirements

### Requirement: Source label and file hash
The system SHALL require at least one source tag on every KeePass import upload, and SHALL compute a hash of the uploaded file and keep the uploaded file name. The source tag names SHALL be what each origin record shows as its source. The same file hash imported again for the same user MUST NOT create new origin records.

#### Scenario: Source shown from tags
- **WHEN** a user imports `Passwords.kdbx` with the source tags `fileA` and `fileB`
- **THEN** the origin records show the source as `fileA, fileB` and the file name as `Passwords.kdbx`

#### Scenario: No source tag rejected
- **WHEN** a user submits a file without a source tag
- **THEN** the form is shown again with an error and nothing is parsed

#### Scenario: Same file twice
- **WHEN** a user confirms an import of a file whose hash was already imported by them
- **THEN** no additional origin records are created

### Requirement: Nothing skipped silently
The system SHALL NOT skip any previewed entry on confirm. New entries SHALL become credentials. The import page SHALL offer a "Review all matches" switch, on by default. With it on, every entry that matches an existing credential SHALL become a new candidate in a pending duplicate group together with the existing credential, whatever its password. With it off, identical entries SHALL only gain an origin record and differing entries SHALL be added to a duplicate group. An import MUST NOT edit an existing credential.

#### Scenario: Identical entry, review all on
- **WHEN** an import with "Review all matches" on contains an entry with the same password as an existing credential
- **THEN** the entry is stored as its own credential in a pending duplicate group with the existing one

#### Scenario: Differing entry
- **WHEN** an import is confirmed containing an entry that matches an existing credential but has a different password
- **THEN** the entry is stored as its own credential in a pending duplicate group together with the existing one

#### Scenario: Identical entry, review all off
- **WHEN** an import with "Review all matches" off contains an entry identical to an existing credential
- **THEN** no new credential is created and the existing credential gains an origin record

#### Scenario: No match
- **WHEN** an entry matches nothing
- **THEN** it becomes a new credential, whatever the switch says

#### Scenario: Remembered decision
- **WHEN** an entry matches a credential in a resolved group and its password was already decided there
- **THEN** no new candidate is created and the remembered decision applies
