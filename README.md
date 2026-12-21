# quickbooks-invoice-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/quickbooks-invoice-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/quickbooks-invoice-doctor/issues)

A zero-dependency Python CLI that audits a QuickBooks Online
invoices CSV export offline. It answers the question every
bookkeeper asks at month end: does the accounts receivable
number match the invoices behind it? Duplicate invoice
numbers, line items that do not sum to the total, paid
invoices still carrying a balance, voided invoices that
never cleared, and old open invoices nobody is chasing all
sit between the invoice list and a receivable you can trust.
This tool finds the rows responsible, before they reach a
close, a lender or a tax return.

It runs on your own machine, in CI, or inside an agency
script, with no account, no API key and no network. Invoice
data never leaves the file.

## Install

Requires Python 3.9 or newer. No dependencies beyond the
standard library.

```bash
pip install quickbooks-invoice-doctor
```

Or run it straight from the source checkout:

```bash
python3 quickbooks_invoice_doctor.py samples/sample.csv --as-of 2026-12-16
```

## Input

One row per invoice, or one row per line item grouped by
invoice number. Both shapes are detected from the columns
present. Required columns: an invoice number column
(`Invoice No.`, `Doc Number` and friends) and an amount
column (`Amount`, `Total`, or a line amount). Optional
columns the checks use when present: `Customer`,
`Invoice Date`, `Due Date`, `Terms`, `Open Balance`,
`Status`, `Currency`, `Product/Service`, `Quantity`, `Rate`,
`Line Amount`, `Transaction Type`, `Sales Tax`, `Discount`,
`Shipping` and `Amount Paid`.

Header matching is case-insensitive and punctuation-proof,
so `Invoice No.`, `invoice_no` and `INVOICE NO` are the same
column, and the common QuickBooks spellings are accepted:
`Doc Number`, `Balance Due`, `Product/Service`, `Qty` and
similar.

Amounts are read the way QuickBooks writes them: a currency
symbol, thousands separators and parentheses for negatives
are all fine (`$1,234.56`, `(150.00)`). A comma decimal such
as `1234,56` is rejected as ambiguous rather than guessed.
Money math uses `Decimal`, never floats.

With line-item columns, rows sharing an invoice number are
one invoice while their invoice-level fields agree or are
blank on some rows, which covers exports that fill the total
only on the first line. A row whose customer, dates, total,
balance or status conflicts with the earlier rows starts a
second invoice with the same number, and that is flagged as
a duplicate. Without line-item columns, every row is its own
invoice and a repeated number is a duplicate. A trailing
totals row from a report export is skipped. Rows typed as
Payment, Bill, Sales Receipt and similar non-invoice types
are excluded and counted in the summary; credit memos are
audited without the negative-total and overdue checks that
do not apply to them.

## Usage

```bash
# Audit an invoices export (exit 1 if any error is found)
python3 quickbooks_invoice_doctor.py invoices.csv

# Pin the date overdue and stale checks are measured against
python3 quickbooks_invoice_doctor.py invoices.csv --as-of 2026-12-16

# CI gate: fail on warnings too
python3 quickbooks_invoice_doctor.py invoices.csv --strict

# Flag open invoices older than 60 days, expect USD only
python3 quickbooks_invoice_doctor.py invoices.csv --stale-days 60 --currency USD

# Machine-readable findings for a fixing spreadsheet
python3 quickbooks_invoice_doctor.py invoices.csv --format csv --out findings.csv
python3 quickbooks_invoice_doctor.py invoices.csv --json
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `csv_file` | required | QuickBooks invoices CSV path |
| `--format text\|json\|csv` | `text` | Report format; csv is one finding per row |
| `--json` | off | Shortcut for `--format json` |
| `--check` | off | CI gate: exit 1 when any error is found |
| `--strict` | off | Exit 1 on warnings as well as errors |
| `--fail-on error\|warning\|never` | `error` | Fail level; `--strict` and `--check` override it |
| `--as-of YYYY-MM-DD` | today | Date overdue, stale and future checks are measured against |
| `--tolerance AMOUNT` | `0.01` | Allowed rounding gap for money checks; exactly at the tolerance passes |
| `--stale-days DAYS` | `90` | Flag unpaid invoices older than this many days |
| `--sent-lag-days DAYS` | off | Warn when a created or sent date is more than DAYS before or after the invoice date |
| `--concentration-threshold PERCENT` | `50` | Flag one customer owing more than this percent of the open balance |
| `--currency CODE` | none | Expected currency; invoices in another currency are errors |
| `--verbose` | off | Show every finding, not just examples |
| `--max-examples N` | `3` | Example findings per check code in text mode |
| `--out FILE` | stdout | Write the report to a file |

Exit codes: 0 clean at the fail level, 1 findings at or
above the fail level, 2 file or usage error (missing file,
a missing invoice number or amount column, or a bad flag
value, so the file is not a QuickBooks invoices export).

## Example

Real output from the bundled messy sample
(`samples/sample.csv`, 20 rows grouping into 18 invoices,
measured as of 2026-12-16):

```text
quickbooks-invoice-doctor 1.0.0
Rows: 20  Invoices: 18
Health score: 30/100
Errors: 10  Warnings: 13
As of: 2026-12-16

Primary currency: USD
Total invoiced: 9050.00  Open balance: 8750.00  Overdue: 2 invoice(s), 3700.00
Aging of open balance (USD):
  current      10 invoice(s)  4500.00
  1-30         0 invoice(s)  0.00
  31-60        1 invoice(s)  200.00
  61-90        1 invoice(s)  3500.00
  90+          0 invoice(s)  0.00
  no due date  1 invoice(s)  550.00
Top customers by open balance:
  Acme Corp  4600.00  (52.6 percent)
  Theta LLC  700.00  (8.0 percent)
  Beta LLC  600.00  (6.9 percent)
  Iota Co  550.00  (6.3 percent)
  Pi Co  400.00  (4.6 percent)

Per month (USD):
  2026-08 invoices 1 invoiced 550.00 open 550.00
  2026-09 invoices 1 invoiced 3500.00 open 3500.00
  2026-11 invoices 1 invoiced 450.00 open 0.00
  2026-12 invoices 13 invoiced 4550.00 open 4700.00

Top fixes:
  overdue_invoice x2
  stale_open_invoice x2
  missing_terms x2
  customer_concentration x1
  line_total_mismatch x1
```

Every finding then prints with its row, the invoice number,
what is wrong, and a fix hint. The sample exits 1.

The other bundled samples, also as of 2026-12-16:

* `samples/clean.csv`: 6 rows, 5 invoices, 0 errors,
  0 warnings, health 100/100, exit 0. Total invoiced
  1800.00, open balance 1175.00, nothing overdue.
* `samples/warnings-only.csv`: 4 rows, 4 invoices,
  0 errors, 3 warnings (an invoice 15 days overdue, a
  future-dated invoice and a missing due date whose terms
  imply one), health 85/100, exit 0 by default and exit 1
  with `--strict`. Open balance 1400.00, of which 200.00
  is overdue.

## What it checks

Errors:

* `duplicate_invoice_number`: the same invoice number on
  two invoice instances, the classic merged-export or
  reused-number double count.
* `duplicate_invoice_conflict`: a duplicate number that
  disagrees with the first copy on customer, invoice date,
  total, open balance or status, so the copies are not the
  same invoice.
* `line_total_mismatch`: line items (plus tax and shipping,
  minus discount, when those columns exist) do not sum to
  the invoice total beyond `--tolerance`.
* `line_amount_mismatch`: a line amount does not equal
  quantity times rate.
* `paid_with_open_balance`: status Paid but money is still
  open.
* `open_with_zero_balance`: status Open, Overdue or
  Partially Paid but the open balance is zero, so aging and
  reminders keep chasing a settled invoice.
* `voided_with_balance`, `deleted_with_balance`: a voided
  or deleted invoice still carrying an open balance.
* `due_before_invoice_date`: the due date is before the
  invoice date.
* `missing_customer`, `missing_invoice_number`,
  `missing_total`: fields an invoice cannot be booked,
  chased or deduplicated without.
* `negative_total`: a negative invoice total, which is a
  credit memo wearing an invoice number.
* `negative_open_balance`: the customer has overpaid or a
  credit is unapplied.
* `open_balance_exceeds_total`: more is owed than was
  invoiced.
* `paid_balance_mismatch`: total minus amount paid does not
  equal the open balance, when an amount paid column exists.
* `currency_mismatch`: an invoice currency differs from
  `--currency` when given.
* `invalid_total`, `invalid_open_balance`,
  `invalid_line_amount`, `invalid_quantity`, `invalid_rate`,
  `invalid_tax`, `invalid_discount`, `invalid_shipping`,
  `invalid_paid_amount`: amounts that are not plain numbers.
* `invalid_invoice_date`, `invalid_due_date`: dates this
  tool cannot read.
* `bad_row`: more cells than the header, the sign of an
  unquoted comma shifting the columns.

Warnings:

* `overdue_invoice`: unpaid balance past its due date as of
  `--as-of`, with the aging bucket (1-30, 31-60, 61-90,
  90+) in the message. A missing due date falls back to the
  date the terms imply.
* `stale_open_invoice`: unpaid invoice older than
  `--stale-days` (default 90; exactly at the threshold
  passes).
* `customer_concentration`: one customer owes more than
  `--concentration-threshold` percent of the open balance.
  Only checked when at least three customers owe money, so
  a one-customer export is never flagged.
* `future_dated_invoice`: invoice date after `--as-of`.
* `sent_lag`: with `--sent-lag-days 7`, an invoice dated
  December 1 and sent December 11 warns; December 8 does not.
  Created and sent dates are checked separately in either
  direction. Missing or unreadable dates are skipped.
* `missing_due_date`, `missing_terms`: unpaid invoice with
  no due date or no terms. Paid and voided invoices are not
  flagged for these.
* `terms_due_mismatch`: the due date is not the date the
  terms (Net 30 and friends, or due on receipt) imply,
  which means it was overridden.
* `overdue_status_not_due`: status Overdue but the due date
  has not passed.
* `partial_but_nothing_paid`: status Partially Paid but the
  full total is still open.
* `zero_total`: an invoice total of zero that was never
  voided.
* `voided_with_total`, `deleted_with_total`: a voided or
  deleted invoice whose total never cleared.
* `duplicate_line_item`: an identical line repeated inside
  one invoice, which can be legitimate or a double billing.
* `incomplete_line`, `missing_item`, `negative_quantity`,
  `zero_quantity`, `negative_rate`: line rows that cannot
  be priced or read cleanly.
* `missing_status`, `unknown_status`,
  `unknown_transaction_type`: values this tool does not
  know, which may be custom QuickBooks values.
* `missing_open_balance`, `missing_invoice_date`,
  `missing_currency`, `invalid_currency`: blank or malformed
  fields that hide money or drop the invoice from summaries.
* `currency_mixing`: an invoice in a currency other than
  the file currency. Its amounts are excluded from the
  summary totals rather than added across currencies.

The summary also prints rows and invoices, total invoiced,
total open balance, the overdue count and amount, the aging
buckets (current, 1-30, 31-60, 61-90, 90+, no due date),
the top five customers by open balance with their share,
and a per month breakdown of invoiced and open amounts.

## Health score

```text
health = max(0, 100 - (100 * errors + 20 * warnings) // invoices)
```

One error per invoice scores 0. A clean file scores 100.
The score is a triage number for comparing exports over
time, not a grade.

## Judgment calls

* Line-item grouping trusts invoice-level fields: rows with
  the same number group together while customer, dates,
  terms, total, balance, status and currency agree or are
  blank on some rows. A conflicting row starts a second
  instance and is flagged as a duplicate. Two truly
  identical copies of a one-line invoice group together and
  surface as a `duplicate_line_item` warning plus a line
  total mismatch, because the file cannot tell them apart
  from two identical lines.
* Summary totals cover the primary currency (the most
  common, or `--currency`) and exclude voided and deleted
  invoices from total invoiced. Duplicates are included,
  because the file claims them and the findings say so.
  Open balance counts unpaid invoices with a positive
  balance; paid, voided and deleted balances are findings,
  not receivable.
* Tax, discount and shipping: the same value repeated on
  every line counts once as an invoice-level figure, and
  different values per line are summed as per-line figures.
  If your export writes per-line tax that happens to be
  equal on every line, the line total check will report a
  mismatch; that is the honest prompt to look.
* Terms are read for a day count (`Net 30`) or due on
  receipt. Other terms text is left alone. The implied due
  date is used for overdue and aging only when the due date
  itself is missing.
* Slash dates are read month first, matching the US
  QuickBooks export, with a day-first fallback for values
  that cannot be month first. Export ISO dates to remove
  the ambiguity entirely.
* Overdue and stale are warnings, not errors: late payment
  is a business fact, not a data defect. They become exit
  failures only under `--strict` or `--fail-on warning`.
* Optional columns that are absent entirely switch their
  checks off instead of flagging every invoice: no status
  column means no status checks, and likewise for customer,
  due date, terms, currency and the line-item columns.
* `--as-of` defaults to today, so the same file can gain
  overdue warnings as time passes. Pin `--as-of` in CI and
  in saved reports so results stay reproducible.

## Development

```bash
python3 -m unittest discover -s tests
```

124 tests, zero dependencies. Samples live in `samples/`
and are covered by the test suite, so the numbers in this
README cannot drift silently.

## License

MIT. Copyright (c) 2026 Amir Hussain.
