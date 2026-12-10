from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4
import json
import re

from sqlalchemy import String, delete, func, select
from sqlalchemy.orm import Session

from backend.app.db.enums import (
    AuditActorType,
    CaseState,
    ChangeRequestState,
    InspectionEventType,
    LegacyEntityType,
)
from backend.app.db.models.phase1 import (
    AuditEvent,
    Base as ModelsBase,
    BusinessEligibilityCertificate,
    BusinessEligibilityCertificateLink,
    BusinessEligibilityVersion,
    Case,
    CaseApplication,
    CaseAssessment,
    Certificate,
    CertificateScope,
    CertificateVersion,
    CaseEvaluationScope,
    CaseEvaluationScopeBlock,
    CaseEvaluationScopeSelection,
    CaseEvaluationScopeUnkeyedEntry,
    ChangeApproval,
    ChangeRequest,
    ChangeRequestDetail,
    Company,
    EvaluationScopeTaxonomyNode,
    EvaluationScopeTaxonomyVersion,
    InspectionEvent,
    InspectionOutcome,
    InspectionPeriodSegment,
    InspectionMinutesRecord,
    LegacyIdMap,
    MigrationAnomaly,
    Site,
)
from backend.app.domain.legacy_snapshot import read_core_sheet_rows
from backend.app.domain.evaluation_scope import parse_legacy_evaluation_scope, validate_taxonomy_integrity
from backend.app.domain.inspection_periods import InspectionPeriodSourceState, parse_legacy_inspection_periods
from backend.app.domain.inspection_minutes_source import parse_source_minutes
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

CONFIRMED_BLANKED_ROWS_PATH = Path(__file__).resolve().parents[3] / "artifacts" / "phase3q" / "confirmed_blanked_rows.json"
CONFIRMED_BLANKED_RESURRECTIONS_PATH = (
    Path(__file__).resolve().parents[3] / "artifacts" / "phase3q" / "confirmed_blanked_resurrections.json"
)
EVALUATION_SCOPE_TAXONOMY_PATH = Path(__file__).resolve().parents[3] / "artifacts" / "legacy_snapshot" / "evaluation_scope_taxonomy.json"


PRIMARY_TARGET_MAP = {
    "db.cty": Company,
    "db.cso": Site,
    "db.ktra": Case,
    "db.cc": Certificate,
    "db.dkkd": BusinessEligibilityCertificate,
    "db.Tdoi": ChangeRequest,
    "db.Tdoi2": ChangeRequestDetail,
}


FIELD_ALIASES = {
    "company_code_gmp": {"MÃƒÆ’ CTY GMP", "MÃƒÆ’Ã†â€™ CTY GMP", "MÃ CTY GMP"},
    "company_code_glp": {"MÃƒÆ’ CTY GLP", "MÃƒÆ’Ã†â€™ CTY GLP", "MÃ CTY GLP"},
    "company_code_gmpbb": {"MÃƒÆ’ CTY GMPbb", "MÃƒÆ’Ã†â€™ CTY GMPbb", "MÃ CTY GMPbb"},
    "company_name": {"TÃƒÅ N CÃƒâ€NG TY", "TÃƒÆ’Ã…Â N CÃƒÆ’Ã¢â‚¬ÂNG TY", "TÃŠN CÃ”NG TY", "TÊN CÔNG TY"},
    "company_short_name": {"TÃƒÅ N VIÃ¡ÂºÂ¾T TÃ¡ÂºÂ®T", "TÃƒÆ’Ã…Â N VIÃƒÂ¡Ã‚ÂºÃ‚Â¾T TÃƒÂ¡Ã‚ÂºÃ‚Â®T", "TÃŠN VIáº¾T Táº®T", "TÊN VIẾT TẮT"},
    "company_address": {"Ã„ÂÃ¡Â»Å A CHÃ¡Â»Ë† TRÃ¡Â»Â¤ SÃ¡Â»Å¾", "Ãƒâ€žÃ‚ÂÃƒÂ¡Ã‚Â»Ã…Â A CHÃƒÂ¡Ã‚Â»Ã‹â€  TRÃƒÂ¡Ã‚Â»Ã‚Â¤ SÃƒÂ¡Ã‚Â»Ã…Â¾", "Äá»ŠA CHá»ˆ TRá»¤ Sá»ž", "ĐỊA CHỈ TRỤ SỞ"},
    "company_inactive_flag": {"NGÃ¡Â»ÂªNG HOÃ¡ÂºÂ T Ã„ÂÃ¡Â»ËœNG", "NGÃƒÂ¡Ã‚Â»Ã‚ÂªNG HOÃƒÂ¡Ã‚ÂºÃ‚Â T Ãƒâ€žÃ‚ÂÃƒÂ¡Ã‚Â»Ã‹Å“NG", "NGƯNG HOẠT ĐỘNG"},
    "company_legacy_id_ref": {"ID Cty", "ID CTY"},
    "assigned_specialist_text": {"Chuyên viên phụ trách"},
    "site_code_gmp": {"MÃƒÆ’ CS GMP", "MÃƒÆ’Ã†â€™ CS GMP", "MÃ CS GMP"},
    "site_code_glp": {"MÃƒÆ’ CS GLP", "MÃƒÆ’Ã†â€™ CS GLP", "MÃ CS GLP"},
    "site_code_gmpbb": {"MÃƒÆ’ CS GMPbb", "MÃƒÆ’Ã†â€™ CS GMPbb", "MÃ CS GMPbb"},
    "site_name": {"TÃƒÅ N CÃ†Â  SÃ¡Â»Å¾", "TÃƒÆ’Ã…Â N CÃƒâ€ Ã‚Â  SÃƒÂ¡Ã‚Â»Ã…Â¾", "TÃŠN CÆ  Sá»ž", "TÊN CƠ SỞ"},
    "site_address": {"Ã„ÂÃ¡Â»Å A CHÃ¡Â»Ë† CÃ†Â  SÃ¡Â»Å¾", "Ãƒâ€žÃ‚ÂÃƒÂ¡Ã‚Â»Ã…Â A CHÃƒÂ¡Ã‚Â»Ã‹â€  CÃƒâ€ Ã‚Â  SÃƒÂ¡Ã‚Â»Ã…Â¾", "Äá»ŠA CHá»ˆ CÆ  Sá»ž", "ĐỊA CHỈ CƠ SỞ"},
    "province_name": {"TÃ¡Â»Ë†NH/TP", "TÃƒÂ¡Ã‚Â»Ã‹â€ NH/TP", "Tá»ˆNH/TP", "TỈNH/TP"},
    "site_legacy_id_ref": {"ID CÃ†Â  SÃ¡Â»Å¾", "ID CÃƒâ€ Ã‚Â  SÃƒÂ¡Ã‚Â»Ã…Â¾", "ID CÆ  Sá»ž", "ID CƠ SỞ"},
    "inspection_gxp_type": {"LOÃ¡ÂºÂ I KT", "LOÃƒÂ¡Ã‚ÂºÃ‚Â I KT", "LOẠI KT"},
    "evaluation_scope_raw": {"PHẠM VI KIỂM TRA"},
    "scope_code": {"MÃƒÆ’ DC", "MÃƒÆ’Ã†â€™ DC", "MÃ DC"},
    "applicable_standard": {"TIÃƒÅ U CHUÃ¡ÂºÂ¨N ÃƒÂP DÃ¡Â»Â¤NG", "TIÃƒÆ’Ã…Â U CHUÃƒÂ¡Ã‚ÂºÃ‚Â¨N ÃƒÆ’Ã‚ÂP DÃƒÂ¡Ã‚Â»Ã‚Â¤NG", "TIÃŠU CHUáº¨N ÃP Dá»¤NG", "TIÊU CHUẨN ÁP DỤNG"},
    "inspection_type": {"LOÃ¡ÂºÂ I KIÃ¡Â»â€šM TRA", "LOÃƒÂ¡Ã‚ÂºÃ‚Â I KIÃƒÂ¡Ã‚Â»Ã¢â‚¬Å¡M TRA", "LOáº I KIá»‚M TRA", "LOẠI KIỂM TRA"},
    "submitted_at": {"NgÃƒÂ y nÃ¡Â»â„¢p", "NgÃƒÆ’Ã‚Â y nÃƒÂ¡Ã‚Â»Ã¢â€žÂ¢p", "NgÃ y ná»™p", "Ngày nộp"},
    "dossier_code": {"MÃƒÂ£ hÃ¡Â»â€œ sÃ†Â¡", "MÃƒÆ’Ã‚Â£ hÃƒÂ¡Ã‚Â»Ã¢â‚¬Å“ sÃƒâ€ Ã‚Â¡", "MÃ£ há»“ sÆ¡", "Mã hồ sơ"},
    "assessed_at": {"NgÃƒÂ y thÃ¡ÂºÂ©m Ã„â€˜Ã¡Â»â€¹nh", "NgÃƒÆ’Ã‚Â y thÃƒÂ¡Ã‚ÂºÃ‚Â©m Ãƒâ€žÃ¢â‚¬ËœÃƒÂ¡Ã‚Â»Ã¢â‚¬Â¹nh", "NgÃ y tháº©m Ä‘á»‹nh", "Ngày thẩm định"},
    "assessor_name": {"NgÃ†Â°Ã¡Â»Âi thÃ¡ÂºÂ©m Ã„â€˜Ã¡Â»â€¹nh", "NgÃƒâ€ Ã‚Â°ÃƒÂ¡Ã‚Â»Ã‚Âi thÃƒÂ¡Ã‚ÂºÃ‚Â©m Ãƒâ€žÃ¢â‚¬ËœÃƒÂ¡Ã‚Â»Ã¢â‚¬Â¹nh", "NgÆ°á»i tháº©m Ä‘á»‹nh", "Người thẩm định"},
    "assessment_result": {"KÃ¡ÂºÂ¿t quÃ¡ÂºÂ£", "KÃƒÂ¡Ã‚ÂºÃ‚Â¿t quÃƒÂ¡Ã‚ÂºÃ‚Â£", "Káº¿t quáº£", "Kết quả"},
    "outcome_result": {"Đ. giá"},
    "inspected_at": {"NgÃƒÂ y K.tra", "NgÃƒÆ’Ã‚Â y K.tra", "NgÃ y K.tra", "Ngày K.tra"},
    "decision_reference": {"Q. Ã„â€˜Ã¡Â»â€¹nh", "Q. Ãƒâ€žÃ¢â‚¬ËœÃƒÂ¡Ã‚Â»Ã¢â‚¬Â¹nh", "Q. Ä‘á»‹nh", "Q. định"},
    "bbkt_reference": {"B. bÃ¡ÂºÂ£n", "B. bÃƒÂ¡Ã‚ÂºÃ‚Â£n", "B. báº£n", "B. bản"},
    "inspection_case_legacy_id_ref": {"ID Ã„ÂÃ¡Â»Â¢T KTRA", "ID Ãƒâ€žÃ‚ÂÃƒÂ¡Ã‚Â»Ã‚Â¢T KTRA", "ID Äá»¢T KTRA", "ID ĐỢT KTRA"},
    "certificate_type": {"LOÃ¡ÂºÂ I CC", "LOÃƒÂ¡Ã‚ÂºÃ‚Â I CC", "LOẠI CC"},
    "certificate_scope_text": {"PHẠM VI CHỨNG NHẬN"},
    "certificate_scope_short_text": {"VIẾT RÚT GỌN PHẠM VI"},
    "certificate_standard": {"TIÊU CHUẨN ÁP DỤNG"},
    "certificate_valid_until": {"THỜI HẠN HIỆU LỰC"},
    "certificate_number": {"Mã số CC"},
    "certificate_issue_date": {"Ngày cấp CC"},
    "certificate_expiry_date": {"Hết hạn CC"},
    "certificate_issuer": {"Cơ quan cấp chứng nhận"},
    "latest_flag": {"MÃ¡Â»Å¡I NHÃ¡ÂºÂ¤T", "MÃƒÂ¡Ã‚Â»Ã…Â¡I NHÃƒÂ¡Ã‚ÂºÃ‚Â¤T", "Má»šI NHáº¤T", "MỚI NHẤT"},
    "latest_legacy_id": {"ID MÃ¡Â»Å¡I NHÃ¡ÂºÂ¤T", "ID MÃƒÂ¡Ã‚Â»Ã…Â¡I NHÃƒÂ¡Ã‚ÂºÃ‚Â¤T", "ID Má»šI NHáº¤T", "ID MỚI NHẤT"},
    "foreign_investment_text": {"DOANH NGHIỆP NƯỚC NGOÀI"},
    "contact_information": {"LIÊN HỆ"},
    "facility_leader_name": {"NGƯỜI ĐỨNG ĐẦU CƠ SỞ"},
    "professional_responsible_person_name": {"NGÃ†Â¯Ã¡Â»Å’I CHÃ¡Â»Å U TRÃƒÂCH NHIÃ¡Â»â€ M CHUYÃƒÅ N MÃƒâ€N", "NGÃƒâ€ Ã‚Â¯ÃƒÂ¡Ã‚Â»Ã…â€™I CHÃƒÂ¡Ã‚Â»Ã…Â U TRÃƒÆ’Ã‚ÂCH NHIÃƒÂ¡Ã‚Â»Ã¢â‚¬Â M CHUYÃƒÆ’Ã…Â N MÃƒÆ’Ã¢â‚¬ÂN", "NGÆ¯á»ŒI CHá»ŠU TRÃCH NHIá»†M CHUYÃŠN MÃ”N", "NGƯỜI CHỊU TRÁCH NHIỆM CHUYÊN MÔN"},
    "quality_assurance_person_name": {"NGƯỜI PHỤ TRÁCH QA"},
    "inactive_status_text": {"NGỪNG HOẠT ĐỘNG"},
    "linked_certificate_ids": {"ID CC"},
    "business_eligibility_decision_reference": {"Số QĐ cấp"},
    "business_eligibility_issuance_sequence_text": {"LẦN CẤP"},
    "business_eligibility_issuance_history_text": {"LỊCH SỬ CẤP"},
    "business_eligibility_professional_license_number": {"CHỨNG CHỈ HÀNH NGHỀ"},
    "business_eligibility_professional_license_issued_on": {"NGÀY CẤP CCHN"},
    "business_eligibility_professional_license_issuer": {"NƠI CẤP CCHN"},
    "business_eligibility_responsible_license_issued_on": {"NGÀY CẤP CCHN - PTCM"},
    "business_eligibility_responsible_license_issuer": {"NƠI CẤP CCHN - PTCM"},
    "business_eligibility_business_activity_text": {"HOẠT ĐỘNG KINH DOANH"},
    "business_eligibility_professional_qualification_text": {"TRÌNH ĐỘ CHUYÊN MÔN"},
    "business_eligibility_handled_by_name": {"NGƯỜI XỬ LÝ"},
    "business_eligibility_application_dossier_reference": {"HỒ SƠ ĐỀ NGHỊ CẤP/ĐIỀU CHỈNH"},
    "change_scope_label": {"PHÃ¡ÂºÂ M VI", "PHÃƒÂ¡Ã‚ÂºÃ‚Â M VI", "PHáº M VI", "PHẠM VI"},
    "change_description": {"MÃƒâ€ TÃ¡ÂºÂ¢", "MÃƒÆ’Ã¢â‚¬Â TÃƒÂ¡Ã‚ÂºÃ‚Â¢", "MÃ” Táº¢", "MÔ TẢ"},
    "requester_name": {"Ã„ÂÃ†Â N VÃ¡Â»Å  Ã„ÂÃ¡Â»â‚¬ NGHÃ¡Â»Å ", "Ãƒâ€žÃ‚ÂÃƒâ€ Ã‚Â N VÃƒÂ¡Ã‚Â»Ã…Â  Ãƒâ€žÃ‚ÂÃƒÂ¡Ã‚Â»Ã¢â€šÂ¬ NGHÃƒÂ¡Ã‚Â»Ã…Â ", "ÄÆ N Vá»Š Äá»€ NGHá»Š", "ĐƠN VỊ ĐỀ NGHỊ"},
    "handled_on": {"NgÃƒÂ y xÃ¡Â»Â­ lÃƒÂ½", "NgÃƒÆ’Ã‚Â y xÃƒÂ¡Ã‚Â»Ã‚Â­ lÃƒÆ’Ã‚Â½", "NgÃ y xá»­ lÃ½", "Ngày xử lý"},
    "handled_by_name": {"NgÃ†Â°Ã¡Â»Âi xÃ¡Â»Â­ lÃƒÂ½", "NgÃƒâ€ Ã‚Â°ÃƒÂ¡Ã‚Â»Ã‚Âi xÃƒÂ¡Ã‚Â»Ã‚Â­ lÃƒÆ’Ã‚Â½", "NgÆ°á»i xá»­ lÃ½", "Người xử lý"},
    "effective_on": {"NgÃƒÂ y hiÃ¡Â»â€¡u lÃ¡Â»Â±c cÃ¡Â»Â§a TÃ„Â", "NgÃƒÆ’Ã‚Â y hiÃƒÂ¡Ã‚Â»Ã¢â‚¬Â¡u lÃƒÂ¡Ã‚Â»Ã‚Â±c cÃƒÂ¡Ã‚Â»Ã‚Â§a TÃƒâ€žÃ‚Â", "NgÃ y hiá»‡u lá»±c cá»§a TÄ", "Ngày hiệu lực của TĐ"},
    "approval_reference": {"CV chÃ¡ÂºÂ¥p nhÃ¡ÂºÂ­n & ngÃƒÂ y", "CV chÃƒÂ¡Ã‚ÂºÃ‚Â¥p nhÃƒÂ¡Ã‚ÂºÃ‚Â­n & ngÃƒÆ’Ã‚Â y", "CV cháº¥p nháº­n & ngÃ y", "CV chấp nhận & ngày"},
    "change_request_legacy_id_ref": {"ID GÃ¡Â»â€˜c", "ID GÃƒÂ¡Ã‚Â»Ã¢â‚¬Ëœc", "ID Gá»‘c", "ID Gốc"},
    "classification_id": {"ID PhÃƒÂ¢n loÃ¡ÂºÂ¡i", "ID PhÃƒÆ’Ã‚Â¢n loÃƒÂ¡Ã‚ÂºÃ‚Â¡i", "ID PhÃ¢n loáº¡i", "ID Phân loại"},
    "classification_label": {"PHÃƒâ€šN LOÃ¡ÂºÂ I", "PHÃƒÆ’Ã¢â‚¬Å¡N LOÃƒÂ¡Ã‚ÂºÃ‚Â I", "PHÃ‚N LOáº I", "PHÂN LOẠI"},
    "approval_status": {"TÃƒÅ’NH TRÃ¡ÂºÂ NG CHÃ¡ÂºÂ¤P NHÃ¡ÂºÂ¬N", "TÃƒÆ’Ã…â€™NH TRÃƒÂ¡Ã‚ÂºÃ‚Â NG CHÃƒÂ¡Ã‚ÂºÃ‚Â¤P NHÃƒÂ¡Ã‚ÂºÃ‚Â¬N", "TÃŒNH TRáº NG CHáº¤P NHáº¬N", "TÌNH TRẠNG CHẤP NHẬN"},
    "old_value": {"THÃƒâ€NG TIN CÃ…Â¨", "THÃƒÆ’Ã¢â‚¬ÂNG TIN CÃƒâ€¦Ã‚Â¨", "THÃ”NG TIN CÅ¨", "THÔNG TIN CŨ"},
    "new_value": {"THÃƒâ€NG TIN MÃ¡Â»Å¡I", "THÃƒÆ’Ã¢â‚¬ÂNG TIN MÃƒÂ¡Ã‚Â»Ã…Â¡I", "THÃ”NG TIN Má»šI", "THÔNG TIN MỚI"},
    "note": {"GHI CHÃƒÅ¡", "GHI CHÃƒÆ’Ã…Â¡", "GHI CHÃš", "GHI CHÚ"},
}


REMEDIATION_KEY_BY_REASON = {
    "missing_company_fk": "company_legacy_id",
    "missing_site_fk": "site_legacy_id",
    "missing_case_fk": "case_legacy_id",
    "missing_change_request_fk": "change_request_legacy_id",
}


class ImportCollisionError(RuntimeError):
    """Raised when production-safe import detects conflicting existing data."""


class CertificateCaseSourceIntegrityError(ImportCollisionError):
    """Strict source preflight rejected unresolved Certificate -> Case ownership."""

    def __init__(self, report: dict[str, Any]):
        self.report = report
        link_count = len(report["effective_anomalies"])
        parent_count = len(report.get("effective_parent_anomalies", []))
        importable_excluded_count = len(report.get("excluded_importable_certificate_rows", []))
        super().__init__(
            "Legacy Certificate-Case source integrity preflight blocked "
            f"{link_count} unresolved Certificate-Case link(s) and "
            f"{parent_count} unimportable source-parent association(s), and "
            f"{importable_excluded_count} importable confirmed-blanked Certificate row(s)."
        )


@dataclass(frozen=True)
class ImportExecutionOptions:
    ensure_schema: bool = True
    reset_existing_data: bool = True
    allow_existing_records: bool = False
    persist_audit_event: bool = True
    strict_certificate_case_source_links: bool = False


@dataclass
class ImportStats:
    inserted_counts: dict[str, int] = field(default_factory=dict)
    existing_counts: dict[str, int] = field(default_factory=dict)

    def record_inserted(self, table: str) -> None:
        self.inserted_counts[table] = self.inserted_counts.get(table, 0) + 1

    def record_existing(self, table: str) -> None:
        self.existing_counts[table] = self.existing_counts.get(table, 0) + 1


@dataclass(frozen=True)
class LengthAuditRule:
    source_sheet: str
    source_label: str
    target_model: type[Any]
    target_column: str
    classification: str
    value_getter: Callable[[dict[str, str]], str | None]


@dataclass(frozen=True)
class SchemaLengthViolation:
    sheet: str
    source_label: str
    source_row_key: str
    target: str
    actual_length: int
    max_length: int
    classification: str
    sample: str


class SchemaLengthValidationError(RuntimeError):
    """Raised when mapped legacy values exceed canonical bounded-string columns."""

    def __init__(self, violations: list[SchemaLengthViolation]):
        self.violations = violations
        summary: dict[str, int] = {}
        for violation in violations:
            summary[violation.target] = summary.get(violation.target, 0) + 1
        detail = ", ".join(f"{target}={count}" for target, count in sorted(summary.items()))
        super().__init__(f"Schema length preflight failed for {len(violations)} value(s): {detail}")


class ConfirmedBlankedResurrectionError(RuntimeError):
    """Raised when a confirmed blanked row is overridden without explicit owner approval."""


class ConfirmedBlankedContractError(RuntimeError):
    """Raised when the owner-approved confirmed-blank contract is missing or invalid."""


LENGTH_AUDIT_RULES: tuple[LengthAuditRule, ...] = (
    LengthAuditRule("db.cty", "TÊN CÔNG TY", Company, "legal_name", "narrative_name", lambda row: row.get("company_name")),
    LengthAuditRule("db.cty", "COMPANY NAME", Company, "english_name", "narrative_name", lambda row: row.get("COMPANY NAME")),
    LengthAuditRule("db.cty", "TÊN VIẾT TẮT", Company, "short_name", "short_label", lambda row: row.get("company_short_name")),
    LengthAuditRule("db.cty", "MÃ CTY GMP", Company, "legacy_gmp_company_code", "identifier", lambda row: row.get("company_code_gmp")),
    LengthAuditRule("db.cty", "MÃ CTY GLP", Company, "legacy_glp_company_code", "identifier", lambda row: row.get("company_code_glp")),
    LengthAuditRule("db.cty", "MÃ CTY GMPbb", Company, "legacy_gmpbb_company_code", "identifier", lambda row: row.get("company_code_gmpbb")),
    LengthAuditRule("db.cso", "TÊN CƠ SỞ", Site, "site_name", "narrative_name", lambda row: row.get("site_name")),
    LengthAuditRule("db.cso", "SITE NAME", Site, "site_name_en", "narrative_name", lambda row: row.get("SITE NAME")),
    LengthAuditRule("db.cso", "TỈNH/TP", Site, "province_name", "short_label", lambda row: row.get("province_name")),
    LengthAuditRule("db.cso", "TÊN VIẾT TẮT", Site, "short_name", "short_label", lambda row: row.get("company_short_name")),
    LengthAuditRule("db.cso", "MÃ CS GMP", Site, "legacy_gmp_site_code", "identifier", lambda row: row.get("site_code_gmp")),
    LengthAuditRule("db.cso", "MÃ CS GLP", Site, "legacy_glp_site_code", "identifier", lambda row: row.get("site_code_glp")),
    LengthAuditRule("db.cso", "MÃ CS GMPbb", Site, "legacy_gmpbb_site_code", "identifier", lambda row: row.get("site_code_gmpbb")),
    LengthAuditRule("db.ktra", "LOẠI KT", Case, "gxp_type", "identifier", lambda row: row.get("inspection_gxp_type")),
    LengthAuditRule("db.ktra", "MÃ DC", Case, "scope_code", "identifier", lambda row: row.get("scope_code")),
    LengthAuditRule("db.ktra", "TIÊU CHUẨN ÁP DỤNG", Case, "applicable_standard", "short_label", lambda row: row.get("applicable_standard")),
    LengthAuditRule("db.ktra", "LOẠI KIỂM TRA", Case, "inspection_type", "short_label", lambda row: row.get("inspection_type")),
    LengthAuditRule("db.ktra", "Mã hồ sơ", CaseApplication, "dossier_code", "identifier", lambda row: row.get("dossier_code")),
    LengthAuditRule("db.ktra", "Người thẩm định", CaseAssessment, "assessor_name", "person_name", lambda row: row.get("assessor_name")),
    LengthAuditRule("db.ktra", "Kết quả", CaseAssessment, "assessment_result", "narrative", lambda row: row.get("assessment_result")),
    LengthAuditRule("db.ktra", "Q. định", InspectionOutcome, "decision_reference", "reference", lambda row: row.get("decision_reference")),
    LengthAuditRule("db.ktra", "B. bản", InspectionOutcome, "bbkt_reference", "reference", lambda row: row.get("bbkt_reference")),
    LengthAuditRule("db.ktra", "Đ. giá", InspectionOutcome, "outcome_result", "narrative", lambda row: row.get("outcome_result")),
    LengthAuditRule("db.cc", "LOẠI CC", Certificate, "certificate_type", "short_label", lambda row: row.get("certificate_type")),
    LengthAuditRule("db.cc", "MÃ DC", Certificate, "line_code", "identifier", lambda row: row.get("scope_code")),
    LengthAuditRule("db.cc", "Mã số CC", CertificateVersion, "certificate_number", "identifier", lambda row: row.get("certificate_number")),
    LengthAuditRule(
        "db.cc",
        "TIÊU CHUẨN ÁP DỤNG",
        CertificateVersion,
        "applicable_standard",
        "short_label",
        lambda row: row.get("certificate_standard") or row.get("applicable_standard"),
    ),
    LengthAuditRule("db.cc", "Cơ quan cấp chứng nhận", CertificateVersion, "issuing_authority", "short_label", lambda row: row.get("certificate_issuer")),
    LengthAuditRule("db.dkkd", "Mã số CC", BusinessEligibilityVersion, "certificate_number", "identifier", lambda row: row.get("certificate_number")),
    LengthAuditRule(
        "db.dkkd",
        "NGƯỜI CHỊU TRÁCH NHIỆM CHUYÊN MÔN",
        BusinessEligibilityVersion,
        "professional_responsible_person_name",
        "person_name",
        lambda row: row.get("professional_responsible_person_name"),
    ),
    LengthAuditRule("db.Tdoi", "PHẠM VI", ChangeRequest, "scope_label", "short_label", lambda row: row.get("change_scope_label")),
    LengthAuditRule("db.Tdoi", "ĐƠN VỊ ĐỀ NGHỊ", ChangeRequest, "requester_name", "person_name", lambda row: row.get("requester_name")),
    LengthAuditRule("db.Tdoi", "Người xử lý", ChangeApproval, "handled_by_name", "person_name", lambda row: row.get("handled_by_name")),
    LengthAuditRule("db.Tdoi", "Kết quả", ChangeApproval, "result_label", "narrative", lambda row: row.get("assessment_result")),
    LengthAuditRule("db.Tdoi", "CV chấp nhận & ngày", ChangeApproval, "approval_reference", "reference", lambda row: row.get("approval_reference")),
    LengthAuditRule("db.Tdoi2", "PHÂN LOẠI", ChangeRequestDetail, "classification_label", "short_label", lambda row: row.get("classification_label")),
    LengthAuditRule("db.Tdoi2", "TÌNH TRẠNG CHẤP NHẬN", ChangeRequestDetail, "approval_status", "short_label", lambda row: row.get("approval_status")),
)


def normalize_row(row: dict[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key, value in row.items():
        mapped_key = key
        for canonical_key, aliases in FIELD_ALIASES.items():
            if key in aliases:
                mapped_key = canonical_key
                break
        normalized[mapped_key] = value
    return normalized


def _apply_company_assigned_specialist(
    *,
    company: Company,
    assigned_specialist_text: str | None,
    legacy_company_id: int | None,
    legacy_site_id: int | None,
) -> None:
    value = str(assigned_specialist_text or "").strip() or None
    if value is None:
        return
    if company.assigned_specialist_text in {None, ""}:
        company.assigned_specialist_text = value
        return
    if company.assigned_specialist_text != value:
        raise ImportCollisionError(
            "Conflicting db.cso assigned specialist values for "
            f"legacy company {legacy_company_id!r}: {company.assigned_specialist_text!r} vs {value!r} "
            f"(from legacy site {legacy_site_id!r})"
        )


def parse_int(value: str | int | None) -> int | None:
    """Parse literal non-negative source IDs without rounding or truncation.

    Spreadsheet integer strings with a zero-only decimal suffix remain valid.
    Source keys, parent FKs and the read-only auditor share this contract.
    """
    text = str(value if value is not None else "").strip()
    if not re.fullmatch(r"[0-9]+(?:\.0+)?", text):
        return None
    return int(text.split(".", 1)[0])


def normalize_inspection_gxp_type(value: str | None) -> str | None:
    raw_value = str(value or "").strip()
    canonical_values = {"gmp": "GMP", "glp": "GLP", "gmpbb": "GMPbb"}
    return canonical_values.get(raw_value.lower())


def source_row_number(row: dict[str, str]) -> int | None:
    return parse_int(row.get("__excel_row_number"))


def source_row_key(*, legacy_row_id: int | None, source_row_number_value: int | None) -> str | None:
    if legacy_row_id is not None:
        return str(legacy_row_id)
    if source_row_number_value is not None:
        return f"row:{source_row_number_value}"
    return None


def parse_dt(value: str) -> datetime | None:
    text = (value or "").strip()
    if not text or text == "-":
        return None
    normalized = text.replace("+00:00", "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(normalized, fmt)
        except ValueError:
            continue
    return None


def parse_date(value: str):
    dt = parse_dt(value)
    return dt.date() if dt else None


def parse_legacy_inspection_period(value: str | None) -> tuple[date, date] | None:
    """Compatibility projection for callers that require exactly one segment."""
    result = parse_legacy_inspection_periods(value)
    if result.state != InspectionPeriodSourceState.KNOWN or len(result.segments) != 1:
        return None
    segment = result.segments[0]
    return segment.started_on, segment.ended_on


def _normalized_string_value(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text or text == "-":
        return None
    return text


def _rule_max_length(rule: LengthAuditRule) -> int | None:
    column = rule.target_model.__table__.c[rule.target_column]
    if not isinstance(column.type, String):
        return None
    return column.type.length


def _source_row_key_from_raw_row(raw_row: dict[str, str]) -> str:
    normalized = normalize_row(raw_row)
    legacy_id = parse_int(normalized.get("ID", ""))
    row_number = source_row_number(normalized)
    return source_row_key(legacy_row_id=legacy_id, source_row_number_value=row_number) or "row:unknown"


def build_schema_length_audit(snapshot: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    audit_rows: list[dict[str, Any]] = []
    for rule in LENGTH_AUDIT_RULES:
        max_length = _rule_max_length(rule)
        if max_length is None:
            continue
        values: list[tuple[str, int, str]] = []
        for raw_row in snapshot[rule.source_sheet]:
            row = normalize_row(raw_row)
            text = _normalized_string_value(rule.value_getter(row))
            if text is None:
                continue
            values.append((_source_row_key_from_raw_row(raw_row), len(text), text))
        if not values:
            audit_rows.append(
                {
                    "target": f"{rule.target_model.__tablename__}.{rule.target_column}",
                    "sql_type": str(rule.target_model.__table__.c[rule.target_column].type),
                    "legacy_source": f"{rule.source_sheet}.{rule.source_label}",
                    "semantic_class": rule.classification,
                    "mapped_rows": 0,
                    "max_length": 0,
                    "p95_length": 0,
                    "p99_length": 0,
                    "rows_exceeding_limit": 0,
                    "longest_source_row_key": None,
                    "representative_row_keys": [],
                }
            )
            continue
        lengths = sorted(length for _row_key, length, _text in values)
        over_limit = [row_key for row_key, length, _text in values if length > max_length]
        longest_row_key, longest_length, _longest_text = max(values, key=lambda item: item[1])
        audit_rows.append(
            {
                "target": f"{rule.target_model.__tablename__}.{rule.target_column}",
                "sql_type": str(rule.target_model.__table__.c[rule.target_column].type),
                "legacy_source": f"{rule.source_sheet}.{rule.source_label}",
                "semantic_class": rule.classification,
                "mapped_rows": len(values),
                "max_length": longest_length,
                "p95_length": lengths[min(len(lengths) - 1, int((len(lengths) - 1) * 0.95))],
                "p99_length": lengths[min(len(lengths) - 1, int((len(lengths) - 1) * 0.99))],
                "rows_exceeding_limit": len(over_limit),
                "longest_source_row_key": longest_row_key,
                "representative_row_keys": over_limit[:5],
            }
        )
    return audit_rows


def validate_snapshot_schema_lengths(snapshot: dict[str, list[dict[str, str]]]) -> None:
    violations: list[SchemaLengthViolation] = []
    for rule in LENGTH_AUDIT_RULES:
        max_length = _rule_max_length(rule)
        if max_length is None:
            continue
        for raw_row in snapshot[rule.source_sheet]:
            row = normalize_row(raw_row)
            text = _normalized_string_value(rule.value_getter(row))
            if text is None:
                continue
            if len(text) <= max_length:
                continue
            violations.append(
                SchemaLengthViolation(
                    sheet=rule.source_sheet,
                    source_label=rule.source_label,
                    source_row_key=_source_row_key_from_raw_row(raw_row),
                    target=f"{rule.target_model.__tablename__}.{rule.target_column}",
                    actual_length=len(text),
                    max_length=max_length,
                    classification=rule.classification,
                    sample=text[:200],
                )
            )
    if violations:
        raise SchemaLengthValidationError(violations)


def is_latest_flag(value: str) -> bool:
    text = (value or "").strip()
    return bool(text and text != "-")


def create_schema(session: Session) -> None:
    engine = session.get_bind()
    ModelsBase.metadata.create_all(engine)


def _normalize_comparable(value: Any) -> Any:
    if hasattr(value, "value"):
        return value.value
    return value


def _assert_fields_match(
    entity: Any,
    expected_fields: dict[str, Any],
    *,
    context: str,
) -> None:
    mismatches: list[str] = []
    for field_name, expected_value in expected_fields.items():
        actual_value = getattr(entity, field_name)
        if _normalize_comparable(actual_value) != _normalize_comparable(expected_value):
            mismatches.append(
                f"{field_name}: expected {_normalize_comparable(expected_value)!r}, got {_normalize_comparable(actual_value)!r}"
            )
    if mismatches:
        raise ImportCollisionError(f"{context} has conflicting existing data: {'; '.join(mismatches)}")


def _source_identity_key(legacy_id: int | None, row_number: int | None) -> str | None:
    return source_row_key(legacy_row_id=legacy_id, source_row_number_value=row_number)


def _load_existing_entity(
    session: Session,
    *,
    model: type[Any],
    entity_type: LegacyEntityType | None,
    legacy_field_name: str | None,
    identity_key: str | None,
) -> Any | None:
    if identity_key is None:
        return None

    legacy_map = None
    if entity_type is not None:
        legacy_map = session.scalar(
            select(LegacyIdMap).where(
                LegacyIdMap.entity_type == entity_type,
                LegacyIdMap.legacy_id == identity_key,
            )
        )
    if legacy_map is not None:
        entity = session.get(model, legacy_map.target_entity_id)
        if entity is None:
            raise ImportCollisionError(
                f"LegacyIdMap for {entity_type.value}:{identity_key} points to missing {model.__tablename__} id={legacy_map.target_entity_id}."
            )
        if legacy_map.target_table != model.__tablename__:
            raise ImportCollisionError(
                f"LegacyIdMap for {entity_type.value}:{identity_key} points to unexpected table {legacy_map.target_table!r}."
            )
        return entity

    if legacy_field_name is None or identity_key.startswith("row:"):
        return None

    try:
        legacy_numeric = int(identity_key)
    except ValueError:
        return None

    entity = session.scalar(select(model).where(getattr(model, legacy_field_name) == legacy_numeric))
    if entity is not None:
        if entity_type is None:
            return entity
        raise ImportCollisionError(
            f"Existing {model.__tablename__} row with legacy identity {identity_key} is missing LegacyIdMap lineage."
        )
    return None


def _ensure_legacy_map(
    session: Session,
    *,
    entity_type: LegacyEntityType | None,
    identity_key: str | None,
    target_table: str,
    target_entity_id: str,
) -> None:
    if entity_type is None or identity_key is None:
        return

    existing = session.scalar(
        select(LegacyIdMap).where(
            LegacyIdMap.entity_type == entity_type,
            LegacyIdMap.legacy_id == identity_key,
        )
    )
    if existing is not None:
        if existing.target_table != target_table or existing.target_entity_id != target_entity_id:
            raise ImportCollisionError(
                f"LegacyIdMap collision for {entity_type.value}:{identity_key}; "
                f"expected {target_table}:{target_entity_id}, found {existing.target_table}:{existing.target_entity_id}."
            )
        return

    note = "source_row_key_fallback" if identity_key.startswith("row:") else None
    session.add(
        LegacyIdMap(
            entity_type=entity_type,
            legacy_id=identity_key,
            target_table=target_table,
            target_entity_id=target_entity_id,
            note=note,
        )
    )


def _ensure_entity(
    session: Session,
    stats: ImportStats,
    *,
    table_name: str,
    model: type[Any],
    entity_type: LegacyEntityType | None,
    legacy_field_name: str | None,
    identity_key: str | None,
    expected_fields: dict[str, Any],
    build_entity: Any,
    options: ImportExecutionOptions,
) -> Any:
    if options.allow_existing_records and entity_type is None and identity_key is not None and identity_key.startswith("row:"):
        raise ImportCollisionError(
            f"{table_name}[{identity_key}] cannot be replayed idempotently because no canonical LegacyEntityType lineage exists."
        )
    if options.allow_existing_records:
        existing = _load_existing_entity(
            session,
            model=model,
            entity_type=entity_type,
            legacy_field_name=legacy_field_name,
            identity_key=identity_key,
        )
        if existing is not None:
            _assert_fields_match(existing, expected_fields, context=f"{table_name}[{identity_key}]")
            _ensure_legacy_map(
                session,
                entity_type=entity_type,
                identity_key=identity_key,
                target_table=table_name,
                target_entity_id=existing.id,
            )
            stats.record_existing(table_name)
            return existing

    entity = build_entity()
    session.add(entity)
    session.flush()
    _ensure_legacy_map(
        session,
        entity_type=entity_type,
        identity_key=identity_key,
        target_table=table_name,
        target_entity_id=entity.id,
    )
    stats.record_inserted(table_name)
    return entity


def _ensure_single_child(
    session: Session,
    stats: ImportStats,
    *,
    table_name: str,
    model: type[Any],
    filters: dict[str, Any],
    expected_fields: dict[str, Any],
    build_entity: Any,
    options: ImportExecutionOptions,
) -> Any:
    existing = session.scalar(select(model).filter_by(**filters))
    if existing is not None:
        if not options.allow_existing_records:
            raise ImportCollisionError(f"{table_name} already contains a row for {filters!r} during reset import mode.")
        _assert_fields_match(existing, expected_fields, context=f"{table_name}{filters!r}")
        stats.record_existing(table_name)
        return existing

    entity = build_entity()
    session.add(entity)
    session.flush()
    stats.record_inserted(table_name)
    return entity


def _ensure_inspection_period_segments(
    session: Session,
    stats: ImportStats,
    *,
    inspection_outcome_id: str,
    segments: tuple[Any, ...],
    options: ImportExecutionOptions,
    outcome_was_existing: bool,
) -> None:
    """Persist the source sequence exactly; a rerun may not silently reshape it."""
    existing = list(
        session.scalars(
            select(InspectionPeriodSegment)
            .where(InspectionPeriodSegment.inspection_outcome_id == inspection_outcome_id)
            .order_by(InspectionPeriodSegment.ordinal)
        )
    )
    expected = [(segment.ordinal, segment.started_on, segment.ended_on) for segment in segments]
    actual = [(segment.ordinal, segment.started_on, segment.ended_on) for segment in existing]
    if existing:
        if not options.allow_existing_records or actual != expected:
            raise ImportCollisionError(
                "inspection_period_segment sequence differs from the source-proven Ngay K.tra segments"
            )
        stats.record_existing("inspection_period_segment")
        return
    if outcome_was_existing and expected:
        raise ImportCollisionError(
            "existing inspection_outcome has no source-proven inspection_period_segment children; "
            "historical backfill requires separate authorization"
        )
    for ordinal, started_on, ended_on in expected:
        session.add(
            InspectionPeriodSegment(
                inspection_outcome_id=inspection_outcome_id,
                ordinal=ordinal,
                started_on=started_on,
                ended_on=ended_on,
            )
        )
        stats.record_inserted("inspection_period_segment")
    session.flush()


def _ensure_inspection_event(
    session: Session,
    stats: ImportStats,
    *,
    case_id: str,
    event_type: InspectionEventType,
    occurred_at: datetime | None,
    payload: str | None,
    options: ImportExecutionOptions,
) -> None:
    matching = session.scalars(
        select(InspectionEvent).where(
            InspectionEvent.case_id == case_id,
            InspectionEvent.event_type == event_type,
        )
    ).all()
    for event in matching:
        if event.occurred_at == occurred_at and event.payload == payload:
            stats.record_existing("inspection_event")
            return
    if matching and options.allow_existing_records:
        raise ImportCollisionError(
            f"inspection_event[{case_id},{event_type.value}] has conflicting existing data."
        )
    session.add(
        InspectionEvent(
            case_id=case_id,
            event_type=event_type,
            occurred_at=occurred_at,
            payload=payload,
        )
    )
    session.flush()
    stats.record_inserted("inspection_event")


def _ensure_business_eligibility_link(
    session: Session,
    stats: ImportStats,
    *,
    business_eligibility_version_id: str,
    certificate_id: str,
    options: ImportExecutionOptions,
) -> None:
    existing = session.scalar(
        select(BusinessEligibilityCertificateLink).where(
            BusinessEligibilityCertificateLink.business_eligibility_version_id == business_eligibility_version_id,
            BusinessEligibilityCertificateLink.certificate_id == certificate_id,
        )
    )
    if existing is not None:
        stats.record_existing("business_eligibility_certificate_link")
        return
    session.add(
        BusinessEligibilityCertificateLink(
            business_eligibility_version_id=business_eligibility_version_id,
            certificate_id=certificate_id,
        )
    )
    session.flush()
    stats.record_inserted("business_eligibility_certificate_link")


def _ensure_certificate_scopes(
    session: Session,
    stats: ImportStats,
    *,
    certificate_version_id: str,
    scope_texts: list[str],
    options: ImportExecutionOptions,
) -> None:
    expected_rows = [
        {
            "certificate_version_id": certificate_version_id,
            "scope_key": None,
            "scope_text": scope_text,
            "language_code": "vi",
            "sort_order": sort_order,
        }
        for sort_order, scope_text in enumerate(scope_texts)
    ]
    existing_rows = session.scalars(
        select(CertificateScope)
        .where(CertificateScope.certificate_version_id == certificate_version_id)
        .order_by(CertificateScope.sort_order.asc(), CertificateScope.created_at.asc(), CertificateScope.id.asc())
    ).all()
    if existing_rows:
        existing_payload = [
            {
                "certificate_version_id": row.certificate_version_id,
                "scope_key": row.scope_key,
                "scope_text": row.scope_text,
                "language_code": row.language_code,
                "sort_order": row.sort_order,
            }
            for row in existing_rows
        ]
        if existing_payload != expected_rows:
            raise ImportCollisionError(
                f"certificate_scope[{certificate_version_id}] has conflicting existing data."
            )
        stats.record_existing("certificate_scope")
        return

    for payload in expected_rows:
        session.add(CertificateScope(**payload))
    session.flush()
    if expected_rows:
        stats.inserted_counts["certificate_scope"] = stats.inserted_counts.get("certificate_scope", 0) + len(expected_rows)


def _ensure_migration_anomaly(
    session: Session,
    stats: ImportStats,
    *,
    payload: dict[str, Any],
    options: ImportExecutionOptions,
) -> None:
    source_row_key = str(payload.get("source_row_key", "")).strip()
    if not source_row_key:
        raise ImportCollisionError(
            f"migration_anomaly[{payload.get('source_sheet', 'unknown')}] is missing canonical source_row_key."
        )
    existing = session.scalar(
        select(MigrationAnomaly).where(
            MigrationAnomaly.source_sheet == payload["source_sheet"],
            MigrationAnomaly.source_row_key == source_row_key,
            MigrationAnomaly.reason == payload["reason"],
            MigrationAnomaly.required_field == payload["required_field"],
            MigrationAnomaly.raw_fk_value == (payload["raw_fk_value"] or None),
            MigrationAnomaly.override_value == (payload["override_value"] or None),
            MigrationAnomaly.status == payload["status"],
        )
    )
    if existing is not None:
        if options.allow_existing_records:
            detail_json = existing.detail_json or ""
            expected_detail = json.dumps(payload, ensure_ascii=False)
            if detail_json != expected_detail:
                raise ImportCollisionError(
                    "migration_anomaly conflict for "
                    f"source_sheet={payload['source_sheet']!r} "
                    f"source_row_key={source_row_key!r} "
                    f"reason={payload['reason']!r}: conflicting existing detail_json."
                )
            stats.record_existing("migration_anomaly")
            return
        raise ImportCollisionError("migration_anomaly row already exists during reset import mode.")
    session.add(
        MigrationAnomaly(
            source_sheet=payload["source_sheet"],
            source_row_key=source_row_key,
            legacy_row_id=payload["legacy_row_id"],
            reason=payload["reason"],
            required_field=payload["required_field"],
            raw_fk_value=payload["raw_fk_value"] or None,
            override_value=payload["override_value"],
            status=payload["status"],
            detail_json=json.dumps(payload, ensure_ascii=False),
        )
    )
    session.flush()
    stats.record_inserted("migration_anomaly")


def _ensure_audit_event(session: Session, stats: ImportStats, *, options: ImportExecutionOptions) -> None:
    if not options.persist_audit_event:
        return
    payload = "Read-only import from legacy workbook snapshot"
    existing = session.scalar(
        select(AuditEvent).where(
            AuditEvent.actor_type == AuditActorType.MIGRATION,
            AuditEvent.action == "phase2_import_completed",
            AuditEvent.entity_type == "legacy_workbook_snapshot",
            AuditEvent.entity_id == "Danh sach Kiem tra GPs.xlsb",
            AuditEvent.payload_redacted == payload,
        )
    )
    if existing is not None:
        if not options.allow_existing_records:
            raise ImportCollisionError("phase2_import audit event already exists during reset import mode.")
        stats.record_existing("audit_event")
        return
    session.add(
        AuditEvent(
            actor_type=AuditActorType.MIGRATION,
            action="phase2_import_completed",
            entity_type="legacy_workbook_snapshot",
            entity_id="Danh sach Kiem tra GPs.xlsb",
            payload_redacted=payload,
        )
    )
    session.flush()
    stats.record_inserted("audit_event")


def _validate_snapshot_source_keys(snapshot: dict[str, list[dict[str, str]]]) -> None:
    for source_sheet, rows in snapshot.items():
        seen: set[str] = set()
        for raw_row in rows:
            # V1 must not interpret duplicate-heading physical columns as
            # one scalar FK. All values are exported positionally; mapping
            # ownership requires separately reviewed raw-header evidence.
            if "__excel_duplicate_headers" in raw_row:
                raise ImportCollisionError(
                    f"Ambiguous duplicate Excel headers in {source_sheet}, "
                    f"source row {raw_row.get('__excel_row_number', 'unknown')}; "
                    "approve physical-column ownership before importing this snapshot."
                )
            row = normalize_row(raw_row)
            raw_legacy_id = str(row.get("ID") or "").strip()
            legacy_id = parse_int(raw_legacy_id)
            if raw_legacy_id and legacy_id is None:
                raise ImportCollisionError(
                    f"Invalid legacy ID {raw_legacy_id!r} in sheet {source_sheet}; "
                    "nonblank source IDs must be integral literals."
                )
            row_key = _source_identity_key(legacy_id, source_row_number(row))
            if row_key is None:
                continue
            if row_key in seen:
                raise ImportCollisionError(f"Duplicate source row key {row_key!r} detected in sheet {source_sheet}.")
            seen.add(row_key)


def _add_legacy_map(session: Session, entity_type: LegacyEntityType, legacy_id: int | None, target_table: str, target_entity_id: str):
    if legacy_id is None:
        return
    session.add(
        LegacyIdMap(
            entity_type=entity_type,
            legacy_id=str(legacy_id),
            target_table=target_table,
            target_entity_id=target_entity_id,
        )
    )


def _reset_import_tables(session: Session) -> None:
    for model in [
        AuditEvent,
        CaseEvaluationScopeUnkeyedEntry,
        CaseEvaluationScopeSelection,
        CaseEvaluationScopeBlock,
        CaseEvaluationScope,
        EvaluationScopeTaxonomyNode,
        EvaluationScopeTaxonomyVersion,
        BusinessEligibilityCertificateLink,
        BusinessEligibilityVersion,
        BusinessEligibilityCertificate,
        CertificateScope,
        CertificateVersion,
        Certificate,
        InspectionEvent,
        InspectionMinutesRecord,
        InspectionPeriodSegment,
        InspectionOutcome,
        CaseAssessment,
        CaseApplication,
        Case,
        ChangeApproval,
        ChangeRequestDetail,
        ChangeRequest,
        Site,
        Company,
        LegacyIdMap,
        MigrationAnomaly,
    ]:
        session.execute(delete(model))
    session.flush()


def _get_override(
    overrides: dict[str, dict[str, dict[str, Any]]] | None,
    sheet: str,
    row_key: str | None,
    remediation_key: str,
) -> int | None:
    if overrides is None or row_key is None:
        return None
    row_override = overrides.get(sheet, {}).get(row_key, {})
    return parse_int(row_override.get(remediation_key))


def _load_json_contract(path: Path, *, required: bool, contract_label: str) -> dict[str, Any]:
    if not path.exists():
        if required:
            raise ConfirmedBlankedContractError(
                f"Required owner-approved {contract_label} contract is missing: {path}"
            )
        return {"rows": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfirmedBlankedContractError(
            f"Owner-approved {contract_label} contract is invalid JSON: {path}: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise ConfirmedBlankedContractError(
            f"Owner-approved {contract_label} contract must be a JSON object: {path}"
        )
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ConfirmedBlankedContractError(
            f"Owner-approved {contract_label} contract must contain a rows list: {path}"
        )
    return payload


def _validated_contract_rows(payload: dict[str, Any], *, contract_label: str, path: Path) -> list[dict[str, Any]]:
    rows = payload.get("rows", [])
    seen_keys: set[tuple[str, str]] = set()
    validated_rows: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ConfirmedBlankedContractError(
                f"Owner-approved {contract_label} contract row #{index} must be an object: {path}"
            )
        source_sheet = str(row.get("source_sheet", "")).strip()
        source_row_key = str(row.get("source_row_key", "")).strip()
        if not source_sheet:
            raise ConfirmedBlankedContractError(
                f"Owner-approved {contract_label} contract row #{index} is missing source_sheet: {path}"
            )
        if not source_row_key:
            raise ConfirmedBlankedContractError(
                f"Owner-approved {contract_label} contract row #{index} is missing source_row_key: {path}"
            )
        identity = (source_sheet, source_row_key)
        if identity in seen_keys:
            raise ConfirmedBlankedContractError(
                f"Owner-approved {contract_label} contract contains duplicate identity {source_sheet}:{source_row_key}: {path}"
            )
        seen_keys.add(identity)
        validated_rows.append(row)
    return validated_rows


def load_confirmed_blanked_contract_rows() -> list[dict[str, Any]]:
    payload = _load_json_contract(
        CONFIRMED_BLANKED_ROWS_PATH,
        required=True,
        contract_label="confirmed-blanked",
    )
    return _validated_contract_rows(
        payload,
        contract_label="confirmed-blanked",
        path=CONFIRMED_BLANKED_ROWS_PATH,
    )


def load_confirmed_blanked_row_keys() -> set[tuple[str, str]]:
    return {
        (
            str(row.get("source_sheet", "")).strip(),
            str(row.get("source_row_key", "")).strip(),
        )
        for row in load_confirmed_blanked_contract_rows()
    }


def load_confirmed_blanked_null_key_budgets() -> dict[str, int]:
    budgets: dict[str, int] = {}
    for row in load_confirmed_blanked_contract_rows():
        source_sheet = str(row.get("source_sheet", "")).strip()
        source_row_key = str(row.get("source_row_key", "")).strip()
        if source_row_key.startswith("row:"):
            budgets[source_sheet] = budgets.get(source_sheet, 0) + 1
    return budgets


# Canonical ordered FK graph for Phase-2 source-materialization checks and
# signed resurrection key ownership. Each tuple is
# (normalized source field, parent source sheet, missing-FK reason, optional).
# Do not duplicate the per-sheet owner map in authorization logic.
SOURCE_PARENT_FK_REQUIREMENTS = {
    "db.cty": (),
    "db.cso": (("company_legacy_id_ref", "db.cty", "missing_company_fk", False),),
    "db.ktra": (("site_legacy_id_ref", "db.cso", "missing_site_fk", False),),
    "db.cc": (
        ("inspection_case_legacy_id_ref", "db.ktra", "missing_case_fk", True),
        ("site_legacy_id_ref", "db.cso", "missing_site_fk", False),
    ),
    # db.dkkd ID CTY is legacy evidence, not a canonical parent FK.
    # Once db.cso.ID resolves, db.cso.ID Cty owns the canonical Company.
    "db.dkkd": (
        ("site_legacy_id_ref", "db.cso", "missing_site_fk", False),
    ),
    "db.Tdoi": (("site_legacy_id_ref", "db.cso", "missing_site_fk", False),),
    "db.Tdoi2": (("change_request_legacy_id_ref", "db.Tdoi", "missing_change_request_fk", False),),
}


def load_confirmed_blanked_resurrections() -> dict[tuple[str, str], dict[str, int]]:
    payload = _load_json_contract(
        CONFIRMED_BLANKED_RESURRECTIONS_PATH,
        required=False,
        contract_label="confirmed-blanked resurrection",
    )
    approved: dict[tuple[str, str], dict[str, int]] = {}
    for row in _validated_contract_rows(
        payload,
        contract_label="confirmed-blanked resurrection",
        path=CONFIRMED_BLANKED_RESURRECTIONS_PATH,
    ):
        source_sheet = str(row.get("source_sheet", "")).strip()
        source_row_key = str(row.get("source_row_key", "")).strip()
        override_payload = row.get("approved_override")
        if not isinstance(override_payload, dict):
            raise ConfirmedBlankedContractError(
                "Owner-approved confirmed-blanked resurrection contract row "
                f"{source_sheet}:{source_row_key} is missing approved_override."
            )
        if not override_payload:
            raise ConfirmedBlankedContractError(
                "Owner-approved confirmed-blanked resurrection contract row "
                f"{source_sheet}:{source_row_key} has no valid approved override values."
            )
        allowed_keys = {
            REMEDIATION_KEY_BY_REASON[reason]
            for _, _, reason, _ in SOURCE_PARENT_FK_REQUIREMENTS.get(source_sheet, ())
        }
        invalid_keys = sorted(set(override_payload) - allowed_keys)
        if invalid_keys:
            raise ConfirmedBlankedContractError(
                "Owner-approved confirmed-blanked resurrection contract row "
                f"{source_sheet}:{source_row_key} contains unsupported "
                f"approved_override key(s) for this source sheet: {invalid_keys}. "
                "Only the sheet's actual parent FK owner(s) can authorize resurrection."
            )
        parsed_override: dict[str, int] = {}
        for key, value in override_payload.items():
            parsed_value = parse_int(value)
            if parsed_value is None:
                raise ConfirmedBlankedContractError(
                    "Owner-approved confirmed-blanked resurrection contract row "
                    f"{source_sheet}:{source_row_key} has invalid approved_override "
                    f"value for {key!s}: {value!r}. Refusing partial authorization."
                )
            parsed_override[str(key)] = parsed_value
        approved[(source_sheet, source_row_key)] = parsed_override
    return approved


def _validate_confirmed_blanked_override_contract(
    overrides: dict[str, dict[str, dict[str, Any]]] | None,
    *,
    confirmed_blanked_row_keys: set[tuple[str, str]],
    approved_resurrections: dict[tuple[str, str], dict[str, int]],
) -> None:
    # An approval is valid only for a row already independently classified
    # as confirmed-blanked. Do this even when no remediation overrides are
    # supplied: an unused, stale approval must not be silently accepted.
    unconfirmed_approvals = sorted(set(approved_resurrections) - confirmed_blanked_row_keys)
    if unconfirmed_approvals:
        sheet, row_key = unconfirmed_approvals[0]
        raise ConfirmedBlankedContractError(
            "Owner-approved confirmed-blanked resurrection contract references "
            f"unconfirmed row {sheet}:{row_key}; only independently confirmed-blanked "
            "source identities may be authorized."
        )
    if not overrides:
        return
    for source_sheet, rows in overrides.items():
        for source_row_key, override_payload in rows.items():
            key = (source_sheet, source_row_key)
            if key not in confirmed_blanked_row_keys:
                continue
            if not isinstance(override_payload, dict):
                raise ConfirmedBlankedResurrectionError(
                    f"Confirmed blanked row {source_sheet}:{source_row_key} requires an explicit approved_override payload."
                )
            approved_override = approved_resurrections.get(key)
            if approved_override is None:
                raise ConfirmedBlankedResurrectionError(
                    f"Confirmed blanked row {source_sheet}:{source_row_key} cannot be resurrected by a generic remediation override. "
                    f"Add an explicit approval entry to {CONFIRMED_BLANKED_RESURRECTIONS_PATH} first."
                )
            normalized_override: dict[str, int] = {}
            for remediation_key, value in override_payload.items():
                parsed_value = parse_int(value)
                if parsed_value is None:
                    raise ConfirmedBlankedResurrectionError(
                        "Confirmed blanked row "
                        f"{source_sheet}:{source_row_key} has invalid remediation "
                        f"override value for {remediation_key!s}: {value!r}; "
                        "the complete payload must match the signed approval."
                    )
                normalized_override[str(remediation_key)] = parsed_value
            if normalized_override != approved_override:
                raise ConfirmedBlankedResurrectionError(
                    f"Confirmed blanked row {source_sheet}:{source_row_key} override does not match the approved resurrection contract."
                )


def _confirmed_blank_match_method(row_key: str | None) -> str | None:
    if row_key is None:
        return None
    if row_key.startswith("row:"):
        return "source_sheet+source_row_key:excel_row_fallback"
    if row_key.isdigit():
        return "source_sheet+source_row_key:numeric_legacy_id"
    return "source_sheet+source_row_key"


def _confirmed_blanked_parent_dependency(
    *,
    reason: str,
    raw_fk_value: str,
    confirmed_blanked_row_keys: set[tuple[str, str]],
) -> dict[str, str] | None:
    raw_fk = str(raw_fk_value or "").strip()
    if not raw_fk:
        return None
    parent_sheet_by_reason = {
        "missing_case_fk": "db.ktra",
        "missing_change_request_fk": "db.Tdoi",
    }
    parent_sheet = parent_sheet_by_reason.get(reason)
    if parent_sheet is None:
        return None
    if (parent_sheet, raw_fk) not in confirmed_blanked_row_keys:
        return None
    return {
        "classification": "cascade_from_confirmed_blanked_parent",
        "parent_source_sheet": parent_sheet,
        "parent_source_row_key": raw_fk,
    }


def _record_anomaly(
    session: Session,
    stats: ImportStats,
    options: ImportExecutionOptions,
    anomaly_rows: list[dict[str, Any]],
    *,
    source_sheet: str,
    legacy_row_id: int | None,
    source_row_number_value: int | None,
    reason: str,
    required_field: str,
    raw_fk_value: str,
    override_value: int | None,
    status_override: str | None = None,
    extra_detail: dict[str, Any] | None = None,
) -> None:
    row_key = source_row_key(legacy_row_id=legacy_row_id, source_row_number_value=source_row_number_value)
    status = status_override or ("overridden" if override_value is not None else "open")
    row = {
        "source_sheet": source_sheet,
        "legacy_row_id": None if legacy_row_id is None else str(legacy_row_id),
        "source_row_number": source_row_number_value,
        "source_row_key": row_key,
        "reason": reason,
        "required_field": required_field,
        "raw_fk_value": raw_fk_value,
        "override_value": None if override_value is None else str(override_value),
        "status": status,
    }
    if extra_detail:
        row.update(extra_detail)
    if status == "excluded_confirmed_blanked":
        row.setdefault("classification", "confirmed_blanked_row")
        row["migration_action"] = "exclude_from_business_import"
    anomaly_rows.append(row)
    _ensure_migration_anomaly(
        session,
        stats,
        payload=row,
        options=options,
    )


def _resolve_legacy_fk(
    session: Session,
    stats: ImportStats,
    options: ImportExecutionOptions,
    anomaly_rows: list[dict[str, Any]],
    overrides: dict[str, dict[str, dict[str, Any]]] | None,
    *,
    source_sheet: str,
    legacy_row_id: int | None,
    source_row_number_value: int | None,
    raw_value: str,
    reason: str,
    required_field: str,
    target_map: dict[int, str],
    confirmed_blanked_row_keys: set[tuple[str, str]],
    confirmed_blanked_null_key_budgets: dict[str, int],
) -> str | None:
    remediation_key = REMEDIATION_KEY_BY_REASON[reason]
    row_key = source_row_key(legacy_row_id=legacy_row_id, source_row_number_value=source_row_number_value)
    parsed_legacy_id = parse_int(raw_value)
    is_confirmed_blanked = (source_sheet, row_key or "") in confirmed_blanked_row_keys
    match_method = _confirmed_blank_match_method(row_key) if is_confirmed_blanked else None
    parent_dependency = _confirmed_blanked_parent_dependency(
        reason=reason,
        raw_fk_value=raw_value,
        confirmed_blanked_row_keys=confirmed_blanked_row_keys,
    )
    extra_detail: dict[str, Any] = {
        "is_confirmed_blanked": is_confirmed_blanked,
        "confirmed_blank_match_method": match_method,
    }
    if parent_dependency is not None:
        extra_detail.update(parent_dependency)
    if parsed_legacy_id is not None and parsed_legacy_id in target_map:
        return target_map[parsed_legacy_id]

    override_legacy_id = _get_override(
        overrides,
        source_sheet,
        source_row_key(legacy_row_id=legacy_row_id, source_row_number_value=source_row_number_value),
        remediation_key,
    )
    if override_legacy_id is not None and override_legacy_id in target_map:
        _record_anomaly(
            session,
            stats,
            options,
            anomaly_rows,
            source_sheet=source_sheet,
            legacy_row_id=legacy_row_id,
            source_row_number_value=source_row_number_value,
            reason=reason,
            required_field=required_field,
            raw_fk_value=raw_value,
            override_value=override_legacy_id,
            extra_detail=extra_detail,
        )
        return target_map[override_legacy_id]

    status_override = None
    if is_confirmed_blanked:
        status_override = "excluded_confirmed_blanked"
    elif row_key is None and legacy_row_id is None and not str(raw_value or "").strip():
        remaining_budget = confirmed_blanked_null_key_budgets.get(source_sheet, 0)
        if remaining_budget > 0:
            status_override = "excluded_confirmed_blanked"
            confirmed_blanked_null_key_budgets[source_sheet] = remaining_budget - 1
            extra_detail["is_confirmed_blanked"] = True
            extra_detail["confirmed_blank_match_method"] = "null_key_budget_fallback"
    _record_anomaly(
        session,
        stats,
        options,
        anomaly_rows,
        source_sheet=source_sheet,
        legacy_row_id=legacy_row_id,
        source_row_number_value=source_row_number_value,
        reason=reason,
        required_field=required_field,
        raw_fk_value=raw_value,
        override_value=override_legacy_id,
        status_override=status_override,
        extra_detail=extra_detail,
    )
    return None


def _resolve_optional_legacy_fk(
    session: Session,
    stats: ImportStats,
    options: ImportExecutionOptions,
    anomaly_rows: list[dict[str, Any]],
    overrides: dict[str, dict[str, dict[str, Any]]] | None,
    *,
    source_sheet: str,
    legacy_row_id: int | None,
    source_row_number_value: int | None,
    raw_value: str,
    reason: str,
    required_field: str,
    target_map: dict[int, str],
    confirmed_blanked_row_keys: set[tuple[str, str]],
    confirmed_blanked_null_key_budgets: dict[str, int],
) -> str | None:
    if not str(raw_value or "").strip():
        return None
    return _resolve_legacy_fk(
        session,
        stats,
        options,
        anomaly_rows,
        overrides,
        source_sheet=source_sheet,
        legacy_row_id=legacy_row_id,
        source_row_number_value=source_row_number_value,
        raw_value=raw_value,
        reason=reason,
        required_field=required_field,
        target_map=target_map,
        confirmed_blanked_row_keys=confirmed_blanked_row_keys,
        confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
    )


def _validate_confirmed_blanked_source_materialization(
    snapshot: dict[str, list[dict[str, str]]],
    *,
    confirmed_blanked_row_keys: set[tuple[str, str]],
    overrides: dict[str, dict[str, dict[str, Any]]] | None,
    preview_for_source_audit: bool = False,
) -> tuple[dict[str, list[dict[str, str]]], list[dict[str, Any]]]:
    """Check the import's parent graph and build an immutable strict-audit view.

    Only an exact owner-approved resurrection can project an actually used FK
    override. Source rows remain untouched. Non-approved generic overrides
    retain legacy import behavior but cannot manufacture strict source evidence.
    """
    importable_ids: dict[str, set[int]] = {sheet: set() for sheet in SOURCE_PARENT_FK_REQUIREMENTS}
    effective_snapshot = {sheet: [] for sheet in snapshot}
    applied_source_fk_overrides: list[dict[str, Any]] = []
    # Only expressly submitted, confirmed-blanked restoration requests must
    # materialize. Unused signed approvals are not themselves execution orders.
    requested_resurrections = {
        (sheet, row_key)
        for sheet, rows in (overrides or {}).items()
        for row_key in rows
        if (sheet, row_key) in confirmed_blanked_row_keys
    }
    matched_resurrections: set[tuple[str, str]] = set()
    for source_sheet, requirements in SOURCE_PARENT_FK_REQUIREMENTS.items():
        for raw_row in snapshot[source_sheet]:
            row = normalize_row(raw_row)
            effective_row = dict(row)
            legacy_id = parse_int(row.get("ID"))
            row_key = source_row_key(
                legacy_row_id=legacy_id, source_row_number_value=source_row_number(row)
            )
            identity = (source_sheet, row_key or "")
            is_confirmed_blanked = identity in confirmed_blanked_row_keys
            has_approved_resurrection = identity in requested_resurrections
            if has_approved_resurrection:
                matched_resurrections.add(identity)
            used_overrides: list[tuple[str, str, int, str]] = []
            materializable = True
            for field, parent_sheet, reason, optional in requirements:
                raw_parent = str(row.get(field) or "").strip()
                override_key = REMEDIATION_KEY_BY_REASON[reason]
                approved_parent_id = (
                    _get_override(overrides, source_sheet, row_key, override_key)
                    if has_approved_resurrection else None
                )
                # A signed FK value must identify an importable parent, even
                # if the original source FK is already resolvable. Otherwise
                # the importer silently discards a contradictory authorization.
                if (
                    approved_parent_id is not None
                    and approved_parent_id not in importable_ids[parent_sheet]
                ):
                    raise ConfirmedBlankedResurrectionError(
                        "Confirmed blanked source row "
                        f"{source_sheet}:{row_key} has approved {override_key}="
                        f"{approved_parent_id} but that parent is not importable. "
                        "Refusing an unused signed FK approval before schema creation."
                    )
                if optional and not raw_parent:
                    # _resolve_optional_legacy_fk returns None immediately for
                    # an empty Case FK. Even an exactly signed resurrection
                    # cannot make that resolver use the approved Case ID.
                    # Reject the contradictory contract rather than silently
                    # import an administrative Certificate in its place.
                    if has_approved_resurrection and _get_override(
                        overrides, source_sheet, row_key,
                        REMEDIATION_KEY_BY_REASON[reason],
                    ) is not None:
                        raise ConfirmedBlankedResurrectionError(
                            "Confirmed blanked source row "
                            f"{source_sheet}:{row_key} has an empty optional "
                            f"{field} but the approved override cannot be "
                            "applied by the importer's optional FK resolver. "
                            "Refusing to alter Certificate issuance basis implicitly."
                        )
                    continue
                parent_id = parse_int(raw_parent)
                if parent_id not in importable_ids[parent_sheet]:
                    replacement_id = _get_override(
                        overrides, source_sheet, row_key, override_key
                    )
                    if replacement_id in importable_ids[parent_sheet]:
                        parent_id = replacement_id
                        if has_approved_resurrection:
                            used_overrides.append((field, raw_parent, replacement_id, override_key))
                if parent_id not in importable_ids[parent_sheet]:
                    materializable = False
                    break
            if not materializable and has_approved_resurrection:
                raise ConfirmedBlankedResurrectionError(
                    "Confirmed blanked source row "
                    f"{source_sheet}:{row_key} has an approved resurrection "
                    "request but its source parents cannot be materialized. "
                    "Refusing an unapplied restoration before schema creation."
                )
            if materializable:
                if is_confirmed_blanked and not has_approved_resurrection:
                    if not preview_for_source_audit:
                        raise ConfirmedBlankedResurrectionError(
                            "Confirmed blanked source row "
                            f"{source_sheet}:{row_key} has importable source parents but "
                            "no explicit owner-approved resurrection override. "
                            "Refusing to import before schema creation or reset."
                        )
                else:
                    if has_approved_resurrection:
                        for field, raw_parent, replacement_id, override_key in used_overrides:
                            effective_row[field] = str(replacement_id)
                            applied_source_fk_overrides.append({
                                "source_sheet": source_sheet,
                                "source_row_key": row_key,
                                "source_field": field,
                                "raw_fk_value": raw_parent,
                                "effective_fk_value": replacement_id,
                                "approved_override_key": override_key,
                            })
                    if legacy_id is not None:
                        importable_ids[source_sheet].add(legacy_id)
            effective_snapshot[source_sheet].append(effective_row)
    unmatched_resurrections = sorted(requested_resurrections - matched_resurrections)
    if unmatched_resurrections:
        sheet, row_key = unmatched_resurrections[0]
        raise ConfirmedBlankedResurrectionError(
            "Approved restoration request for confirmed blanked source row "
            f"{sheet}:{row_key} was not found in the supplied snapshot. "
            "Refusing an unapplied resurrection before schema creation."
        )
    return effective_snapshot, applied_source_fk_overrides


def import_snapshot(
    session: Session,
    snapshot: dict[str, list[dict[str, str]]],
    remediation_overrides: dict[str, dict[str, dict[str, Any]]] | None = None,
    *,
    options: ImportExecutionOptions | None = None,
) -> dict[str, Any]:
    resolved_options = options or ImportExecutionOptions()
    _validate_snapshot_source_keys(snapshot)
    validate_snapshot_schema_lengths(snapshot)
    # Owner authorization precedes effective-population classification.
    # The standalone audit (without a signed override) still treats every
    # confirmed-blanked Certificate as excluded.
    confirmed_blanked_row_keys = load_confirmed_blanked_row_keys()
    approved_confirmed_blanked_resurrections = load_confirmed_blanked_resurrections()
    _validate_confirmed_blanked_override_contract(
        remediation_overrides,
        confirmed_blanked_row_keys=confirmed_blanked_row_keys,
        approved_resurrections=approved_confirmed_blanked_resurrections,
    )
    if resolved_options.strict_certificate_case_source_links:
        # Fail before schema creation, reset, or any persistent migration action.
        # Import the read-only owner locally to avoid an import-time dependency cycle.
        from backend.app.domain.legacy_certificate_case_source_audit import (
            audit_certificate_case_source_links,
        )

        approved_certificate_row_keys = set(
            (remediation_overrides or {}).get("db.cc", {})
        )
        reviewed_blanked_certificate_keys = {
            source_key
            for source_sheet, source_key in confirmed_blanked_row_keys
            if source_sheet == "db.cc"
            and source_key not in approved_certificate_row_keys
        }
        # Project only FKs actually used by an exactly owner-approved
        # resurrection. Do not reinterpret already-resolving Case references
        # or change the captured source. The default-mode guard still runs
        # below with its established fail-closed exception semantics.
        effective_source, projection_evidence = _validate_confirmed_blanked_source_materialization(
            snapshot,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            overrides=remediation_overrides,
            preview_for_source_audit=True,
        )
        source_link_report = audit_certificate_case_source_links(
            effective_source,
            excluded_certificate_row_keys=reviewed_blanked_certificate_keys,
        )
        if projection_evidence:
            raw_source_report = audit_certificate_case_source_links(
                snapshot,
                excluded_certificate_row_keys=reviewed_blanked_certificate_keys,
            )
            source_link_report["approved_source_fk_provenance"] = projection_evidence
            source_link_report["original_source_classification_counts"] = raw_source_report[
                "classification_counts"
            ]
            source_link_report["original_source_effective_anomalies"] = raw_source_report[
                "effective_anomalies"
            ]
        if (
            source_link_report["effective_anomalies"]
            or source_link_report["effective_parent_anomalies"]
            or source_link_report["excluded_importable_certificate_rows"]
        ):
            raise CertificateCaseSourceIntegrityError(source_link_report)
    # The ordinary importer and strict mode share the same validated owner
    # authorization. Check materialization before creating/resetting tables.
    _validate_confirmed_blanked_source_materialization(
        snapshot,
        confirmed_blanked_row_keys=confirmed_blanked_row_keys,
        overrides=remediation_overrides,
    )
    confirmed_blanked_null_key_budgets = load_confirmed_blanked_null_key_budgets()
    if resolved_options.ensure_schema:
        create_schema(session)
    if resolved_options.reset_existing_data:
        _reset_import_tables(session)
    taxonomy_artifact, taxonomy_version = _load_evaluation_scope_taxonomy(session)
    taxonomy_nodes = {
        (node.gxp_type, node.node_key): node
        for node in session.scalars(
            select(EvaluationScopeTaxonomyNode).where(
                EvaluationScopeTaxonomyNode.taxonomy_version_id == taxonomy_version.id
            )
        )
    }
    anomaly_rows: list[dict[str, Any]] = []
    # db.cso is the canonical owner of Site -> Company, even when an
    # independent db.dkkd Company FK was entered differently in Excel.
    site_owner_company_conflicts: list[dict[str, Any]] = []
    skipped_rows: dict[str, list[dict[str, Any]]] = {sheet: [] for sheet in snapshot}
    stats = ImportStats()

    company_ids: dict[int, str] = {}
    site_ids: dict[int, str] = {}
    case_ids: dict[int, str] = {}
    certificate_ids: dict[int, str] = {}
    change_ids: dict[int, str] = {}

    for raw_row in snapshot["db.cty"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        identity_key = _source_identity_key(legacy_id, row_number)
        expected_fields = {
            "legacy_company_id": legacy_id,
            "legacy_gmp_company_code": row.get("company_code_gmp") or None,
            "legacy_glp_company_code": row.get("company_code_glp") or None,
            "legacy_gmpbb_company_code": row.get("company_code_gmpbb") or None,
            "legal_name": row.get("company_name") or "(missing legacy company name)",
            "english_name": row.get("COMPANY NAME") or None,
            "short_name": row.get("company_short_name") or None,
            "legal_address": row.get("company_address") or None,
            "legal_address_en": row.get("LEGAL ADDRESS") or None,
            "is_inactive": bool(row.get("company_inactive_flag")),
        }
        entity = _ensure_entity(
            session,
            stats,
            table_name="company",
            model=Company,
            entity_type=LegacyEntityType.COMPANY,
            legacy_field_name="legacy_company_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: Company(**expected_fields),
            options=resolved_options,
        )
        if legacy_id is not None:
            company_ids[legacy_id] = entity.id

    for raw_row in snapshot["db.cso"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        company_id = _resolve_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.cso",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=row.get("company_legacy_id_ref", ""),
            reason="missing_company_fk",
            required_field="ID Cty",
            target_map=company_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if company_id is None:
            skipped_rows["db.cso"].append({"legacy_id": legacy_id, "reason": "missing_company_fk", "raw_fk": row.get("company_legacy_id_ref", "")})
            continue
        identity_key = _source_identity_key(legacy_id, row_number)
        expected_fields = {
            "legacy_site_id": legacy_id,
            "company_id": company_id,
            "legacy_gmp_site_code": row.get("site_code_gmp") or None,
            "legacy_glp_site_code": row.get("site_code_glp") or None,
            "legacy_gmpbb_site_code": row.get("site_code_gmpbb") or None,
            "site_name": row.get("site_name") or "(missing legacy site name)",
            "site_name_en": row.get("SITE NAME") or None,
            "site_address": row.get("site_address") or None,
            "site_address_en": row.get("SITE ADDRESS") or None,
            "province_name": row.get("province_name") or None,
            "short_name": row.get("company_short_name") or None,
            "foreign_investment_text": row.get("foreign_investment_text") or None,
            "contact_information": row.get("contact_information") or None,
            "facility_leader_name": row.get("facility_leader_name") or None,
            "professional_responsible_person_name": row.get("professional_responsible_person_name") or None,
            "quality_assurance_person_name": row.get("quality_assurance_person_name") or None,
            "current_status_text": row.get("inactive_status_text") or None,
        }
        entity = _ensure_entity(
            session,
            stats,
            table_name="site",
            model=Site,
            entity_type=LegacyEntityType.SITE,
            legacy_field_name="legacy_site_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: Site(**expected_fields),
            options=resolved_options,
        )
        company = session.get(Company, company_id)
        if company is None:
            raise ImportCollisionError(f"Missing company {company_id!r} while applying db.cso derived company fields")
        _apply_company_assigned_specialist(
            company=company,
            assigned_specialist_text=row.get("assigned_specialist_text"),
            legacy_company_id=parse_int(row.get("company_legacy_id_ref", "")),
            legacy_site_id=legacy_id,
        )
        if legacy_id is not None:
            site_ids[legacy_id] = entity.id

    for raw_row in snapshot["db.ktra"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        site_id = _resolve_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.ktra",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=row.get("site_legacy_id_ref", ""),
            reason="missing_site_fk",
            required_field="ID Cơ Sở",
            target_map=site_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if site_id is None:
            skipped_rows["db.ktra"].append({"legacy_id": legacy_id, "reason": "missing_site_fk", "raw_fk": row.get("site_legacy_id_ref", "")})
            continue
        submitted_at = parse_dt(row.get("submitted_at", ""))
        assessed_at = parse_dt(row.get("assessed_at", ""))
        inspection_period_result = parse_legacy_inspection_periods(row.get("inspected_at", ""))
        inspection_segments = (
            inspection_period_result.segments
            if inspection_period_result.state == InspectionPeriodSourceState.KNOWN
            else ()
        )
        # The old two-column view can represent one visit only.  Never invent
        # an enclosing range for disconnected source visits.
        inspection_period = (
            (inspection_segments[0].started_on, inspection_segments[0].ended_on)
            if len(inspection_segments) == 1
            else None
        )
        inspected_at = (
            datetime.combine(inspection_period[0], time.min)
            if inspection_period is not None
            else None
        )
        identity_key = _source_identity_key(legacy_id, row_number)
        normalized_gxp_type = normalize_inspection_gxp_type(row.get("inspection_gxp_type"))
        expected_fields = {
            "legacy_inspection_id": legacy_id,
            "site_id": site_id,
            "gxp_type": normalized_gxp_type or str(row.get("inspection_gxp_type") or "").strip() or "UNKNOWN",
            "legacy_inspection_code": (
                f"KT-{legacy_id}-{normalized_gxp_type}" if legacy_id is not None and normalized_gxp_type is not None else None
            ),
            "scope_code": row.get("scope_code") or None,
            "applicable_standard": row.get("applicable_standard") or None,
            "inspection_type": row.get("inspection_type") or None,
            # db.ktra.Kết quả and B. bản are not issuance evidence. Even
            # a subsequently imported db.cc certificate must be evaluated by
            # its Certificate owner, not by a guessed initial Case state.
            # Preserve APPLICATION_RECEIVED as the import-safe starting state;
            # historical lifecycle reconciliation requires dated source evidence.
            "state": CaseState.APPLICATION_RECEIVED,
            "opened_year": submitted_at.year if submitted_at else None,
        }
        entity = _ensure_entity(
            session,
            stats,
            table_name="case",
            model=Case,
            entity_type=LegacyEntityType.CASE,
            legacy_field_name="legacy_inspection_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: Case(**expected_fields),
            options=resolved_options,
        )
        if legacy_id is not None:
            case_ids[legacy_id] = entity.id
        _import_case_evaluation_scope(
            session,
            case=entity,
            raw_value=row.get("evaluation_scope_raw", ""),
            taxonomy=taxonomy_artifact,
            version=taxonomy_version,
            taxonomy_nodes=taxonomy_nodes,
            options=resolved_options,
        )
        _ensure_single_child(
            session,
            stats,
            table_name="case_application",
            model=CaseApplication,
            filters={"case_id": entity.id},
            expected_fields={
                "case_id": entity.id,
                "submitted_on": submitted_at,
                "dossier_code": row.get("dossier_code") or None,
                "dossier_reference": row.get("decision_reference") or None,
                "applicant_name": None,
            },
            build_entity=lambda: CaseApplication(
                case_id=entity.id,
                submitted_on=submitted_at,
                dossier_code=row.get("dossier_code") or None,
                dossier_reference=row.get("decision_reference") or None,
            ),
            options=resolved_options,
        )
        _ensure_single_child(
            session,
            stats,
            table_name="case_assessment",
            model=CaseAssessment,
            filters={"case_id": entity.id},
            expected_fields={
                "case_id": entity.id,
                "assessed_on": assessed_at,
                "assessor_name": row.get("assessor_name") or None,
                # db.ktra.Kết quả is the dossier assessment, distinct from Đ. giá.
                "assessment_result": row.get("assessment_result") or None,
                "notes": None,
            },
            build_entity=lambda: CaseAssessment(
                case_id=entity.id,
                assessed_on=assessed_at,
                assessor_name=row.get("assessor_name") or None,
                assessment_result=row.get("assessment_result") or None,
            ),
            options=resolved_options,
        )
        minutes_raw = row.get("bbkt_reference") or None
        minutes_records = parse_source_minutes(minutes_raw)
        minutes_scalar = minutes_records[0] if len(minutes_records) == 1 else {}
        minutes_fields = {
            "minutes_recorded_on": minutes_scalar.get("recorded_on"),
            "minutes_recorded_time": minutes_scalar.get("recorded_time"),
            "minutes_legacy_raw": minutes_raw,
        }
        existing_outcome = session.scalar(select(InspectionOutcome).filter_by(case_id=entity.id))
        outcome = _ensure_single_child(
            session,
            stats,
            table_name="inspection_outcome",
            model=InspectionOutcome,
            filters={"case_id": entity.id},
            expected_fields={
                "case_id": entity.id,
                "inspected_on": inspection_period[0] if inspection_period is not None else None,
                "inspected_to_on": inspection_period[1] if inspection_period is not None else None,
                "inspection_period_state": inspection_period_result.state.value,
                "decision_reference": row.get("decision_reference") or None,
                "bbkt_reference": row.get("bbkt_reference") or None,
                **minutes_fields,
                "outcome_result": normalize_legacy_inspection_grade(row.get("outcome_result")) or None,
            },
            build_entity=lambda: InspectionOutcome(
                case_id=entity.id,
                inspected_on=inspection_period[0] if inspection_period is not None else None,
                inspected_to_on=inspection_period[1] if inspection_period is not None else None,
                inspection_period_state=inspection_period_result.state.value,
                decision_reference=row.get("decision_reference") or None,
                bbkt_reference=row.get("bbkt_reference") or None,
                **minutes_fields,
                outcome_result=normalize_legacy_inspection_grade(row.get("outcome_result")) or None,
            ),
            options=resolved_options,
        )
        existing_minutes = list(session.scalars(
            select(InspectionMinutesRecord)
            .where(InspectionMinutesRecord.inspection_outcome_id == outcome.id)
            .order_by(InspectionMinutesRecord.ordinal)
        ))
        if existing_outcome is not None:
            actual_minutes = [
                {key: getattr(record, key) for key in (
                    "ordinal", "recorded_on", "recorded_time", "precision",
                    "source_format", "legacy_raw",
                )} for record in existing_minutes
            ]
            if actual_minutes != minutes_records:
                raise ImportCollisionError("inspection_minutes_record source sequence differs; historical repair not authorized")
        else:
            for record in minutes_records:
                session.add(InspectionMinutesRecord(inspection_outcome_id=outcome.id, **record))
                stats.record_inserted("inspection_minutes_record")
            session.flush()
        _ensure_inspection_period_segments(
            session,
            stats,
            inspection_outcome_id=outcome.id,
            segments=inspection_segments,
            options=resolved_options,
            outcome_was_existing=existing_outcome is not None,
        )
        if submitted_at:
            _ensure_inspection_event(
                session,
                stats,
                case_id=entity.id,
                event_type=InspectionEventType.APPLICATION_SUBMITTED,
                occurred_at=submitted_at,
                payload=row.get("dossier_code") or None,
                options=resolved_options,
            )
        if assessed_at:
            _ensure_inspection_event(
                session,
                stats,
                case_id=entity.id,
                event_type=InspectionEventType.ASSESSMENT_COMPLETED,
                occurred_at=assessed_at,
                payload=row.get("assessment_result") or None,
                options=resolved_options,
            )
        if inspected_at:
            _ensure_inspection_event(
                session,
                stats,
                case_id=entity.id,
                event_type=InspectionEventType.INSPECTION_EXECUTED,
                occurred_at=inspected_at,
                payload=row.get("decision_reference") or None,
                options=resolved_options,
            )

    for raw_row in snapshot["db.cc"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        raw_case_fk = row.get("inspection_case_legacy_id_ref", "")
        case_id = _resolve_optional_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.cc",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=raw_case_fk,
            reason="missing_case_fk",
            required_field="ID Đợt KTRA",
            target_map=case_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if str(raw_case_fk or "").strip() and case_id is None:
            skipped_rows["db.cc"].append({"legacy_id": legacy_id, "reason": "missing_case_fk", "raw_fk": raw_case_fk})
            continue
        site_id = _resolve_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.cc",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=row.get("site_legacy_id_ref", ""),
            reason="missing_site_fk",
            required_field="ID Cơ Sở",
            target_map=site_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if site_id is None:
            skipped_rows["db.cc"].append({"legacy_id": legacy_id, "reason": "missing_site_fk", "raw_fk": row.get("site_legacy_id_ref", "")})
            continue
        identity_key = _source_identity_key(legacy_id, row_number)
        certificate_standard = row.get("certificate_standard") or row.get("applicable_standard") or None
        expected_fields = {
            "legacy_certificate_id": legacy_id,
            "case_id": case_id,
            "site_id": site_id,
            "certificate_type": row.get("certificate_type") or "UNKNOWN",
            "line_code": row.get("scope_code") or None,
            "issuance_basis": "inspection_case" if case_id is not None else "administrative_no_inspection",
            "latest_flag": is_latest_flag(row.get("latest_flag", "")),
            "latest_legacy_certificate_id": parse_int(row.get("latest_legacy_id", "")),
        }
        entity = _ensure_entity(
            session,
            stats,
            table_name="certificate",
            model=Certificate,
            entity_type=LegacyEntityType.CERTIFICATE,
            legacy_field_name="legacy_certificate_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: Certificate(**expected_fields),
            options=resolved_options,
        )
        if legacy_id is not None:
            certificate_ids[legacy_id] = entity.id
        version = _ensure_single_child(
            session,
            stats,
            table_name="certificate_version",
            model=CertificateVersion,
            filters={"certificate_id": entity.id, "version_no": 1},
            expected_fields={
                "certificate_id": entity.id,
                "version_no": 1,
                "issue_date": parse_date(row.get("certificate_issue_date", "")),
                "expiry_date": parse_date(row.get("certificate_expiry_date", "") or row.get("certificate_valid_until", "")),
                "certificate_number": row.get("certificate_number") or None,
                "applicable_standard": certificate_standard,
                "issuing_authority": row.get("certificate_issuer") or None,
                "is_latest_version": True,
            },
            build_entity=lambda: CertificateVersion(
                certificate_id=entity.id,
                version_no=1,
                issue_date=parse_date(row.get("certificate_issue_date", "")),
                expiry_date=parse_date(row.get("certificate_expiry_date", "") or row.get("certificate_valid_until", "")),
                certificate_number=row.get("certificate_number") or None,
                applicable_standard=certificate_standard,
                issuing_authority=row.get("certificate_issuer") or None,
                is_latest_version=True,
            ),
            options=resolved_options,
        )
        certificate_scope_text = str(row.get("certificate_scope_text") or "").strip()
        if certificate_scope_text:
            _ensure_certificate_scopes(
                session,
                stats,
                certificate_version_id=version.id,
                scope_texts=[certificate_scope_text],
                options=resolved_options,
            )
        if entity.case_id is not None:
            _ensure_inspection_event(
                session,
                stats,
                case_id=entity.case_id,
                event_type=InspectionEventType.CERTIFICATE_ISSUED,
                occurred_at=None,
                payload=row.get("certificate_type") or None,
                options=resolved_options,
            )

    for raw_row in snapshot["db.dkkd"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        site_id = _resolve_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.dkkd",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=row.get("site_legacy_id_ref", ""),
            reason="missing_site_fk",
            required_field="ID Cơ Sở",
            target_map=site_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if site_id is None:
            skipped_rows["db.dkkd"].append({"legacy_id": legacy_id, "reason": "missing_site_fk", "raw_fk": row.get("site_legacy_id_ref", "")})
            continue
        # Site ID and its owning Company are sourced exclusively from db.cso.
        # Preserve the original db.dkkd ID CTY in the imported source evidence,
        # but never let it override canonical Site.company_id.
        site_owner = session.get(Site, site_id)
        if site_owner is None or site_owner.company_id is None:
            raise ImportCollisionError("Resolved db.dkkd Site has no canonical db.cso Company owner")
        owner_company = session.get(Company, site_owner.company_id)
        if owner_company is None or owner_company.legacy_company_id is None:
            raise ImportCollisionError("Canonical db.cso Site owner has no original db.cty identity")
        company_id = site_owner.company_id
        source_company_id = parse_int(row.get("company_legacy_id_ref", ""))
        if source_company_id != owner_company.legacy_company_id:
            site_owner_company_conflicts.append({
                "source_sheet": "db.dkkd",
                "legacy_dkkd_id": legacy_id,
                "source_row_number": row_number,
                "site_legacy_id": site_owner.legacy_site_id,
                "original_ddk_company_legacy_id": source_company_id,
                "canonical_site_owner_company_legacy_id": owner_company.legacy_company_id,
                "resolution": "CANONICAL_SITE_OWNER_FROM_DB_CSO",
                "source_value_unchanged": True,
            })
        identity_key = _source_identity_key(legacy_id, row_number)
        expected_fields = {
            "legacy_dkkd_id": legacy_id,
            "site_id": site_id,
            "company_id": company_id,
            "latest_flag": is_latest_flag(row.get("latest_flag", "")),
            "latest_legacy_dkkd_id": parse_int(row.get("latest_legacy_id", "")),
            "replaces_legacy_dkkd_id": parse_int(row.get("THAY THẾ GIẤY ID", "")),
            "replaced_by_legacy_dkkd_id": parse_int(row.get("BỊ THAY THẾ BỞI GIẤY ID", "")),
        }
        entity = _ensure_entity(
            session,
            stats,
            table_name="business_eligibility_certificate",
            model=BusinessEligibilityCertificate,
            entity_type=LegacyEntityType.BUSINESS_ELIGIBILITY,
            legacy_field_name="legacy_dkkd_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: BusinessEligibilityCertificate(**expected_fields),
            options=resolved_options,
        )
        version = _ensure_single_child(
            session,
            stats,
            table_name="business_eligibility_version",
            model=BusinessEligibilityVersion,
            filters={"business_eligibility_certificate_id": entity.id, "version_no": 1},
            expected_fields={
                "business_eligibility_certificate_id": entity.id,
                "version_no": 1,
                "certificate_number": row.get("certificate_number") or None,
                "issued_on": parse_date(row.get("certificate_issue_date", "")),
                "expires_on": None,
                "professional_responsible_person_name": row.get("professional_responsible_person_name") or None,
                "quality_assurance_person_name": row.get("quality_assurance_person_name") or None,
                "professional_qualification_text": row.get("business_eligibility_professional_qualification_text") or None,
                "professional_license_number": row.get("business_eligibility_professional_license_number") or None,
                "professional_license_issued_on": parse_date(row.get("business_eligibility_professional_license_issued_on", "")),
                "professional_license_issuer": row.get("business_eligibility_professional_license_issuer") or None,
                "responsible_license_issued_on": parse_date(row.get("business_eligibility_responsible_license_issued_on", "")),
                "responsible_license_issuer": row.get("business_eligibility_responsible_license_issuer") or None,
                "decision_reference": row.get("business_eligibility_decision_reference") or None,
                "issuance_sequence_text": row.get("business_eligibility_issuance_sequence_text") or None,
                "issuance_history_text": row.get("business_eligibility_issuance_history_text") or None,
                "business_activity_text": row.get("business_eligibility_business_activity_text") or None,
                "current_status_text": None,
                "handled_by_name": row.get("business_eligibility_handled_by_name") or None,
                "application_dossier_reference": row.get("business_eligibility_application_dossier_reference") or None,
                "notes": row.get("GHI CHÚ") or None,
            },
            build_entity=lambda: BusinessEligibilityVersion(
                business_eligibility_certificate_id=entity.id,
                version_no=1,
                certificate_number=row.get("certificate_number") or None,
                issued_on=parse_date(row.get("certificate_issue_date", "")),
                professional_responsible_person_name=row.get("professional_responsible_person_name") or None,
                quality_assurance_person_name=row.get("quality_assurance_person_name") or None,
                professional_qualification_text=row.get("business_eligibility_professional_qualification_text") or None,
                professional_license_number=row.get("business_eligibility_professional_license_number") or None,
                professional_license_issued_on=parse_date(row.get("business_eligibility_professional_license_issued_on", "")),
                professional_license_issuer=row.get("business_eligibility_professional_license_issuer") or None,
                responsible_license_issued_on=parse_date(row.get("business_eligibility_responsible_license_issued_on", "")),
                responsible_license_issuer=row.get("business_eligibility_responsible_license_issuer") or None,
                decision_reference=row.get("business_eligibility_decision_reference") or None,
                issuance_sequence_text=row.get("business_eligibility_issuance_sequence_text") or None,
                issuance_history_text=row.get("business_eligibility_issuance_history_text") or None,
                business_activity_text=row.get("business_eligibility_business_activity_text") or None,
                current_status_text=None,
                handled_by_name=row.get("business_eligibility_handled_by_name") or None,
                application_dossier_reference=row.get("business_eligibility_application_dossier_reference") or None,
                notes=row.get("GHI CHÚ") or None,
            ),
            options=resolved_options,
        )
        for part in (row.get("linked_certificate_ids") or "").split(";"):
            cert_legacy_id = parse_int(part)
            if cert_legacy_id is None or cert_legacy_id not in certificate_ids:
                continue
            _ensure_business_eligibility_link(
                session,
                stats,
                business_eligibility_version_id=version.id,
                certificate_id=certificate_ids[cert_legacy_id],
                options=resolved_options,
            )

    for raw_row in snapshot["db.Tdoi"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        site_id = _resolve_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.Tdoi",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=row.get("site_legacy_id_ref", ""),
            reason="missing_site_fk",
            required_field="ID Cơ Sở",
            target_map=site_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if site_id is None:
            skipped_rows["db.Tdoi"].append({"legacy_id": legacy_id, "reason": "missing_site_fk", "raw_fk": row.get("site_legacy_id_ref", "")})
            continue
        identity_key = _source_identity_key(legacy_id, row_number)
        expected_fields = {
            "legacy_change_request_id": legacy_id,
            "site_id": site_id,
            "scope_label": row.get("change_scope_label") or None,
            "description": row.get("change_description") or None,
            "submitted_on": parse_date(row.get("submitted_at", "")),
            "requester_name": row.get("requester_name") or None,
            "state": ChangeRequestState.EFFECTIVE if row.get("effective_on") else ChangeRequestState.RECEIVED,
        }
        entity = _ensure_entity(
            session,
            stats,
            table_name="change_request",
            model=ChangeRequest,
            entity_type=LegacyEntityType.CHANGE_REQUEST,
            legacy_field_name="legacy_change_request_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: ChangeRequest(**expected_fields),
            options=resolved_options,
        )
        if legacy_id is not None:
            change_ids[legacy_id] = entity.id
        _ensure_single_child(
            session,
            stats,
            table_name="change_approval",
            model=ChangeApproval,
            filters={"change_request_id": entity.id},
            expected_fields={
                "change_request_id": entity.id,
                "handled_on": parse_date(row.get("handled_on", "")),
                "handled_by_name": row.get("handled_by_name") or None,
                "result_label": row.get("assessment_result") or None,
                "effective_on": parse_date(row.get("effective_on", "")),
                "approval_reference": row.get("approval_reference") or None,
            },
            build_entity=lambda: ChangeApproval(
                change_request_id=entity.id,
                handled_on=parse_date(row.get("handled_on", "")),
                handled_by_name=row.get("handled_by_name") or None,
                result_label=row.get("assessment_result") or None,
                effective_on=parse_date(row.get("effective_on", "")),
                approval_reference=row.get("approval_reference") or None,
            ),
            options=resolved_options,
        )

    for raw_row in snapshot["db.Tdoi2"]:
        row = normalize_row(raw_row)
        legacy_id = parse_int(row.get("ID", ""))
        row_number = source_row_number(row)
        change_request_id = _resolve_legacy_fk(
            session,
            stats,
            resolved_options,
            anomaly_rows,
            remediation_overrides,
            source_sheet="db.Tdoi2",
            legacy_row_id=legacy_id,
            source_row_number_value=row_number,
            raw_value=row.get("change_request_legacy_id_ref", ""),
            reason="missing_change_request_fk",
            required_field="ID Gốc",
            target_map=change_ids,
            confirmed_blanked_row_keys=confirmed_blanked_row_keys,
            confirmed_blanked_null_key_budgets=confirmed_blanked_null_key_budgets,
        )
        if change_request_id is None:
            skipped_rows["db.Tdoi2"].append({"legacy_id": legacy_id, "reason": "missing_change_request_fk", "raw_fk": row.get("change_request_legacy_id_ref", "")})
            continue
        identity_key = _source_identity_key(legacy_id, row_number)
        expected_fields = {
            "legacy_change_detail_id": legacy_id,
            "change_request_id": change_request_id,
            "classification_id": parse_int(row.get("classification_id", "")),
            "classification_label": row.get("classification_label") or None,
            "approval_status": row.get("approval_status") or None,
            "old_value": row.get("old_value") or None,
            "new_value": row.get("new_value") or None,
            "note": row.get("note") or None,
        }
        _ensure_entity(
            session,
            stats,
            table_name="change_request_detail",
            model=ChangeRequestDetail,
            entity_type=None,
            legacy_field_name="legacy_change_detail_id",
            identity_key=identity_key,
            expected_fields=expected_fields,
            build_entity=lambda expected_fields=expected_fields: ChangeRequestDetail(**expected_fields),
            options=resolved_options,
        )

    _ensure_audit_event(session, stats, options=resolved_options)
    session.flush()
    report = build_reconciliation(
        session,
        snapshot,
        skipped_rows,
        anomaly_rows,
        remediation_overrides or {},
        stats=stats,
    )
    # Explicit source-vs-canonical reconciliation, not hidden FK normalization.
    report["site_owner_company_conflicts"] = site_owner_company_conflicts
    report["site_owner_company_conflict_count"] = len(site_owner_company_conflicts)
    return report


def _load_evaluation_scope_taxonomy(session: Session) -> tuple[dict[str, Any], EvaluationScopeTaxonomyVersion]:
    artifact = json.loads(EVALUATION_SCOPE_TAXONOMY_PATH.read_text(encoding="utf-8"))
    validate_taxonomy_integrity(artifact)
    version = session.scalar(select(EvaluationScopeTaxonomyVersion).where(EvaluationScopeTaxonomyVersion.taxonomy_content_sha256 == artifact["taxonomy_content_sha256"]))
    if version is not None:
        return artifact, version
    version = EvaluationScopeTaxonomyVersion(taxonomy_content_sha256=artifact["taxonomy_content_sha256"], source_workbook_sha256=artifact.get("source_workbook_sha256"), schema_version=artifact["schema_version"])
    session.add(version)
    session.flush()
    pending: list[tuple[dict[str, Any], str | None]] = []
    for definition in artifact["named_ranges"].values():
        gxp_type = definition["gxp_type"]
        for row in definition["rows"]:
            key = row["key"]
            parent_key = key.rsplit(".", 1)[0] if "." in key else None
            pending.append(
                (
                    {
                        "id": str(uuid4()),
                        "taxonomy_version_id": version.id,
                        "parent_node_id": None,
                        "gxp_type": gxp_type,
                        "source_name": definition["source_name"],
                        "node_key": key,
                        "description": row["description"],
                        "hint": row["hint"] or None,
                        "main_topic": row["main_topic"] or None,
                        "short_render": row["short_render"] or None,
                        "no_expand": row["no_expand"] or None,
                        "source_order": row["source_order"],
                        "source_excel_row": row["source_excel_row"],
                    },
                    parent_key,
                )
            )
    node_ids = {
        (row["gxp_type"], row["node_key"]): row["id"]
        for row, _ in pending
    }
    for row, parent_key in pending:
        if parent_key is not None:
            parent_id = node_ids.get((row["gxp_type"], parent_key))
            if parent_id is None:
                raise ImportCollisionError(
                    f"Taxonomy node {row['node_key']!r} has no authoritative parent {parent_key!r}."
                )
            row["parent_node_id"] = parent_id
    insert_rows = sorted(
        (row for row, _ in pending),
        key=lambda row: (
            row["gxp_type"],
            row["node_key"].count("."),
            row["source_order"],
        ),
    )
    # Use Core executemany with explicit UUIDs so taxonomy seeding does not
    # depend on ORM ordered INSERT..RETURNING UUID sentinel correlation.
    session.execute(EvaluationScopeTaxonomyNode.__table__.insert(), insert_rows)
    session.flush()
    return artifact, version


def _import_case_evaluation_scope(
    session: Session,
    *,
    case: Case,
    raw_value: str,
    taxonomy: dict[str, Any],
    version: EvaluationScopeTaxonomyVersion,
    taxonomy_nodes: dict[tuple[str, str], EvaluationScopeTaxonomyNode],
    options: ImportExecutionOptions,
) -> None:
    parsed = parse_legacy_evaluation_scope(raw_value, gxp_type=case.gxp_type, taxonomy=taxonomy)
    if parsed["classification"] == "BLANK":
        return
    existing = session.scalar(
        select(CaseEvaluationScope).where(CaseEvaluationScope.case_id == case.id)
    )
    if existing is not None:
        if not options.allow_existing_records:
            raise ImportCollisionError(
                f"Case {case.legacy_inspection_id!r} already has a canonical evaluation scope; "
                "reset the target before importing."
            )
        if (
            existing.source_classification != parsed["classification"]
            or existing.raw_legacy_value != parsed["raw_value"]
        ):
            raise ImportCollisionError(
                f"Existing canonical evaluation scope does not match case {case.legacy_inspection_id!r}."
            )
        return
    scope = CaseEvaluationScope(
        case_id=case.id,
        taxonomy_version_id=version.id if parsed["classification"].startswith("STRUCTURED") and parsed["taxonomy_validation"]["status"] == "available" else None,
        source_classification=parsed["classification"],
        raw_legacy_value=parsed["raw_value"],
        rendered_prose=parsed["rendered_prose"] or None,
        limitation_text=parsed["limitation_text"],
    )
    session.add(scope)
    session.flush()
    if parsed["classification"] == "PROSE_ONLY":
        return
    if parsed["classification"] != "STRUCTURED_VALID" or parsed["taxonomy_validation"]["status"] != "available":
        raise ImportCollisionError(f"Cannot canonically import evaluation scope for case {case.legacy_inspection_id!r}: {parsed['classification']}")
    for parsed_block in parsed["scopes"]:
        block = CaseEvaluationScopeBlock(case_evaluation_scope_id=scope.id, ordinal=parsed_block["source_order"], name=parsed_block["name"] or None, note=parsed_block["note"] or None, raw_block_value=parsed_block["raw_value"])
        session.add(block)
        session.flush()
        for item in parsed_block["selected_nodes"]:
            if item["taxonomy_status"] != "KNOWN_NODE":
                raise ImportCollisionError(f"Unresolved evaluation-scope node {item['key']!r} for case {case.legacy_inspection_id!r}")
            node = taxonomy_nodes.get((case.gxp_type, item["key"]))
            if node is None:
                raise ImportCollisionError(f"Missing seeded taxonomy node {item['key']!r}")
            session.add(CaseEvaluationScopeSelection(block_id=block.id, taxonomy_node_id=node.id, source_order=item["source_order"], custom_description=item["description"], node_key_snapshot=node.node_key, taxonomy_description_snapshot=node.description))
        for item in parsed_block["unkeyed_entries"]:
            session.add(CaseEvaluationScopeUnkeyedEntry(block_id=block.id, source_order=item["source_order"], text=item["text"]))


def build_reconciliation(
    session: Session,
    snapshot: dict[str, list[dict[str, str]]],
    skipped_rows: dict[str, list[dict[str, Any]]],
    anomaly_rows: list[dict[str, Any]],
    remediation_overrides: dict[str, dict[str, dict[str, Any]]],
    *,
    stats: ImportStats | None = None,
) -> dict[str, Any]:
    resolved_stats = stats or ImportStats()
    excluded_rows_by_sheet: dict[str, list[dict[str, Any]]] = {}
    for row in anomaly_rows:
        if row.get("status") != "excluded_confirmed_blanked":
            continue
        excluded_rows_by_sheet.setdefault(row["source_sheet"], []).append(
            {
                "source_row_key": row.get("source_row_key"),
                "legacy_row_id": row.get("legacy_row_id"),
                "reason": row.get("reason"),
                "status": row.get("status"),
            }
        )

    target_counts = {
        source_name: session.scalar(select(func.count()).select_from(model))
        for source_name, model in PRIMARY_TARGET_MAP.items()
    }
    source_counts = {source_name: len(rows) for source_name, rows in snapshot.items()}
    excluded_row_counts = {sheet: len(rows) for sheet, rows in excluded_rows_by_sheet.items()}
    effective_source_counts = {
        source_name: source_counts[source_name] - excluded_row_counts.get(source_name, 0)
        for source_name in PRIMARY_TARGET_MAP
    }
    mismatches = {
        source_name: {"source_count": source_counts[source_name], "target_count": target_counts[source_name]}
        for source_name in PRIMARY_TARGET_MAP
        if source_counts[source_name] != target_counts[source_name]
    }
    effective_mismatches = {
        source_name: {
            "effective_source_count": effective_source_counts[source_name],
            "target_count": target_counts[source_name],
            "excluded_count": excluded_row_counts.get(source_name, 0),
        }
        for source_name in PRIMARY_TARGET_MAP
        if effective_source_counts[source_name] != target_counts[source_name]
    }
    applied_override_count = sum(1 for row in anomaly_rows if row["status"] == "overridden")
    unresolved_anomaly_counts = {
        source_name: sum(
            1
            for row in anomaly_rows
            if row["source_sheet"] == source_name and row.get("status") not in {"excluded_confirmed_blanked", "overridden"}
        )
        for source_name in PRIMARY_TARGET_MAP
    }
    imported_row_counts = {
        source_name: source_counts[source_name] - len(skipped_rows.get(source_name, []))
        for source_name in PRIMARY_TARGET_MAP
    }
    source_balance = {
        source_name: {
            "source_count": source_counts[source_name],
            "imported_count": imported_row_counts[source_name],
            "intentionally_skipped_count": excluded_row_counts.get(source_name, 0),
            "unresolved_count": unresolved_anomaly_counts.get(source_name, 0),
            "skipped_count": len(skipped_rows.get(source_name, [])),
            "balanced": imported_row_counts[source_name] + len(skipped_rows.get(source_name, [])) == source_counts[source_name],
        }
        for source_name in PRIMARY_TARGET_MAP
    }
    return {
        "source_counts": source_counts,
        "effective_source_counts": effective_source_counts,
        "target_counts": target_counts,
        "mismatches": mismatches,
        "effective_mismatches": effective_mismatches,
        "skipped_rows": {sheet: len(rows) for sheet, rows in skipped_rows.items() if rows},
        "skipped_row_samples": {sheet: rows[:10] for sheet, rows in skipped_rows.items() if rows},
        "excluded_rows": excluded_row_counts,
        "excluded_row_samples": {sheet: rows[:10] for sheet, rows in excluded_rows_by_sheet.items()},
        "anomaly_rows": anomaly_rows,
        "applied_override_count": applied_override_count,
        "remediation_override_keys": sorted(remediation_overrides.keys()),
        "inserted_counts": dict(sorted(resolved_stats.inserted_counts.items())),
        "existing_counts": dict(sorted(resolved_stats.existing_counts.items())),
        "source_balance": source_balance,
        "derived_counts": {
            "evaluation_scope_taxonomy_version": session.scalar(
                select(func.count()).select_from(EvaluationScopeTaxonomyVersion)
            ),
            "evaluation_scope_taxonomy_node": session.scalar(
                select(func.count()).select_from(EvaluationScopeTaxonomyNode)
            ),
            "case_evaluation_scope": session.scalar(
                select(func.count()).select_from(CaseEvaluationScope)
            ),
            "case_evaluation_scope_block": session.scalar(
                select(func.count()).select_from(CaseEvaluationScopeBlock)
            ),
            "case_evaluation_scope_selection": session.scalar(
                select(func.count()).select_from(CaseEvaluationScopeSelection)
            ),
            "case_evaluation_scope_unkeyed_entry": session.scalar(
                select(func.count()).select_from(CaseEvaluationScopeUnkeyedEntry)
            ),
            "case_application": session.scalar(select(func.count()).select_from(CaseApplication)),
            "case_assessment": session.scalar(select(func.count()).select_from(CaseAssessment)),
            "inspection_outcome": session.scalar(select(func.count()).select_from(InspectionOutcome)),
            "inspection_event": session.scalar(select(func.count()).select_from(InspectionEvent)),
            "certificate_version": session.scalar(select(func.count()).select_from(CertificateVersion)),
            "certificate_scope": session.scalar(select(func.count()).select_from(CertificateScope)),
            "business_eligibility_version": session.scalar(select(func.count()).select_from(BusinessEligibilityVersion)),
            "business_eligibility_certificate_link": session.scalar(select(func.count()).select_from(BusinessEligibilityCertificateLink)),
            "change_approval": session.scalar(select(func.count()).select_from(ChangeApproval)),
            "legacy_id_map": session.scalar(select(func.count()).select_from(LegacyIdMap)),
            "migration_anomaly": session.scalar(select(func.count()).select_from(MigrationAnomaly)),
        },
    }


@dataclass
class Phase2Result:
    database_url: str
    reconciliation: dict[str, Any]
    report_path: Path


def import_workbook_to_database(
    session: Session,
    workbook_path: str | Path,
    report_path: str | Path,
    remediation_overrides: dict[str, dict[str, dict[str, Any]]] | None = None,
    *,
    options: ImportExecutionOptions | None = None,
) -> Phase2Result:
    snapshot = read_core_sheet_rows(workbook_path)
    reconciliation = import_snapshot(session, snapshot, remediation_overrides=remediation_overrides, options=options)
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Phase 2 Reconciliation Report", "", "## Source vs target counts", ""]
    for source_name in PRIMARY_TARGET_MAP:
        lines.append(f"- `{source_name}`: source `{reconciliation['source_counts'][source_name]}`, target `{reconciliation['target_counts'][source_name]}`")
    lines.extend(["", "## Effective source vs target counts", ""])
    for source_name in PRIMARY_TARGET_MAP:
        lines.append(
            f"- `{source_name}`: effective source `{reconciliation['effective_source_counts'][source_name]}`, "
            f"target `{reconciliation['target_counts'][source_name]}`, "
            f"excluded `{reconciliation['excluded_rows'].get(source_name, 0)}`"
        )
    lines.extend(["", "## Derived target counts", ""])
    for key, value in reconciliation["derived_counts"].items():
        lines.append(f"- `{key}`: `{value}`")
    lines.extend(["", "## Mismatches", ""])
    if reconciliation["mismatches"]:
        for key, value in reconciliation["mismatches"].items():
            lines.append(f"- `{key}`: source `{value['source_count']}`, target `{value['target_count']}`")
    else:
        lines.append("- none")
    lines.extend(["", "## Effective mismatches after confirmed exclusions", ""])
    if reconciliation["effective_mismatches"]:
        for key, value in reconciliation["effective_mismatches"].items():
            lines.append(
                f"- `{key}`: effective source `{value['effective_source_count']}`, "
                f"target `{value['target_count']}`, excluded `{value['excluded_count']}`"
            )
    else:
        lines.append("- none")
    lines.extend(["", "## Skipped rows", ""])
    if reconciliation["skipped_rows"]:
        for key, value in reconciliation["skipped_rows"].items():
            lines.append(f"- `{key}`: skipped `{value}`")
    else:
        lines.append("- none")
    lines.extend(["", "## Confirmed excluded blanked rows", ""])
    if reconciliation["excluded_rows"]:
        for key, value in reconciliation["excluded_rows"].items():
            lines.append(f"- `{key}`: excluded `{value}`")
    else:
        lines.append("- none")
    lines.extend(["", "## Overrides", "", f"- applied overrides: `{reconciliation['applied_override_count']}`"])
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return Phase2Result(str(session.get_bind().url), reconciliation, report_path)
