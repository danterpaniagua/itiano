# settings-hub Specification

## Purpose
Central settings area: personal settings for every user and system-wide settings for staff. Also stores the key/value app settings used across the app.

## Requirements

### Requirement: User settings page
The system SHALL provide `/settings/` (login required; `/settings/user/` redirects to it) where each user edits first and last name, work schedule (days, start and end time, timezone, Jira display name, holiday country and region), Jira account, contact channels and avatar.

#### Scenario: Jira account selection
- **WHEN** a user chooses a Jira account from the dropdown and saves
- **THEN** the account id is stored on the user's profile

#### Scenario: Invalid country or region
- **WHEN** a country not in the list, or a region not belonging to the chosen country, is posted
- **THEN** an error message is shown and the schedule is not saved

#### Scenario: Avatar
- **WHEN** a user uploads a photo
- **THEN** it replaces the previous one; removing it reverts to the default avatar

### Requirement: Contact channels
The system SHALL let a user add, edit and delete their own contact channels from user settings.

#### Scenario: Add channel
- **WHEN** a user submits the add-channel form
- **THEN** the channel is stored and the user returns to settings

### Requirement: Staff-only app settings
The system SHALL restrict `/settings/app/` and all app-level settings pages (Jira, Tickets, Time Report, Holidays, Vault, Notifications, tags, categories) to staff, returning access denied to non-staff and redirecting anonymous users to log in.

#### Scenario: Non-staff
- **WHEN** a non-staff user opens `/settings/app/`
- **THEN** access is denied

### Requirement: App settings hub
The system SHALL show on `/settings/app/` cards linking to Jira, Tickets, Time Report, Holidays, Vault and Notifications settings. The sidebar SHALL list User Settings, and App Settings only for staff. The Holidays page exists at `/settings/holidays/`; its behavior is specified with time tracking.

#### Scenario: Sidebar for non-staff
- **WHEN** a non-staff user views settings
- **THEN** no App Settings link is shown

### Requirement: Jira status configuration
Staff SHALL manage Jira statuses at `/settings/jira/`: add a status with a name, category and "closed" flag; delete one; toggle the closed flag in place. Names MUST be unique case-insensitively, non-empty, with a valid category (in_progress, blocked, done, testing, backlog, other).

#### Scenario: Duplicate status
- **WHEN** staff add a status whose name matches an existing one ignoring case
- **THEN** an error is shown and nothing is created

#### Scenario: Toggle closed
- **WHEN** staff toggle a status's closed flag
- **THEN** the flag is inverted

### Requirement: Jira base URL and reconcile recipients
Staff SHALL set the Jira base URL, the Jira reconcile projects, and the reconcile notification recipients (users and teams, stored as comma-separated values) at `/settings/jira/`.

#### Scenario: Recipients saved
- **WHEN** staff submit checked users and teams
- **THEN** only valid team ids are stored and used for reconcile notifications

### Requirement: Tags and categories
Staff SHALL create, rename and delete ticket tags and categories; `/settings/tags/` and `/settings/categories/` redirect to `/settings/tickets/`. Automation-managed tags MUST NOT be editable or deletable.

#### Scenario: Redirect
- **WHEN** staff open `/settings/tags/`
- **THEN** they are redirected to the Tickets settings page

### Requirement: Time report settings
Staff SHALL configure the report project, service and environment hierarchy and related report thresholds at `/settings/time-report/`.

#### Scenario: Open page
- **WHEN** staff open `/settings/time-report/`
- **THEN** the page is shown

### Requirement: Vault settings
Staff SHALL manage vault teams (create, edit, members), containers (create, edit, delete), team access grants (add, change level, remove) and the clipboard clear timeout at `/settings/vault/...`.

#### Scenario: Add member
- **WHEN** staff add a user to a team
- **THEN** the user becomes a team member

### Requirement: Notifications settings
Staff SHALL manage the notifications master switch and alert rules at `/settings/notifications/`, as specified in the notifications capability.

#### Scenario: Toggle off
- **WHEN** staff save the form with the switch unchecked
- **THEN** `notifications_enabled` is stored as `False`
