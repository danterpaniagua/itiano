# Spec Delta

## MODIFIED Requirements

### Requirement: Range
The system SHALL accept `range` of `today`, `week`, `month` or `custom`, defaulting to `week`. A custom range SHALL be selected and repaired as defined by the `time-date-range` capability (native date pickers, ISO values, no error message).

#### Scenario: Invalid custom range
- **WHEN** a custom range has a bad From date
- **THEN** the map shows today and no error is shown
