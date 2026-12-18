# Proposal

## Why

When a user has several tickets In Progress, only one can own the time. Today the app picks the owner by itself: the ticket that entered In Progress most recently wins and the others show as paused. That rarely matches what the person is actually working on. The user already orders their work in Jira (dragging cards on the board), and Jira sends each ticket's Rank in every webhook event, so the app can follow that order instead of guessing.

## What Changes

- Among a user's In Progress tickets, the one with the lowest Jira Rank (top of the board) owns the In Progress time and the rest are paused. Time is tracked for the first ticket only.
- A ticket that enters In Progress keeps whatever Rank it has in Jira, so it can land anywhere in the order. There is no "goes on top" rule and no ordering screen in the app: the order is read from Jira.
- The rule applies from a cut-over date, set when this ships and editable by staff. Instants before it keep the old rule (the latest entry wins), so time already reported does not change.
- A ticket's rank at any instant is the Rank in its latest stored webhook event up to that instant, carried forward over events that lack it. A ticket with no known rank counts last, with the old tie-break among such tickets.
- The Rank custom field id (default `customfield_10019`) and the cut-over date are staff settings in the Jira settings area.
- The ticket keeps its latest known rank, refreshed by the webhook and by `jira_reconcile`, so a rank change Jira made without an event (a rebalance) is picked up on the next reconcile.
- /time/current/ shows a short read-only hint that the In Progress order follows the Jira board.
- One shared ordering function feeds every Exclusive consumer, so /time/current/, the Time Report, the In Progress map and the tag report agree.
- Add the docs, a `docs/versions.md` row and the `VERSION` bump to 6.7.0.

Out of scope: any reordering screen in the app, writing ranks back to Jira, a per-user manual order, changing Overlap mode, ranking across different projects, and recomputing time before the cut-over.

## Capabilities

### New Capabilities
- `in-progress-rank-order`: how the owner of In Progress time is chosen from the Jira Rank, the cut-over date, the stored rank and its staff settings, and the page hint.

### Modified Capabilities
- `timetracking-report`: the "Time mode" requirement no longer says the most recently entered ticket always wins.
- `timetracking-map`: the "Exclusive ownership" requirement no longer says the latest entry always wins.

## Impact

- Code: a new pure module for rank timelines and owner selection (`timetracking/rank_order.py`); the two copies of the Exclusive sweep (`DailyReportView._exclusive_ip_slices` in `timetracking/views.py` and `owned_slices` in `timetracking/focus_map.py`, which also feeds the map and the tag report) call it for the owner and add rank-change instants as sweep points; `jira_integration` (ticket `rank` fields, webhook and reconcile updates); `settings_hub` Jira settings (two fields); `/time/current/` template (one line of text).
- Data: two nullable fields on `JiraTicket` and one data migration that sets the cut-over to the day it is applied; no rewrite of events.
- Performance: the existing bulk event loader is extended to project the rank path; no per-ticket queries.
- Docs: `.claude/feature_timetracking_report.md`, `.claude/feature_jira_workflow.md`, the time docs page, `docs/versions.md`, `VERSION`.
