# Spec Delta

## ADDED Requirements

### Requirement: Candidates with the same password
The system SHALL allow a duplicate group to hold candidates whose passwords are the same, when they come from different imports. The review screen SHALL show them as "same" and each candidate's source tags and file name, so the user can choose the right one by origin.

#### Scenario: Same password, two files
- **WHEN** two imported files hold the same entry with the same password and review all matches was on
- **THEN** the group shows both candidates as "same", each with its own source tags and file name

#### Scenario: Winner with equal passwords
- **WHEN** the user keeps one of two candidates that have the same password
- **THEN** the other is soft-deleted with a changelog entry and its origin records move to the winner, which shows both as selected
