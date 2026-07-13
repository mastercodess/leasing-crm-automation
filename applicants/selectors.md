# CRMIQ Agent Dashboard — Selector Reference

Source of truth for both the scraper (Layer 1) and the Chrome extension (Layer 2).
When CRMIQ changes their UI, fix here first.

## URL
`https://<your-tenant>.elevate.cafe/crmiqnet/content2/dashboard/agentdashboard`
(URL does not change for tab/bucket clicks — Angular client-side state)

## Top-level navigation

| Element | Selector | Notes |
|---|---|---|
| Applicants tab | `text=/Applicants\\s*\\(/i` or `[role="tab"]:has-text("Applicants")` | Has count e.g. "Applicants (8)" |
| Residents tab | `text=/Residents\\s*\\(/i` | Same shape |
| Agent filter chip | `mat-chip:near(:text("Agent"))` | Click `button` inside to clear |

## Applicants tab — buckets (clickable rows)

Match by exact label text. All click-target rows.

1. `text="Application in Progress"`
2. `text="Non-Approved Applicants"`
3. `text="Generate Lease"`
4. `text="Lease Sent"`
5. `text="Countersign Lease"`
6. `text="Needs Move In"`

## Bucket table — per-row stable attributes

The N suffix is row index (1-based per bucket).

| Field | Selector |
|---|---|
| Unit number | `[data-selenium-id="property1"]` (first one in row, e.g. "514") |
| Internal unit code | `[data-selenium-id="unit1"]` (e.g. "7019A102") |
| Property name | second `[data-selenium-id="property1"]` (e.g. "Maple Court Apartments") |
| Vacant date | `[data-selenium-id^="ds-applicant-unitVacantDate"]` |
| Available date | `[data-selenium-id^="ds-applicant-unitAvailableDate"]` |
| Move-in date | `[data-selenium-id^="ds-applicant-moveInDate"]` |
| App started/submitted | within row, text "Started : ..." / "Submitted : ..." |
| Applicant name | `[data-selenium-id^="personName"]` (button text) |
| Guest Card ID | regex `/p\\d{7}/` over row text — appears next to action icons |
| Quick-view trigger | `[data-selenium-id^="ds-person-quick-view-"]` |
| Next Step button | last cell of row, text e.g. "Post Charges", "Evaluate", "Run Screening", "Execute Lease" |

## Notes

- Rows have `cdkdrag class` and `role="row"` — table is Angular CDK drag-disabled.
- Action icons (call/text/email) are inside the same name cell as the Guest Card ID.
- Each bucket renders its OWN table — column set varies slightly by bucket.
- `data-selenium-id` attributes are stable (vendor ships them for their own QA).
