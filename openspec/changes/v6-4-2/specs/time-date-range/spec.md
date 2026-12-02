# Spec Delta

## Purpose
Defines how every time page (Current report, Time Report, In Progress map, ticket timeline) reads, shows and repairs a custom date range, so the selection behaves the same on all of them.

## ADDED Requirements

### Requirement: Custom range control
Every time page that offers a custom range SHALL present From and To as native date pickers with a calendar-icon Apply button next to the Today / Week / Month buttons, and SHALL fill them with ISO `yyyy-mm-dd` values when a custom range is active.

#### Scenario: Picking a date
- **WHEN** a user clicks the From or To field on the Current report, the Time Report or the map
- **THEN** the browser's date picker opens and Apply submits `range=custom` with ISO `date_from` and `date_to`

#### Scenario: Links and badges
- **WHEN** a custom range is active
- **THEN** links that keep the range (tags, statuses, mode) and the range badge use ISO dates

### Requirement: Accepted date formats
The system SHALL read `date_from` and `date_to` as ISO `yyyy-mm-dd`, `dd/mmm/yyyy` (English month abbreviation, case-insensitive), or numeric `dd-mm-yyyy`, `dd/mm/yyyy`, `dd.mm.yyyy` with a two- or four-digit year, where a two-digit year means 20yy.

#### Scenario: Typed URL
- **WHEN** a page is opened with `range=custom&date_from=01-11-26&date_to=30-11-26`
- **THEN** the range is 1 to 30 November 2026

#### Scenario: Old bookmark
- **WHEN** a page is opened with `date_from=23/Oct/2026`
- **THEN** the range starts on 23 October 2026

#### Scenario: Impossible date
- **WHEN** a date such as `31/02/2026` or `23/Xyz/2026` is given
- **THEN** it is treated as invalid

### Requirement: Range repair rules
The system SHALL repair an invalid custom range instead of reporting an error: an invalid or missing From becomes today and the range becomes "today"; an invalid or missing To becomes From; a To earlier than From becomes From. The end of a custom range SHALL be the end of the To day in the viewer's timezone, capped at the current time.

#### Scenario: Invalid From
- **WHEN** `range=custom` and `date_from` is not a valid date
- **THEN** the page shows today and no error message

#### Scenario: Missing To
- **WHEN** `date_from` is valid and `date_to` is missing or invalid
- **THEN** the range is the single From day

#### Scenario: Reversed range
- **WHEN** `date_to` is before `date_from`
- **THEN** To is set equal to From

#### Scenario: Future end
- **WHEN** To is a future date
- **THEN** the range ends now
