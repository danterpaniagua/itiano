# core-dashboard-docs Specification

## Purpose
The core app provides the home dashboard of per-app cards, the central documentation hub, health and profile endpoints, login configuration, per-user timezone activation and automatic user profiles.

## Requirements

### Requirement: Login and home
The system SHALL serve the dashboard at `/`, require login for it (anonymous users redirected to `/accounts/login/`), and send users to `/` after login. Authentication URLs SHALL come from Django's standard `/accounts/` views.

#### Scenario: Anonymous
- **WHEN** an anonymous user opens `/`
- **THEN** they are redirected to the login page

### Requirement: Dashboard cards for all users
The dashboard SHALL show cards for Tickets (count of tickets not closed or cancelled), Jira Integration (count of Jira tickets), Credential Vault (user's own credentials), Clipboard, Notes (user's notes), Notifications (unread count) and Time Tracking, each linking to its app.

#### Scenario: Open tickets count
- **WHEN** the dashboard renders
- **THEN** the Tickets card shows the number of tickets whose state is neither closed nor cancelled

### Requirement: Staff-only dashboard cards
The dashboard SHALL show the Contacts (count), JSON Sandbox, App Settings and Automations (count of active triggers) cards only to staff users.

#### Scenario: Non-staff
- **WHEN** a non-staff user views the dashboard
- **THEN** Contacts, JSON Sandbox, App Settings and Automations cards are absent

### Requirement: Time Tracking card
The Time Tracking card SHALL show today's and this week's (Monday start) In Progress hours for the user's assigned Jira tickets, computed in the user's schedule timezone from status changelog transitions to "In Progress", including a still-ongoing segment up to now. Tickets are matched by the profile's Jira account id, else by the work schedule's Jira username (case-insensitive). With neither set, the card SHALL show a prompt linking to user settings to set a Jira username.

#### Scenario: No Jira identity
- **WHEN** the user has no Jira account id and no Jira username
- **THEN** hours are 0 and the "Set Jira username" link is shown

### Requirement: Central docs hub
The system SHALL serve `/docs/` (login required) as tabs that include each app's docs fragment: Tickets, Jira, Clipboard, Notes, Time Tracking, Vault and Notifications for everyone, and Contacts, Automations, JSON Sandbox and Settings only for staff.

#### Scenario: Staff tabs
- **WHEN** a non-staff user opens `/docs/`
- **THEN** the Contacts, Automations, JSON Sandbox and Settings tabs are not rendered

### Requirement: Health and profile endpoints
The system SHALL expose `/health/` without login, returning `{"status": "ok"}` when the database connection works and `{"status": "error"}` with status 503 otherwise. `/profile/` (login required) SHALL redirect to `/settings/#profile`.

#### Scenario: Database down
- **WHEN** the database connection fails
- **THEN** `/health/` returns 503

### Requirement: User timezone
For authenticated users the system SHALL activate the timezone from their work schedule for each request, falling back to the default timezone when none is set or it is invalid, and for anonymous users.

#### Scenario: Schedule timezone
- **WHEN** a user's work schedule has a timezone
- **THEN** datetimes in that request render in that timezone

### Requirement: Automatic user profile
The system SHALL create a user profile when a user is created, with role admin for superusers and requester otherwise.

#### Scenario: New superuser
- **WHEN** a superuser account is created
- **THEN** its profile role is admin

### Requirement: Context data
The system SHALL expose the app version and, for authenticated users, the unread notification count and 8 most recent notifications to all templates.

#### Scenario: Unread badge
- **WHEN** an authenticated user has unread notifications
- **THEN** the count is available to templates
