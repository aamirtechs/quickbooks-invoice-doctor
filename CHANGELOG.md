# Changelog

## 1.0.0 - 2026-12-16

Initial release.

* Offline audit of one QuickBooks Online invoices CSV
  export, one row per invoice or one row per line item
  grouped by invoice number. Header matching is
  case-insensitive and punctuation-proof and accepts
  QuickBooks spellings such as Invoice No., Doc Number,
  Balance Due and Product/Service. A file missing an
  invoice number column or an amount column is rejected
  with exit 2. A trailing totals row is skipped, and
  payment, bill and sales receipt rows are excluded and
  counted.
* Money is Decimal throughout. Currency symbols, thousands
  separators and parentheses negatives are accepted; comma
  decimals are rejected as ambiguous. Slash dates read
  month first with a day-first fallback.
* Errors: duplicate invoice number, duplicate number
  conflicting on customer, date, total, balance or status,
  line items not summing to the invoice total (tax and
  shipping added, discount subtracted, when those columns
  exist), line amount not equal to quantity times rate,
  paid invoice with an open balance, open invoice with a
  zero balance, voided or deleted invoice with a balance,
  due date before invoice date, missing customer, invoice
  number or total, negative total, negative open balance,
  open balance past the total, amount paid not reconciling
  with total and open balance, currency differing from
  `--currency`, invalid amounts and dates, rows with more
  cells than the header.
* Warnings: overdue invoice with aging bucket (1-30,
  31-60, 61-90, 90+), stale open invoice past
  `--stale-days`, one customer past the concentration
  threshold of the open balance, future-dated invoice,
  missing due date or terms on an unpaid invoice, due date
  not matching the terms, overdue status before the due
  date, partially paid with nothing paid, zero total,
  voided or deleted total never cleared, duplicate line
  item, incomplete or unnamed lines, negative or zero
  quantity, negative rate, missing or unknown status,
  unknown transaction type, missing open balance, invoice
  date or currency, invalid currency code, currency mixing
  against the file currency.
* Report: rows and invoices, health score (100 minus (100
  times errors plus 20 times warnings) divided by invoices,
  floored at 0), as-of date, primary currency, total
  invoiced, total open balance, overdue count and amount,
  aging buckets, top five customers by open balance with
  share, per month invoiced and open breakdown, top five
  fix codes, findings grouped by code with row, invoice
  number, message and fix hint.
* Flags: `--format text|json|csv`, `--json`, `--check`,
  `--strict`, `--fail-on error|warning|never`, `--as-of`,
  `--tolerance`, `--stale-days`,
  `--concentration-threshold`, `--currency`, `--verbose`,
  `--max-examples`, `--out`. Exit codes 0 clean at the fail
  level, 1 findings at or above it, 2 file or usage error.
* Samples, measured as of 2026-12-16:
  `samples/clean.csv` (6 rows, 5 invoices, health 100,
  exit 0), `samples/warnings-only.csv` (4 rows, 4 invoices,
  0 errors, 3 warnings, health 85, exit 0 by default and 1
  with `--strict`), `samples/sample.csv` (20 rows,
  18 invoices, 10 errors, 13 warnings, health 30, exit 1).
* Judgment calls: line rows group while invoice-level
  fields agree or are blank, and a conflicting row starts a
  duplicate instance; identical copies of a one-line
  invoice surface as a duplicate line warning; summary
  totals cover the primary currency and exclude voided and
  deleted invoices from total invoiced; repeated tax,
  discount or shipping counts once and differing per-line
  values are summed; terms imply a due date only when the
  due date is missing; overdue and stale are warnings;
  concentration needs at least three customers owing;
  absent optional columns switch their checks off.
* Zero dependencies, Python 3.9 or newer. 124 tests.
