# Tasks

## 1. Shared date range

- [x] 1.1 Add `timetracking/date_range.py` (tolerant `parse_date`, `resolve_dates` repair rules, `format_date`)
- [x] 1.2 Keep `parse_map_date` / `format_map_date` / `MONTHS` as aliases in `map_views.py`

## 2. Pages use it

- [x] 2.1 `DailyReportView` (Current) reads the custom range through `resolve_dates`
- [x] 2.2 `resolve_range` (Time Report and map) uses `resolve_dates`, returns ISO texts and no error
- [x] 2.3 `TimeReportView` and `TimeMapView` pass `custom_date_from` / `custom_date_to`, drop `range_error`
- [x] 2.4 Ticket timeline reads `date_from` / `date_to` through `resolve_dates`

## 3. Templates

- [x] 3.1 Add `_date_range_inputs.html` (date pickers + Apply)
- [x] 3.2 Use it in the Current report, the Time Report and the map; remove the warning alert and the `dd/mmm/yyyy` inputs
- [x] 3.3 Links, hidden fields and the badge carry the ISO values

## 4. Tests

- [x] 4.1 `date_range` tests: formats (ISO, `dd/mmm/yyyy`, `dd-mm-yy`, `dd/mm/yyyy`), invalid dates, repair rules
- [x] 4.2 Update the map / report tests that expect the warning, the week fallback and the `dd/mmm/yyyy` placeholder
- [x] 4.3 Add page tests: report and map with `date_from=01-11-26&date_to=30-11-26`, date picker inputs rendered, timeline missing To

## 5. Specs and bookkeeping

- [x] 5.1 Bump `VERSION` to 6.4.2 and add the v6.4.2 row to `docs/versions.md`
- [x] 5.2 Update `.claude/feature_timetracking_report.md` and `feature_timetracking_tag_report.md` date-range notes
- [ ] 5.3 Archive the change so the main specs pick up the deltas
