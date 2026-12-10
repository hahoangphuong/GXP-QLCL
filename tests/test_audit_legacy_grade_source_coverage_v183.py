"""V183 source-coverage tests. Synthetic 1,533-row source, no database."""
from __future__ import annotations

from copy import deepcopy
import unittest
from tools.audit_legacy_grade_source_coverage_v183 import audit, categorize


def fixture():
    ids = [i for i in range(1, 1534) if i not in (507, 1387)]
    canonical = set(ids[:752])
    empty = set(ids[752:978])
    literals = ids[978:]
    assert len(literals) == 553
    reviewed_literals = set(literals[:440])
    data = {"db.ktra": []}
    fields = []
    for key in range(1, 1534):
        if key == 507:
            grade = "c"
        elif key == 1387:
            grade = "2"
        elif key in canonical:
            grade = "A"
        elif key in empty:
            grade = ""
        elif key in reviewed_literals:
            grade = "Đạt"
        else:
            grade = "-"
        data["db.ktra"].append({
            "ID": str(key),
            "Kết quả": "Đạt",
            "Đ. giá": grade,
            "ĐÁNH GIÁ CUỐI": "",
        })
        if key in canonical or key in reviewed_literals or key in (507, 1387):
            simple = key in canonical
            fields.append({
                "legacy_inspection_id": key,
                "field": "InspectionOutcome.outcome_result",
                "source_normalized_value": grade,
                "source_is_simple_grade_code": simple,
                "approved": False,
                "write_authorized": False,
                "review_decision": None,
            })
    assert len(fields) == 1194
    packet = {
        "schema": "gxp-v178-confidential-human-evidence/no-write/v1",
        "total_field_rows": 1958,
        "unique_cases": 1403,
        "human_field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
        "fields": fields + [
            {"field": "CaseAssessment.assessment_result"} for _ in range(764)
        ],
    }
    return data, packet


class V183SourceCoverageTests(unittest.TestCase):
    def test_complete_overlap_and_113_residual(self):
        report = audit(*fixture())
        self.assertEqual(report["not_in_v178_review_preserve_literal_113"], 113)
        self.assertEqual(report["reviewed_nonstandard_442"], 442)
        self.assertEqual(report["residual_safe_distribution"], {"-": 113, "[REDACTED_OTHER]": 0})
        self.assertEqual(report["groups"], {
            "ALREADY_CANONICAL": 752, "CANONICALIZED": 2,
            "EMPTY": 226, "PRESERVE_LITERAL": 553,
        })
        self.assertEqual(report["changed_id_normalized"], [
            {"legacy_inspection_id": 507, "normalized": "C"},
            {"legacy_inspection_id": 1387, "normalized": "B"},
        ])

    def test_explicit_sentinel_is_preserved_not_empty(self):
        self.assertEqual(categorize("-"), ("PRESERVE_LITERAL", "-"))
        self.assertEqual(categorize("???"), ("PRESERVE_LITERAL", "???"))
        self.assertEqual(categorize(None), ("EMPTY", None))
        self.assertEqual(categorize(""), ("EMPTY", None))

    def test_covered_values_preserve_exact_free_text(self):
        self.assertEqual(categorize("Khắc phục (Mức độ 2)"),
                         ("PRESERVE_LITERAL", "Khắc phục (Mức độ 2)"))

    def test_boolean_and_unexpected_type_fails(self):
        with self.assertRaises(TypeError):
            categorize(True)

    def test_all_unsupported_raw_types_fail_before_stringification(self):
        for value in (False, 1.0, 2.0, [], {}, (), set()):
            with self.subTest(value=repr(value)):
                with self.assertRaises(TypeError):
                    categorize(value)

    def test_raw_integer_grades_remain_supported(self):
        self.assertEqual(categorize(1), ("CANONICALIZED", "A"))
        self.assertEqual(categorize(2), ("CANONICALIZED", "B"))
        self.assertEqual(categorize(3), ("CANONICALIZED", "C"))
        self.assertEqual(categorize(4), ("CANONICALIZED", "D"))

    def test_rejects_wrong_source_token_in_manifest(self):
        s, p = fixture()
        p["fields"][0]["source_normalized_value"] = "X"
        # First is canonical and thus not compared against review text; alter
        # the first nonstandard item instead.
        nonstandard = next(r for r in p["fields"]
                           if r.get("source_is_simple_grade_code") is False)
        nonstandard["source_normalized_value"] = "bad"
        with self.assertRaisesRegex(ValueError, "REVIEW_SOURCE_DRIFT"):
            audit(s, p)

    def test_rejects_unapproved_write(self):
        s, p = fixture()
        nonstandard = next(r for r in p["fields"]
                           if r.get("source_is_simple_grade_code") is False)
        nonstandard["write_authorized"] = True
        with self.assertRaisesRegex(ValueError, "REVIEW_OWNER"):
            audit(s, p)

    def test_rejects_changed_nonstandard_category(self):
        s, p = fixture()
        p["fields"][0]["source_is_simple_grade_code"] = False
        with self.assertRaisesRegex(ValueError, "REVIEW_SOURCE_DRIFT|REVIEW_COUNTS|NONSTANDARD_CROSS_GROUP"):
            audit(s, p)

    def test_rejects_deleted_record(self):
        s, p = fixture()
        s["db.ktra"].pop()
        with self.assertRaisesRegex(ValueError, "SOURCE_COUNT"):
            audit(s, p)


if __name__ == "__main__":
    unittest.main()
