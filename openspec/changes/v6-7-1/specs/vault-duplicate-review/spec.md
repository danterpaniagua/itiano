# Spec Delta

## ADDED Requirements

### Requirement: Resolution sets the review state
The system SHALL set the credential chosen as the winner of a duplicate group to valid, recording the user who chose it and the time. Marking a group as none-right SHALL leave every candidate pending. Reopening a group MUST NOT change any review state.

#### Scenario: Winner becomes valid
- **WHEN** a user keeps one of three pending candidates
- **THEN** the winner is valid, the other two are soft-deleted and the changelog records the resolution

#### Scenario: None is right
- **WHEN** a user marks a group of two pending candidates as none-right
- **THEN** both stay pending and both stay in the list
