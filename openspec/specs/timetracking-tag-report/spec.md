# timetracking-tag-report Specification

## Purpose
The tag report at `/time/report/` lists the viewer's Jira tickets grouped by tag with working-hours figures (In Progress, Blocked, Overlapped, Paused) and can produce a copyable AI prompt. Closed periods can generate personal notes automatically.

## Requirements

### Requirement: Access and scope
The system SHALL require login for `/time/report/` and `/time/report/prompt/` and SHALL only include non-deleted tickets assigned to the viewer (by Jira account id, else by username).

#### Scenario: Anonymous
- **WHEN** an unauthenticated user requests the page
- **THEN** the system redirects to login

### Requirement: Range
The system SHALL accept `range` of `today`, `week`, `month` or `custom` (`date_from`/`date_to` typed as `dd/mmm/yyyy`, ISO also accepted), defaulting to `week`. An invalid or reversed custom range SHALL show an error and fall back to `week`.

#### Scenario: Default
- **WHEN** no range is given
- **THEN** the last 7 days are used

#### Scenario: Reversed custom range
- **WHEN** `date_to` is before `date_from`
- **THEN** an error is shown and week is used

### Requirement: Tag selection
The system SHALL use the repeatable `tags` parameter, or the `time_report_default_tags` setting (default `SmartPedidos, SmartLoyalty, Operaciones, SmartCloud`) when none is selected. A ticket SHALL be listed under every selected tag it carries, while the grand total counts each ticket once.

#### Scenario: No tags selected
- **WHEN** no `tags` parameter is given
- **THEN** the default tags apply

### Requirement: Working-hours figures
For each ticket the system SHALL compute, in working hours inside the range: IP (time owned under exclusive ownership with the carry-over rule, decided across all of the viewer's tickets regardless of the tag filter), Blocked (statuses whose category is `blocked`), Overlapped (In Progress time the ticket did not own) and Paused = Blocked + Overlapped. A ticket SHALL be listed only if it had owned IP time, Blocked or Overlapped periods, or was created or finished in the range.

#### Scenario: Paused total
- **WHEN** a ticket has Blocked and Overlapped time
- **THEN** its Paused value equals their sum

#### Scenario: Inactive ticket
- **WHEN** a ticket has no activity and was not created or finished in the range
- **THEN** it is not listed

### Requirement: Created and finished
The system SHALL show Created from Jira `fields.created` (falling back to the ticket's stored creation time) and Finished as the time the ticket reached its current done status, or "-" when not done or reopened.

#### Scenario: Reopened ticket
- **WHEN** a ticket was Done and later reopened
- **THEN** Finished is "-"

### Requirement: Layout totals
The system SHALL show Paused as a group of Blocked, Overlapped and Total sub-columns, a subtotal row per tag section and a grand total row.

#### Scenario: Subtotals
- **WHEN** several tags are shown
- **THEN** each section ends with a subtotal and a grand total follows

### Requirement: Prompt generation
`GET /time/report/prompt/` SHALL return JSON `{prompt}` for the same query string, built from the `prompt_time_report` system prompt by replacing `{tag}`, `{range}` and `{tickets}` as plain text; when the template has no `{tickets}` the block SHALL be appended. Each ticket SHALL appear once under the first selected tag it carries, with its times, a transition map and context taken from the "Qué pasó" description section (max 1500 characters) or else the first 600 characters of the description. Nothing SHALL be sent to external services.

#### Scenario: No tickets placeholder
- **WHEN** the template lacks `{tickets}`
- **THEN** the ticket block is appended at the end

#### Scenario: No activity
- **WHEN** no ticket has activity
- **THEN** the tickets block states there are no tickets with activity in the range

### Requirement: Automatic personal reports
The `time_report_close` command SHALL, for each active user with a Jira link, create a private note with the prompt for each closed weekly, monthly or N-day period enabled in settings, recording every handled period in `GeneratedTimeReport` so reruns create nothing, deleted notes are not recreated, and periods without activity are recorded as empty without a note.

#### Scenario: Rerun
- **WHEN** the command runs twice for the same closed period
- **THEN** the second run creates no note
