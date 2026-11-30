# Itiano

Soft-ITIL ticket management platform. Supports Incidents and Service Requests with a shared state machine, role-based permissions, and a modular Django architecture.

## Quick start (Docker)

```bash
cp .env.example .env
# Edit .env: set SECRET_KEY and ALLOWED_HOSTS (MONGODB_URI already points to the local `mongo` service)
docker compose up --build
```

App runs at `http://localhost:8000`.

```bash
# Create superuser
docker compose exec app python manage.py createsuperuser
```

## Local development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env: set MONGODB_URI (and MONGODB_DB) to your MongoDB instance

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### Local HTTPS

Some integrations (e.g. Jira webhooks) require a valid HTTPS endpoint even in local dev. With `DEBUG=True`, `django-extensions` is enabled and `runserver_plus` can serve over HTTPS with a self-signed certificate:

```bash
python manage.py runserver_plus --cert-file certs/dev-cert
```

This generates `certs/dev-cert.crt` / `certs/dev-cert.key` on first run (the `certs/` dir is gitignored) and serves at `https://localhost:8000`. Your browser will warn about the self-signed cert — accept it to proceed.

The Docker Compose `app` service serves HTTPS the same way: when `DEBUG=True` it generates (or reuses) `certs/dev-cert.crt` / `certs/dev-cert.key` on startup and binds gunicorn to them. No extra steps needed — just set `DEBUG=True` in `.env` and `docker compose up`.

## Running tests

Tests need MongoDB as a replica set (the compose `mongo` service); they use a separate test database (`test_<MONGODB_DB>`). Run inside the container:

```bash
docker compose exec app python manage.py test itsm jira_integration json_sandbox automations clipboard vault notes contacts timetracking settings_hub notifications
```

Single test:

```bash
docker compose exec app python manage.py test itsm.tests.TestClassName.test_method_name
```

## Environment variables

| Variable | Description | Example |
|---|---|---|
| `SECRET_KEY` | Django secret key | long random string |
| `DEBUG` | Debug mode | `False` |
| `ALLOWED_HOSTS` | Allowed hosts | `localhost,127.0.0.1` |
| `MONGODB_URI` | MongoDB connection string. Default: the local compose service. Atlas: `mongodb+srv://...` (credentials may be inline) | `mongodb://mongo:27017/?replicaSet=rs0` |
| `MONGODB_USERNAME` | MongoDB user, only if not inline in the URI | — |
| `MONGODB_PASSWORD` | MongoDB password, only if not inline in the URI | — |
| `MONGODB_DB` | Database name | `itiano` |
| `JIRA_WEBHOOK_SECRET` | HMAC secret for Jira webhook validation | random string |
| `JIRA_API_BASE_URL` | Jira Cloud base URL, used by `jira_reconcile` | `https://yourcompany.atlassian.net` |
| `JIRA_API_EMAIL` | Jira account email for Basic Auth, used by `jira_reconcile` | — |
| `JIRA_API_TOKEN` | Jira API token for Basic Auth, used by `jira_reconcile` | — |

## Jira reconciliation

The webhook (`jira_integration`) is the primary source of ticket status history. If the app is
down when Jira sends a webhook, that event is lost — Jira does not retry indefinitely. The
`jira_reconcile` management command polls the Jira REST API for tickets updated since the last
successful run and backfills any missing status transitions from the changelog.

Set `JIRA_API_BASE_URL`, `JIRA_API_EMAIL`, and `JIRA_API_TOKEN`, then run it on a schedule via
host cron (there is no Celery/scheduler in this stack):

```bash
python manage.py jira_reconcile          # same as: jira_reconcile by_time
```

```cron
# /etc/cron.d/itiano-jira-reconcile — hourly
0 * * * * root cd /path/to/itiano && docker compose exec -T app python manage.py jira_reconcile >> /path/to/itiano/logs/jira_reconcile.log 2>&1
```

### Holidays

Public holidays never count as working time. Each user picks a country in Settings → User → Schedule (default Argentina). `sync_holidays` fetches the holidays of Argentina and of every country users selected (Argentina from `api.argentinadatos.com`, the rest from Nager.Date, national holidays only), idempotently. Run it monthly (Settings → Holidays also has a **Sync now** button):

```cron
# /etc/cron.d/itiano-sync-holidays — monthly
0 4 1 * * root cd /path/to/itiano && docker compose exec -T app python manage.py sync_holidays >> /path/to/itiano/logs/sync_holidays.log 2>&1
```

Options: `--years 2026 2027`, `--countries AR PY`, `--dry-run`. If an API is down, the stored holidays are kept. A country without stored holidays only applies the user's working days. Staff can add custom holidays (whole country or one region such as a province) in Settings → Holidays; they apply to users whose Region (a dropdown in Settings → User → Schedule) is the same, and the sync never touches them. The selectable regions live in `timetracking/countries.py` (`REGIONS`, Argentina's provinces to start).

### Personal Time Report notes

`time_report_close` creates, for every user with a Jira link, a private note with the Time Report prompt of each
week, month or N-day period that has closed (choose which in Settings → Time Report → Auto report creation). It is
idempotent, so run it daily:

```cron
# /etc/cron.d/itiano-time-report-close — daily, shortly after midnight
10 0 * * * root cd /path/to/itiano && docker compose exec -T app python manage.py time_report_close >> /path/to/itiano/logs/time_report_close.log 2>&1
```

Options: `--backfill N` (last N closed periods per kind), `--dry-run`, `--user NAME`, `--today YYYY-MM-DD`.

For a one-off backfill of recent tickets that predate the webhook or were otherwise missed
entirely (not just their status history — the ticket itself), use `last [N]` (defaults to 300):

```bash
python manage.py jira_reconcile last          # last 300 tickets by issue number
python manage.py jira_reconcile last 500      # last 500
```

Unlike `by_time`, `last` creates the local ticket if it doesn't exist yet, and never touches the
`by_time` watermark.

## Notification rules

Alert rules (Settings → Notifications) are evaluated by the `jira_rules_check` management command,
which notifies once per (rule, ticket) and is safe to run every few minutes from host cron. It does
not need Jira API credentials — it reads the tickets the webhook already stored:

```bash
python manage.py jira_rules_check
```

```cron
# /etc/cron.d/itiano-jira-rules-check — every 5 minutes
*/5 * * * * root cd /path/to/itiano && docker compose exec -T app python manage.py jira_rules_check >> /path/to/itiano/logs/jira_rules_check.log 2>&1
```

## Architecture

| App | Responsibility |
|---|---|
| `core` | Auth, `UserProfile` with role, dashboard with Jira In Progress time, base templates |
| `itsm` | Ticket models, state machine, views, permissions, attachments, Jira metadata tab |
| `jira_integration` | Jira webhook ingestion, event history, parent/child relationships, label and status filters |
| `json_sandbox` | Interactive JSONPath expression evaluator (staff only) |
| `automations` | Automation engine: Triggers with JSONPath filters fire Actions that create tickets |
| `clipboard` | Per-user encrypted clipboard, accessible from any page |
| `vault` | Encrypted credential store with versioning, KeePass import, per-user PBKDF2 key derivation |
| `notes` | Private notebooks per user with Markdown support and note sharing |
| `contacts` | Contact directory with configurable HTTP notification channels |
| `timetracking` | Jira time tracking per user: In Progress Gantt timeline, custom date range report, ticket activity drill-down with Jira comments |
| `settings_hub` | App settings (Tags, Categories — staff only) and user settings (schedule, timezone, Jira username) |
| `notifications` | In-app notifications: `notify()` alerts a user or a `core.Team`, surfaced via navbar bell + full list page |

See `.claude/architecture.md` for full architecture detail.

## Roles

| Role | Access |
|---|---|
| `requester` | Creates and views their own tickets |
| `agent` | Handles assigned and unassigned tickets |
| `manager` | Full access, can reassign and cancel |
| `admin` | Full control including configuration |

## Version

The active version is read from the `VERSION` file at the project root and shown in the app footer.

## Logs

Gunicorn access and error logs are written to `logs/` (bind-mounted from the host).

## Media files

Files attached to tickets are stored in `media/` (bind-mounted from the host, created automatically). In development (`DEBUG=True`) Django serves them directly at `/media/`. In production a front-end web server (nginx or equivalent) is required to serve `MEDIA_ROOT`.

## Migrating from PostgreSQL (v6.0.0)

v6.0.0 replaces PostgreSQL with MongoDB. To carry the old data over, on the old stack:

```bash
python manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e sessions -e admin.logentry > itiano_data.json
```

Then on the new stack (empty database, after `migrate`):

```bash
python manage.py import_legacy_dump itiano_data.json --dry-run   # validate
python manage.py import_legacy_dump itiano_data.json
```

Integer ids become ObjectIds, so old links with numeric ids stop working. Sessions are not imported (log in again).

## MongoDB backups

The database runs in the compose `mongo` service (volume `mongo_data`). Schedule a nightly dump from host cron and keep the
files outside the repo (see `.claude/commands/local-dev.md` for the exact line and the restore command).
