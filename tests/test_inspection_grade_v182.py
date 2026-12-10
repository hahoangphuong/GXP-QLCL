"""V182 standalone grade normalization regression; stdlib unittest."""
from __future__ import annotations
import ast
from pathlib import Path
import unittest

from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade as normalize


class V182GradeTests(unittest.TestCase):
    def test_numeric_one_to_four(self):
        self.assertEqual({v: normalize(v) for v in "1234"}, {
            "1": "A", "2": "B", "3": "C", "4": "D",
        })

    def test_letter_grade_case_and_padding(self):
        for upper in "ABCD":
            self.assertEqual(normalize(upper), upper)
            self.assertEqual(normalize(upper.lower()), upper)
            self.assertEqual(normalize(" " + upper.lower() + " "), upper)

    def test_numeric_python_int(self):
        self.assertEqual([normalize(n) for n in (1,2,3,4)], ["A","B","C","D"])

    def test_source_free_text_unchanged(self):
        for text in (
            "Đạt", "Kh. Đạt", "Kh. đạt",
            "Kh. Đạt (Chờ báo cáo khắc phục)",
            "Khắc phục", "khắc phục",
            "Khắc phục (Mức độ 2)", "Báo cáo khắc phục",
            "Nguyễn Đức Toàn", "A-B", "Loại C", "2/BB", "C.", "0", "5",
        ):
            self.assertEqual(normalize(text), text)

    def test_preserve_punctuation_and_noncode_whitespace(self):
        self.assertEqual(normalize("  Khắc phục (Mức độ 2)  "), "  Khắc phục (Mức độ 2)  ")

    def test_null_and_blank_preserved(self):
        self.assertIsNone(normalize(None))
        self.assertEqual(normalize(""), "")
        self.assertEqual(normalize(" - "), " - ")

    def test_invalid_input_types_rejected(self):
        for item in (True, False, 1.0, {}, []):
            with self.assertRaises(TypeError):
                normalize(item)

    def test_id_507_and_1387_grade_mapping(self):
        self.assertEqual(normalize("c"), "C")
        self.assertEqual(normalize("2"), "B")

    def test_only_outcome_owner_changed_in_importer(self):
        p = Path(__file__).resolve().parents[1] / "backend/app/domain/phase2_import.py"
        source = p.read_text(encoding="utf-8")
        tree = ast.parse(source)
        calls = [
            x for x in ast.walk(tree)
            if isinstance(x, ast.Call)
            and isinstance(x.func, ast.Name)
            and x.func.id == "normalize_legacy_inspection_grade"
        ]
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertEqual(len(call.args), 1)
            a = call.args[0]
            self.assertIsInstance(a, ast.Call)
            self.assertIsInstance(a.func, ast.Attribute)
            self.assertEqual(a.func.attr, "get")
            self.assertIsInstance(a.func.value, ast.Name)
            self.assertEqual(a.func.value.id, "row")
            self.assertEqual(a.args[0].value, "outcome_result")
        self.assertIn('"assessment_result": row.get("assessment_result") or None', source)

    def test_second_application_idempotent(self):
        for value in ("a", "c", "2", "4", "Đạt", "Khắc phục (Mức độ 2)"):
            self.assertEqual(normalize(normalize(value)), normalize(value))


if __name__ == "__main__":
    unittest.main()
