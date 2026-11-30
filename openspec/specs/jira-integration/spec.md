# jira-integration Specification

## Purpose
Mirror Jira tickets and their history locally via a webhook receiver and a reconciliation command, and expose browsing and staff maintenance pages for the mirrored data.

## Requirements

### Requirement: Webhook endpoint accepts only POST
The system SHALL expose a webhook endpoint at `webhook/` under the Jira integration URL prefix that accepts POST requests without CSRF or login, and MUST reject other methods with HTTP 405.

#### Scenario: GET to the webhook
- **WHEN** a GET request is sent to the webhook endpoint
- **THEN** the response is 405 Method Not Allowed

### Requirement: Webhook signature verification
When the `JIRA_WEBHOOK_SECRET` setting is non-empty, the system SHALL require an `X-Hub-Signature` header of the form `sha256=<hex HMAC-SHA256 of the body>` and MUST respond 403 when it is missing or does not match. When the secret is empty, the system SHALL accept requests without a signature.

#### Scenario: Valid signature
- **WHEN** a secret is configured and the request carries the correct HMAC signature
- **THEN** the payload is processed and the response is 200

#### Scenario: Missing or wrong signature
- **WHEN** a secret is configured and the signature header is absent or incorrect
- **THEN** the response is 403 and nothing is stored

#### Scenario: No secret configured
- **WHEN** the secret is empty and a request has no signature
- **THEN** the payload is processed normally

### Requirement: Webhook payload handling
The system SHALL respond 400 to a body that is not valid JSON, and 200 without storing anything when the payload has no `issue` or the issue has no key.

#### Scenario: Invalid JSON
- **WHEN** the body is not valid JSON
- **THEN** the response is 400

#### Scenario: Payload without an issue
- **WHEN** a valid payload has no issue object
- **THEN** the response is 200 and no ticket or event is created

### Requirement: Ticket upsert from webhook
For any non-delete event with an issue key, the system SHALL create or update the `JiraTicket` keyed by issue key, setting title (max 500 chars), project key, issue type, assignee display name, assignee account id, string labels and parent key from the payload's `fields` snapshot. It SHALL store a `JiraEvent` with the event type, a human-readable summary, the full payload, and `received_at` taken from the payload's millisecond `timestamp` (current time when absent or non-numeric), and then dispatch the payload to the automations pipeline with source `jira`.

#### Scenario: New ticket event
- **WHEN** a `jira:issue_created` payload arrives for an unknown key
- **THEN** a ticket is created with fields from the snapshot and one event is stored with `received_at` from the payload timestamp

#### Scenario: Unassigned ticket
- **WHEN** the payload has no assignee
- **THEN** the ticket's assignee and assignee account id are empty

### Requirement: Status updates come from changelog items
The system SHALL set `JiraTicket.status` from the `toString` of the first changelog item whose field is `status`. When no such item exists, the system MUST use the snapshot status only for `jira:issue_created` events and only if the ticket has no status yet; it MUST NOT overwrite status from the snapshot on any other event.

#### Scenario: Update with status changelog
- **WHEN** a `jira:issue_updated` payload has a status changelog item with toString "In Progress"
- **THEN** the ticket status becomes "In Progress"

#### Scenario: Update without status changelog
- **WHEN** a `jira:issue_updated` payload has only a snapshot status (e.g. localized "En curso")
- **THEN** the ticket status is unchanged

#### Scenario: Creation arrives after transition
- **WHEN** a `jira:issue_created` payload arrives for a ticket that already has a status
- **THEN** the existing status is preserved

### Requirement: Soft deletion via webhook
On `jira:issue_deleted` the system SHALL set `is_deleted=True` on the matching ticket, update no other fields, store no event, and respond 200.

#### Scenario: Delete event
- **WHEN** a `jira:issue_deleted` payload arrives for a known ticket
- **THEN** the ticket is flagged deleted and keeps its other data

### Requirement: Event summary
The system SHALL build each event summary from its changelog items as `field: from → to` (or `field set to to`) joined by `; `, else `Comment by <author>` / `Comment added` for comment payloads, else a title-cased event type; summaries are truncated to 500 characters with an ellipsis.

#### Scenario: Status change summary
- **WHEN** the changelog has a status item from "Backlog" to "Testing"
- **THEN** the summary contains `status: Backlog → Testing`

### Requirement: Ticket list page
The system SHALL provide a login-required ticket list at the Jira URL root showing all tickets with their event counts and last event, with filters by labels (ticket must have every selected label) and by status (any selected status).

#### Scenario: Filter by label
- **WHEN** a logged-in user selects a label
- **THEN** only tickets carrying that label are listed

#### Scenario: Anonymous user
- **WHEN** an unauthenticated user requests the list
- **THEN** the user is redirected to login

### Requirement: Ticket detail page
The system SHALL provide a login-required detail page per issue key showing the ticket, its events newest first with pretty-printed payloads, a status timeline built from status changelog items (newest first, each entry with a duration and an "ongoing" flag for the last one), the current user's own time entries for the ticket, its parent (from the local ticket, or the latest event's payload when not stored) and its children (local tickets with that parent plus subtasks from the latest event payload). It MUST return 404 for an unknown key.

#### Scenario: Unknown key
- **WHEN** the detail page is requested for an unknown issue key
- **THEN** the response is 404

#### Scenario: Timeline durations
- **WHEN** a ticket has two status transitions
- **THEN** the intermediate status shows the time between them and the last status shows time until now as ongoing

### Requirement: Staff maintenance actions
The system SHALL restrict toggling a ticket's deleted flag, resending an event to automations, and opening an event in the sandbox to staff users (others receive 403). Toggle and resend MUST be POST-only. Toggle SHALL invert `is_deleted` and redirect to the detail page; resend SHALL dispatch the stored payload to automations with source `jira` and redirect; sandbox SHALL place the payload in the session and redirect to the sandbox page.

#### Scenario: Non-staff toggle
- **WHEN** a non-staff user POSTs to toggle-deleted
- **THEN** the response is 403 and the flag is unchanged

#### Scenario: Staff toggle
- **WHEN** a staff user POSTs to toggle-deleted on a deleted ticket
- **THEN** the ticket becomes not deleted

### Requirement: Reconcile credentials from environment
The `jira_reconcile` command SHALL read `JIRA_API_BASE_URL`, `JIRA_API_EMAIL` and `JIRA_API_TOKEN` from settings (environment variables) and MUST abort with a message on stderr, doing no work, when any is empty. It SHALL authenticate with HTTP basic auth and retry up to three times on HTTP 429, honoring `Retry-After`.

#### Scenario: Missing credentials
- **WHEN** the command runs with any credential unset
- **THEN** it prints a not-configured message and exits without calling Jira

### Requirement: Scheduled reconcile (by_time)
`jira_reconcile` (default mode `by_time`) SHALL search Jira via JQL for issues in the projects of AppSetting `jira_reconcile_projects` (default `GITIN`; empty means all) updated since the watermark in AppSetting `jira_reconcile_watermark`, or, when no valid watermark exists, since `jira_reconcile_lookback_hours` ago (default 24; invalid or non-positive values fall back to 24). It SHALL skip issues not already stored locally. The watermark SHALL be set to the run start time only when the run had zero errors.

#### Scenario: Clean run
- **WHEN** a by_time run finishes with no errors
- **THEN** the watermark is set to the run start time

#### Scenario: Run with errors
- **WHEN** at least one issue fails during the run
- **THEN** the watermark is not advanced

#### Scenario: Unknown ticket
- **WHEN** Jira returns an issue with no local ticket
- **THEN** it is skipped and not created

### Requirement: Per-ticket backfill
For each reconciled known ticket the command SHALL refresh body fields from the live issue (never status), insert a `jira:issue_updated` event for each changelog history containing status items not already stored (deduplicated by history id at `payload.changelog.id`, `received_at` from the history's `created`, payload marked `source: jira_reconcile`), and insert a `jira:issue_commented` event for each Jira comment not already stored (deduplicated by comment id). `JiraTicket.status` SHALL be moved only when the backfilled change is not older than the latest recorded event for the ticket.

#### Scenario: Missed status transition
- **WHEN** Jira has a status change not stored locally
- **THEN** an event is created with the change's real timestamp and the ticket status is updated if it is the newest

#### Scenario: Older backfill
- **WHEN** a missing change is older than the latest stored event
- **THEN** the event is stored but the ticket status is not rolled back

#### Scenario: Repeat run
- **WHEN** the command runs again with nothing new in Jira
- **THEN** no new events are created

### Requirement: Last-N backfill mode
`jira_reconcile last [N]` SHALL use the first project in `jira_reconcile_projects`, find its highest issue number via Jira search, and reconcile keys from `highest - N + 1` (minimum 1) through `highest`, where N defaults to AppSetting `jira_reconcile_last_count` (default 300; invalid values fall back to 300) and an explicit N overrides it. In this mode the command SHALL create missing local tickets seeded from the live snapshot including status, count 404 issues as not found without error, and MUST NOT change the watermark.

#### Scenario: Range
- **WHEN** the highest issue is GITIN-1800 and N is 300
- **THEN** GITIN-1501 through GITIN-1800 are reconciled

#### Scenario: Missing issue in range
- **WHEN** a key in the range does not exist in Jira
- **THEN** it is counted as not found and the run continues

#### Scenario: No project configured
- **WHEN** the projects setting is empty
- **THEN** the command reports that no range can be determined and does nothing

### Requirement: Reconcile completion notification
When a run scanned at least one issue, the command SHALL notify the users listed in AppSetting `jira_reconcile_notify_users` (comma-separated usernames) and members of teams in `jira_reconcile_notify_teams`, once per recipient, with a message summarizing events created (and tickets created in last mode). It SHALL send nothing when there are no recipients.

#### Scenario: User in user list and team
- **WHEN** a user is both listed and in a listed team
- **THEN** that user receives a single notification

### Requirement: Rules check command
The `jira_rules_check` command SHALL evaluate every active notification rule and print the number notified per rule, doing nothing when notifications are disabled system-wide, and continuing after a rule fails.

#### Scenario: Notifications disabled
- **WHEN** notifications are disabled system-wide
- **THEN** the command prints that nothing was evaluated and runs no rules
