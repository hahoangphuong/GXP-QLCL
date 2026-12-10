"""V181 nonstandard grade source-context tests, no database, no private data."""
from __future__ import annotations
import unittest

from tools.investigate_db_ktra_nonstandard_v181 import (
    EXPECTED, investigate, group,
)
from tools.qualify_db_ktra_grade_owner_v173 import digest


def fixture():
    values = []
    for value, count in EXPECTED.items():
        values.extend([value] * count)
    values.append("Unclassified synthetic value")
    assert len(values) == 442
    records, source = [], {}
    for i, value in enumerate(values, 1):
        kind = group(value, "Unclassified synthetic value")
        source[i] = {
            "ID": str(i),
            "Đ. giá": value,
            "Kết quả": "Đạt",
            "ĐÁNH GIÁ CUỐI": "B",
            "Mã hồ sơ": f"{i}/TEST",
            "B. bản": "123/BB",
            "Other synthetic field": value if kind != "RESULT_LITERAL_REVIEW" else "",
        }
        records.append({
            "legacy_inspection_id": i,
            "case_id": str(i),
            "field": "InspectionOutcome.outcome_result",
            "source_column": "Đ. giá",
            "source_normalized_value": value,
            "source_value_sha256": digest(value),
            "current_value_at_evidence_snapshot": None,
            "current_value_sha256": digest(None),
            "owner_id": f"outcome-{i}",
            "owner_row_version_at_snapshot": 3,
            "write_authorized": False,
            "approved": False,
            "review_decision": None,
        })
    return records, source


class V181SourceContextTests(unittest.TestCase):
    def test_all_442_and_fifteen_selected(self):
        r = investigate(*fixture())
        self.assertEqual((r["count_nonstandard"], r["distinct_values"]), (442, 11))
        self.assertEqual(
            (r["result_literal_review_count"], r["remediation_context_review_count"],
             r["unresolved_anomaly_count"]), (427, 12, 3)
        )
        self.assertEqual(len(r["private_selected_records"]), 15)
        self.assertTrue(all(x["requires_human_adjudication"] for x in r["private_selected_records"]))
        self.assertTrue(all(not x["write_authorized"] for x in r["private_selected_records"]))

    def test_other_exact_field_evidence_not_claimed_as_proof(self):
        r = investigate(*fixture())
        self.assertTrue(all(
            "Other synthetic field" in x["other_exact_matching_source_columns"]
            for x in r["private_selected_records"]
        ))
        self.assertFalse(r["result_literal_preservation"]["mapping_to_A_D_authorized"])

    def test_rejects_missing_source(self):
        rows, source = fixture()
        source.pop(1)
        with self.assertRaisesRegex(ValueError, "SOURCE_IDENTITY"):
            investigate(rows, source)

    def test_rejects_source_mutation(self):
        rows, source = fixture()
        source[1]["Đ. giá"] = "B"
        with self.assertRaisesRegex(ValueError, "SOURCE_OWNER_INTEGRITY"):
            investigate(rows, source)

    def test_rejects_approval(self):
        rows, source = fixture()
        rows[0]["write_authorized"] = True
        with self.assertRaisesRegex(ValueError, "SOURCE_OWNER_INTEGRITY"):
            investigate(rows, source)

    def test_rejects_source_hash_mutation(self):
        rows, source = fixture()
        rows[0]["source_value_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "SOURCE_OWNER_INTEGRITY"):
            investigate(rows, source)

    def test_rejects_wrong_count(self):
        rows, source = fixture()
        rows.pop()
        with self.assertRaisesRegex(ValueError, "INPUT_COUNT"):
            investigate(rows, source)

    def test_rejects_unknown_value_shift(self):
        rows, source = fixture()
        rows[-1]["source_normalized_value"] = "Đạt"
        with self.assertRaisesRegex(ValueError, "DISTINCT_SOURCE_VALUES|KNOWN_VALUE_COUNTS"):
            investigate(rows, source)

    def test_rejects_duplicate_id(self):
        rows, source = fixture()
        rows[-1]["legacy_inspection_id"] = 1
        with self.assertRaisesRegex(ValueError, "SOURCE_IDENTITY"):
            investigate(rows, source)

    def test_anomaly_values_are_not_auto_normalized(self):
        r = investigate(*fixture())
        self.assertEqual(r["automatic_assignment_count"], 0)
        self.assertEqual(r["human_field_approvals"], 0)
        self.assertFalse(r["historical_writes_authorized"])


if __name__ == "__main__":
    unittest.main()
