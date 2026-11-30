# timetracking-report Specification

## Purpose
The "Current" time report at `/time/current/` shows the signed-in user's Jira tickets and the time spent per status over a selectable range, plus a per-ticket timeline at `/time/current/ticket/<issue_key>/`. It is reconstructed from stored Jira webhook events.

## Requirements

### Requirement: Login and ticket scope
The system SHALL require login for the report and the ticket timeline, and SHALL only report tickets assigned to the viewer, matched by `UserProfile.jira_account_id` against the ticket's assignee account id, falling back to `WorkSchedule.jira_username` against the assignee name (case-insensitive).

#### Scenario: Anonymous visitor
- **WHEN** an unauthenticated user requests `/time/current/`
- **THEN** the system redirects to login

#### Scenario: Matching by account id
- **WHEN** the viewer has a Jira account id configured
- **THEN** only tickets whose assignee account id equals it are reported

### Requirement: Range selector
The system SHALL accept `range` with values `today`, `week`, `month` or `custom`, defaulting to `today`. Custom ranges SHALL use `date_from` and `date_to` as ISO `YYYY-MM-DD` dates interpreted in the viewer's `WorkSchedule.timezone`; the range end SHALL be capped at the current time.

#### Scenario: Unknown range value
- **WHEN** `range` is not one of the allowed values
- **THEN** the report uses `today`

#### Scenario: Week and month windows
- **WHEN** `range=week` or `range=month`
- **THEN** the window starts at local midnight 7 or 30 days before now and ends now

#### Scenario: Reversed custom range
- **WHEN** `date_to` is earlier than `date_from`
- **THEN** `date_to` is set equal to `date_from`

### Requirement: Time mode
The system SHALL accept `time=overlap` or `time=exclusive`, defaulting to exclusive for any other value. In exclusive mode only one ticket owns In Progress time at any instant: a ticket with an active In Progress subtask of the same user yields to it, otherwise the most recently entered ticket wins, and the previous ticket resumes when the owner leaves In Progress. Only In Progress time is exclusive.

#### Scenario: Default mode
- **WHEN** the request has no `time` parameter
- **THEN** exclusive mode is used

#### Scenario: Two tickets in progress
- **WHEN** two unrelated tickets are In Progress and exclusive mode is active
- **THEN** the later-entered ticket owns the overlapping time and the other is shown as paused in the Today panel

### Requirement: In Progress time within a range
The system SHALL count In Progress time for the portion of each stay overlapping the range, including stays that began before the range or are still open. A stay that ended before the range start counts zero.

#### Scenario: Stay spans range start
- **WHEN** a ticket entered In Progress before the range start and is still In Progress
- **THEN** its time counts from the range start to now

### Requirement: Carried-over stays
The system SHALL NOT count, in wall-clock time, the hours before the schedule's start time on a local day for a stay that began on an earlier day, and SHALL count nothing for such a stay on a non-working day. A stay entered that day counts from its entry.

#### Scenario: Overnight stay
- **WHEN** a ticket was left In Progress overnight
- **THEN** its time on the next working day starts at the schedule start time

### Requirement: Time by Status
The system SHALL show per-status totals where In Progress is calendar time with a sum and an average per contributing ticket, and Blocked, Testing and Backlog categories are measured in working hours and omitted when zero. Terminal statuses (`JiraStatusConfig.is_terminal`) SHALL NOT appear as bars but SHALL be summarised in a closed footer. The card SHALL be highlighted when a Blocked or Testing ticket exceeds the `stuck_threshold_hours` setting (default 16 working hours).

#### Scenario: Unused status
- **WHEN** no ticket spent time in Testing during the range
- **THEN** no Testing row is shown

#### Scenario: Trend baseline
- **WHEN** the previous equal-length window has less than `trend_min_baseline_seconds` (default 300) for a status
- **THEN** the trend shows "new" instead of a percentage

### Requirement: Done tickets panel
The system SHALL list as Done only tickets whose current status is literally `Done` and whose latest Done entry falls inside the range, newest first. Tickets that were reopened SHALL be excluded.

#### Scenario: Reopened ticket
- **WHEN** a ticket reached Done in the range and was later reopened
- **THEN** it is not listed

### Requirement: Currently In Progress panel
The system SHALL list all of the viewer's tickets currently In Progress regardless of range or filters, with time since the current stay began, total In Progress time today in the viewer's timezone, and the latest comment. When more than one ticket is In Progress it SHALL show a warning state. A subtask whose parent resolves to a stored ticket SHALL be shown inside a parent envelope, and the parent only receives time during windows where none of its children were active.

#### Scenario: Several tickets in progress
- **WHEN** two or more tickets are In Progress
- **THEN** the panel shows a warning highlight and count

### Requirement: Filters
The system SHALL support repeatable `tags` and `statuses` parameters that filter tickets across all panels and are preserved across range changes.

#### Scenario: Tag filter
- **WHEN** `tags` is given
- **THEN** panels list only tickets matching the selected tags

### Requirement: Time by Project and Environment
The system SHALL show Time by Project and Time by Environment from tag attribution of In Progress time, with an All and a Labor (schedule-clipped working time) value per tag. When `ReportProject` rows exist, Time by Project SHALL be shown as a project/service hierarchy.

#### Scenario: Labor value
- **WHEN** the Labor toggle is selected
- **THEN** values are In Progress seconds clipped to the viewer's work schedule

### Requirement: Status history pivot and Gantt
The system SHALL show a status history pivot (columns ordered by `JiraStatusConfig` category; terminal columns show the latest entry timestamp, others show duration) and a Gantt, both grouping subtasks under their parent.

#### Scenario: Terminal column
- **WHEN** a status is configured terminal
- **THEN** its pivot cell shows the latest time the ticket entered it

### Requirement: Ticket timeline
The ticket timeline SHALL show the all-time status history, time by status and manual time entries for the chosen `date_from`/`date_to` (default today), the latest comments (`last_msgs` of 1, 3, 5 or 10, default 3), range-filtered comments, and a Jira link `{jira_base_url}/browse/<key>` only when `jira_base_url` is set.

#### Scenario: Invalid last_msgs
- **WHEN** `last_msgs` is not 1, 3, 5 or 10
- **THEN** 3 comments are shown

#### Scenario: No base URL
- **WHEN** the `jira_base_url` setting is empty
- **THEN** no Jira link is rendered
