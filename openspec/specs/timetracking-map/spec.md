# timetracking-map Specification

## Purpose
The In Progress map at `/time/map/` shows how a user's focus moved between tickets over a range, either as an exclusive focus chain (default) or as a list of every entry into In Progress.

## Requirements

### Requirement: Access and scope
The system SHALL require login and SHALL show only the viewer's own tickets, matched by Jira account id, falling back to `WorkSchedule.jira_username`.

#### Scenario: Anonymous
- **WHEN** an unauthenticated user requests `/time/map/`
- **THEN** the system redirects to login

### Requirement: Range
The system SHALL accept `range` of `today`, `week`, `month` or `custom`, defaulting to `week`, with custom `date_from`/`date_to` typed as `dd/mmm/yyyy` (ISO also accepted). An invalid or reversed range SHALL show an inline error and fall back to `week`.

#### Scenario: Invalid custom range
- **WHEN** a custom range has a bad date
- **THEN** an error is shown and week is used

### Requirement: View mode
The system SHALL use `time=exclusive` by default and `time=overlap` to show the entries map.

#### Scenario: Overlap view
- **WHEN** `time=overlap`
- **THEN** every entry into In Progress is shown instead of the focus chain

### Requirement: Tag filter
The `tags` parameter (repeatable, AND) SHALL filter on Jira labels and only hide tickets; ownership and owned time are computed over all of the viewer's tickets first.

#### Scenario: Filtering
- **WHEN** a tag filter hides a ticket that owned time
- **THEN** other tickets' owned time is unchanged

### Requirement: Exclusive ownership
In exclusive view only one ticket SHALL own In Progress time at any instant: the latest entry wins, a parent yields to its active child, and the previous ticket resumes when the owner leaves. Stays are decided by status category, so moving between two In Progress-category statuses is one stay.

#### Scenario: Resume
- **WHEN** the owner leaves In Progress while another ticket is still In Progress
- **THEN** the other ticket resumes owning time

### Requirement: Carry-over rule
A stay that began before a local day SHALL restart at the schedule's first working hour on that day and count nothing on a non-working day; same-day entries count from entry.

#### Scenario: Non-working day
- **WHEN** a stay runs through a non-working day
- **THEN** that day contributes no time

### Requirement: Focus chain
The system SHALL list days newest first, omit days with no counted time, and number each day's stays in time order. A return to a paused ticket lasting under 60 seconds SHALL be folded into that ticket's earlier card while its time still counts.

#### Scenario: Short return
- **WHEN** focus returns to a paused ticket for under 60 seconds
- **THEN** it is folded into the earlier card

### Requirement: Parent and subtask handling
A subtask stay while its parent is also In Progress SHALL be shown in a parent envelope; a subtask stay while its parent is not In Progress SHALL be a plain card noting it is a subtask, with a warning only when the parent is one of the viewer's own tickets. Time SHALL NOT change because of these presentation rules.

#### Scenario: Parent not in progress
- **WHEN** a subtask is worked while its own parent ticket is not In Progress
- **THEN** the card shows a parent-not-in-progress warning

### Requirement: Alert banner
In exclusive view the system SHALL show a banner counting stays that ran under a parent that was not In Progress, only for parents that are the viewer's own tickets, and hide it when there are none.

#### Scenario: No such stays
- **WHEN** no stay matches
- **THEN** no banner is shown
