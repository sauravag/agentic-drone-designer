# Task 8 report: generic tables and text lists
Status: DONE.
- RED: initial run of DataTableView.test.tsx failed (no tests ran; ./DataTableView import unresolved).
- GREEN: vitest 674 passed; tsc clean; coverage All files 98.98% stmts.
- Added web/src/results/DataTableView.tsx, Results.css, DataTableView.test.tsx (8 tests, incl. 10,000-row cap, exactly-100 no button, XSS text, row headers, focus to region after Show all). Fixture lookups use `!` (L11).
- Concern: CSS is a small duplicate of Report.css table styling (kept separate; ReportView untouched). Focus ring comes from the global :focus-visible in base.css.
