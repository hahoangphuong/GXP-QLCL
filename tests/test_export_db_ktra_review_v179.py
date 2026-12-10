"""V179 operator review export tests; source-only, no database."""
from __future__ import annotations
import csv
import io
import unittest
from test_build_db_ktra_human_evidence_v178 import fixture
from tools.build_db_ktra_human_evidence_v178 import make_packet
from tools.export_db_ktra_review_v179 import review_export, safe_csv, HEADER


def packet():
    return make_packet(*fixture())


class V179ReviewExportTests(unittest.TestCase):
    def test_all_rows_and_no_approval_fields(self):
        raw, md, summary = review_export(packet())
        reader = csv.DictReader(io.StringIO(raw.removeprefix("\ufeff")))
        rows = list(reader)
        self.assertEqual(len(rows), 1958)
        self.assertEqual(tuple(reader.fieldnames), tuple(HEADER))
        self.assertNotIn("approval_reference", reader.fieldnames)
        self.assertNotIn("reviewer_decision", reader.fieldnames)
        self.assertEqual(summary["field_reviews"], 1958)
        self.assertEqual(summary["unique_cases"], 1403)
        self.assertFalse(summary["historical_writes_authorized"])
        self.assertIn("KHÔNG có quyền ghi", md)

    def test_counts_and_grade_shape(self):
        _, _, summary = review_export(packet())
        self.assertEqual(summary["counts"], {
            "HISTORICAL_BATCH4_CLEANUP_REVIEW": 764,
            "REPLACE_EXISTING_PROTECTED_REVIEW": 555,
            "SENTINEL_REVIEW": 403,
            "SQL_NULL_REVIEW": 236,
        })
        self.assertEqual(sum(summary["grade_source_shapes"].values()), 1194)

    def test_csv_formula_injection_escape(self):
        for s in ("=1+1", "+cmd", "-2+3", "@SUM(A1)", "  =SUM(A1:A2)", "\t=cmd", "\n+calc"):
            self.assertTrue(safe_csv(s).startswith("'"))
        self.assertEqual(safe_csv("Đạt"), "Đạt")

    def test_distinguish_null_from_literal_dash(self):
        self.assertEqual(safe_csv(None), "(SQL NULL)")
        self.assertEqual(safe_csv("-"), "'-")
        self.assertEqual(safe_csv(""), "(empty string)")

    def test_rejects_forged_approval(self):
        doc = packet()
        doc["fields"][0]["approved"] = True
        with self.assertRaisesRegex(ValueError, "SOURCE_OWNER_DENY"):
            review_export(doc)

    def test_rejects_changed_source_hash(self):
        doc = packet()
        doc["fields"][0]["source_value_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "EVIDENCE_VALUE_SHA"):
            review_export(doc)

    def test_rejects_duplicate_review_key(self):
        doc = packet()
        doc["fields"][1] = dict(doc["fields"][0])
        with self.assertRaisesRegex(ValueError, "ITEM_KEY"):
            review_export(doc)

    def test_rejects_wrong_owner(self):
        doc = packet()
        doc["fields"][0]["source_column"] = "ĐÁNH GIÁ CUỐI"
        with self.assertRaisesRegex(ValueError, "SOURCE_OWNER_DENY"):
            review_export(doc)

    def test_rejects_wrong_old_sentinel(self):
        doc = packet()
        row = next(r for r in doc["fields"] if r["review_category"] == "SENTINEL_REVIEW")
        row["current_value_at_evidence_snapshot"] = None
        from tools.qualify_db_ktra_grade_owner_v173 import digest
        row["current_value_sha256"] = digest(None)
        with self.assertRaisesRegex(ValueError, "SENTINEL_OLD_VALUE"):
            review_export(doc)


if __name__ == "__main__":
    unittest.main()
