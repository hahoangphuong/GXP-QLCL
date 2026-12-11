"""V204 original VBA/source discovery never proves import execution or approval."""
import tempfile
from pathlib import Path
import unittest
from zipfile import ZipFile
from tools.discover_original_legacy_vba_v204 import (
    decode_vba,inspect_vba,scan,gate
)

SAMPLE=b"""VERSION 5.00\nPrivate Sub SetDataControl()\n edDKKetqua = DataKTCl(12)\n edKTKetqua = DataKTCl(17)\n edDanhgiaCuoi = DataKTCl(28)\nEnd Sub\n"""

class V204Tests(unittest.TestCase):
    def test_three_control_names_present_but_mapping_unproven(self):
        r=inspect_vba(SAMPLE,"MainForm.frm")
        self.assertTrue(r["control_presence_proven"])
        self.assertFalse(r["column_12_17_28_bindings_proven"])
        self.assertFalse(r["source_version_at_import_proven"])
        self.assertFalse(r["business_owner_approved"])
        self.assertEqual(len(r["controls_present"]),3)
    def test_one_control_missing_fails_closed(self):
        r=inspect_vba(b"edDKKetqua = DataKTCl(12)","test.frm")
        self.assertFalse(r["control_presence_proven"])
    def test_substring_not_control(self):
        r=inspect_vba(b"myedDKKetquaSuffix = 12","test.bas")
        self.assertEqual(r["controls_present"],[])
    def test_invalid_utf8_latin1_still_parses_names(self):
        r=inspect_vba(b"edDKKetqua = 12\xff","test.bas")
        self.assertEqual(r["controls_present"],["edDKKetqua"])
    def test_empty_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);f=root/"empty.zip"
            with ZipFile(f,"w") as z:z.writestr("readme.txt", "none")
            r=scan([root])
            self.assertEqual(r["candidate_files"],1)
            self.assertEqual(r["vba_sources_parsed"],0)
    def test_vba_inside_zip_not_marked_approved(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);f=root/"forms.zip"
            with ZipFile(f,"w") as z:z.writestr("MainForm.frm",SAMPLE)
            r=scan([root])
            self.assertEqual(r["vba_sources_parsed"],1)
            self.assertFalse(r["original_vba_version_attested"])
            self.assertFalse(r["source_to_column_binding_independently_proven"])
            self.assertEqual(len(r["private_candidates"][0]["vba_members"]),1)
    def test_vba_direct_hashed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"MainForm.frm").write_bytes(SAMPLE)
            r=scan([root])
            self.assertEqual(r["candidate_files"],1)
            self.assertEqual(r["vba_sources_parsed"],1)
            self.assertEqual(r["control_source_counts"]["edKTKetqua"],1)
    def test_non_sources_not_parsed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"other.txt").write_text("edKTKetqua")
            r=scan([root]);self.assertEqual(r["candidate_files"],0)
    def test_binary_workbook_fingerprint_not_assumed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"source.xlsm").write_bytes(b"fake\x00binary")
            r=scan([root])
            self.assertEqual(r["candidate_files"],1)
            self.assertEqual(r["vba_sources_parsed"],0)
            self.assertFalse(r["source_workbook_version_at_import_attested"])
    def test_symlink_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"original.frm").write_bytes(SAMPLE)
            (root/"link.frm").symlink_to(root/"original.frm")
            r=scan([root]);self.assertEqual(r["candidate_files"],1)
    def test_root_is_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"real").mkdir()
            (root/"link").symlink_to(root/"real")
            with self.assertRaisesRegex(RuntimeError,"V204_ROOT"):
                scan([root/"link"])
    def test_root_count_guard(self):
        with self.assertRaisesRegex(RuntimeError,"V204_ROOT_COUNT"):
            scan([])
    def test_member_size_guard(self):
        with self.assertRaisesRegex(RuntimeError,"V204_VBA_TOO_LARGE"):
            inspect_vba(b"a"*(4*1024*1024+1),"big.frm")
    def test_no_owner_receipt_in_empty_folder(self):
        with tempfile.TemporaryDirectory() as d:
            r=scan([Path(d)])
            self.assertFalse(r["business_owner_approved"])
            self.assertEqual(r["database_writes"],0)
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V204_TEST"):
            gate(False,"TEST")

if __name__=="__main__":unittest.main()
