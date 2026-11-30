# jira-workflow Specification

## Purpose
Define how Jira statuses are categorized and how a ticket's status history is derived from stored events, including terminal-status handling and known Jira data quirks.

## Requirements

### Requirement: Status configuration drives categories and terminal states
The system SHALL store per-status configuration (`JiraStatusConfig`) with a unique status name, a category among in_progress, blocked, done, testing, backlog or other (default other), and an "is terminal" flag. Terminal statuses used by Time Report views SHALL be those flagged terminal, matched case-insensitively, falling back to `done` and `descartado` when none are configured.

#### Scenario: Terminal by flag
- **WHEN** a status is configured with the terminal flag
- **THEN** reports treat reaching it as closed rather than ongoing

#### Scenario: No configuration
- **WHEN** no status configuration exists
- **THEN** "Done" and "Descartado" are treated as terminal

### Requirement: Status originates from changelog
A ticket's status history SHALL be built from `status` changelog items of its stored events, ordered by event `received_at`, each giving a from-status, a to-status and a transition time.

#### Scenario: Two transitions
- **WHEN** events contain Backlog to In Progress and then In Progress to Testing
- **THEN** history has segments Backlog, In Progress and Testing in that order

### Requirement: Segment start and end times
In the Time Report segment builder, the first segment SHALL start at the `received_at` of the `jira:issue_created` event, or, when none exists, the earliest event's `received_at`. Its initial status SHALL be the status name in the creation event's snapshot, or the first transition's from-status when that is empty. Each later segment SHALL start at its transition's `received_at` and end at the next transition's `received_at`; the last segment SHALL have no end.

#### Scenario: Pre-webhook ticket
- **WHEN** a ticket has no creation event
- **THEN** the earliest event time is used as the creation time

#### Scenario: Re-opened terminal ticket
- **WHEN** a terminal status is followed by another transition
- **THEN** the terminal segment ends at that transition and has a duration

### Requirement: Open segments
A segment with no end in a non-terminal status SHALL be treated as ongoing and measured up to the current time. A segment with no end in a terminal status SHALL be treated as closed at its entry time and MUST NOT accrue time.

#### Scenario: Ongoing status
- **WHEN** the last segment is "In Progress" with no end
- **THEN** it is ongoing and its duration extends to now

#### Scenario: Closed ticket
- **WHEN** the last segment is a terminal status with no end
- **THEN** only its entry timestamp is shown, with no running duration

### Requirement: Out-of-order event tolerance
The system SHALL NOT let a late `jira:issue_created` event or a snapshot status roll back a status set by a changelog item, and SHALL tolerate localized snapshot names by never using them for transitions.

#### Scenario: Created after updated
- **WHEN** the creation webhook arrives after a transition webhook for the same ticket
- **THEN** the ticket keeps the status from the transition

### Requirement: Unassigned and deleted tickets
Tickets without an assignee SHALL have empty assignee fields and not appear in any user's Time report; tickets flagged deleted SHALL be excluded from the ticket list's status filter options.

#### Scenario: Unassigned ticket
- **WHEN** a ticket has no assignee
- **THEN** it appears in no user's Time report
