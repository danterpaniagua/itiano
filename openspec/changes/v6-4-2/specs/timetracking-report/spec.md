# Spec Delta

## MODIFIED Requirements

### Requirement: Range selector
The system SHALL accept `range` with values `today`, `week`, `month` or `custom`, defaulting to `today`. Custom ranges SHALL follow the `time-date-range` capability: date pickers with ISO `YYYY-MM-DD` values, tolerant parsing, and the repair rules, interpreted in the viewer's `WorkSchedule.timezone`; the range end SHALL be capped at the current time.

#### Scenario: Unknown range value
- **WHEN** `range` is not one of the allowed values
- **THEN** the report uses `today`

#### Scenario: Week and month windows
- **WHEN** `range=week` or `range=month`
- **THEN** the window starts at local midnight 7 or 30 days before now and ends now

#### Scenario: Reversed custom range
- **WHEN** `date_to` is earlier than `date_from`
- **THEN** `date_to` is set equal to `date_from`

### Requirement: Ticket timeline
The ticket timeline SHALL show the all-time status history, time by status and manual time entries for the chosen `date_from`/`date_to` (default today, read with the `time-date-range` rules), the latest comments (`last_msgs` of 1, 3, 5 or 10, default 3), range-filtered comments, and a Jira link `{jira_base_url}/browse/<key>` only when `jira_base_url` is set.

#### Scenario: Invalid last_msgs
- **WHEN** `last_msgs` is not 1, 3, 5 or 10
- **THEN** 3 comments are shown

#### Scenario: No base URL
- **WHEN** the `jira_base_url` setting is empty
- **THEN** no Jira link is rendered

#### Scenario: Missing To date
- **WHEN** `date_from` is valid and `date_to` is missing or invalid
- **THEN** the timeline covers the From day only
