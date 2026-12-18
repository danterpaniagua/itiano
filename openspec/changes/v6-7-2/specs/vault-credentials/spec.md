# Spec Delta

## MODIFIED Requirements

### Requirement: KeePass import preview
The system SHALL accept a `.kdbx` (with password) or `.xml` (KeePassX) upload at `/vault/import/` together with at least one source tag and a destination, show a preview that lists the source tags to apply, the resolved destination (and whether it will be created) and, for every entry, its match basis and outcome (new, identical or differing, as defined by the import origins rules), and reject other file types with an error. Posting `/vault/import/confirm/` without a pending preview SHALL redirect to the import page.

#### Scenario: Unsupported file
- **WHEN** a `.csv` file is uploaded
- **THEN** the form is shown with "Unsupported file type. Use .kdbx or .xml."

#### Scenario: Confirm without preview
- **WHEN** import confirm is posted with no pending preview
- **THEN** the user is redirected to the import page

#### Scenario: Preview shows outcome
- **WHEN** a valid file with a new, an identical and a differing entry is uploaded with a source tag
- **THEN** the preview lists all three entries with their match basis and outcome, and none is marked as skipped

#### Scenario: Preview counts and tags
- **WHEN** a file is previewed in which 3 entries match existing pending credentials with the same password
- **THEN** the preview lists the selected source tags and shows those 3 as identical, confirming their credentials

#### Scenario: Preview shows the destination
- **WHEN** a file named `Servicios IT.kdbx` is previewed with the default destination and no `imports` container exists
- **THEN** the preview shows `imports/Servicios-IT` marked as "will be created"
