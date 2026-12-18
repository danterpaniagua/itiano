# Spec Delta

## MODIFIED Requirements

### Requirement: Time mode
The system SHALL accept `time=overlap` or `time=exclusive`, defaulting to exclusive for any other value. In exclusive mode only one ticket owns In Progress time at any instant: a ticket with an active In Progress subtask of the same user yields to it, otherwise the owner is decided by the Jira Rank order from the cut-over date on (lowest Rank wins) and by the most recently entered ticket before it, and the previous ticket resumes when the owner leaves In Progress. Only In Progress time is exclusive.

#### Scenario: Default mode
- **WHEN** the request has no `time` parameter
- **THEN** exclusive mode is used

#### Scenario: Two tickets in progress
- **WHEN** two unrelated tickets are In Progress before the cut-over and exclusive mode is active
- **THEN** the later-entered ticket owns the overlapping time and the other is shown as paused in the Today panel

#### Scenario: Two tickets in progress after the cut-over
- **WHEN** two unrelated tickets are In Progress after the cut-over and exclusive mode is active
- **THEN** the ticket with the lower Jira Rank owns the overlapping time and the other is shown as paused in the Today panel
