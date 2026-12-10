# FieldLedger design system direction

## Design principles

1. **Evidence before decision:** keep original source, extracted value and approved value visibly distinct.
2. **One next step:** show the current owner and next action for each record.
3. **Money is never implied:** approval, planned payment and recorded payment use different labels and colors.
4. **Exceptions are actionable:** say what differs, by how much, and what confirmation is missing.
5. **Dense data stays legible:** use aligned tables for counts and money; use summary cards only for rollups.
6. **Human-readable first:** avoid internal schema names and unexplained workflow acronyms.

## Visual language

- Deep evergreen navigation and ink text, light warm-neutral workspace, quiet sage surfaces, restrained teal/green for approved or completed states, amber for waiting, rust/red for rejected or blocking errors.
- Remove ornamental gradients/contours from functional pages. Reserve large illustration only for genuine first-run help.
- Establish a clear type scale: 12–13 px helper/meta; 14–16 px body and table; 20–24 px section titles; 30–36 px page title.
- Use a spacing scale of 4/8/12/16/24/32 px, 8 px corner radius for controls, 12 px for cards, thin neutral borders, and visible focus rings.
- Status always includes text/icon; color is supplementary.

## Components

- App shell with grouped navigation, organization/workspace status, account menu, page breadcrumb and global search.
- Page header with title, purpose, primary action and concise reporting period control.
- Queue metric strip, filter chips, search field, data table with sticky headers, row menu, pagination/virtualization where needed.
- Status badge, source chip, evidence preview, calculation panel, variance indicator, activity timeline, confirmation banner, empty state with action.
- Multi-step source comparison, day-by-day H/S/L/D/M grid, weekly meal grid, line-item editor, rate-policy card, payment allocation summary.
- Form sections with labels, units, examples, required status, validation next to the field and explicit save result.

## Data presentation

- Use `₹` and Indian digit grouping. Keep the raw decimal and rounded payable explicit when rounding affects payment.
- Format dates consistently as `DD MMM YYYY` in UI; keep ISO dates in API and exports.
- Show source reference next to every extracted or calculated value (document, row/page, date/rate source).
- Use `<`/variance signs with a text summary; do not rely on red/green alone.
- Tables collapse to labeled key-value rows on phone, with category grids allowed horizontal scroll only when necessary.

## Accessibility and responsive behavior

- Target WCAG AA contrast, semantic headings/tables, keyboard operation, visible focus, accessible names for icon buttons, and errors tied to controls.
- Honor reduced motion; do not use animation to communicate status.
- Desktop: persistent grouped nav and wide evidence/calculation columns. Tablet: collapsible nav and two-column forms. Phone: single-column review, sticky bottom action bar, touch targets ≥44 px, stacked filters, clear source open/close controls.
