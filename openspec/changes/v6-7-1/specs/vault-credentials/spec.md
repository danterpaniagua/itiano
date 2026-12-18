# Spec Delta

## MODIFIED Requirements

### Requirement: KeePass import preview
The system SHALL accept a `.kdbx` (with password) or `.xml` (KeePassX) upload at `/vault/import/`, require at least one source tag, show a preview that lists the source tags to apply and, for each entry, whether it will be created, gain an origin record or go to review, and reject other file types with an error. Posting `/vault/import/confirm/` without a pending preview SHALL redirect to the import page.

#### Scenario: Unsupported file
- **WHEN** a `.csv` file is uploaded
- **THEN** the form is shown with "Unsupported file type. Use .kdbx or .xml."

#### Scenario: Confirm without preview
- **WHEN** import confirm is posted with no pending preview
- **THEN** the user is redirected to the import page

#### Scenario: Preview counts
- **WHEN** a file is previewed with "Review all matches" on and 3 of its entries match existing credentials
- **THEN** the preview shows those 3 as "review" and lists the selected source tags
