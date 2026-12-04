"""Tests for carrier_insurance_doctor."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import carrier_insurance_doctor as cid

AS_OF = datetime(2026, 11, 30, tzinfo=timezone.utc)
HEADER = ("certificate_id,carrier,mc_number,policy_type,"
          "coverage_limit,effective_date,expiry_date,insurer,"
          "certificate_status,operation_type,certificate_file")
CLEAN_ROW = ["C-1", "Blue Ridge Freight", "MC-123456", "liability",
             "1000000", "2026-01-01", "2027-06-30",
             "Great West Casualty", "active", "general", "cert-1.pdf"]
CLEAN_CARGO = ["C-2", "Blue Ridge Freight", "MC-123456", "cargo",
               "100000", "2026-01-01", "2027-06-30",
               "Great West Casualty", "active", "general", "cert-2.pdf"]


def write_csv(directory, rows, header=HEADER, name="certs.csv"):
    """Write rows to a CSV file in directory and return its path."""
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n")
        for row in rows:
            handle.write(",".join(row) + "\n")
    return path


def run_rows(rows, **kwargs):
    """Parse and audit rows, returning (certificates, findings)."""
    with tempfile.TemporaryDirectory() as directory:
        path = write_csv(directory, rows)
        certificates, findings = cid.parse_csv(path, AS_OF)
    findings.extend(cid.audit(certificates, AS_OF, **kwargs))
    return certificates, findings


def rules(findings):
    """Return the sorted rule names of a finding list."""
    return sorted(item.rule for item in findings)


def row_for(cert_id="C-1", **overrides):
    """Return a copy of CLEAN_ROW with the given fields replaced."""
    fields = {"id": 0, "carrier": 1, "mc": 2, "type": 3, "limit": 4,
              "effective": 5, "expiry": 6, "insurer": 7, "status": 8,
              "operation": 9, "file": 10}
    row = list(CLEAN_ROW)
    row[0] = cert_id
    for key, value in overrides.items():
        row[fields[key]] = value
    return row


class TestParsing(unittest.TestCase):
    """Date, money, and CSV parsing."""

    def test_parse_timestamp_iso(self):
        parsed = cid.parse_timestamp("2026-11-20T08:15:00Z")
        self.assertEqual((parsed.year, parsed.month, parsed.day,
                          parsed.hour, parsed.minute),
                         (2026, 11, 20, 8, 15))

    def test_parse_timestamp_date_only(self):
        parsed = cid.parse_timestamp("2026-11-20")
        self.assertEqual((parsed.year, parsed.month, parsed.day),
                         (2026, 11, 20))

    def test_parse_timestamp_day_month_year(self):
        parsed = cid.parse_timestamp("20/11/2026 08:15")
        self.assertEqual((parsed.year, parsed.month, parsed.day),
                         (2026, 11, 20))

    def test_parse_timestamp_invalid_returns_none(self):
        self.assertIsNone(cid.parse_timestamp("not-a-date"))
        self.assertIsNone(cid.parse_timestamp(""))
        self.assertIsNone(cid.parse_timestamp(None))

    def test_parse_money_plain(self):
        amount, valid = cid.parse_money("1000000")
        self.assertEqual(amount, Decimal("1000000"))
        self.assertTrue(valid)

    def test_parse_money_dollar_and_commas(self):
        amount, valid = cid.parse_money("$1,000,000.00")
        self.assertEqual(amount, Decimal("1000000.00"))
        self.assertTrue(valid)

    def test_parse_money_invalid(self):
        amount, valid = cid.parse_money("abc")
        self.assertIsNone(amount)
        self.assertFalse(valid)

    def test_parse_money_negative_invalid(self):
        amount, valid = cid.parse_money("-500")
        self.assertIsNone(amount)
        self.assertFalse(valid)

    def test_parse_money_empty_is_missing_not_invalid(self):
        amount, valid = cid.parse_money("")
        self.assertIsNone(amount)
        self.assertTrue(valid)

    def test_clean_rows_parse_with_no_findings(self):
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO])
        self.assertEqual(findings, [])

    def test_header_aliases(self):
        header = ("certificate,carrier_name,mc,coverage_type,limit,"
                  "start_date,end_date,insurance_company,status,"
                  "operation,file_reference")
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO], )
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW, CLEAN_CARGO],
                             header=header)
            certificates, parsed = cid.parse_csv(path, AS_OF)
        self.assertEqual(len(certificates), 2)
        self.assertEqual(parsed, [])
        self.assertEqual(certificates[0]["carrier"],
                         "Blue Ridge Freight")

    def test_bom_header(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "certs.csv")
            with open(path, "w", encoding="utf-8-sig") as handle:
                handle.write(HEADER + "\n")
                handle.write(",".join(CLEAN_ROW) + "\n")
                handle.write(",".join(CLEAN_CARGO) + "\n")
            certificates, findings = cid.parse_csv(path, AS_OF)
        self.assertEqual(len(certificates), 2)
        self.assertEqual(findings, [])

    def test_malformed_row_skipped_and_reported(self):
        rows = [CLEAN_ROW, CLEAN_CARGO,
                ["C-9", "Bad Row", "only", "three"]]
        _, findings = run_rows(rows)
        self.assertIn("malformed-row", rules(findings))
        self.assertEqual(len(findings), 1)

    def test_blank_lines_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "certs.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(HEADER + "\n\n")
                handle.write(",".join(CLEAN_ROW) + "\n\n")
                handle.write(",".join(CLEAN_CARGO) + "\n")
            certificates, findings = cid.parse_csv(path, AS_OF)
        self.assertEqual(len(certificates), 2)
        self.assertEqual(findings, [])

    def test_duplicate_certificate_id(self):
        _, findings = run_rows([CLEAN_ROW, row_for("C-1",
                                carrier="Other Carrier")])
        self.assertIn("duplicate-certificate-id", rules(findings))

    def test_missing_carrier(self):
        _, findings = run_rows([row_for(carrier="")])
        self.assertIn("missing-carrier", rules(findings))

    def test_missing_mc(self):
        _, findings = run_rows([row_for(mc="")])
        self.assertIn("missing-mc", rules(findings))

    def test_missing_policy_type(self):
        _, findings = run_rows([row_for(type="")])
        self.assertIn("missing-policy-type", rules(findings))

    def test_unknown_policy_type(self):
        _, findings = run_rows([row_for(type="umbrella")])
        self.assertIn("unknown-policy-type", rules(findings))

    def test_missing_coverage(self):
        _, findings = run_rows([row_for(limit="")])
        self.assertIn("missing-coverage", rules(findings))

    def test_invalid_coverage(self):
        _, findings = run_rows([row_for(limit="abc")])
        self.assertIn("invalid-coverage", rules(findings))

    def test_invalid_effective_date(self):
        _, findings = run_rows([row_for(effective="not-a-date")])
        self.assertIn("invalid-date", rules(findings))

    def test_invalid_expiry_date(self):
        _, findings = run_rows([row_for(expiry="not-a-date")])
        self.assertIn("invalid-date", rules(findings))

    def test_empty_expiry_date(self):
        _, findings = run_rows([row_for(expiry="")])
        self.assertIn("invalid-date", rules(findings))

    def test_effective_after_expiry(self):
        _, findings = run_rows([row_for(effective="2027-06-01",
                                        expiry="2027-01-01")])
        self.assertIn("invalid-policy-dates", rules(findings))

    def test_missing_insurer(self):
        _, findings = run_rows([row_for(insurer="")])
        self.assertIn("missing-insurer", rules(findings))

    def test_missing_certificate_file_is_warning(self):
        _, findings = run_rows([row_for(file=""), CLEAN_CARGO])
        self.assertEqual(rules(findings), ["missing-certificate-file"])
        self.assertEqual(findings[0].severity, "warning")

    def test_extra_columns_ignored(self):
        header = HEADER + ",notes,extra"
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW + ["x", "y"],
                                         CLEAN_CARGO + ["x", "y"]],
                             header=header)
            certificates, findings = cid.parse_csv(path, AS_OF)
        self.assertEqual(len(certificates), 2)
        self.assertEqual(findings, [])

    def test_missing_file_raises(self):
        with self.assertRaises(ValueError):
            cid.parse_csv("/nonexistent/certs.csv", AS_OF)

    def test_empty_file_raises(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "empty.csv")
            open(path, "w").close()
            with self.assertRaises(ValueError):
                cid.parse_csv(path, AS_OF)

    def test_no_certificate_id_column_raises(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW],
                             header="carrier,mc_number")
            with self.assertRaises(ValueError):
                cid.parse_csv(path, AS_OF)


class TestLiabilityFloors(unittest.TestCase):
    """Liability and cargo floors by operation type."""

    def test_general_below_750k(self):
        _, findings = run_rows([row_for(limit="500000"),
                                CLEAN_CARGO])
        self.assertIn("liability-below-minimum", rules(findings))

    def test_general_exactly_750k_passes(self):
        _, findings = run_rows([row_for(limit="750000"),
                                CLEAN_CARGO])
        self.assertEqual(findings, [])

    def test_general_above_floor_passes(self):
        _, findings = run_rows([row_for(limit="1000000"),
                                CLEAN_CARGO])
        self.assertEqual(findings, [])

    def test_hazmat_below_1m(self):
        _, findings = run_rows([row_for(limit="750000",
                                        operation="hazmat"),
                                row_for("C-2", type="cargo",
                                        operation="hazmat")])
        self.assertIn("liability-below-minimum", rules(findings))

    def test_hazmat_exactly_1m_passes(self):
        _, findings = run_rows([row_for(limit="1000000",
                                        operation="hazmat"),
                                row_for("C-2", type="cargo",
                                        operation="hazmat")])
        self.assertEqual(findings, [])

    def test_hazmat_high_below_5m(self):
        _, findings = run_rows([row_for(limit="1000000",
                                        operation="hazmat-high"),
                                row_for("C-2", type="cargo",
                                        operation="hazmat-high")])
        self.assertIn("liability-below-minimum", rules(findings))

    def test_hazmat_high_exactly_5m_passes(self):
        _, findings = run_rows([row_for(limit="5000000",
                                        operation="hazmat-high"),
                                row_for("C-2", type="cargo",
                                        operation="hazmat-high")])
        self.assertEqual(findings, [])

    def test_hazmat_column_yes(self):
        header = HEADER.replace(",operation_type,",
                                ",hazmat,")
        row = list(CLEAN_ROW)
        row[9] = "yes"
        cargo = list(CLEAN_CARGO)
        cargo[9] = "yes"
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [row, cargo], header=header)
            certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(certificates, AS_OF))
        self.assertEqual(findings, [])

    def test_hazmat_column_high(self):
        header = HEADER.replace(",operation_type,",
                                ",hazmat,")
        row = list(CLEAN_ROW)
        row[9] = "high"
        cargo = list(CLEAN_CARGO)
        cargo[9] = "high"
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [row, cargo], header=header)
            certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(certificates, AS_OF))
        self.assertIn("liability-below-minimum", rules(findings))

    def test_unknown_operation_type_warns_and_uses_general(self):
        _, findings = run_rows([row_for(limit="750000",
                                        operation="mystery"),
                                row_for("C-2", type="cargo",
                                        operation="mystery")])
        self.assertEqual(rules(findings),
                         ["unknown-operation-type",
                          "unknown-operation-type"])
        self.assertEqual(findings[0].severity, "warning")

    def test_min_liability_raises_floor(self):
        _, findings = run_rows(
            [row_for(limit="750000"), CLEAN_CARGO],
            min_liability=Decimal("1000000"))
        self.assertIn("liability-below-minimum", rules(findings))

    def test_min_liability_never_lowers_fmcsa_floor(self):
        _, findings = run_rows(
            [row_for(limit="500000"), CLEAN_CARGO],
            min_liability=Decimal("500000"))
        self.assertIn("liability-below-minimum", rules(findings))

    def test_hazmat_flag_raises_general_rows(self):
        _, findings = run_rows([row_for(limit="750000"),
                                CLEAN_CARGO], hazmat=True)
        self.assertIn("liability-below-minimum", rules(findings))

    def test_hazmat_flag_keeps_hazmat_high_at_5m(self):
        _, findings = run_rows(
            [row_for(limit="1000000", operation="hazmat-high"),
             row_for("C-2", type="cargo", operation="hazmat-high")],
            hazmat=True)
        self.assertIn("liability-below-minimum", rules(findings))

    def test_cargo_below_100k(self):
        _, findings = run_rows([CLEAN_ROW,
                                row_for("C-2", type="cargo",
                                        limit="50000")])
        self.assertIn("cargo-below-minimum", rules(findings))

    def test_cargo_exactly_100k_passes(self):
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO])
        self.assertEqual(findings, [])

    def test_min_cargo_raises_floor(self):
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO],
                               min_cargo=Decimal("250000"))
        self.assertIn("cargo-below-minimum", rules(findings))

    def test_invalid_coverage_skips_floor_check(self):
        _, findings = run_rows([row_for(limit="abc"), CLEAN_CARGO])
        self.assertEqual(rules(findings), ["invalid-coverage"])

    def test_unknown_type_skips_floor_check(self):
        _, findings = run_rows([row_for(type="umbrella")])
        self.assertEqual(rules(findings), ["unknown-policy-type"])


class TestExpiryAndStatus(unittest.TestCase):
    """Expired, expiring soon, and certificate status."""

    def test_expired_policy(self):
        _, findings = run_rows([row_for(expiry="2026-11-15"),
                                row_for("C-2", type="cargo",
                                        expiry="2026-11-15")])
        self.assertEqual(rules(findings),
                         ["certificate-expired",
                          "certificate-expired"])

    def test_expiry_on_as_of_date_is_not_expired(self):
        _, findings = run_rows([row_for(expiry="2026-11-30"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")])
        self.assertEqual(rules(findings), ["expiring-soon"])

    def test_expiring_soon_within_30_days(self):
        _, findings = run_rows([row_for(expiry="2026-12-20"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")])
        self.assertEqual(rules(findings), ["expiring-soon"])

    def test_expiring_soon_exactly_30_days(self):
        _, findings = run_rows([row_for(expiry="2026-12-30"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")])
        self.assertEqual(rules(findings), ["expiring-soon"])

    def test_expiring_soon_31_days_passes(self):
        _, findings = run_rows([row_for(expiry="2026-12-31"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")])
        self.assertEqual(findings, [])

    def test_expiry_days_flag(self):
        _, findings = run_rows([row_for(expiry="2026-12-31"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")],
                               expiry_days=60)
        self.assertEqual(rules(findings), ["expiring-soon"])

    def test_policy_not_effective(self):
        _, findings = run_rows([row_for(effective="2027-01-15",
                                        expiry="2028-01-14"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")])
        self.assertEqual(rules(findings), ["policy-not-effective"])

    def test_policy_effective_on_as_of_passes(self):
        _, findings = run_rows([row_for(effective="2026-11-30"),
                                CLEAN_CARGO])
        self.assertEqual(findings, [])

    def test_impossible_dates_do_not_also_warn_not_effective(self):
        _, findings = run_rows([row_for(effective="2027-06-01",
                                        expiry="2027-01-01"),
                                row_for("C-2", type="cargo",
                                        expiry="2027-06-30")])
        self.assertEqual(rules(findings), ["invalid-policy-dates"])

    def test_cancelled_certificate(self):
        _, findings = run_rows([row_for(status="cancelled"),
                                CLEAN_CARGO])
        self.assertEqual(rules(findings), ["certificate-cancelled"])

    def test_pending_certificate_is_warning(self):
        _, findings = run_rows([row_for(status="pending"),
                                CLEAN_CARGO])
        self.assertEqual(rules(findings), ["certificate-pending"])
        self.assertEqual(findings[0].severity, "warning")

    def test_status_expired_with_future_expiry(self):
        _, findings = run_rows([row_for(status="expired"),
                                CLEAN_CARGO])
        self.assertEqual(rules(findings), ["certificate-expired"])

    def test_status_expired_with_past_expiry_is_one_finding(self):
        _, findings = run_rows([row_for(status="expired",
                                        expiry="2026-11-15"),
                                row_for("C-2", type="cargo",
                                        expiry="2026-11-15")])
        self.assertEqual(rules(findings),
                         ["certificate-expired",
                          "certificate-expired"])

    def test_unknown_status_is_warning(self):
        _, findings = run_rows([row_for(status="weird"),
                                CLEAN_CARGO])
        self.assertEqual(rules(findings),
                         ["unknown-certificate-status"])


class TestDuplicatesAndCargo(unittest.TestCase):
    """Duplicate certificates and missing cargo cover."""

    def test_duplicate_certificate(self):
        duplicate = row_for("C-3")
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO, duplicate])
        self.assertIn("duplicate-certificate", rules(findings))
        dup = [item for item in findings
               if item.rule == "duplicate-certificate"]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0].certificate, "C-3")

    def test_same_carrier_different_expiry_is_not_duplicate(self):
        other = row_for("C-3", expiry="2027-12-31")
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO, other])
        self.assertNotIn("duplicate-certificate", rules(findings))

    def test_same_carrier_different_insurer_is_not_duplicate(self):
        other = row_for("C-3", insurer="Other Insurer")
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO, other])
        self.assertNotIn("duplicate-certificate", rules(findings))

    def test_duplicate_match_is_case_insensitive(self):
        other = row_for("C-3", carrier="blue ridge freight",
                        insurer="great west casualty")
        _, findings = run_rows([CLEAN_ROW, CLEAN_CARGO, other])
        self.assertIn("duplicate-certificate", rules(findings))

    def test_missing_cargo(self):
        _, findings = run_rows([CLEAN_ROW])
        self.assertEqual(rules(findings), ["missing-cargo"])

    def test_missing_cargo_names_carrier(self):
        _, findings = run_rows([CLEAN_ROW])
        self.assertIn("Blue Ridge Freight", findings[0].message)

    def test_cargo_only_carrier_has_no_missing_cargo(self):
        _, findings = run_rows([CLEAN_CARGO])
        self.assertEqual(findings, [])

    def test_unknown_type_carrier_has_no_missing_cargo(self):
        _, findings = run_rows([row_for(type="umbrella")])
        self.assertEqual(rules(findings), ["unknown-policy-type"])

    def test_two_liability_carriers_each_missing_cargo(self):
        other = row_for("C-3", carrier="Other Carrier",
                        mc="MC-999999")
        _, findings = run_rows([CLEAN_ROW, other])
        self.assertEqual(rules(findings),
                         ["missing-cargo", "missing-cargo"])


class TestSummary(unittest.TestCase):
    """Summary counts and the per-carrier table."""

    def test_summary_counts(self):
        certs, findings = run_rows(
            [row_for(limit="500000"),
             row_for("C-2", type="cargo", limit="50000"),
             row_for("C-3", carrier="Other Carrier",
                     mc="MC-999999", expiry="2026-11-15")])
        summary = cid.summarize(certs, findings)
        self.assertEqual(summary["certificates"], 3)
        self.assertEqual(summary["findings"], 4)
        self.assertEqual(summary["errors"], 4)
        self.assertEqual(summary["warnings"], 0)
        self.assertEqual(summary["expired"], 1)
        self.assertEqual(summary["below_minimum"], 2)
        self.assertEqual(summary["missing_cargo"], 1)

    def test_per_carrier_table_values(self):
        certs, findings = run_rows([CLEAN_ROW, CLEAN_CARGO])
        summary = cid.summarize(certs, findings)
        table = summary["per_carrier"]
        self.assertEqual(len(table), 1)
        row = table["blue ridge freight"]
        self.assertEqual(row["carrier"], "Blue Ridge Freight")
        self.assertEqual(row["mc"], "MC-123456")
        self.assertEqual(row["liability"], Decimal("1000000"))
        self.assertEqual(row["cargo"], Decimal("100000"))
        self.assertEqual(row["verdict"], "PASS")

    def test_per_carrier_verdicts(self):
        certs, findings = run_rows(
            [row_for(limit="500000"), CLEAN_CARGO,
             row_for("C-3", carrier="Warn Carrier",
                     mc="MC-111111", file=""),
             row_for("C-4", carrier="Warn Carrier",
                     mc="MC-111111", type="cargo", file="")])
        summary = cid.summarize(certs, findings)
        table = summary["per_carrier"]
        self.assertEqual(table["blue ridge freight"]["verdict"],
                         "HOLD")
        self.assertEqual(table["warn carrier"]["verdict"], "CAUTION")

    def test_per_carrier_max_limits_and_earliest_expiry(self):
        certs, findings = run_rows(
            [row_for(limit="1000000", expiry="2027-06-30"),
             row_for("C-2", type="cargo", limit="100000",
                     expiry="2027-06-30"),
             row_for("C-3", limit="750000", expiry="2027-01-31")])
        summary = cid.summarize(certs, findings)
        row = summary["per_carrier"]["blue ridge freight"]
        self.assertEqual(row["liability"], Decimal("1000000"))
        self.assertEqual(row["earliest_expiry"].date().isoformat(),
                         "2027-01-31")

    def test_missing_limits_show_none(self):
        certs, findings = run_rows([row_for(type="umbrella")])
        summary = cid.summarize(certs, findings)
        row = summary["per_carrier"]["blue ridge freight"]
        self.assertIsNone(row["liability"])
        self.assertIsNone(row["cargo"])
        self.assertEqual(row["verdict"], "HOLD")


class TestOutput(unittest.TestCase):
    """Text, JSON, file, and exit-code behavior."""

    def test_text_output_clean(self):
        certs, findings = run_rows([CLEAN_ROW, CLEAN_CARGO])
        summary = cid.summarize(certs, findings)
        text = cid.render_text(certs, findings, summary)
        self.assertIn("Certificates: 2, findings: 0", text)
        self.assertIn("All certificates clean.", text)
        self.assertIn("PASS", text)

    def test_json_output(self):
        certs, findings = run_rows([CLEAN_ROW, CLEAN_CARGO])
        summary = cid.summarize(certs, findings)
        data = json.loads(cid.render_json(certs, findings, summary))
        self.assertEqual(data["certificates"], 2)
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["per_carrier"]["blue ridge freight"]
                         ["liability"], "1000000")
        self.assertEqual(data["per_carrier"]["blue ridge freight"]
                         ["verdict"], "PASS")

    def test_finding_str(self):
        finding = cid.Finding("C-1", "certificate-expired",
                              "error", "expired")
        self.assertEqual(str(finding),
                         "ERROR [certificate-expired] C-1: expired")

    def test_finding_as_dict(self):
        finding = cid.Finding("C-1", "certificate-expired",
                              "error", "expired")
        self.assertEqual(finding.as_dict(),
                         {"certificate": "C-1",
                          "rule": "certificate-expired",
                          "severity": "error",
                          "message": "expired"})

    def test_main_check_exits_1_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [row_for(limit="500000")])
            with redirect_stdout(io.StringIO()):
                code = cid.main([path, "--check"])
        self.assertEqual(code, 1)

    def test_main_check_exits_0_when_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW, CLEAN_CARGO])
            with redirect_stdout(io.StringIO()):
                code = cid.main([path, "--check"])
        self.assertEqual(code, 0)

    def test_main_strict_exits_1_on_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [row_for(file=""),
                                         row_for("C-2", type="cargo",
                                                 file="")])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cid.main([path, "--check"]), 0)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cid.main([path, "--check", "--strict"]), 1)

    def test_main_json_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW, CLEAN_CARGO])
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = cid.main([path, "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buffer.getvalue())
        self.assertEqual(data["certificates"], 2)

    def test_main_out_writes_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW, CLEAN_CARGO])
            out = os.path.join(directory, "report.txt")
            with redirect_stdout(io.StringIO()):
                code = cid.main([path, "--out", out])
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8") as handle:
                self.assertIn("All certificates clean.",
                              handle.read())

    def test_main_bad_as_of_exits_2(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW, CLEAN_CARGO])
            with redirect_stdout(io.StringIO()):
                code = cid.main([path, "--as-of", "not-a-date"])
        self.assertEqual(code, 2)

    def test_main_missing_file_exits_2(self):
        with redirect_stdout(io.StringIO()):
            code = cid.main(["/nonexistent/certs.csv"])
        self.assertEqual(code, 2)

    def test_main_bad_min_liability_exits_2(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_csv(directory, [CLEAN_ROW, CLEAN_CARGO])
            with self.assertRaises(SystemExit) as caught:
                cid.main([path, "--min-liability", "abc"])
        self.assertEqual(caught.exception.code, 2)


class TestExampleFiles(unittest.TestCase):
    """The shipped example files, with the README numbers."""

    @property
    def examples(self):
        return os.path.join(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))), "examples")

    def test_sample_counts(self):
        path = os.path.join(self.examples, "sample.csv")
        certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(certificates, AS_OF))
        summary = cid.summarize(certificates, findings)
        self.assertEqual(summary["certificates"], 40)
        self.assertEqual(summary["findings"], 32)
        self.assertEqual(summary["errors"], 24)
        self.assertEqual(summary["warnings"], 8)
        self.assertEqual(summary["expired"], 3)
        self.assertEqual(summary["expiring_soon"], 4)
        self.assertEqual(summary["below_minimum"], 3)
        self.assertEqual(summary["missing_cargo"], 5)
        self.assertEqual(summary["duplicate_certificates"], 1)
        self.assertEqual(summary["cancelled"], 1)
        self.assertEqual(len(summary["per_carrier"]), 21)

    def test_sample_check_exits_1(self):
        path = os.path.join(self.examples, "sample.csv")
        with redirect_stdout(io.StringIO()):
            code = cid.main([path, "--as-of", "2026-11-30",
                             "--check"])
        self.assertEqual(code, 1)

    def test_clean_passes_at_default_now(self):
        path = os.path.join(self.examples, "clean.csv")
        with redirect_stdout(io.StringIO()):
            code = cid.main([path, "--check"])
        self.assertEqual(code, 0)

    def test_warnings_only_passes_check_fails_strict_at_now(self):
        path = os.path.join(self.examples, "warnings-only.csv")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cid.main([path, "--check"]), 0)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(
                cid.main([path, "--check", "--strict"]), 1)

    def test_sample_min_liability_1m(self):
        path = os.path.join(self.examples, "sample.csv")
        certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(
            certificates, AS_OF, min_liability=Decimal("1000000")))
        summary = cid.summarize(certificates, findings)
        self.assertEqual(summary["findings"], 35)
        self.assertEqual(summary["errors"], 27)
        self.assertEqual(summary["below_minimum"], 6)

    def test_sample_min_cargo_250k(self):
        path = os.path.join(self.examples, "sample.csv")
        certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(
            certificates, AS_OF, min_cargo=Decimal("250000")))
        summary = cid.summarize(certificates, findings)
        self.assertEqual(summary["findings"], 44)
        self.assertEqual(summary["errors"], 36)
        self.assertEqual(summary["below_minimum"], 15)

    def test_sample_expiry_days_60(self):
        path = os.path.join(self.examples, "sample.csv")
        certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(certificates, AS_OF,
                                  expiry_days=60))
        summary = cid.summarize(certificates, findings)
        self.assertEqual(summary["findings"], 34)
        self.assertEqual(summary["errors"], 24)
        self.assertEqual(summary["warnings"], 10)
        self.assertEqual(summary["expiring_soon"], 6)

    def test_sample_hazmat_flag(self):
        path = os.path.join(self.examples, "sample.csv")
        certificates, findings = cid.parse_csv(path, AS_OF)
        findings.extend(cid.audit(certificates, AS_OF, hazmat=True))
        summary = cid.summarize(certificates, findings)
        self.assertEqual(summary["findings"], 35)
        self.assertEqual(summary["errors"], 27)
        self.assertEqual(summary["below_minimum"], 6)

def test_carrier_filter_and_case_insensitive_match(self):
        import json
        path = os.path.join(self.examples, "sample.csv")
        buf = io.StringIO()
        with redirect_stdout(buf): cid.main([path, "--as-of", "2026-11-30", "--carrier", "Blue Ridge Freight", "--json"])
        data = json.loads(buf.getvalue())
        self.assertEqual((data["summary"]["certificates"], data["summary"]["findings"], data["summary"]["errors"]), (3, 1, 1))
        self.assertEqual(data["findings"][0]["code"], "duplicate-certificate")
        self.assertIn("C-118", json.dumps(data["findings"][0]))
        buf2 = io.StringIO()
        with redirect_stdout(buf2): cid.main([path, "--as-of", "2026-11-30", "--carrier", "blue ridge freight", "--json"])
        self.assertEqual(json.loads(buf2.getvalue()), data)          

if __name__ == "__main__":
    unittest.main()
