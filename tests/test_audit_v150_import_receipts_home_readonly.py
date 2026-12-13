import json
from pathlib import Path
import tempfile
import unittest
from tools.audit_v150_import_receipts_home_readonly import inspect_report,summarize,in_home

class V150Tests(unittest.TestCase):
    def test_home_receipts_aggregate_and_secret_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td)
            loc=home/"project"/"artifacts"/"legacy-production"/"20260909T093000Z"
            loc.mkdir(parents=True)
            (loc/"report.json").write_text(json.dumps({
                "started_at_utc":"2026-09-09T09:30:00Z","import_mode":"rehearsal",
                "target_database":"gxp_legacy_rehearsal","deployment_git_sha":"a"*40,
                "snapshot_sha256":"b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296",
                "validation_status":"pass","database_url":"SECRET_DO_NOT_PRINT"}))
            r=summarize(home,configured_root=home/"project"/"artifacts",home=home)
            self.assertEqual(r["reports_parsed"],1)
            self.assertEqual(r["september_09_flags"]["REHEARSAL_TARGET_MODE"],1)
            self.assertEqual(r["september_09_flags"]["COMMIT_SHA_RECORDED"],1)
            self.assertNotIn("SECRET",json.dumps(r))
            self.assertFalse(r["historic_import_execution_proven"])
            self.assertEqual(r["database_writes"],0)

    def test_symlink_skip_denied_config_outside(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td)/"gxp"
            home.mkdir()
            private=home/".ssh"/"legacy-production"/"20260909"
            private.mkdir(parents=True)
            (private/"report.json").write_text("{}")
            (home/"link").symlink_to(private,target_is_directory=True)
            r=summarize(home,configured_root=Path("/etc"),home=home)
            self.assertEqual(r["reports_parsed"],0)
            self.assertFalse(r["configured_artifacts_root_under_home"])
            self.assertFalse(in_home(Path("/etc"),home))

    def test_bad_report_no_leak(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"report.json"
            f.write_text("SECRET_NOT_JSON")
            with self.assertRaises(ValueError):
                inspect_report(f)

    def test_no_report_not_negative_execution_proof(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td)
            r=summarize(home,home=home)
            self.assertEqual(r["reports_parsed"],0)
            self.assertFalse(r["source_at_import_proven"])
            self.assertFalse(r["historic_import_execution_proven"])
if __name__=="__main__":
    unittest.main()
