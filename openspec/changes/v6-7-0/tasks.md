# Tasks

Tests are written with each group and run when the user asks (inside Docker, per `.claude/commands/local-dev.md`).

## 1. Stored rank and settings

- [x] 1.1 Add `rank` and `rank_updated_at` to `JiraTicket` with a migration, and a data migration that writes `jira_rank_cutover` with the day it is applied when none exists; verify `makemigrations --check` is clean and a test shows the setting is created once and an existing value is kept.
- [x] 1.2 Add the rank settings helpers (field id default `customfield_10019`, validation `customfield_<digits>`, cut-over parse with fall-back when invalid) and the staff form fields in the Jira settings page; verify tests for saving, invalid field id, invalid date, non-staff denial and defaults.
- [x] 1.3 Store the rank from webhook events that carry it (reading the configured field), and from `jira_reconcile` when the live issue's rank differs from what the events imply; verify tests for a webhook with and without a rank, a changed rank, and a reconcile run that stores a differing rank and leaves an equal one alone.

## 2. Rank order engine (pure)

- [x] 2.1 Add `timetracking/rank_order.py` with `rank_timelines`, `rank_at`, `change_instants` and `pick_owner` (cut-over rule, lowest rank wins, unknown last with the old tie-break, final point from the ticket's stored rank); verify unit tests for carry-forward over events without a rank, a rank change, unknown ranks, instants before and after the cut-over, and that no rank data reproduces today's owner exactly.

## 3. Wire into every consumer

- [x] 3.1 Use the engine in `DailyReportView._exclusive_ip_slices`: add the rank path to its event projection, add rank-change instants as sweep points, choose the owner with `pick_owner`; verify tests that two In Progress tickets are ordered by Rank after the cut-over and by latest entry before it, that a re-rank mid-day switches the owner at that instant, and that a parent still yields to its active child.
- [x] 3.2 Use the engine in `focus_map.owned_slices`, its callers in the map view and the tag report (extending their event loading with the rank path); verify tests with the same fixture as 3.1 for the map chain and the tag report totals.
- [x] 3.3 Add one cross-consumer test building the same scenario through the time page, the Time Report, the map and the tag report and comparing each ticket's In Progress time; verify they agree, and that Overlap mode is unchanged.

## 4. Page hint

- [ ] 4.1 Get your approval of an ASCII preview of the one-line hint on /time/current/ (muted text under the Today panel header, shown only in Exclusive mode with the rank order in effect, no controls) before building it; verify approval is recorded here.
- [ ] 4.2 Add the hint and its context flag to the time page; verify tests that it shows in Exclusive mode after the cut-over and is absent in Overlap mode and before the cut-over.

## 5. Delivery

- [x] 5.1 Update `.claude/feature_timetracking_report.md`, `.claude/feature_jira_workflow.md` and the time docs page with the Rank rule, the cut-over, the settings and the reconcile note; verify each describes them.
- [x] 5.2 Add the v6.7.0 row to `docs/versions.md` and bump `VERSION` to 6.7.0; verify the index row and file content.
- [x] 5.3 Run `openspec validate v6-7-0 --strict`; verify it passes.

## Workflow follow-up

- Archive `v6-6-0` and `v6-5-0` first if still open, then this change, after the user approves the delivered branch.
