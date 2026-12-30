import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import quickbooks_invoice_doctor as doc

HEADER = ["Invoice No.", "Customer", "Invoice Date", "Due Date",
          "Terms", "Amount", "Open Balance", "Status",
          "Currency", "Product/Service", "Quantity", "Rate",
          "Line Amount"]
SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")
AS_OF = date(2026, 12, 16)


def base_row(**over):
    row = {h: "" for h in HEADER}
    row.update({
        "Invoice No.": "1001", "Customer": "Acme Corp",
        "Invoice Date": "2026-12-01", "Due Date": "2026-12-31",
        "Terms": "Net 30", "Amount": "100.00",
        "Open Balance": "100.00", "Status": "Open",
        "Currency": "USD", "Product/Service": "Service",
        "Quantity": "1", "Rate": "100.00",
        "Line Amount": "100.00",
    })
    row.update(over)
    return row


def write_csv(rows, header=HEADER):
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for r in rows:
            if isinstance(r, dict):
                writer.writerow([r.get(h, "") for h in header])
            else:
                writer.writerow(r)
    return path


def audit_rows(rows, header=HEADER, **opts):
    path = write_csv(rows, header)
    try:
        loaded, _, col_for = doc.load_rows(path)
    finally:
        os.unlink(path)
    full = {"as_of": AS_OF}
    for field in doc.FIELD_HEADERS:
        full["has_" + field + "_column"] = field in col_for
    full.update(opts)
    findings = doc.audit(loaded, full)
    return loaded, findings, full


def codes(findings):
    return [f.code for f in findings]


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = doc.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestLoadingAndParsing(unittest.TestCase):
    def test_clean_single_invoice_no_findings(self):
        _, findings, _ = audit_rows([base_row()])
        self.assertEqual(findings, [])

    def test_missing_invoice_number_column(self):
        header = [h for h in HEADER if h != "Invoice No."]
        path = write_csv([base_row()], header=header)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_missing_amount_column(self):
        header = [h for h in HEADER
                  if h not in ("Amount", "Line Amount")]
        path = write_csv([base_row()], header=header)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_missing_file(self):
        with self.assertRaises(doc.UsageError):
            doc.load_rows("/nonexistent/invoices.csv")

    def test_empty_file(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_header_only_file_is_clean(self):
        loaded, findings, opts = audit_rows([])
        self.assertEqual(loaded, [])
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["health_score"], 100)
        self.assertEqual(summary["invoices"], 0)

    def test_snake_case_header_aliases(self):
        header = ["invoice_no", "customer_name", "invoice_date",
                  "due_date", "terms", "total", "open_balance",
                  "status", "currency", "item", "qty", "price",
                  "line_total"]
        row = ["1001", "Acme Corp", "2026-12-01", "2026-12-31",
               "Net 30", "100.00", "100.00", "Open", "USD",
               "Service", "1", "100.00", "100.00"]
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(findings, [])

    def test_doc_number_and_balance_aliases(self):
        header = ["Doc Number", "Name", "Date", "Due Date",
                  "Terms", "Total Amount", "Balance Due",
                  "Status"]
        row = ["1001", "Acme Corp", "2026-12-01", "2026-12-31",
               "Net 30", "100.00", "100.00", "Open"]
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(findings, [])

    def test_totals_row_is_skipped(self):
        loaded, findings, _ = audit_rows(
            [base_row(), ["Total", "", "", "", "", "100.00",
                          "100.00", "", "", "", "", "", ""]])
        self.assertEqual(len(loaded), 1)
        self.assertEqual(findings, [])

    def test_money_with_symbol_and_thousands(self):
        value, err = doc.parse_money("$1,234.56")
        self.assertIsNone(err)
        self.assertEqual(value, Decimal("1234.56"))

    def test_money_parentheses_negative(self):
        value, err = doc.parse_money("(150.00)")
        self.assertIsNone(err)
        self.assertEqual(value, Decimal("-150.00"))

    def test_money_trailing_minus(self):
        value, _ = doc.parse_money("150.00-")
        self.assertEqual(value, Decimal("-150.00"))

    def test_money_comma_decimal_rejected(self):
        value, err = doc.parse_money("1234,56")
        self.assertIsNone(value)
        self.assertEqual(err, "bad_separator")

    def test_money_letters_rejected(self):
        value, err = doc.parse_money("abc")
        self.assertIsNone(value)
        self.assertEqual(err, "not_a_number")

    def test_money_blank_is_none(self):
        self.assertEqual(doc.parse_money("  "), (None, None))

    def test_date_formats(self):
        self.assertEqual(doc.parse_date("2026-12-01"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("12/01/2026"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("Dec 1, 2026"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("25/12/2026"),
                         date(2026, 12, 25))
        self.assertIsNone(doc.parse_date("not a date"))

    def test_terms_days(self):
        self.assertEqual(doc.terms_days("Net 30"), 30)
        self.assertEqual(doc.terms_days("Net 15"), 15)
        self.assertEqual(doc.terms_days("Due on receipt"), 0)
        self.assertIsNone(doc.terms_days("2% 10 Net 30".replace(
            "Net 30", "custom")))
        self.assertIsNone(doc.terms_days(""))

    def test_status_canonicalization(self):
        self.assertEqual(doc.canonical_status("Paid"), "paid")
        self.assertEqual(doc.canonical_status("Partially Paid"),
                         "partially_paid")
        self.assertEqual(doc.canonical_status("Voided"), "voided")
        self.assertEqual(doc.canonical_status("Overdue"),
                         "overdue")
        self.assertEqual(doc.canonical_status("Open"), "open")
        self.assertIsNone(doc.canonical_status("Whatever"))


class TestGrouping(unittest.TestCase):
    def test_line_rows_group_into_one_invoice(self):
        rows = [base_row(**{"Product/Service": "A",
                            "Line Amount": "60.00",
                            "Rate": "60.00"}),
                base_row(**{"Product/Service": "B",
                            "Line Amount": "40.00",
                            "Rate": "40.00"})]
        loaded, findings, opts = audit_rows(rows)
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["rows"], 2)
        self.assertEqual(summary["invoices"], 1)

    def test_total_only_on_first_line_still_groups(self):
        rows = [base_row(**{"Product/Service": "A",
                            "Line Amount": "60.00",
                            "Rate": "60.00"}),
                base_row(**{"Product/Service": "B", "Amount": "",
                            "Open Balance": "", "Customer": "",
                            "Line Amount": "40.00",
                            "Rate": "40.00"})]
        _, findings, opts = audit_rows(rows)
        self.assertEqual(findings, [])
        self.assertEqual(len(opts["_invoices"]), 1)

    def test_conflicting_same_number_is_duplicate(self):
        rows = [base_row(),
                base_row(**{"Amount": "200.00",
                            "Open Balance": "200.00",
                            "Rate": "200.00",
                            "Line Amount": "200.00"})]
        _, findings, _ = audit_rows(rows)
        self.assertIn("duplicate_invoice_number", codes(findings))
        self.assertIn("duplicate_invoice_conflict",
                      codes(findings))

    def test_duplicate_without_line_columns(self):
        header = HEADER[:9]
        _, findings, _ = audit_rows([base_row(), base_row()],
                                    header=header)
        self.assertEqual(codes(findings),
                         ["duplicate_invoice_number"])

    def test_duplicate_conflict_names_fields(self):
        header = HEADER[:9]
        rows = [base_row(),
                base_row(**{"Customer": "Other Co"})]
        _, findings, _ = audit_rows(rows, header=header)
        conflict = [f for f in findings
                    if f.code == "duplicate_invoice_conflict"]
        self.assertEqual(len(conflict), 1)
        self.assertIn("customer", conflict[0].message)

    def test_identical_line_warns_not_duplicate_invoice(self):
        row = base_row(Amount="200.00",
                       **{"Open Balance": "200.00"})
        _, findings, _ = audit_rows([row, dict(row)])
        self.assertEqual(codes(findings), ["duplicate_line_item"])

    def test_non_invoice_rows_excluded(self):
        header = HEADER + ["Transaction Type"]
        rows = [dict(base_row(), **{"Transaction Type": "Invoice"}),
                dict(base_row(**{"Invoice No.": "1002"}),
                     **{"Transaction Type": "Payment"})]
        loaded, findings, opts = audit_rows(rows, header=header)
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["excluded_non_invoice_rows"], 1)
        self.assertEqual(summary["invoices"], 1)

    def test_unknown_transaction_type_warns(self):
        header = HEADER + ["Transaction Type"]
        row = dict(base_row(), **{"Transaction Type": "Memo"})
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(codes(findings),
                         ["unknown_transaction_type"])

    def test_credit_memo_negative_total_ok(self):
        header = HEADER + ["Transaction Type"]
        row = dict(base_row(**{"Amount": "-50.00",
                               "Open Balance": "-50.00",
                               "Rate": "-50.00",
                               "Line Amount": "-50.00"}),
                   **{"Transaction Type": "Credit Memo"})
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(findings, [])


class TestInvoiceChecks(unittest.TestCase):
    def test_missing_invoice_number(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice No.": ""})])
        self.assertIn("missing_invoice_number", codes(findings))

    def test_missing_customer_is_error(self):
        _, findings, _ = audit_rows([base_row(Customer="")])
        self.assertEqual(codes(findings), ["missing_customer"])
        self.assertEqual(findings[0].severity, "error")

    def test_missing_total_is_error(self):
        _, findings, _ = audit_rows([base_row(Amount="")])
        self.assertIn("missing_total", codes(findings))

    def test_invalid_total(self):
        _, findings, _ = audit_rows([base_row(Amount="abc")])
        self.assertIn("invalid_total", codes(findings))

    def test_invalid_open_balance(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Open Balance": "1,00"})])
        self.assertIn("invalid_open_balance", codes(findings))

    def test_missing_open_balance_warns(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Open Balance": ""})])
        self.assertEqual(codes(findings),
                         ["missing_open_balance"])

    def test_paid_with_open_balance(self):
        _, findings, _ = audit_rows([base_row(Status="Paid")])
        self.assertEqual(codes(findings),
                         ["paid_with_open_balance"])

    def test_paid_with_zero_balance_clean(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Paid", **{"Open Balance": "0.00"})])
        self.assertEqual(findings, [])

    def test_open_with_zero_balance(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Open Balance": "0.00"})])
        self.assertEqual(codes(findings),
                         ["open_with_zero_balance"])

    def test_overdue_status_zero_balance(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Overdue",
                      **{"Open Balance": "0.00"})])
        self.assertIn("open_with_zero_balance", codes(findings))

    def test_partial_but_nothing_paid(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Partially Paid")])
        self.assertEqual(codes(findings),
                         ["partial_but_nothing_paid"])

    def test_partial_with_part_paid_clean(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Partially Paid",
                      **{"Open Balance": "40.00"})])
        self.assertEqual(findings, [])

    def test_voided_with_balance_and_total(self):
        _, findings, _ = audit_rows([base_row(Status="Voided")])
        self.assertIn("voided_with_balance", codes(findings))
        self.assertIn("voided_with_total", codes(findings))

    def test_voided_zeroed_clean(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Voided", Amount="0.00",
                      **{"Open Balance": "0.00", "Rate": "0.00",
                         "Line Amount": "0.00"})])
        self.assertEqual(findings, [])

    def test_deleted_with_balance(self):
        _, findings, _ = audit_rows([base_row(Status="Deleted")])
        self.assertIn("deleted_with_balance", codes(findings))

    def test_negative_total(self):
        _, findings, _ = audit_rows(
            [base_row(Amount="-100.00",
                      **{"Open Balance": "0.00",
                         "Rate": "-100.00",
                         "Line Amount": "-100.00",
                         "Status": "Paid"})])
        self.assertIn("negative_total", codes(findings))

    def test_zero_total_warns(self):
        _, findings, _ = audit_rows(
            [base_row(Amount="0.00", Status="Paid",
                      **{"Open Balance": "0.00", "Rate": "0.00",
                         "Line Amount": "0.00"})])
        self.assertEqual(codes(findings), ["zero_total"])

    def test_negative_open_balance(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Open Balance": "-10.00"})])
        self.assertEqual(codes(findings),
                         ["negative_open_balance"])

    def test_open_balance_exceeds_total(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Open Balance": "150.00"})])
        self.assertEqual(codes(findings),
                         ["open_balance_exceeds_total"])

    def test_open_balance_at_total_clean(self):
        _, findings, _ = audit_rows([base_row()])
        self.assertNotIn("open_balance_exceeds_total",
                         codes(findings))

    def test_unknown_status_warns(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Pending Review")])
        self.assertEqual(codes(findings), ["unknown_status"])

    def test_missing_status_warns(self):
        _, findings, _ = audit_rows([base_row(Status="")])
        self.assertEqual(codes(findings), ["missing_status"])

    def test_no_status_column_switches_check_off(self):
        header = [h for h in HEADER if h != "Status"]
        _, findings, _ = audit_rows([base_row()], header=header)
        self.assertEqual(findings, [])

    def test_bad_row_extra_cells(self):
        row = [base_row()[h] for h in HEADER] + ["extra"]
        _, findings, _ = audit_rows([row])
        self.assertIn("bad_row", codes(findings))


class TestDateAndTermsChecks(unittest.TestCase):
    def test_sent_lag_is_opt_in(self):
        path = write_csv([base_row(**{"Sent Date": "2026-12-11"})],
                         HEADER + ["Sent Date"])
        self.addCleanup(os.unlink, path)
        args = [path, "--json", "--as-of", "2026-12-16"]
        self.assertEqual(json.loads(run_main(args)[1])["findings"], [])
        status, out, _ = run_main(args + ["--sent-lag-days", "7"])
        self.assertEqual(status, 0)
        warning, = json.loads(out)["findings"]
        self.assertEqual(warning["code"], "sent_lag")
        self.assertEqual(warning["severity"], "warning")
        self.assertIn("10 days after", warning["message"])

    def test_sent_lag_threshold_and_missing_dates(self):
        for value in ("2026-12-08", "2026-11-24", "2026-12-04",
                      "", "not a date"):
            with self.subTest(value=value):
                _, findings, _ = audit_rows(
                    [base_row(Sent=value)], HEADER + ["Sent"],
                    sent_lag_days=7)
                self.assertEqual(findings, [])
        _, findings, _ = audit_rows([base_row()], sent_lag_days=7)
        self.assertEqual(findings, [])

    def test_created_lag_before_invoice_with_recent_sent_date(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Created Date": "2026-11-21",
                         "Sent Date": "2026-12-02"})],
            HEADER + ["Created Date", "Sent Date"], sent_lag_days=7)
        self.assertEqual(codes(findings), ["sent_lag"])
        self.assertIn("10 days before", findings[0].message)

    def test_sent_lag_zero_is_not_off(self):
        _, findings, _ = audit_rows(
            [base_row(Sent="2026-12-02")], HEADER + ["Sent"],
            sent_lag_days=0)
        self.assertEqual(codes(findings), ["sent_lag"])
        self.assertIn("1 day after", findings[0].message)

    def test_due_before_invoice_date(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Due Date": "2026-11-01", "Terms": ""})])
        self.assertIn("due_before_invoice_date", codes(findings))

    def test_due_same_day_as_invoice_clean(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-12-16",
                         "Due Date": "2026-12-16",
                         "Terms": "Due on receipt"})])
        self.assertEqual(findings, [])

    def test_missing_due_date_warns_with_implied(self):
        _, findings, _ = audit_rows([base_row(**{"Due Date": ""})])
        self.assertEqual(codes(findings), ["missing_due_date"])
        self.assertIn("2026-12-31", findings[0].message)

    def test_missing_terms_warns(self):
        _, findings, _ = audit_rows([base_row(Terms="")])
        self.assertEqual(codes(findings), ["missing_terms"])

    def test_paid_invoice_missing_terms_not_flagged(self):
        _, findings, _ = audit_rows(
            [base_row(Terms="", Status="Paid",
                      **{"Due Date": "", "Open Balance": "0.00"})])
        self.assertEqual(findings, [])

    def test_terms_due_mismatch(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Due Date": "2027-01-15"})])
        self.assertEqual(codes(findings), ["terms_due_mismatch"])

    def test_invalid_invoice_date(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "not-a-date"})])
        self.assertIn("invalid_invoice_date", codes(findings))

    def test_invalid_due_date(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Due Date": "soon"})])
        self.assertIn("invalid_due_date", codes(findings))

    def test_missing_invoice_date_warns(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": ""})])
        self.assertEqual(codes(findings),
                         ["missing_invoice_date"])

    def test_future_dated_invoice(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-12-25",
                         "Due Date": "2027-01-24"})])
        self.assertEqual(codes(findings),
                         ["future_dated_invoice"])

    def test_invoice_on_as_of_not_future(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-12-16",
                         "Due Date": "2027-01-15"})])
        self.assertEqual(findings, [])

    def test_overdue_invoice_bucket_1_30(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-11-01",
                         "Due Date": "2026-12-01"})])
        self.assertEqual(codes(findings), ["overdue_invoice"])
        self.assertIn("1-30", findings[0].message)
        self.assertIn("still says Open", findings[0].message)

    def test_overdue_buckets(self):
        self.assertEqual(doc.aging_bucket(1), "1-30")
        self.assertEqual(doc.aging_bucket(30), "1-30")
        self.assertEqual(doc.aging_bucket(31), "31-60")
        self.assertEqual(doc.aging_bucket(60), "31-60")
        self.assertEqual(doc.aging_bucket(61), "61-90")
        self.assertEqual(doc.aging_bucket(90), "61-90")
        self.assertEqual(doc.aging_bucket(91), "90+")

    def test_due_on_as_of_not_overdue(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-11-16",
                         "Due Date": "2026-12-16"})])
        self.assertEqual(findings, [])

    def test_paid_invoice_not_overdue(self):
        _, findings, _ = audit_rows(
            [base_row(Status="Paid",
                      **{"Invoice Date": "2026-11-01",
                         "Due Date": "2026-12-01",
                         "Open Balance": "0.00"})])
        self.assertEqual(findings, [])

    def test_implied_due_date_drives_overdue(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-11-01",
                         "Due Date": "", "Terms": "Net 15"})])
        self.assertIn("overdue_invoice", codes(findings))
        self.assertIn("missing_due_date", codes(findings))

    def test_overdue_status_not_due(self):
        _, findings, _ = audit_rows([base_row(Status="Overdue")])
        self.assertEqual(codes(findings),
                         ["overdue_status_not_due"])

    def test_stale_open_invoice(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-08-01",
                         "Due Date": "2026-08-31"})])
        self.assertIn("stale_open_invoice", codes(findings))

    def test_exactly_stale_threshold_passes(self):
        # 2026-09-17 to 2026-12-16 is exactly 90 days.
        _, findings, _ = audit_rows(
            [base_row(**{"Invoice Date": "2026-09-17",
                         "Due Date": "2027-01-16",
                         "Terms": ""})])
        self.assertNotIn("stale_open_invoice", codes(findings))

    def test_stale_days_flag(self):
        rows = [base_row(**{"Invoice Date": "2026-11-01",
                            "Due Date": "2027-01-31",
                            "Terms": ""})]
        _, findings, _ = audit_rows(rows, stale_days=30)
        self.assertIn("stale_open_invoice", codes(findings))
        _, findings, _ = audit_rows(rows, stale_days=90)
        self.assertNotIn("stale_open_invoice", codes(findings))


class TestLineChecks(unittest.TestCase):
    def test_line_total_mismatch(self):
        rows = [base_row(**{"Product/Service": "A",
                            "Line Amount": "60.00",
                            "Rate": "60.00"}),
                base_row(**{"Product/Service": "B",
                            "Line Amount": "30.00",
                            "Rate": "30.00"})]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings),
                         ["line_total_mismatch"])

    def test_line_total_within_tolerance_passes(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Line Amount": "99.99",
                         "Rate": "99.99"})])
        self.assertEqual(findings, [])

    def test_line_total_beyond_tolerance_fails(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Line Amount": "99.98",
                         "Rate": "99.98"})])
        self.assertEqual(codes(findings),
                         ["line_total_mismatch"])

    def test_tolerance_flag(self):
        rows = [base_row(**{"Line Amount": "99.50",
                            "Rate": "99.50"})]
        _, findings, _ = audit_rows(
            rows, tolerance=Decimal("1.00"))
        self.assertEqual(findings, [])

    def test_line_amount_mismatch_qty_rate(self):
        _, findings, _ = audit_rows(
            [base_row(Quantity="2", Rate="40.00",
                      **{"Line Amount": "100.00"})])
        self.assertEqual(codes(findings),
                         ["line_amount_mismatch"])

    def test_line_priced_from_qty_and_rate(self):
        _, findings, _ = audit_rows(
            [base_row(Quantity="2", Rate="50.00",
                      **{"Line Amount": ""})])
        self.assertEqual(findings, [])

    def test_incomplete_line_warns_and_skips_sum(self):
        _, findings, _ = audit_rows(
            [base_row(Rate="", **{"Line Amount": ""})])
        self.assertEqual(codes(findings), ["incomplete_line"])

    def test_missing_item_warns(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Product/Service": ""})])
        self.assertEqual(codes(findings), ["missing_item"])

    def test_negative_quantity_warns(self):
        _, findings, _ = audit_rows(
            [base_row(Quantity="-1", Rate="-100.00",
                      Amount="-100.00",
                      **{"Open Balance": "0.00", "Status": "Paid",
                         "Line Amount": "100.00"})])
        self.assertIn("negative_quantity", codes(findings))

    def test_zero_quantity_warns(self):
        _, findings, _ = audit_rows(
            [base_row(Quantity="0", **{"Line Amount": "0.00"},
                      Amount="0.00", Status="Paid",
                      **{"Open Balance": "0.00"})])
        self.assertIn("zero_quantity", codes(findings))

    def test_negative_rate_warns(self):
        _, findings, _ = audit_rows(
            [base_row(Rate="-100.00", Quantity="-1")])
        self.assertIn("negative_rate", codes(findings))

    def test_invalid_quantity(self):
        _, findings, _ = audit_rows([base_row(Quantity="two")])
        self.assertIn("invalid_quantity", codes(findings))

    def test_invalid_rate(self):
        _, findings, _ = audit_rows([base_row(Rate="free")])
        self.assertIn("invalid_rate", codes(findings))

    def test_invalid_line_amount(self):
        _, findings, _ = audit_rows(
            [base_row(**{"Line Amount": "lots"})])
        self.assertIn("invalid_line_amount", codes(findings))

    def test_tax_counts_once_when_repeated(self):
        header = HEADER + ["Sales Tax"]
        rows = [dict(base_row(**{"Product/Service": "A",
                                 "Line Amount": "60.00",
                                 "Rate": "60.00",
                                 "Amount": "110.00",
                                 "Open Balance": "110.00"}),
                     **{"Sales Tax": "10.00"}),
                dict(base_row(**{"Product/Service": "B",
                                 "Line Amount": "40.00",
                                 "Rate": "40.00",
                                 "Amount": "110.00",
                                 "Open Balance": "110.00"}),
                     **{"Sales Tax": "10.00"})]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertEqual(findings, [])

    def test_per_line_tax_is_summed(self):
        header = HEADER + ["Sales Tax"]
        rows = [dict(base_row(**{"Product/Service": "A",
                                 "Line Amount": "60.00",
                                 "Rate": "60.00",
                                 "Amount": "115.00",
                                 "Open Balance": "115.00"}),
                     **{"Sales Tax": "6.00"}),
                dict(base_row(**{"Product/Service": "B",
                                 "Line Amount": "40.00",
                                 "Rate": "40.00",
                                 "Amount": "115.00",
                                 "Open Balance": "115.00"}),
                     **{"Sales Tax": "9.00"})]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertEqual(findings, [])

    def test_discount_subtracted(self):
        header = HEADER + ["Discount"]
        row = dict(base_row(Amount="90.00",
                            **{"Open Balance": "90.00"}),
                   **{"Discount": "10.00"})
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(findings, [])

    def test_invalid_tax(self):
        header = HEADER + ["Sales Tax"]
        row = dict(base_row(), **{"Sales Tax": "some"})
        _, findings, _ = audit_rows([row], header=header)
        self.assertIn("invalid_tax", codes(findings))

    def test_no_line_columns_no_line_checks(self):
        _, findings, _ = audit_rows([base_row()],
                                    header=HEADER[:9])
        self.assertEqual(findings, [])


class TestCurrencyAndConcentration(unittest.TestCase):
    def three_customers(self, amounts):
        rows = []
        for idx, amount in enumerate(amounts):
            rows.append(base_row(
                **{"Invoice No.": str(1001 + idx),
                   "Customer": "Customer %d" % idx,
                   "Amount": "%.2f" % amount,
                   "Open Balance": "%.2f" % amount,
                   "Rate": "%.2f" % amount,
                   "Line Amount": "%.2f" % amount}))
        return rows

    def test_currency_mixing_warns_on_minority(self):
        rows = [base_row(),
                base_row(**{"Invoice No.": "1002",
                            "Customer": "Beta LLC"}),
                base_row(**{"Invoice No.": "1003",
                            "Customer": "Gamma Inc",
                            "Currency": "EUR"})]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings), ["currency_mixing"])

    def test_expected_currency_mismatch_is_error(self):
        _, findings, _ = audit_rows([base_row(Currency="EUR")],
                                    currency="USD")
        self.assertEqual(codes(findings), ["currency_mismatch"])
        self.assertEqual(findings[0].severity, "error")

    def test_invalid_currency_warns(self):
        _, findings, _ = audit_rows([base_row(Currency="US")])
        self.assertEqual(codes(findings), ["invalid_currency"])

    def test_missing_currency_warns(self):
        _, findings, _ = audit_rows([base_row(Currency="")])
        self.assertEqual(codes(findings), ["missing_currency"])

    def test_no_currency_column_no_currency_checks(self):
        header = [h for h in HEADER if h != "Currency"]
        _, findings, _ = audit_rows([base_row()], header=header)
        self.assertEqual(findings, [])

    def test_concentration_warns(self):
        _, findings, _ = audit_rows(
            self.three_customers([600, 200, 200]))
        self.assertEqual(codes(findings),
                         ["customer_concentration"])

    def test_concentration_exactly_at_threshold_passes(self):
        _, findings, _ = audit_rows(
            self.three_customers([500, 250, 250]))
        self.assertEqual(findings, [])

    def test_concentration_needs_three_customers(self):
        _, findings, _ = audit_rows(
            self.three_customers([900, 100]))
        self.assertEqual(findings, [])

    def test_concentration_threshold_flag(self):
        rows = self.three_customers([400, 300, 300])
        _, findings, _ = audit_rows(
            rows, concentration_threshold=Decimal("30"))
        self.assertEqual(codes(findings),
                         ["customer_concentration"])

    def test_paid_balances_do_not_concentrate(self):
        rows = self.three_customers([600, 200, 200])
        rows[0]["Status"] = "Paid"
        rows[0]["Open Balance"] = "0.00"
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])


class TestPaidAmount(unittest.TestCase):
    HEADER_PAID = HEADER + ["Amount Paid"]

    def test_paid_balance_mismatch(self):
        row = dict(base_row(Status="Partially Paid",
                            **{"Open Balance": "40.00"}),
                   **{"Amount Paid": "50.00"})
        _, findings, _ = audit_rows([row],
                                    header=self.HEADER_PAID)
        self.assertEqual(codes(findings),
                         ["paid_balance_mismatch"])

    def test_paid_balance_agrees(self):
        row = dict(base_row(Status="Partially Paid",
                            **{"Open Balance": "40.00"}),
                   **{"Amount Paid": "60.00"})
        _, findings, _ = audit_rows([row],
                                    header=self.HEADER_PAID)
        self.assertEqual(findings, [])

    def test_invalid_paid_amount(self):
        row = dict(base_row(), **{"Amount Paid": "some"})
        _, findings, _ = audit_rows([row],
                                    header=self.HEADER_PAID)
        self.assertIn("invalid_paid_amount", codes(findings))


class TestSummaryAndSamples(unittest.TestCase):
    def run_sample(self, name, *extra):
        path = os.path.join(SAMPLES, name)
        return run_main([path, "--as-of", "2026-12-16"]
                        + list(extra))

    def test_clean_sample(self):
        code, out, _ = self.run_sample("clean.csv")
        self.assertEqual(code, 0)
        self.assertIn("Rows: 6  Invoices: 5", out)
        self.assertIn("Health score: 100/100", out)
        self.assertIn("Total invoiced: 1800.00", out)
        self.assertIn("Open balance: 1175.00", out)
        self.assertIn("No findings", out)

    def test_warnings_only_sample(self):
        code, out, _ = self.run_sample("warnings-only.csv")
        self.assertEqual(code, 0)
        self.assertIn("Rows: 4  Invoices: 4", out)
        self.assertIn("Health score: 85/100", out)
        self.assertIn("Errors: 0  Warnings: 3", out)
        self.assertIn("Overdue: 1 invoice(s), 200.00", out)

    def test_warnings_only_strict_exits_1(self):
        code, _, _ = self.run_sample("warnings-only.csv",
                                     "--strict")
        self.assertEqual(code, 1)

    def test_sample_counts(self):
        code, out, _ = self.run_sample("sample.csv")
        self.assertEqual(code, 1)
        self.assertIn("Rows: 20  Invoices: 18", out)
        self.assertIn("Health score: 30/100", out)
        self.assertIn("Errors: 10  Warnings: 13", out)
        self.assertIn("Total invoiced: 9050.00", out)
        self.assertIn("Open balance: 8750.00", out)
        self.assertIn("Overdue: 2 invoice(s), 3700.00", out)

    def test_sample_json_summary(self):
        code, out, _ = self.run_sample("sample.csv", "--json")
        self.assertEqual(code, 1)
        payload = json.loads(out)
        summary = payload["summary"]
        self.assertEqual(summary["invoices"], 18)
        self.assertEqual(summary["aging"]["61-90"]["amount"],
                         "3500.00")
        self.assertEqual(summary["aging"]["31-60"]["amount"],
                         "200.00")
        self.assertEqual(summary["aging"]["no due date"]
                         ["amount"], "550.00")
        self.assertEqual(summary["top_customers_open"][0]
                         ["customer"], "Acme Corp")
        self.assertEqual(summary["top_customers_open"][0]
                         ["share_percent"], "52.6")
        self.assertEqual(len(payload["findings"]), 23)

    def test_health_score_formula(self):
        rows = [base_row(Customer="")]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        # One error on one invoice scores 0.
        self.assertEqual(summary["health_score"], 0)

    def test_per_month_breakdown(self):
        code, out, _ = self.run_sample("clean.csv", "--json")
        self.assertEqual(code, 0)
        summary = json.loads(out)["summary"]
        self.assertEqual(summary["per_month"][0]["month"],
                         "2026-11")
        self.assertEqual(summary["per_month"][1]["invoiced"],
                         "1300.00")


class TestCli(unittest.TestCase):
    def test_json_flag(self):
        path = write_csv([base_row()])
        try:
            code, out, _ = run_main([path, "--json",
                                     "--as-of", "2026-12-16"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["tool"],
                         "quickbooks-invoice-doctor")
        self.assertEqual(payload["findings"], [])

    def test_csv_format(self):
        path = write_csv([base_row(Customer="")])
        try:
            code, out, _ = run_main([path, "--format", "csv",
                                     "--as-of", "2026-12-16"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 1)
        lines = out.strip().splitlines()
        self.assertEqual(lines[0],
                         "severity,code,row,invoice,message,fix")
        self.assertIn("missing_customer", lines[1])

    def test_fail_on_never(self):
        path = write_csv([base_row(Customer="")])
        try:
            code, _, _ = run_main([path, "--fail-on", "never",
                                   "--as-of", "2026-12-16"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)

    def test_fail_on_warning(self):
        path = write_csv([base_row(Terms="")])
        try:
            code, _, _ = run_main([path, "--fail-on", "warning",
                                   "--as-of", "2026-12-16"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 1)

    def test_check_flag(self):
        path = write_csv([base_row(Customer="")])
        try:
            code, _, _ = run_main([path, "--check",
                                   "--as-of", "2026-12-16"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 1)

    def test_missing_file_exit_2(self):
        code, _, err = run_main(["/nonexistent/invoices.csv"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_bad_as_of_exit_2(self):
        path = write_csv([base_row()])
        try:
            with self.assertRaises(SystemExit) as ctx:
                with redirect_stderr(io.StringIO()):
                    doc.main([path, "--as-of", "next-week"])
        finally:
            os.unlink(path)
        self.assertEqual(ctx.exception.code, 2)

    def test_negative_tolerance_exit_2(self):
        path = write_csv([base_row()])
        try:
            with self.assertRaises(SystemExit) as ctx:
                with redirect_stderr(io.StringIO()):
                    doc.main([path, "--tolerance", "-1"])
        finally:
            os.unlink(path)
        self.assertEqual(ctx.exception.code, 2)

    def test_concentration_over_100_exit_2(self):
        path = write_csv([base_row()])
        try:
            with self.assertRaises(SystemExit) as ctx:
                with redirect_stderr(io.StringIO()):
                    doc.main([path,
                              "--concentration-threshold", "101"])
        finally:
            os.unlink(path)
        self.assertEqual(ctx.exception.code, 2)

    def test_out_file(self):
        path = write_csv([base_row()])
        fd, out_path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            code, out, _ = run_main([path, "--as-of",
                                     "2026-12-16",
                                     "--out", out_path])
            self.assertEqual(code, 0)
            self.assertEqual(out, "")
            with open(out_path, encoding="utf-8") as fh:
                self.assertIn("Health score: 100/100", fh.read())
        finally:
            os.unlink(path)
            os.unlink(out_path)

    def test_out_unwritable_exit_2(self):
        path = write_csv([base_row()])
        try:
            code, _, err = run_main(
                [path, "--out", "/nonexistent-dir/report.txt"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 2)
        self.assertIn("cannot write", err)

    def test_max_examples_limits_findings(self):
        rows = [base_row(**{"Invoice No.": str(1001 + i),
                            "Customer": "Customer %d" % i,
                            "Terms": ""})
                for i in range(5)]
        path = write_csv(rows)
        try:
            code, out, _ = run_main([path, "--as-of",
                                     "2026-12-16",
                                     "--max-examples", "2"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        self.assertIn("missing_terms x5", out)
        self.assertIn("... and 3 more", out)

    def test_verbose_shows_all(self):
        rows = [base_row(**{"Invoice No.": str(1001 + i),
                            "Customer": "Customer %d" % i,
                            "Terms": ""})
                for i in range(5)]
        path = write_csv(rows)
        try:
            _, out, _ = run_main([path, "--as-of", "2026-12-16",
                                  "--verbose"])
        finally:
            os.unlink(path)
        self.assertNotIn("... and", out)

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as ctx:
            with redirect_stdout(io.StringIO()) as out:
                doc.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(doc.VERSION, out.getvalue())


if __name__ == "__main__":
    unittest.main()
