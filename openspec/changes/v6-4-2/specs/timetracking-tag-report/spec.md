# Spec Delta

## MODIFIED Requirements

### Requirement: Range
The system SHALL accept `range` of `today`, `week`, `month` or `custom`, defaulting to `week`. A custom range SHALL be selected and repaired as defined by the `time-date-range` capability (native date pickers, ISO values, no error message).

#### Scenario: Default
- **WHEN** no range is given
- **THEN** the last 7 days are used

#### Scenario: Reversed custom range
- **WHEN** `date_to` is before `date_from`
- **THEN** To is set equal to From and no error is shown

#### Scenario: Typed format in the URL
- **WHEN** the page is opened with `range=custom&date_from=01-11-26&date_to=30-11-26`
- **THEN** the report covers 1 to 30 November 2026
