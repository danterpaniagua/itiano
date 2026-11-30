# notes Specification

## Purpose
Markdown notes organised in personal notebooks, shareable with other users, with `@` mentions of tickets and credentials, and global system prompt notes.

## Requirements

### Requirement: Personal notes and notebooks
The system SHALL let authenticated users create, edit and delete their own notes (title, Markdown body, optional notebook) and create and delete personal notebooks. A note with an empty title SHALL be saved as "Untitled". A notebook that contains notes or child notebooks MUST NOT be deleted.

#### Scenario: Untitled
- **WHEN** a note is saved with a blank title
- **THEN** its title is "Untitled"

#### Scenario: Non-empty notebook
- **WHEN** a user deletes a notebook that has notes
- **THEN** the notebook remains

### Requirement: Nested notebooks
The system SHALL support notebooks nested by parent, with names unique per owner and parent (top-level names unique per owner). The note editor SHALL show each notebook's full path.

#### Scenario: Same name under different parents
- **WHEN** two different parent notebooks each contain a notebook named "11"
- **THEN** both are allowed

#### Scenario: Duplicate top-level name
- **WHEN** a user creates a top-level notebook with an existing name
- **THEN** no duplicate is created

### Requirement: Generated file ordering
When a notebook is selected, the system SHALL list its notes ordered by `file_id` and then by most recent update.

#### Scenario: Ordered files
- **WHEN** a notebook holds notes with file ids "2026-10" and "2026-11"
- **THEN** they are listed in that order

### Requirement: Sharing
Owners SHALL share a note with another user as read or write (add, change, remove), and users SHALL see notes shared with them under "Shared with me". Read-shared notes MUST open read-only; saving requires owner or write permission; all others get 403. Only the owner can delete or share, and a writer cannot change the notebook.

#### Scenario: Read share
- **WHEN** a user with read permission opens the note
- **THEN** it opens read-only, and a POST to save it returns 403

#### Scenario: Write share
- **WHEN** a user with write permission saves
- **THEN** title and body are updated and the notebook is unchanged

#### Scenario: No access
- **WHEN** a user with no share opens another user's note
- **THEN** access is denied

### Requirement: Mention parsing
The system SHALL recognise `@KEY-123` (Jira key), `@ticket:<24-hex id>` and `@cred:<24-hex id>` at a word boundary, ignoring fenced code blocks and inline code, normalising ids to lowercase, and rebuild the note's set of mentions on every save through the editor. Mentions MUST NOT grant access to the mentioned object.

#### Scenario: Email address
- **WHEN** a body contains `user@host.com`
- **THEN** no mention is recorded

#### Scenario: Code
- **WHEN** a token appears inside a fenced block or inline code
- **THEN** it is ignored

#### Scenario: Resave
- **WHEN** a note is saved after a mention was removed from its body
- **THEN** that mention is no longer recorded

### Requirement: Mention autocomplete
`GET /notes/mentions/search/?q=` SHALL return at most 8 results per kind of only objects the user may see: Jira tickets, ITSM tickets (by role) and credentials (name, type, location, tags; never secrets). Free text requires at least 2 characters; `ticket:` and `cred:` prefixes restrict the kind; a Jira-key-like prefix returns only Jira tickets.

#### Scenario: Short query
- **WHEN** the query has fewer than 2 characters and no prefix
- **THEN** no results are returned

#### Scenario: Prefix
- **WHEN** the query is `cred:`
- **THEN** only credentials the user can see are returned

### Requirement: Mention preview
`POST /notes/mentions/resolve/` SHALL return the body with each mention replaced by a chip resolved for the viewer, showing a label and link when allowed, and a "no access", "deleted" or "not found" state otherwise without revealing names or titles.

#### Scenario: Not visible
- **WHEN** the viewer may not see a mentioned ticket
- **THEN** the chip shows no access and no title

### Requirement: Backlinks
ITSM ticket, Jira ticket and credential pages SHALL show a "Notes mentioning this" card listing only notes the viewer owns or that were shared with them, and nothing when there are none.

#### Scenario: Other user's private note
- **WHEN** another user's unshared note mentions the object
- **THEN** it is not listed for the viewer

### Requirement: System prompts
The system SHALL keep registered system prompts as notes with a unique key in global system folders (System Prompts > project folder), created from built-in defaults when staff open Notes, and `get_prompt` SHALL return the note body or the default when the note is missing or blank. Staff and managers, and users with `notes.view_system_prompts`, MAY view them; only staff MAY edit; others get 403. System notes and folders MUST NOT be deleted or shared, and are not shown among a user's personal notebooks.

#### Scenario: Viewer
- **WHEN** a manager opens a system prompt
- **THEN** it opens read-only

#### Scenario: Delete or share
- **WHEN** an owner attempts to delete a system note
- **THEN** a 403 is returned
- **WHEN** an owner attempts to share it
- **THEN** an error message is shown and nothing is shared

#### Scenario: Blank prompt
- **WHEN** the stored prompt body is empty
- **THEN** the built-in default is returned
