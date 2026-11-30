# notifications Specification

## Purpose
In-app notification system. Other parts of the app alert a user, a list of users, or every current member of a team; recipients see them in a navbar bell and on a full page. Staff can also manage Jira alert rules that notify once per matching ticket.

## Requirements

### Requirement: One notification per recipient
The system SHALL store one notification row per recipient with a message (truncated to 500 characters), an optional link, a free-text source tag, a creation time and a nullable read time.

#### Scenario: Team fan-out
- **WHEN** a notification is sent to a team with three members
- **THEN** three separate notifications are created, one per member

#### Scenario: Long message
- **WHEN** a message longer than 500 characters is sent
- **THEN** it is stored truncated to 500 characters

### Requirement: Recipient selection rules
The system SHALL require exactly one of "users" (a user or a collection of users) or "team" when notifying, and SHALL raise an error otherwise. A team SHALL be resolved to its members at the time of the call.

#### Scenario: Both or neither given
- **WHEN** a notification is requested with both users and team, or with neither
- **THEN** a ValueError is raised, even when notifications are disabled system-wide

#### Scenario: Empty recipients
- **WHEN** an empty user list or a team with no members is given
- **THEN** nothing is created and no error occurs

#### Scenario: Membership changes later
- **WHEN** a user joins a team after a notification was sent to it
- **THEN** that user does not receive the earlier notification

### Requirement: System-wide on/off switch
The system SHALL gate all notification creation on the app setting `notifications_enabled` (default on), which staff can change at Settings -> Notifications (`/settings/notifications/`).

#### Scenario: Disabled
- **WHEN** `notifications_enabled` is `False` and any trigger fires
- **THEN** no notification is created

#### Scenario: Non-staff access to the switch
- **WHEN** a non-staff user opens `/settings/notifications/`
- **THEN** access is denied

### Requirement: Notification list page
The system SHALL provide `/notifications/` (login required) listing all of the current user's notifications, newest first, with a Back button that goes to the previous page.

#### Scenario: Own notifications only
- **WHEN** a user opens the list
- **THEN** only that user's notifications are shown

### Requirement: Navbar bell
The system SHALL show, on every page for authenticated users, an unread count and the 8 most recent notifications, computed on each request, and SHALL render the bell both beside the mobile menu toggle (below the lg breakpoint) and beside the avatar (lg and up).

#### Scenario: Unread badge
- **WHEN** a user has unread notifications
- **THEN** the bell shows the number of unread ones

### Requirement: Opening a notification marks it read
The system SHALL, on `GET /notifications/<id>/open/`, set the read time if unset and redirect to the notification's link, or to the list page when the link is blank. Notifications of other users MUST return 404.

#### Scenario: Open with link
- **WHEN** a user opens an unread notification that has a link
- **THEN** it is marked read and the user is redirected to the link

#### Scenario: Another user's notification
- **WHEN** a user opens a notification belonging to someone else
- **THEN** a 404 is returned and nothing changes

### Requirement: Mark all read
The system SHALL provide a POST-only `/notifications/mark-all-read/` that marks all of the user's unread notifications read and redirects to the `next` value only if it is a safe URL for this host, otherwise to the list page.

#### Scenario: Untrusted next
- **WHEN** `next` points to an external host
- **THEN** the user is redirected to `/notifications/`

### Requirement: Vault sharing notifications
The system SHALL notify the team (source `vault_share`) when a credential is created with team visibility and a team, when an existing credential becomes team-visible or changes team, and when a new container access grant is created for a team. Edits that do not newly share, and changes to an existing grant's access level, MUST NOT notify.

#### Scenario: Newly shared on edit
- **WHEN** a credential's visibility changes to team
- **THEN** the team's members are notified

#### Scenario: Unrelated edit
- **WHEN** an already team-shared credential is edited without changing team or visibility
- **THEN** no notification is created

#### Scenario: Container grant
- **WHEN** a container access grant is created for a team
- **THEN** the team's members are notified, linking to the vault filtered by that container

### Requirement: Jira reconcile completion notification
The `jira_reconcile` command SHALL, when at least one issue was scanned, send one notification (source `jira_reconcile`) to the union of users named in `jira_reconcile_notify_users` and members of teams in `jira_reconcile_notify_teams`, deduplicated. With no configured recipients, or no issues scanned, nothing SHALL be sent. These recipients are configured by staff at Settings -> Jira.

#### Scenario: User in both sources
- **WHEN** a user is listed individually and is a member of a configured team
- **THEN** that user receives exactly one notification

#### Scenario: Message format
- **WHEN** the run is a key-range run
- **THEN** the message is "jira_reconcile last: Created <n> Updated <m>"
- **WHEN** the run is a time-based run
- **THEN** the message is "jira_reconcile by_time: Updated: <m>"

#### Scenario: Empty run
- **WHEN** no issues were scanned
- **THEN** no notification is sent

### Requirement: Alert rules
The system SHALL let staff create, edit, activate/deactivate and test alert rules at `/settings/notifications/rules/...`. A rule has a name, a JSON filter, a grace period in minutes (default 15, 0 or more), a message with `{key}`, `{title}`, `{project}`, `{status}` placeholders, optional recipients (users, teams, and optionally the ticket assignee), and a start time set at creation. Saving MUST be rejected with a message for an empty name, empty message, invalid JSON, a malformed or unsupported filter, an invalid placeholder, or an invalid grace period.

#### Scenario: Invalid filter
- **WHEN** staff save a rule whose filter uses an unsupported operator
- **THEN** the rule is not saved and an error message is shown

#### Scenario: Test a rule
- **WHEN** staff open a rule with `?test_key=<issue key>`
- **THEN** the page reports whether the ticket was found and whether the rule matches it, without sending anything

### Requirement: Rule evaluation by command
The `jira_rules_check` command SHALL evaluate every active rule against tickets that are not deleted, were created after the rule's start time and at least the grace period ago, and not yet alerted for that rule, using a payload rebuilt from the current ticket. For each match with at least one recipient it SHALL send one notification (source `jira_rule`) and record a hit so the (rule, ticket) pair alerts only once, up to 50 notifications per rule per run. It MUST do nothing when notifications are disabled.

#### Scenario: Once per ticket
- **WHEN** the command runs twice and a ticket matches both times
- **THEN** recipients are notified only on the first run

#### Scenario: No recipients
- **WHEN** a matching ticket resolves to no recipients
- **THEN** nothing is sent and no hit is recorded

#### Scenario: Assignee recipient
- **WHEN** a rule has "notify assignee" on and the ticket assignee's Jira account id matches a user profile
- **THEN** that user is included, deduplicated with other recipients

#### Scenario: Link
- **WHEN** the Jira base URL is configured
- **THEN** the notification links to the Jira browse URL, otherwise to the ticket timeline
