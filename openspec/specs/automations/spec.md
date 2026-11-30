# automations Specification

## Purpose
Staff-only rules engine that evaluates incoming Jira webhook payloads against triggers and, on match, runs an action that creates or updates a ticket. Every evaluation is recorded in a trigger log.

## Requirements

### Requirement: Staff-only management UI
The system SHALL restrict all pages under `/automations/` (actions, triggers, logs) to authenticated staff users; non-staff authenticated users MUST receive a permission-denied response and anonymous users MUST be redirected to login. The index page SHALL redirect to the action list.

#### Scenario: Non-staff access
- **WHEN** a logged-in non-staff user opens `/automations/actions/`
- **THEN** the system responds with 403

#### Scenario: Index redirect
- **WHEN** a staff user opens `/automations/`
- **THEN** they are redirected to the action list

### Requirement: Dispatch on Jira events
The system SHALL call the dispatcher with source `jira` and the raw payload after each Jira webhook event is stored, and when a staff user resends a stored Jira event. The dispatcher SHALL evaluate every active trigger of that source whose action is also active, and MUST NOT raise errors to the caller.

#### Scenario: Inactive action
- **WHEN** a trigger is active but its action is inactive
- **THEN** the trigger is ignored and no log entry is written

#### Scenario: Dispatch failure
- **WHEN** the dispatcher hits an unexpected error
- **THEN** it is logged and the webhook still returns 200

### Requirement: Trigger filter evaluation
The system SHALL evaluate a trigger's filter as a tree of `and` / `or` groups and leaf conditions `{path, op, value}` against the payload, where an empty filter matches everything. Supported operators SHALL be eq, neq, eq_ci, in, not_in, in_ci, not_in_ci, contains, exists and regex. A path that resolves to nothing, an invalid condition, an unknown operator or a comparison error MUST evaluate to false (except `exists`, which is false for missing, empty-list or empty-string values).

#### Scenario: Missing path
- **WHEN** a condition's JSONPath does not exist in the payload
- **THEN** the condition is false

#### Scenario: List actual value with in
- **WHEN** the path resolves to a list and op is `in`
- **THEN** the condition is true if any list item is in the expected list

#### Scenario: Nested groups
- **WHEN** a filter is `{"and": [A, {"or": [B, C]}]}`
- **THEN** it matches only if A is true and at least one of B or C is true

### Requirement: Value resolution
The system SHALL treat any string starting with `$` as a JSONPath, returning the single match value, a list for multiple matches, or nothing for no match or an invalid expression; any other value SHALL be used literally.

#### Scenario: Literal mapping
- **WHEN** a field mapping value is `"incident"`
- **THEN** that literal is used

### Requirement: Trigger log
The system SHALL write one trigger log entry per evaluated trigger with the payload snapshot and a result of matched, skipped (filter false) or error (action raised; the message is stored as detail). The action runs inside a transaction so a failure leaves no partial ticket changes.

#### Scenario: Skipped
- **WHEN** a trigger filter does not match
- **THEN** a log with result `skipped` is stored and no action runs

#### Scenario: Error
- **WHEN** the action raises an exception
- **THEN** a log with result `error` and the exception text as detail is stored

### Requirement: Log views
The system SHALL show at `/automations/logs/` one row per trigger with its most recent result, time and detail, filterable by result and by source, and SHALL show a single log (with trigger, action, payload) at `/automations/logs/<id>/`.

#### Scenario: Filter by result
- **WHEN** staff select result `error`
- **THEN** only triggers whose latest log is `error` are listed

### Requirement: Action configuration
The system SHALL let staff create, edit and toggle active/inactive actions of type Create Ticket, with a name, description format (plain text, HTML, Markdown, Jira Wiki Markup), JSON field mappings, tag expressions, a system user (requester) and an optional dedup expression. Toggle SHALL be POST-only. Edits that change nothing SHALL report "No changes detected" without saving, and each changed field SHALL be recorded in the action's history (shown, latest 20, on the edit page).

#### Scenario: Apply keeps editing
- **WHEN** staff submit an edit with the Apply button
- **THEN** the changes are saved and the edit page is shown again

#### Scenario: History
- **WHEN** staff change an action's name
- **THEN** a history row with old and new value and user is stored

### Requirement: Trigger configuration
The system SHALL let staff create, edit and toggle triggers with a name, source (Jira), JSON filter, action, optional tag name and active flag, recording field changes in trigger history. A given tag name SHALL be found or created and set on the trigger; a blank tag name clears it.

#### Scenario: Trigger tag
- **WHEN** staff save a trigger with tag name "PROD"
- **THEN** the trigger references the tag "PROD", created if missing

### Requirement: Create-ticket action execution
On match the system SHALL resolve the action's field mappings against the payload to build a ticket (title, description, type, priority, category, creator name, service, sub-service, key). Unknown type SHALL fall back to incident and unknown priority to medium. A category name SHALL be found or created. The requester SHALL be the action's system user. The description SHALL be converted to HTML when the format is Markdown or Jira Wiki.

#### Scenario: Invalid priority
- **WHEN** the mapped priority is not a valid priority value
- **THEN** the ticket gets medium priority

### Requirement: Deduplication
The system SHALL identify an existing ticket by external id, taken from the mapped `key` or else the dedup expression result. When a ticket with that external id exists, it SHALL be updated instead of a new one created, and a ticket event (actor = system user) SHALL be recorded for each changed tracked field (title, description, type, priority, category, service, sub_service, creator_name).

#### Scenario: Repeat event
- **WHEN** a second matching payload has the same key and a new title
- **THEN** the existing ticket's title is updated and a title change event is recorded

### Requirement: Automation tags
The system SHALL stamp tags on the ticket from the action's tag expressions (each resolved value, list or scalar, becomes a tag with the configured color) and from the trigger's tag. On each run it SHALL replace the ticket's previous automation-sourced tags with the new set, creating missing tags and updating a tag's color when one is given.

#### Scenario: Re-run
- **WHEN** a ticket is updated by a later event
- **THEN** its automation tags are replaced by those resolved from the new payload
