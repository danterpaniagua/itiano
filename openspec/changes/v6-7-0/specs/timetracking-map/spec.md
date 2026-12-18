# Spec Delta

## MODIFIED Requirements

### Requirement: Exclusive ownership
In exclusive view only one ticket SHALL own In Progress time at any instant: from the cut-over date the lowest Jira Rank wins and before it the latest entry wins, a parent yields to its active child, and the previous ticket resumes when the owner leaves. Stays are decided by status category, so moving between two In Progress-category statuses is one stay.

#### Scenario: Resume
- **WHEN** the owner leaves In Progress while another ticket is still In Progress
- **THEN** the other ticket resumes owning time

#### Scenario: Rank decides after the cut-over
- **WHEN** two tickets are In Progress after the cut-over
- **THEN** the lower Jira Rank owns the time regardless of which entered later
