"""V175 in-memory live-row drift tests; no PostgreSQL connection required."""
from __future__ import annotations
import unittest
from copy import deepcopy

from test_qualify_db_ktra_two_owners_v174 import data
from tools.qualify_db_ktra_two_owners_v174 import combine
from tools.qualify_db_ktra_grade_owner_v173 import digest
from tools.qualify_db_ktra_live_v175 import verify_live


def fixture():
    src, grade, assess = data()
    joint = combine(src, grade, assess)
    outcome_manifest = {r["legacy_inspection_id"]: r for r in grade["records"]}
    protected = {r["legacy_inspection_id"]: r for r in assess["records"]}
    live = []
    baseline = []
    for key in range(1, 1497):
        source = src["db.ktra"][key - 1]
        g = outcome_manifest.get(key)
        a = protected.get(key)
        old_outcome = (
            g["expected_old_outcome"] if g is not None
            else a["outcome_current_value"] if a is not None
            else None
        )
        old_assessment = None if a is not None or key <= 319 else "-"
        row = {
            "legacy_inspection_id": key, "case_id": str(key),
            "legacy_site_id": key, "assessment_id": "assessment-" + str(key),
            "assessment_version": 2, "assessment_result": old_assessment,
            "outcome_id": str(key), "outcome_version": 2,
            "outcome_result": old_outcome,
            "final_evaluation": source["ĐÁNH GIÁ CUỐI"],
        }
        live.append(row)
        baseline.append({
            "legacy_inspection_id": key, "case_id": str(key),
            "legacy_site_id": key, "assessment_id": row["assessment_id"],
            "assessment_version": 2, "outcome_id": str(key),
            "outcome_version": 2,
            "current_outcome_sha256": digest(old_outcome),
            "final_evaluation_sha256": digest(row["final_evaluation"]),
        })
    previous = {
        "schema": "gxp-v169b-live-grade-preflight/read-only/v1",
        "database": "gxp_legacy_rehearsal", "revision": "20261125_0034",
        "database_writes": 0, "historical_writes_authorized": False,
        "records": baseline,
    }
    return live, src, previous, grade, assess, joint


class LiveFences(unittest.TestCase):
    def test_full_population(self):
        report = verify_live(*fixture())
        self.assertEqual(report["live_case_count"], 1496)
        self.assertEqual(report["review_fields"], 1958)
        self.assertTrue(report["revalidated_in_readonly_snapshot"])
        self.assertFalse(report["historical_writes_authorized"])

    def test_rejects_missing_case(self):
        f = list(fixture())
        f[0] = f[0][:-1]
        with self.assertRaisesRegex(ValueError, "LIVE_COUNT"):
            verify_live(*f)

    def test_rejects_changed_owner(self):
        f = list(fixture())
        f[0][0]["case_id"] = "changed"
        with self.assertRaisesRegex(ValueError, "OWNER_VERSION_DRIFT"):
            verify_live(*f)

    def test_rejects_changed_version(self):
        f = list(fixture())
        f[0][300]["outcome_version"] = 4
        with self.assertRaisesRegex(ValueError, "OWNER_VERSION_DRIFT"):
            verify_live(*f)

    def test_rejects_protected_assessment_write(self):
        f = list(fixture())
        f[0][639]["assessment_result"] = "Đạt"
        with self.assertRaisesRegex(ValueError, "PROTECTED_ASSESSMENT_DRIFT"):
            verify_live(*f)

    def test_rejects_outcome_modification(self):
        f = list(fixture())
        f[0][0]["outcome_result"] = "Không đạt"
        with self.assertRaisesRegex(ValueError, "VALUE_DRIFT"):
            verify_live(*f)

    def test_rejects_final_evaluation_change(self):
        f = list(fixture())
        f[0][0]["final_evaluation"] = "B"
        with self.assertRaisesRegex(ValueError, "VALUE_DRIFT"):
            verify_live(*f)

    def test_rejects_unreviewed_case_change(self):
        f = list(fixture())
        f[0][1495]["assessment_result"] = "Đạt"
        with self.assertRaisesRegex(ValueError, "CONTROL_ASSESSMENT_DRIFT"):
            verify_live(*f)

    def test_rejects_control_marker_replacement(self):
        f = list(fixture())
        f[0][319]["assessment_result"] = "???"
        with self.assertRaisesRegex(ValueError, "CONTROL_STORAGE_DRIFT"):
            verify_live(*f)

    def test_rejects_control_null_replacement(self):
        f = list(fixture())
        f[0][0]["assessment_result"] = "-"
        with self.assertRaisesRegex(ValueError, "LIVE_COHORT_DRIFT"):
            verify_live(*f)

    def test_rejects_control_dash_whitespace(self):
        f = list(fixture())
        f[0][319]["assessment_result"] = " "
        with self.assertRaisesRegex(ValueError, "CONTROL_STORAGE_DRIFT"):
            verify_live(*f)

    def test_rejects_wrong_v174_evidence(self):
        f = list(fixture())
        f[5]["field_approvals"] = 1
        with self.assertRaisesRegex(ValueError, "V174_CONTENT_DRIFT"):
            verify_live(*f)


if __name__ == "__main__":
    unittest.main()
