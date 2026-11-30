# json-sandbox Specification

## Purpose
Staff tool at `/sandbox/` to test JSONPath expressions and automation filters against a pasted JSON payload, with the option to save the work as a note.

## Requirements

### Requirement: Staff-only access
The system SHALL restrict `/sandbox/` to staff users.

#### Scenario: Non-staff
- **WHEN** a non-staff user opens `/sandbox/`
- **THEN** access is denied

### Requirement: JSONPath evaluation
In JSONPath mode the system SHALL parse the payload and evaluate the expression, showing matches as indented JSON, nothing when there are no matches, and an error message for invalid JSON or an invalid expression. Nothing SHALL be persisted by evaluating.

#### Scenario: Matches
- **WHEN** a valid payload and expression are submitted
- **THEN** the matching values are shown

#### Scenario: Invalid payload
- **WHEN** the payload is not valid JSON
- **THEN** an "Invalid JSON payload" error is shown

### Requirement: Filter evaluation
In filter mode the system SHALL evaluate the JSON filter with the automation evaluator and report whether it matched, with errors for an invalid filter JSON.

#### Scenario: Filter result
- **WHEN** a valid filter and payload are submitted
- **THEN** the page shows whether the filter matched

### Requirement: Payload handoff
The system SHALL pre-fill the payload from the session value `sandbox_payload` (consumed once) when set by another page, and show a Back button when `back` is passed.

#### Scenario: Prefilled
- **WHEN** another page stores `sandbox_payload` and redirects to the sandbox
- **THEN** the payload field is pre-filled once

### Requirement: Save as note
A save request SHALL create a note owned by the user in a top-level notebook named "JSON Sandbox" (created on first use), titled with the typed title (max 255) or `JSON sandbox - YYYY-MM-DD HH:MM`, whose body contains Mode, Payload, then JSONPath with Result ("no matches" when it ran without error) or Filter with "Filter matched: yes/no", skipping empty sections and using fences longer than any backtick run in the content. It SHALL then redirect to the note editor with a success message. Nothing SHALL be saved, and an error shown, when payload, expression and filter are all empty or the payload exceeds 1 MB.

#### Scenario: Saved
- **WHEN** staff save with a payload and expression
- **THEN** a note is created in "JSON Sandbox" and the editor opens

#### Scenario: Empty
- **WHEN** everything is empty
- **THEN** an error is shown and no note is created

#### Scenario: Too large
- **WHEN** the payload exceeds 1 MB
- **THEN** an error is shown and no note is created
