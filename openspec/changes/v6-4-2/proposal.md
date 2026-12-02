# Proposal

## Why

The custom date selection behaves differently on each time page. `/time/current/` uses native date pickers and repairs
a bad selection, while `/time/report/` and `/time/map/` use plain text boxes that need `dd/mmm/yyyy`, show a warning and
fall back to the last 7 days. A report URL such as `?range=custom&date_from=01-11-26&date_to=30-11-26` is rejected.
`/time/current/` is the reference behavior; every time page should select dates the same way.

## What Changes

- One shared definition of the custom date range: native date pickers with ISO values, a tolerant parser for typed
  or bookmarked dates, and the same repair rules everywhere (the rules `/time/current/` already applies).
- The Time Report and the In Progress map replace their `dd/mmm/yyyy` text boxes with the same date pickers, and stop
  showing the "Enter a valid range..." warning; links and badges carry ISO dates.
- The ticket timeline reads its `date_from` / `date_to` with the same rules.
- **BREAKING (behavior)**: on the Time Report and the map an invalid or reversed custom range no longer falls back to the
  last 7 days with a warning; it is repaired like on `/time/current/`.

## Capabilities

### New Capabilities
- `time-date-range`: how every time page reads, shows and repairs a custom date range.

### Modified Capabilities
- `timetracking-report`: range selector and ticket timeline defer to the shared date-range behavior.
- `timetracking-tag-report`: range requirement now uses the shared pickers and repair rules (no error, no week fallback).
- `timetracking-map`: same as the tag report.

## Impact

- Code: `timetracking/date_range.py` (new), `map_views.py` (`resolve_range`), `tag_report_views.py`, `views.py`
  (Current page and ticket timeline), template partial `_date_range_inputs.html` used by Current, report and map.
- Tests: the map / report range tests that expect the warning and the `dd/mmm/yyyy` placeholder change; new tests for the
  parser, the repair rules and the three pages.
- No database or migration changes. "Copy as prompt" and settings text keep the `dd/mmm/yyyy` format (content, not a
  selector).

## Out of Scope

- The Time Entries list and entry forms (they use their own single-date fields).
- Changing the Today / Week / Month windows or the default range of each page.
