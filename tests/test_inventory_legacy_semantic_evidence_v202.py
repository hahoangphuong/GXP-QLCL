"""V202 evidence classification: no raw text can create an authorization."""
import unittest
from tools.inventory_legacy_semantic_evidence_v202 import inspect,category,gate

class V202Tests(unittest.TestCase):
    def test_all_three_legacy_fields(self):
        files={"forms/inspection.bas":"Kết quả = a\nĐ. giá = b\nĐÁNH GIÁ CUỐI = c\n".encode()}
        x=inspect(list(files),files.get)
        self.assertEqual(x["matching_lines"],3)
        self.assertEqual(x["files_matching"],1)
        self.assertTrue(all(not h["business_approved"] for h in x["hits"]))
        self.assertEqual(x["hits"][0]["line"],1)
    def test_design_is_not_runtime(self):
        self.assertEqual(category("artifacts/legacy_audit/db_ktra_domain_contract_v1.json"),
                         "DESIGN_ONLY_DOCUMENT")
    def test_importer_is_not_source_form(self):
        self.assertEqual(category("backend/app/domain/phase2_import.py"),"IMPORTER_CODE")
    def test_utf8_nonlegacy(self):
        files={"evidence/note.md":"Kết quả của hồ sơ\n".encode()}
        self.assertEqual(inspect(list(files),files.get)["matching_lines"],1)
    def test_no_false_case_without_terms(self):
        files={"docs/note.md":b"ordinary text\n"}
        self.assertEqual(inspect(list(files),files.get)["matching_lines"],0)
    def test_binary_does_not_become_text(self):
        files={"notes/example.md":b"Ket\x00qua"}
        self.assertEqual(inspect(list(files),files.get)["skipped"]["BINARY"],1)
    def test_non_utf8_skipped(self):
        files={"notes/example.md":b"\xff\xfe"}
        self.assertEqual(inspect(list(files),files.get)["skipped"]["NOT_UTF8"],1)
    def test_missing_git_blob_skipped(self):
        x=inspect(["docs/unknown.md"],lambda _:None)
        self.assertEqual(x["skipped"]["MISSING_GIT_BLOB"],1)
    def test_executable_mapping_no_authority(self):
        files={"backend/file.py":b'outcome_result = row.get("assessment_result")'}
        x=inspect(list(files),files.get)
        self.assertEqual(x["matching_lines"],1)
        self.assertFalse(x["hits"][0]["source_field_owner_verified"])
    def test_unsupported_extension_skipped(self):
        files={"book.xlsx":b"\xff"}
        self.assertEqual(inspect(list(files),files.get)["skipped"]["UNSUPPORTED_SUFFIX"],1)
    def test_line_number_proof(self):
        files={"spec/notes.md":b"first\nsecond\nassessment_result\n"}
        self.assertEqual(inspect(list(files),files.get)["hits"][0]["line"],3)
    def test_cap_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V202_FILE_LIMIT"):
            inspect(["x.md"]*25001,lambda _:b"")
    def test_gate(self):
        with self.assertRaisesRegex(RuntimeError,"V202_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
