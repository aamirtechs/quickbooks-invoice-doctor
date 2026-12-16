# Good first issues

Seeded issues for new contributors. File each one on GitHub with
the `good first issue` and `help wanted` labels.

## 1. Warn when an invoice number breaks the sequence

Title: Flag gaps in the invoice number sequence

Description: Invoice numbers are usually issued in order, so
a gap in a numeric sequence can mean a deleted invoice that
nobody voided properly. Add a warning when plain numeric
invoice numbers skip a value inside the range the file
covers, naming the missing numbers (capped at a few
examples). Skip the check when numbers carry prefixes or
suffixes, since those sequences are not safe to guess.

Difficulty: Easy

Acceptance criteria: a fixture with numbers 1001, 1002 and
1004 warns once and names 1003; consecutive fixtures stay
clean; prefixed numbers such as INV-1001 never warn; the clean
and warnings-only files report exactly as before and the
sample gains exactly one sequence-gap warning, with README
and CHANGELOG updated to match; tests cover the
gap, the consecutive case and the prefixed case.

## 2. Break the summary down by customer

Title: Add a per-customer invoiced and open breakdown

Description: The summary names the top five customers by
open balance, but a bookkeeper handing this to a client
wants every customer. Add a per-customer block to the text
and JSON reports with invoices, total invoiced, open
balance and overdue amount per customer, sorted by open
balance, reusing the existing primary-currency and
voided-exclusion rules.

Difficulty: Easy

Acceptance criteria: a fixture with three customers reports
the exact per-customer invoiced, open and overdue figures;
JSON gains a `per_customer` block; invoices with no
customer group under a clear label; tests cover the
three-customer fixture and the missing-customer grouping.

## 3. Add a second-file diff mode

Title: Add a diff mode comparing two invoice exports

Description: Add a `--diff OLD.csv` flag that compares two
exports by invoice number and reports invoices added,
invoices removed, and invoices whose total, open balance,
status, customer or due date changed. Month-end exports
then answer "what changed since last week" without a
spreadsheet lookup session. The normal audit of the new
file still runs.

Difficulty: Medium

Acceptance criteria: diffing the sample against the clean
file lists the added and removed invoice numbers; a changed
open balance on a shared number is reported with old and
new values; JSON gains a `diff` block; running without
`--diff` is byte-identical to today; tests cover added,
removed, changed and unchanged.

## 4. Warn on invoices sent long after the invoice date

Title: Flag a created or sent date far from the invoice date

Description: Some exports carry a created or sent date next
to the invoice date. When the two are far apart, revenue may
have been backdated into an earlier period or the invoice
sat unsent while the due clock ran. Add a
`--sent-lag-days` flag (default off, suggested value 7 when
set) that warns when a created or sent column exists and
the gap passes the threshold in either direction.

Difficulty: Easy

Acceptance criteria: a fixture with a sent date ten days
after the invoice date warns only when the flag is set; a
same-week sent date never warns; files without the column
report exactly as before; README documents the flag and
the code; tests cover the flag on, flag off and exact
threshold gap.
