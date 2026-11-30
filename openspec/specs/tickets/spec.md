# tickets Specification

## Purpose
Describes the ITSM ticket record (Incident and Service Request), its shared state machine, the transition layer with role rules, and the audit log of events.

## Requirements

### Requirement: Ticket types and creation
The system SHALL support two ticket types, `incident` and `service_request`. Any authenticated user SHALL be able to create a ticket with title, type, priority, optional category and description. A new ticket SHALL be created in state `new` with the creating user as requester, and a `TicketEvent` with empty `from_state`, `to_state` `new` and note "Ticket created." SHALL be recorded.

#### Scenario: User creates a ticket
- **WHEN** an authenticated user submits a valid ticket form
- **THEN** a ticket in state `new` with that user as requester is created, a creation event is written, and the user is redirected to the ticket detail page

#### Scenario: Priority default
- **WHEN** a ticket is created without an explicit priority in the model
- **THEN** its priority defaults to `medium` (choices: low, medium, high, critical)

### Requirement: Ticket states
Tickets SHALL be in exactly one of: `new`, `assigned`, `in_progress`, `pending`, `resolved`, `closed`, `cancelled`. `closed` and `cancelled` SHALL be terminal, with no outbound transitions.

#### Scenario: Terminal state
- **WHEN** a ticket is `closed` or `cancelled`
- **THEN** no transition is available to any user

### Requirement: Transition matrix
The system SHALL allow only these transitions, and only to the listed roles: new->assigned (agent, manager, admin); new->cancelled (requester, manager, admin); assigned->in_progress, assigned->pending (agent, manager, admin); assigned->cancelled (manager, admin); in_progress->pending, in_progress->resolved (agent, manager, admin); in_progress->cancelled (manager, admin); pending->in_progress (agent, manager, admin); pending->cancelled (manager, admin); resolved->closed (requester, manager, admin); resolved->in_progress (requester, agent, manager, admin). Any other transition SHALL be rejected.

#### Scenario: Forbidden transition rejected
- **WHEN** a user posts a transition not available to them for the ticket's current state
- **THEN** the ticket state does not change, no event is written, and an error message is shown on the redirected detail page

#### Scenario: Reopen from resolved
- **WHEN** the requester of a `resolved` ticket requests `in_progress`
- **THEN** the ticket moves to `in_progress`

### Requirement: Transition ownership restrictions
A requester SHALL only transition tickets they requested. An agent SHALL only transition tickets assigned to them, except that an agent may act on a `new` ticket (to claim it).

#### Scenario: Agent acts on another agent's ticket
- **WHEN** an agent attempts a transition on a non-`new` ticket assigned to someone else
- **THEN** no transitions are available and the attempt is rejected

#### Scenario: Requester acts on someone else's ticket
- **WHEN** a requester attempts a transition on a ticket they did not request
- **THEN** the attempt is rejected (the ticket is not visible to them, so access is denied)

### Requirement: Auto-assignment on claim
When a ticket in `new` with no assignee moves to `assigned`, the system SHALL set the assignee to the acting user.

#### Scenario: Agent claims ticket
- **WHEN** an agent moves an unassigned `new` ticket to `assigned`
- **THEN** the ticket is assigned to that agent

### Requirement: Transition audit event
Every successful transition SHALL write a `TicketEvent` with actor, timestamp, `from_state` and `to_state`, atomically with the state change.

#### Scenario: Event on transition
- **WHEN** a transition succeeds
- **THEN** a new event records the actor, previous state and new state

### Requirement: Field-change audit events
Editing a ticket SHALL write one `TicketEvent` per changed tracked field (title, description, type, priority, category, service, sub_service) with `field_name`, `old_value`, `new_value` and actor. If nothing changed, no event SHALL be written and an informational message SHALL be shown.

#### Scenario: Priority edited
- **WHEN** an authorized user changes only the priority
- **THEN** one event with field_name `priority` and old/new values is recorded

#### Scenario: No changes
- **WHEN** the edit form is submitted unchanged
- **THEN** no event is written and "No changes detected." is shown

### Requirement: Ticket list visibility and filters
The ticket list SHALL show all tickets to managers and admins; to agents only tickets assigned to them plus unassigned `new` tickets; to requesters only their own. The list SHALL be filterable by tag, state (multiple) and title substring (case-insensitive).

#### Scenario: Agent list
- **WHEN** an agent opens the list
- **THEN** it contains tickets assigned to them and unassigned `new` tickets only

#### Scenario: Title search
- **WHEN** `q` is supplied
- **THEN** only tickets whose title contains it (case-insensitive) are listed

### Requirement: Comments
Authorized users SHALL be able to add comments to a ticket; comments are listed in creation order.

#### Scenario: Unauthorized comment
- **WHEN** a user who may not comment posts a comment
- **THEN** access is denied (403) and no comment is stored

### Requirement: Tags and attachments
Users who may edit a ticket SHALL be able to add and remove tags (only manually-sourced tags are removable). Users who can view a ticket SHALL be able to upload attachments, rejected when larger than the configured maximum (default 10 MB). Only the uploader or staff SHALL delete an attachment.

#### Scenario: Oversized upload
- **WHEN** a file larger than the maximum is uploaded
- **THEN** it is rejected with an error message and not stored

#### Scenario: Delete someone else's attachment
- **WHEN** a non-staff user who did not upload it deletes an attachment
- **THEN** access is denied
