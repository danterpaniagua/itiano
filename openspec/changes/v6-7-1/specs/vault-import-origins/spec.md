# Spec Delta

## MODIFIED Requirements

### Requirement: Source label and file hash
The system SHALL require at least one source tag on every KeePass import upload, in place of a free-text source label, and SHALL compute a hash of the uploaded file and keep the uploaded file name. The source tag names SHALL be saved on the import record and SHALL be what each origin record shows as its source. The same file hash imported again for the same user MUST NOT create new origin records, and the system SHALL reject it at upload, before parsing, with a message that names the earlier import.

#### Scenario: Label defaults to file name
- **WHEN** a user uploads `Passwords.kdbx` and picks the source tags `fileA` and `fileB`
- **THEN** the origin records show the source as `fileA, fileB` and the file name as `Passwords.kdbx`

#### Scenario: Blank label rejected
- **WHEN** a user submits a file without any source tag
- **THEN** the form is shown again with an error and nothing is parsed

#### Scenario: Same file twice
- **WHEN** a user uploads a file whose hash was already imported by them
- **THEN** the form is shown again with an error naming the earlier import (its source tags, file name and date), nothing is parsed and no master password is needed

#### Scenario: Same file confirmed twice
- **WHEN** a confirm is posted for a file whose hash was imported after its preview was shown
- **THEN** no additional origin records are created and the user is told the file was already imported

#### Scenario: Same name, different content
- **WHEN** a user uploads a file with the name of an earlier import but a different hash
- **THEN** the upload is accepted and the preview shows a note that a file with that name was imported before

### Requirement: Nothing skipped silently
The system SHALL NOT skip any previewed entry on confirm. New entries SHALL become credentials. Identical entries SHALL gain an origin record and SHALL clear the pending review state of the credential they match, as the review state rules define. Differing entries SHALL be added to a duplicate group for review. An import MUST NOT edit the data of an existing credential.

#### Scenario: Differing entry kept
- **WHEN** an import is confirmed containing an entry that matches an existing credential but has a different password
- **THEN** the entry is stored as its own credential in a pending duplicate group together with the existing one

#### Scenario: Identical entry
- **WHEN** an import is confirmed containing an entry identical to an existing credential
- **THEN** no new credential is created, the existing credential gains an origin record and its data is unchanged

#### Scenario: Remembered decision
- **WHEN** an entry matches a credential in a resolved group and its password was already decided there
- **THEN** no new candidate is created and the remembered decision applies
