# clipboard Specification

## Purpose
A per-user scratch clipboard, implemented as one private system note per user. All routes require login.

## Requirements

### Requirement: Clipboard note per user
The system SHALL lazily create one system note titled "Clipboard" owned by the user on first access and reuse it afterwards. `/clipboard/` SHALL redirect to that note's edit page.

#### Scenario: First visit
- **WHEN** a user without a clipboard note opens `/clipboard/`
- **THEN** a system note titled "Clipboard" is created and the user is redirected to its edit page

#### Scenario: Isolation
- **WHEN** two users use the clipboard
- **THEN** each reads and writes only their own note

### Requirement: Legacy content migration
On first creation the note body SHALL be seeded with the user's legacy encrypted clipboard entry, decrypted, if one exists; undecryptable or missing legacy content SHALL yield an empty body.

#### Scenario: Legacy entry
- **WHEN** a user with a legacy clipboard entry first opens the clipboard
- **THEN** the note body equals the decrypted legacy text

### Requirement: Read content
`GET /clipboard/content/` SHALL return JSON `{"content": <body>}`; other methods MUST be rejected.

#### Scenario: Fetch
- **WHEN** a user requests the content URL
- **THEN** the JSON contains the note body

### Requirement: Save content
`POST /clipboard/save/` with a JSON body `{"content": ...}` SHALL update the note body and return `{"ok": true, "changed": true}`, or `changed: false` without writing if the content is identical. Malformed JSON MUST return status 400 with `{"ok": false, "error": "Invalid JSON"}`.

#### Scenario: Changed
- **WHEN** new content is posted
- **THEN** the body is updated and `changed` is true

#### Scenario: Unchanged
- **WHEN** identical content is posted
- **THEN** `changed` is false

#### Scenario: Bad JSON
- **WHEN** the body is not valid JSON
- **THEN** the response is 400

### Requirement: System note protection
The clipboard note SHALL NOT be deletable or shareable through the notes interface.

#### Scenario: Delete attempt
- **WHEN** the owner posts to delete the clipboard note
- **THEN** the request is denied
