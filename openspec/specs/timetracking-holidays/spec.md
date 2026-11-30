# timetracking-holidays Specification

## Purpose
Holidays of a user's country (and optionally region) never count as working days in working-hours calculations. Holidays are stored locally, synced from public APIs, and managed by staff.

## Requirements

### Requirement: Single working-day rule
A date SHALL be a working day for a schedule only when the weekday flag is on AND the date is not a holiday of the schedule's country, or of its region for region-specific holidays. A holiday SHALL never count even if the schedule works that weekday. When the country is empty or has no stored holidays, only the weekday flags apply.

#### Scenario: Holiday on a working weekday
- **WHEN** a holiday falls on a Monday for a Monday-enabled schedule of that country
- **THEN** the date is not a working day

#### Scenario: Saturday holiday with Saturday enabled
- **WHEN** a holiday falls on Saturday and the schedule works Saturdays
- **THEN** the date is not a working day

#### Scenario: No country
- **WHEN** the schedule has no country
- **THEN** only the weekday flags decide

### Requirement: Regional matching
A holiday with a region SHALL apply only to schedules whose region matches it, ignoring case and accents; a holiday with an empty region SHALL apply to the whole country.

#### Scenario: Region match
- **WHEN** a custom holiday has region "Córdoba" and the user's region is "cordoba"
- **THEN** the holiday applies

#### Scenario: Other region
- **WHEN** the user's region differs
- **THEN** the holiday does not apply

### Requirement: Scope of effect
Only schedule-based working-hours figures SHALL change; plain wall-clock durations SHALL be unchanged.

#### Scenario: Wall-clock figure
- **WHEN** a ticket stays In Progress across a holiday
- **THEN** its wall-clock duration is unchanged and its working-hours figure excludes that day

### Requirement: Country and region selection
A schedule SHALL have an optional country from a curated list (AR, PY, UY, CL, BR, BO, PE, CO, MX, ES, US; default AR; empty = none) and an optional region from the country's list (Argentina's provinces and CABA). The user settings form SHALL reject a country not in the list or a region not belonging to the country, storing regions with canonical spelling.

#### Scenario: Invalid region
- **WHEN** a user saves a region that is not in their country's list
- **THEN** the form shows an error and nothing is saved

### Requirement: Holiday sources and sync
Argentina SHALL be fetched from api.argentinadatos.com (kinds inamovible, trasladable and puente all count) and other countries from Nager.Date, keeping only national (`global`) holidays of type Public. Sync SHALL be idempotent per country and year, use a 15 second timeout, send no user data, and upsert by date. For a year that succeeds with at least one item, non-custom national rows no longer returned SHALL be removed; a failed or empty answer SHALL delete nothing.

#### Scenario: API failure
- **WHEN** the API errors for a year
- **THEN** stored rows for that year remain and a warning is logged

#### Scenario: Rerun
- **WHEN** the sync runs again with unchanged data
- **THEN** nothing changes

#### Scenario: Moved holiday
- **WHEN** the API no longer returns a stored date for a successful year
- **THEN** that stored non-custom row is removed

### Requirement: Custom holidays survive sync
Custom holidays SHALL never be modified or removed by sync, and a custom whole-country holiday SHALL prevent creation of an API row for the same date.

#### Scenario: Custom wins
- **WHEN** a custom whole-country holiday exists for a date the API also returns
- **THEN** no API row is created for that date

### Requirement: sync_holidays command
`python manage.py sync_holidays` SHALL sync Argentina plus every country selected by a user (or `--countries`), for `--years` (default: first Jira event year through next year), support `--dry-run` without writing, print per-country-year counts, and exit with an error listing failed country-years while keeping stored data.

#### Scenario: Dry run
- **WHEN** `--dry-run` is used
- **THEN** counts are reported and nothing is written

### Requirement: Best-effort sync on country pick
When a user saves a country that has no stored holidays, the system SHALL attempt one sync for it and ignore any failure.

#### Scenario: Sync fails
- **WHEN** the API is unreachable while saving the schedule
- **THEN** the schedule is still saved

### Requirement: Holidays settings page
Staff SHALL be able to open `/settings/holidays/`, showing a section per active country (Argentina plus selected countries) with holidays per year, the last sync time, and a "Sync now" action. Staff SHALL be able to add custom holidays (valid country, optional region of that country, valid date, name up to 200 characters, unique per country, region and date) and delete custom holidays only.

#### Scenario: Duplicate custom holiday
- **WHEN** staff add a holiday with an existing country, region and date
- **THEN** an error is shown and nothing is created

#### Scenario: Delete API holiday
- **WHEN** a delete is posted for a non-custom holiday
- **THEN** it is not deleted
