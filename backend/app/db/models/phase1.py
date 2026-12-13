from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, UUID_TEXT_SAFE
from backend.app.db.enums import (
    AuditActorType,
    CaseState,
    ChangeRequestState,
    DocumentGenerationStatus,
    DocumentVariantType,
    InspectionEventType,
    LegacyEntityType,
    StorageResolutionStatus,
)


class VersionedMixin:
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": row_version}


class Company(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "company"

    legacy_company_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    legacy_gmp_company_code: Mapped[str | None] = mapped_column(String(32))
    legacy_glp_company_code: Mapped[str | None] = mapped_column(String(32))
    legacy_gmpbb_company_code: Mapped[str | None] = mapped_column(String(32))
    legal_name: Mapped[str] = mapped_column(String(512), nullable=False)
    english_name: Mapped[str | None] = mapped_column(String(512))
    short_name: Mapped[str | None] = mapped_column(String(128))
    legal_address: Mapped[str | None] = mapped_column(Text)
    legal_address_en: Mapped[str | None] = mapped_column(Text)
    assigned_specialist_text: Mapped[str | None] = mapped_column(Text)
    is_inactive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class Site(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "site"

    legacy_site_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("company.id"), nullable=False, index=True)
    legacy_gmp_site_code: Mapped[str | None] = mapped_column(String(32))
    legacy_glp_site_code: Mapped[str | None] = mapped_column(String(32))
    legacy_gmpbb_site_code: Mapped[str | None] = mapped_column(String(32))
    site_name: Mapped[str] = mapped_column(String(512), nullable=False)
    site_name_en: Mapped[str | None] = mapped_column(String(512))
    site_address: Mapped[str | None] = mapped_column(Text)
    site_address_en: Mapped[str | None] = mapped_column(Text)
    province_name: Mapped[str | None] = mapped_column(String(255))
    short_name: Mapped[str | None] = mapped_column(String(255))
    foreign_investment_text: Mapped[str | None] = mapped_column(Text)
    contact_information: Mapped[str | None] = mapped_column(Text)
    facility_leader_name: Mapped[str | None] = mapped_column(Text)
    professional_responsible_person_name: Mapped[str | None] = mapped_column(Text)
    quality_assurance_person_name: Mapped[str | None] = mapped_column(Text)
    current_status_text: Mapped[str | None] = mapped_column(Text)


class Person(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "person"

    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(Text)


class PersonRole(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "person_role"

    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), nullable=False, index=True)
    site_id: Mapped[str | None] = mapped_column(ForeignKey("site.id"), index=True)
    role_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role_title: Mapped[str | None] = mapped_column(String(255))
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class ProfessionalLicense(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "professional_license"

    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), nullable=False, index=True)
    license_number: Mapped[str] = mapped_column(String(128), nullable=False)
    qualification: Mapped[str | None] = mapped_column(String(255))
    issued_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)


class InspectorProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "inspector_profile"

    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), nullable=False, unique=True)
    legacy_initials: Mapped[str | None] = mapped_column(String(32))
    legacy_display_text: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    roster_group: Mapped[str | None] = mapped_column(String(64), index=True)
    honorific: Mapped[str | None] = mapped_column(String(64))
    qualification: Mapped[str | None] = mapped_column(String(255))
    position: Mapped[str | None] = mapped_column(String(255))
    organizational_unit: Mapped[str | None] = mapped_column(String(255))
    professional_specialty: Mapped[str | None] = mapped_column(String(255), index=True)
    legacy_pct_marker: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    legacy_star_marker: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    __table_args__ = (
        CheckConstraint(
            "roster_group IS NULL OR roster_group IN "
            "('DRUG_ADMINISTRATION_AND_TRADITIONAL_MEDICINE', "
            "'NATIONAL_INSTITUTE_OF_DRUG_QUALITY_CONTROL', "
            "'HO_CHI_MINH_CITY_DRUG_QUALITY_CONTROL_INSTITUTE', "
            "'NATIONAL_INSTITUTE_FOR_VACCINE_AND_BIOLOGICALS_CONTROL', "
            "'PROVINCIAL_HEALTH_DEPARTMENTS')",
            name="inspector_profile_roster_group_known",
        ),
    )


class LegacyInspectorSourceRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable source-record identity for a TTviên personnel import."""

    __tablename__ = "legacy_inspector_source_record"

    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_sheet: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    inspector_profile_id: Mapped[str] = mapped_column(ForeignKey("inspector_profile.id"), nullable=False, index=True)
    canonical_payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("snapshot_sha256", "source_sheet", "source_row_number"),
        CheckConstraint("source_row_number >= 1", name="legacy_inspector_source_record_row_positive"),
        CheckConstraint("source_sheet = 'TTviên'", name="legacy_inspector_source_record_sheet_known"),
    )


class DictionaryValue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dictionary_value"

    dictionary_name: Mapped[str] = mapped_column(String(128), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    value_en: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("dictionary_name", "key"),)


class Case(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "case"

    legacy_inspection_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    legacy_inspection_code: Mapped[str | None] = mapped_column(String(64), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False, index=True)
    production_line_id: Mapped[str | None] = mapped_column(ForeignKey("production_line.id"), index=True)
    gxp_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_code: Mapped[str | None] = mapped_column(String(32))
    applicable_standard: Mapped[str | None] = mapped_column(String(255))
    inspection_type: Mapped[str | None] = mapped_column(String(255))
    state: Mapped[CaseState] = mapped_column(Enum(CaseState, name="case_state"), nullable=False, index=True)
    opened_year: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        Index("uq_case_id_site_legacy_review", "id", "site_id", unique=True),
    )


class CaseCertificateNonissuanceDecision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit, immutable no-certificate decision; never inferred from missing GCN.

    Case lifecycle closure is intentionally a separate owner decision.
    """
    __tablename__ = "case_certificate_nonissuance_decision"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    decided_on: Mapped[date] = mapped_column(Date, nullable=False)
    decision_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id"), nullable=False)
    __table_args__ = (
        CheckConstraint("TRIM(decision_reference) <> ''", name="case_nonissuance_reference_nonblank"),
        CheckConstraint("TRIM(explanation) <> ''", name="case_nonissuance_explanation_nonblank"),
    )


class ProductionLine(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    """First-class line identity; lifecycle operations remain service-owned."""

    __tablename__ = "production_line"

    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    __table_args__ = (
        CheckConstraint(
            "effective_to IS NULL OR effective_from < effective_to",
            name="production_line_effective_interval",
        ),
        Index("ix_production_line_site_code", "site_id", "code"),
    )


class ProductionLineTransformation(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    """A merge or split event; graph and business validation are service-owned."""

    __tablename__ = "production_line_transformation"

    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False, index=True)
    transformation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id"), nullable=False, index=True)
    __table_args__ = (
        CheckConstraint(
            "transformation_type IN ('MERGE', 'SPLIT')",
            name="production_line_transformation_type_known",
        ),
        CheckConstraint(
            "TRIM(reason) <> ''",
            name="production_line_transformation_reason_nonblank",
        ),
        Index("ix_production_line_transformation_effective_on", "effective_on"),
    )


class ProductionLineTransformationMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A source or target participant in one line transformation."""

    __tablename__ = "production_line_transformation_member"

    transformation_id: Mapped[str] = mapped_column(
        ForeignKey("production_line_transformation.id"), nullable=False
    )
    production_line_id: Mapped[str] = mapped_column(ForeignKey("production_line.id"), nullable=False)
    member_role: Mapped[str] = mapped_column(String(8), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "transformation_id",
            "production_line_id",
            name="uq_production_line_transformation_member_line",
        ),
        UniqueConstraint(
            "transformation_id",
            "member_role",
            "ordinal",
            name="uq_production_line_transformation_member_role_ordinal",
        ),
        CheckConstraint("member_role IN ('INPUT', 'OUTPUT')", name="production_line_transformation_member_role_known"),
        CheckConstraint("ordinal >= 1", name="production_line_transformation_member_ordinal_positive"),
        Index("ix_production_line_transformation_member_line", "production_line_id"),
    )


class EvaluationScopeTaxonomyVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "evaluation_scope_taxonomy_version"

    taxonomy_content_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    source_workbook_sha256: Mapped[str | None] = mapped_column(String(64))
    schema_version: Mapped[str] = mapped_column(String(128), nullable=False)


class EvaluationScopeTaxonomyNode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "evaluation_scope_taxonomy_node"

    taxonomy_version_id: Mapped[str] = mapped_column(ForeignKey("evaluation_scope_taxonomy_version.id"), nullable=False, index=True)
    parent_node_id: Mapped[str | None] = mapped_column(UUID_TEXT_SAFE, index=True)
    gxp_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_name: Mapped[str] = mapped_column(String(64), nullable=False)
    node_key: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    hint: Mapped[str | None] = mapped_column(Text)
    main_topic: Mapped[str | None] = mapped_column(String(32))
    short_render: Mapped[str | None] = mapped_column(Text)
    no_expand: Mapped[str | None] = mapped_column(String(32))
    source_order: Mapped[int] = mapped_column(Integer, nullable=False)
    source_excel_row: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (
        UniqueConstraint("taxonomy_version_id", "gxp_type", "node_key"),
        # A parent must belong to this exact taxonomy version and GxP family.
        UniqueConstraint("id", "taxonomy_version_id", "gxp_type"),
        ForeignKeyConstraint(
            ["parent_node_id", "taxonomy_version_id", "gxp_type"],
            [
                "evaluation_scope_taxonomy_node.id",
                "evaluation_scope_taxonomy_node.taxonomy_version_id",
                "evaluation_scope_taxonomy_node.gxp_type",
            ],
        ),
    )


class CaseEvaluationScope(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "case_evaluation_scope"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    taxonomy_version_id: Mapped[str | None] = mapped_column(ForeignKey("evaluation_scope_taxonomy_version.id"), index=True)
    source_classification: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_legacy_value: Mapped[str] = mapped_column(Text, nullable=False)
    rendered_prose: Mapped[str | None] = mapped_column(Text)
    limitation_text: Mapped[str | None] = mapped_column(Text)


class CaseEvaluationScopeBlock(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_evaluation_scope_block"

    case_evaluation_scope_id: Mapped[str] = mapped_column(ForeignKey("case_evaluation_scope.id"), nullable=False, index=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    raw_block_value: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("case_evaluation_scope_id", "ordinal"),)


class CaseEvaluationScopeSelection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_evaluation_scope_selection"

    block_id: Mapped[str] = mapped_column(ForeignKey("case_evaluation_scope_block.id"), nullable=False, index=True)
    taxonomy_node_id: Mapped[str] = mapped_column(ForeignKey("evaluation_scope_taxonomy_node.id"), nullable=False, index=True)
    source_order: Mapped[int] = mapped_column(Integer, nullable=False)
    custom_description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    node_key_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    taxonomy_description_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (UniqueConstraint("block_id", "source_order"),)


class CaseEvaluationScopeUnkeyedEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_evaluation_scope_unkeyed_entry"

    block_id: Mapped[str] = mapped_column(ForeignKey("case_evaluation_scope_block.id"), nullable=False, index=True)
    source_order: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (UniqueConstraint("block_id", "source_order"),)


class CaseScopePhase(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    """One logical regulatory scope aggregate for each Case lifecycle phase."""

    __tablename__ = "case_scope_phase"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "phase"),
        CheckConstraint(
            "phase IN ('REQUESTED', 'ASSESSED', 'INSPECTED', 'CONCLUDED')",
            name="case_scope_phase_phase_known",
        ),
    )


class CaseScopeRevision(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    """A versioned scope snapshot; future services enforce immutable establishment."""

    __tablename__ = "case_scope_revision"

    case_scope_phase_id: Mapped[str] = mapped_column(ForeignKey("case_scope_phase.id"), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT", server_default="DRAFT")
    is_current_established: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    supersedes_revision_id: Mapped[str | None] = mapped_column(UUID_TEXT_SAFE)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    established_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    established_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    taxonomy_version_id: Mapped[str | None] = mapped_column(ForeignKey("evaluation_scope_taxonomy_version.id"), index=True)
    source_classification: Mapped[str | None] = mapped_column(String(64))
    raw_legacy_value: Mapped[str | None] = mapped_column(Text)
    rendered_prose: Mapped[str | None] = mapped_column(Text)
    limitation_text: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("case_scope_phase_id", "revision_no"),
        # Allows the composite self-FK to prove a correction stays in one phase.
        UniqueConstraint("id", "case_scope_phase_id"),
        ForeignKeyConstraint(
            ["supersedes_revision_id", "case_scope_phase_id"],
            ["case_scope_revision.id", "case_scope_revision.case_scope_phase_id"],
        ),
        CheckConstraint("revision_no >= 1", name="case_scope_revision_number_positive"),
        CheckConstraint("state IN ('DRAFT', 'ESTABLISHED')", name="case_scope_revision_state_known"),
        CheckConstraint("state <> 'DRAFT' OR NOT is_current_established", name="case_scope_revision_draft_not_current"),
        CheckConstraint(
            "state <> 'ESTABLISHED' OR established_at IS NOT NULL",
            name="case_scope_revision_established_requires_timestamp",
        ),
        CheckConstraint(
            "supersedes_revision_id IS NULL OR supersedes_revision_id <> id",
            name="case_scope_revision_not_self_superseding",
        ),
        CheckConstraint(
            "supersedes_revision_id IS NULL OR NULLIF(TRIM(correction_reason), '') IS NOT NULL",
            name="case_scope_revision_correction_reason_required",
        ),
        Index(
            "uq_case_scope_revision_one_draft",
            "case_scope_phase_id",
            unique=True,
            postgresql_where=text("state = 'DRAFT'"),
        ),
        Index(
            "uq_case_scope_revision_one_current_established",
            "case_scope_phase_id",
            unique=True,
            postgresql_where=text("is_current_established"),
        ),
    )


class CaseScopeRevisionBlock(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_scope_revision_block"

    case_scope_revision_id: Mapped[str] = mapped_column(ForeignKey("case_scope_revision.id"), nullable=False, index=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    raw_block_value: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("case_scope_revision_id", "ordinal"),
        CheckConstraint("ordinal >= 1", name="case_scope_revision_block_ordinal_positive"),
    )


class CaseScopeRevisionSelection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_scope_revision_selection"

    block_id: Mapped[str] = mapped_column(ForeignKey("case_scope_revision_block.id"), nullable=False, index=True)
    taxonomy_node_id: Mapped[str] = mapped_column(ForeignKey("evaluation_scope_taxonomy_node.id"), nullable=False, index=True)
    source_order: Mapped[int] = mapped_column(Integer, nullable=False)
    custom_description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    node_key_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    taxonomy_description_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (
        UniqueConstraint("block_id", "source_order"),
        CheckConstraint("source_order >= 1", name="case_scope_revision_selection_order_positive"),
    )


class CaseScopeRevisionUnkeyedEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "case_scope_revision_unkeyed_entry"

    block_id: Mapped[str] = mapped_column(ForeignKey("case_scope_revision_block.id"), nullable=False, index=True)
    source_order: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (
        UniqueConstraint("block_id", "source_order"),
        CheckConstraint("source_order >= 1", name="case_scope_revision_unkeyed_order_positive"),
    )


class CaseApplication(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "case_application"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    submitted_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dossier_code: Mapped[str | None] = mapped_column(String(128))
    dossier_reference: Mapped[str | None] = mapped_column(Text)
    applicant_name: Mapped[str | None] = mapped_column(String(255))


class LegacyInspectionStorageAnchor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable legacy date/year evidence used by the storage lookup owner."""

    __tablename__ = "legacy_inspection_storage_anchor"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    source_sheet: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    registration_submission_raw: Mapped[str] = mapped_column(Text, nullable=False)
    registration_submission_year: Mapped[int | None] = mapped_column(Integer)
    registration_submission_status: Mapped[str] = mapped_column(String(16), nullable=False)
    inspection_date_raw: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_year: Mapped[int | None] = mapped_column(Integer)
    inspection_year_status: Mapped[str] = mapped_column(String(16), nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint("source_sheet", "source_row"),
        CheckConstraint(
            "registration_submission_status IN ('usable', 'unavailable', 'conflict')",
            name="storage_anchor_registration_status",
        ),
        CheckConstraint(
            "inspection_year_status IN ('usable', 'unavailable', 'conflict')",
            name="storage_anchor_inspection_status",
        ),
    )


class CaseAssessment(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "case_assessment"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    assessed_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assessor_name: Mapped[str | None] = mapped_column(String(255))
    assessment_result: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)


class InspectionPlan(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "inspection_plan"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    plan_start_on: Mapped[date | None] = mapped_column(Date)
    plan_end_on: Mapped[date | None] = mapped_column(Date)
    planning_sheet_name: Mapped[str | None] = mapped_column(String(64))
    decision_document_hint: Mapped[str | None] = mapped_column(String(255))
    decision_reference: Mapped[str | None] = mapped_column(String(255))
    decision_date: Mapped[date | None] = mapped_column(Date)
    decision_legacy_raw: Mapped[str | None] = mapped_column(Text)


class InspectionDecision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One source-ordered inspection decision; scalar plan fields are projections only."""

    __tablename__ = "inspection_decision"

    inspection_plan_id: Mapped[str] = mapped_column(ForeignKey("inspection_plan.id"), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    reference: Mapped[str] = mapped_column(String(255), nullable=False)
    decision_on: Mapped[date] = mapped_column(Date, nullable=False)
    legacy_raw: Mapped[str] = mapped_column(Text, nullable=False)
    relation_type: Mapped[str | None] = mapped_column(String(16))
    related_decision_id: Mapped[str | None] = mapped_column(ForeignKey("inspection_decision.id"), index=True)
    __table_args__ = (
        UniqueConstraint("inspection_plan_id", "ordinal"),
        CheckConstraint("ordinal >= 1", name="inspection_decision_ordinal_positive"),
        CheckConstraint("relation_type IS NULL OR relation_type IN ('REPLACES', 'AMENDS')", name="inspection_decision_relation_known"),
        CheckConstraint("(relation_type IS NULL) = (related_decision_id IS NULL)", name="inspection_decision_relation_shape"),
    )


class QdKtIssuedDocumentBinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Append-only operator link to an exact externally supplied PDF version.

    A stored checksum is metadata, not verified bytes or legal issuance.
    """

    __tablename__ = "qdkt_issued_document_binding"

    inspection_decision_id: Mapped[str] = mapped_column(
        ForeignKey("inspection_decision.id"), nullable=False
    )
    document_version_id: Mapped[str] = mapped_column(
        ForeignKey("document_version.id"), nullable=False
    )
    recorded_checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    linked_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("app_user.id"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (
        UniqueConstraint("inspection_decision_id", name="uq_qdkt_issued_document_decision"),
        UniqueConstraint("document_version_id", name="uq_qdkt_issued_document_version"),
        CheckConstraint(
            "length(recorded_checksum_sha256) = 64",
            name="qdkt_issued_document_checksum_length",
        ),
        CheckConstraint(
            "length(trim(reason)) > 0",
            name="qdkt_issued_document_reason_nonblank",
        ),
    )


class QdKtPreparation(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    """Editable Process A intent, not a document or official decision."""

    __tablename__ = "qdkt_preparation"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="PREPARING")
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id"), nullable=False)
    __table_args__ = (
        CheckConstraint("status IN (\'PREPARING\', \'CANCELLED\')", name="qdkt_preparation_status_known"),
        CheckConstraint("purpose IN ('INITIAL', 'AMENDMENT', 'REPLACEMENT')", name="qdkt_preparation_purpose_known"),
        CheckConstraint("length(trim(notes)) <= 4000", name="qdkt_preparation_notes_length"),
    )


class QdKtPreparationMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Frozen proposed display data, independent of mutable Case team rows."""

    __tablename__ = "qdkt_preparation_member"

    preparation_id: Mapped[str] = mapped_column(ForeignKey("qdkt_preparation.id"), nullable=False, index=True)
    source_team_id: Mapped[str] = mapped_column(UUID_TEXT_SAFE, nullable=False)
    source_team_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    source_member_id: Mapped[str] = mapped_column(UUID_TEXT_SAFE, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    role_code: Mapped[str] = mapped_column(String(16), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    __table_args__ = (
        UniqueConstraint("preparation_id", "sort_order", name="uq_qdkt_prep_member_order"),
        UniqueConstraint("preparation_id", "source_member_id", name="uq_qdkt_prep_member_source"),
        CheckConstraint("source_team_revision >= 1", name="qdkt_preparation_member_revision_positive"),
        CheckConstraint("sort_order >= 0", name="qdkt_preparation_member_order_nonnegative"),
        CheckConstraint("role_code IN ('LEADER', 'SECRETARY', 'MEMBER')", name="qdkt_preparation_member_role_known"),
        CheckConstraint("length(trim(display_name)) > 0", name="qdkt_preparation_member_name_nonblank"),
    )


class QdKtDraftRosterSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One immutable roster projection for an exact QĐKT draft DOCX version.

    A draft is not an approved decision. No issuance metadata belongs here.
    """

    __tablename__ = "qdkt_draft_roster_snapshot"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, index=True)
    document_version_id: Mapped[str] = mapped_column(
        ForeignKey("document_version.id"), nullable=False, unique=True
    )
    source_team_id: Mapped[str] = mapped_column(
        ForeignKey("inspection_team.id"), nullable=False
    )
    source_team_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    draft_id: Mapped[str] = mapped_column(String(128), nullable=False)
    roster_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "draft_id", name="uq_qdkt_snapshot_case_draft_identity"),
        CheckConstraint("length(trim(draft_id)) > 0", name="qdkt_draft_identity_not_blank"),
        CheckConstraint("source_team_revision >= 1", name="qdkt_draft_team_revision_positive"),
        CheckConstraint("length(roster_sha256) = 64", name="qdkt_draft_roster_hash_length"),
    )


class QdKtDraftRosterMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "qdkt_draft_roster_member"

    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("qdkt_draft_roster_snapshot.id"), nullable=False, index=True
    )
    source_team_member_id: Mapped[str] = mapped_column(
        ForeignKey("inspection_team_member.id"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_code: Mapped[str] = mapped_column(String(16), nullable=False)
    job_title: Mapped[str] = mapped_column(String(255), nullable=False)
    __table_args__ = (
        UniqueConstraint("snapshot_id", "position", name="uq_qdkt_draft_member_snapshot_position"),
        UniqueConstraint("snapshot_id", "source_team_member_id", name="uq_qdkt_draft_member_snapshot_source"),
        CheckConstraint("position >= 1", name="qdkt_draft_member_position_positive"),
        CheckConstraint("role_code IN ('LEADER', 'SECRETARY', 'MEMBER')", name="qdkt_draft_member_role_known"),
        CheckConstraint("length(trim(display_name)) > 0", name="qdkt_draft_member_name_not_blank"),
        CheckConstraint("length(trim(job_title)) > 0", name="qdkt_draft_member_job_not_blank"),
    )


class QdKtIssuedRoster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Confirmed roster evidence for one specific InspectionDecision."""

    __tablename__ = "qdkt_issued_roster"

    inspection_decision_id: Mapped[str] = mapped_column(
        ForeignKey("inspection_decision.id"), nullable=False, unique=True
    )
    roster_source: Mapped[str] = mapped_column(String(20), nullable=False)
    source_draft_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("qdkt_draft_roster_snapshot.id")
    )
    confirmed_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("app_user.id"), nullable=False
    )
    roster_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "roster_source IN ('DRAFT_UNCHANGED', 'DRAFT_EDITED', 'USER_ENTERED')",
            name="qdkt_issued_roster_source_known",
        ),
        CheckConstraint(
            "(roster_source = 'USER_ENTERED' AND source_draft_snapshot_id IS NULL) "
            "OR (roster_source IN ('DRAFT_UNCHANGED', 'DRAFT_EDITED') AND source_draft_snapshot_id IS NOT NULL)",
            name="qdkt_issued_roster_draft_link_shape",
        ),
        CheckConstraint("length(roster_sha256) = 64", name="qdkt_issued_roster_digest_length"),
    )


class QdKtIssuedRosterMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Frozen approved display content; not an editable Case team."""

    __tablename__ = "qdkt_issued_roster_member"

    issued_roster_id: Mapped[str] = mapped_column(
        ForeignKey("qdkt_issued_roster.id"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    source_member_id: Mapped[str | None] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_code: Mapped[str] = mapped_column(String(16), nullable=False)
    job_title: Mapped[str] = mapped_column(String(255), nullable=False)
    __table_args__ = (
        UniqueConstraint("issued_roster_id", "position", name="uq_qdkt_issued_member_position"),
        CheckConstraint("position >= 1", name="qdkt_issued_member_position_positive"),
        CheckConstraint("role_code IN ('LEADER', 'SECRETARY', 'MEMBER')", name="qdkt_issued_member_role_known"),
        CheckConstraint("length(trim(display_name)) > 0", name="qdkt_issued_member_name_nonblank"),
        CheckConstraint("length(trim(job_title)) > 0", name="qdkt_issued_member_title_nonblank"),
    )


class InspectionEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "inspection_event"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, index=True)
    event_type: Mapped[InspectionEventType] = mapped_column(
        Enum(InspectionEventType, name="inspection_event_type"),
        nullable=False,
        index=True,
    )
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[str | None] = mapped_column(Text)


class InspectionTeam(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "inspection_team"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    display_text: Mapped[str | None] = mapped_column(Text)


class InspectionTeamParticipantCatalog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "inspection_team_participant_catalog"

    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    participant_kind: Mapped[str] = mapped_column(String(32), nullable=False, server_default="ORGANIZATION_REPRESENTATIVE")
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    organization_name: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    __table_args__ = (CheckConstraint("participant_kind = 'ORGANIZATION_REPRESENTATIVE'", name="team_participant_catalog_kind_known"),)


class InspectionTeamParticipantAlias(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "inspection_team_participant_alias"

    participant_id: Mapped[str] = mapped_column(ForeignKey("inspection_team_participant_catalog.id"), nullable=False, index=True)
    source_system: Mapped[str] = mapped_column(String(64), nullable=False)
    source_sheet: Mapped[str] = mapped_column(String(64), nullable=False)
    source_value: Mapped[str] = mapped_column(Text, nullable=False)
    source_value_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (UniqueConstraint("source_system", "source_sheet", "source_value_hash"),)


class InspectionTeamMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "inspection_team_member"

    team_id: Mapped[str] = mapped_column(ForeignKey("inspection_team.id"), nullable=False, index=True)
    inspector_profile_id: Mapped[str | None] = mapped_column(ForeignKey("inspector_profile.id"), index=True)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("person.id"), index=True)
    participant_catalog_id: Mapped[str | None] = mapped_column(ForeignKey("inspection_team_participant_catalog.id"), index=True)
    identity_kind: Mapped[str | None] = mapped_column(String(32))
    display_name: Mapped[str | None] = mapped_column(String(255))
    legacy_source_token: Mapped[str | None] = mapped_column(Text)
    # Nullable during the expand migration; runtime-created members require it.
    role_code: Mapped[str | None] = mapped_column(String(16))
    role_label: Mapped[str | None] = mapped_column(String(128))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    __table_args__ = (
        CheckConstraint("identity_kind IS NULL OR identity_kind IN ('INSPECTOR_PROFILE', 'LEGACY_PERSON', 'ORGANIZATION_REPRESENTATIVE')", name="team_member_identity_kind_known"),
        CheckConstraint("identity_kind IS NULL OR display_name IS NOT NULL", name="team_member_identity_display_name_required"),
        CheckConstraint(
            "COALESCE(((identity_kind IS NULL AND participant_catalog_id IS NULL AND (inspector_profile_id IS NOT NULL OR person_id IS NOT NULL)) OR "
            "(identity_kind = 'INSPECTOR_PROFILE' AND inspector_profile_id IS NOT NULL AND person_id IS NULL AND participant_catalog_id IS NULL) OR "
            "(identity_kind = 'LEGACY_PERSON' AND inspector_profile_id IS NULL AND person_id IS NULL AND participant_catalog_id IS NULL) OR "
            "(identity_kind = 'ORGANIZATION_REPRESENTATIVE' AND inspector_profile_id IS NULL AND person_id IS NULL AND participant_catalog_id IS NOT NULL)), FALSE)",
            name="team_member_identity_shape",
        ),
        CheckConstraint(
            "role_code IS NULL OR role_code IN ('LEADER', 'SECRETARY', 'MEMBER')",
            name="team_member_role_code_known",
        ),
    )


class InspectionOutcome(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "inspection_outcome"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, unique=True)
    inspected_on: Mapped[date | None] = mapped_column(Date)
    inspected_to_on: Mapped[date | None] = mapped_column(Date)
    # NULL is a transitional, unclassified legacy row.  Business source states
    # are written explicitly by the source-bound importer or a timing owner.
    inspection_period_state: Mapped[str | None] = mapped_column(String(32))
    decision_reference: Mapped[str | None] = mapped_column(String(255))
    bbkt_reference: Mapped[str | None] = mapped_column(String(255))
    outcome_result: Mapped[str | None] = mapped_column(Text)
    final_evaluation: Mapped[str | None] = mapped_column(Text)
    minutes_recorded_on: Mapped[date | None] = mapped_column(Date)
    minutes_recorded_time: Mapped[time | None] = mapped_column(Time(timezone=False))
    minutes_legacy_raw: Mapped[str | None] = mapped_column(Text)
    compliance_due_on: Mapped[date | None] = mapped_column(Date)
    __table_args__ = (
        CheckConstraint(
            "minutes_recorded_time IS NULL OR minutes_recorded_on IS NOT NULL",
            name="inspection_outcome_minutes_time_requires_date",
        ),
    )


class InspectionPeriodSegment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An ordered actual inspection visit; never an inferred date envelope."""

    __tablename__ = "inspection_period_segment"

    inspection_outcome_id: Mapped[str] = mapped_column(
        ForeignKey("inspection_outcome.id"), nullable=False, index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    started_on: Mapped[date] = mapped_column(Date, nullable=False)
    ended_on: Mapped[date] = mapped_column(Date, nullable=False)
    __table_args__ = (
        UniqueConstraint("inspection_outcome_id", "ordinal"),
        CheckConstraint("ordinal >= 1", name="inspection_period_segment_ordinal_positive"),
        CheckConstraint("started_on <= ended_on", name="inspection_period_segment_date_order"),
    )


class InspectionMinutesRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One source-ordered B. bản time occurrence; never an inferred envelope."""

    __tablename__ = "inspection_minutes_record"

    inspection_outcome_id: Mapped[str] = mapped_column(ForeignKey("inspection_outcome.id"), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    recorded_on: Mapped[date] = mapped_column(Date, nullable=False)
    recorded_time: Mapped[time | None] = mapped_column(Time(timezone=False))
    precision: Mapped[str] = mapped_column(String(32), nullable=False)
    source_format: Mapped[str] = mapped_column(String(32), nullable=False)
    legacy_raw: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (
        UniqueConstraint("inspection_outcome_id", "ordinal"),
        CheckConstraint("ordinal >= 1", name="inspection_minutes_record_ordinal_positive"),
        CheckConstraint("recorded_time IS NULL OR recorded_on IS NOT NULL", name="inspection_minutes_record_time_requires_date"),
    )


class CapaCycle(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "capa_cycle"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False, index=True)
    round_no: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_on: Mapped[date | None] = mapped_column(Date)
    incoming_reference: Mapped[str | None] = mapped_column(String(255))
    submitted_on: Mapped[date | None] = mapped_column(Date)
    assessed_on: Mapped[date | None] = mapped_column(Date)
    assessor_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    assessor_name: Mapped[str | None] = mapped_column(String(255))
    result: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="draft", server_default="draft")
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("case_id", "round_no"),)


class InspectionApprovalSubmission(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "inspection_approval_submission"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False)
    stage: Mapped[str] = mapped_column(String(3), nullable=False)
    round_no: Mapped[int] = mapped_column(Integer, nullable=False)
    reference: Mapped[str | None] = mapped_column(String(255))
    submitted_on: Mapped[date | None] = mapped_column(Date)
    submitted_time: Mapped[time | None] = mapped_column(Time(timezone=False))
    completed_on: Mapped[date | None] = mapped_column(Date)
    completed_time: Mapped[time | None] = mapped_column(Time(timezone=False))
    pct_submission_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspection_approval_submission.id"), index=True
    )
    legacy_raw_source: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("case_id", "stage", "round_no"),
        CheckConstraint("round_no >= 1", name="approval_submission_round_positive"),
        CheckConstraint("stage IN ('PCT', 'CT')", name="approval_submission_stage_known"),
        CheckConstraint("submitted_time IS NULL OR submitted_on IS NOT NULL", name="approval_submission_submitted_time_requires_date"),
        CheckConstraint("completed_time IS NULL OR completed_on IS NOT NULL", name="approval_submission_completed_time_requires_date"),
        CheckConstraint(
            "(stage = 'PCT' AND pct_submission_id IS NULL) OR (stage = 'CT' AND pct_submission_id IS NOT NULL)",
            name="approval_submission_pct_parent_shape",
        ),
        Index("ix_approval_submission_case_stage_round", "case_id", "stage", "round_no"),
    )


class InspectionApprovalDocumentLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit append-only binding, not documentary issuance or completion."""

    __tablename__ = "inspection_approval_document_link"

    approval_submission_id: Mapped[str] = mapped_column(
        ForeignKey("inspection_approval_submission.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        ForeignKey("document.id"), nullable=False
    )
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_approval_doc_document"),
    )


class Certificate(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "certificate"

    legacy_certificate_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("case.id"), index=True)
    production_line_id: Mapped[str | None] = mapped_column(ForeignKey("production_line.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False, index=True)
    certificate_type: Mapped[str] = mapped_column(String(32), nullable=False)
    line_code: Mapped[str | None] = mapped_column(String(32))
    issuance_basis: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="inspection_case",
        server_default="inspection_case",
    )
    latest_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    latest_legacy_certificate_id: Mapped[int | None] = mapped_column(Integer)


class CertificateVersion(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "certificate_version"

    certificate_id: Mapped[str] = mapped_column(ForeignKey("certificate.id"), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    issue_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    certificate_number: Mapped[str | None] = mapped_column(String(128))
    applicable_standard: Mapped[str | None] = mapped_column(String(255))
    issuing_authority: Mapped[str | None] = mapped_column(String(255))
    # NULL is transitional: imported legacy rows do not prove grant state.
    lifecycle_state: Mapped[str | None] = mapped_column(String(16))
    is_latest_version: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    __table_args__ = (
        UniqueConstraint("certificate_id", "version_no"),
        CheckConstraint(
            "lifecycle_state IS NULL OR lifecycle_state IN ('DRAFT', 'GRANTED')",
            name="certificate_version_lifecycle_state_known",
        ),
    )


class CertificateScope(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "certificate_scope"

    certificate_version_id: Mapped[str] = mapped_column(ForeignKey("certificate_version.id"), nullable=False, index=True)
    scope_key: Mapped[str | None] = mapped_column(String(128))
    scope_text: Mapped[str] = mapped_column(Text, nullable=False)
    language_code: Mapped[str] = mapped_column(String(8), nullable=False, default="vi", server_default="vi")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class CertificateRelationship(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit lineage between certificate identities; cycle checks are service-owned."""

    __tablename__ = "certificate_relationship"

    source_certificate_id: Mapped[str] = mapped_column(ForeignKey("certificate.id"), nullable=False, index=True)
    target_certificate_id: Mapped[str] = mapped_column(ForeignKey("certificate.id"), nullable=False, index=True)
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    __table_args__ = (
        UniqueConstraint("source_certificate_id", "target_certificate_id", "relation_type"),
        CheckConstraint("source_certificate_id <> target_certificate_id", name="certificate_relationship_not_self"),
        CheckConstraint(
            "relation_type IN ('SUPERSEDED_BY', 'REPLACED_BY')",
            name="certificate_relationship_type_known",
        ),
    )


class BusinessEligibilityCertificate(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "business_eligibility_certificate"

    legacy_dkkd_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False, index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("company.id"), nullable=False, index=True)
    latest_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    latest_legacy_dkkd_id: Mapped[int | None] = mapped_column(Integer)
    replaces_legacy_dkkd_id: Mapped[int | None] = mapped_column(Integer)
    replaced_by_legacy_dkkd_id: Mapped[int | None] = mapped_column(Integer)


class BusinessEligibilityVersion(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "business_eligibility_version"

    business_eligibility_certificate_id: Mapped[str] = mapped_column(
        ForeignKey("business_eligibility_certificate.id"),
        nullable=False,
        index=True,
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    certificate_number: Mapped[str | None] = mapped_column(String(128))
    issued_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    professional_responsible_person_name: Mapped[str | None] = mapped_column(String(255))
    quality_assurance_person_name: Mapped[str | None] = mapped_column(Text)
    professional_qualification_text: Mapped[str | None] = mapped_column(Text)
    professional_license_number: Mapped[str | None] = mapped_column(Text)
    professional_license_issued_on: Mapped[date | None] = mapped_column(Date)
    professional_license_issuer: Mapped[str | None] = mapped_column(Text)
    responsible_license_issued_on: Mapped[date | None] = mapped_column(Date)
    responsible_license_issuer: Mapped[str | None] = mapped_column(Text)
    decision_reference: Mapped[str | None] = mapped_column(Text)
    issuance_sequence_text: Mapped[str | None] = mapped_column(Text)
    issuance_history_text: Mapped[str | None] = mapped_column(Text)
    business_activity_text: Mapped[str | None] = mapped_column(Text)
    current_status_text: Mapped[str | None] = mapped_column(Text)
    handled_by_name: Mapped[str | None] = mapped_column(Text)
    application_dossier_reference: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("business_eligibility_certificate_id", "version_no"),)


class BusinessEligibilityCertificateLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_eligibility_certificate_link"

    business_eligibility_version_id: Mapped[str] = mapped_column(
        ForeignKey("business_eligibility_version.id"),
        nullable=False,
        index=True,
    )
    certificate_id: Mapped[str] = mapped_column(ForeignKey("certificate.id"), nullable=False, index=True)
    link_role: Mapped[str] = mapped_column(String(64), nullable=False, default="source_certificate", server_default="source_certificate")
    __table_args__ = (UniqueConstraint("business_eligibility_version_id", "certificate_id"),)



class BusinessEligibilityGxpSourceGroup(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Physical original DDK GxP cell group; evidence, never an approved link."""

    __tablename__ = "business_eligibility_gxp_source_group"

    source_workbook_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_sheet_name: Mapped[str] = mapped_column(String(32), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    legacy_dkkd_id: Mapped[int | None] = mapped_column(Integer)
    source_group: Mapped[str] = mapped_column(String(3), nullable=False)
    id_cc_excel_column: Mapped[int] = mapped_column(Integer, nullable=False)
    certificate_scope_excel_column: Mapped[int] = mapped_column(Integer, nullable=False)
    applicable_standard_excel_column: Mapped[int] = mapped_column(Integer, nullable=False)
    business_activity_excel_column: Mapped[int] = mapped_column(Integer, nullable=False)

    # Original Excel Value2 source text, including empty cells and whitespace.
    id_cc_raw: Mapped[str] = mapped_column(Text, nullable=False)
    certificate_scope_raw: Mapped[str] = mapped_column(Text, nullable=False)
    applicable_standard_raw: Mapped[str] = mapped_column(Text, nullable=False)
    business_activity_raw: Mapped[str] = mapped_column(Text, nullable=False)

    # Owner-generated source fingerprints; persisted evidence does not certify
    # formula status or create CertificateVersion / Site-coverage ownership.
    source_values_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "source_workbook_sha256", "source_sheet_name",
            "source_row_number", "source_group",
            name="uq_begxp_group_workbook_row_role",
        ),
        CheckConstraint(
            "source_sheet_name = 'db.dkkd'",
            name="begxp_group_source_sheet",
        ),
        CheckConstraint(
            "source_group IN ('GMP', 'GLP', 'GSP', 'GDP')",
            name="begxp_group_role",
        ),
        CheckConstraint(
            "source_row_number > 0 AND id_cc_excel_column > 0",
            name="begxp_group_positive_source_position",
        ),
        CheckConstraint(
            "certificate_scope_excel_column = id_cc_excel_column + 1 "
            "AND applicable_standard_excel_column = id_cc_excel_column + 2 "
            "AND business_activity_excel_column = id_cc_excel_column + 3",
            name="begxp_group_contiguous_source_columns",
        ),
        CheckConstraint(
            "length(source_workbook_sha256) = 64 AND length(source_values_sha256) = 64",
            name="begxp_group_sha256_length",
        ),
        Index("ix_begxp_group_source_workbook", "source_workbook_sha256"),
    )


class BusinessEligibilityGxpReferenceEvidence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """ID CC token provenance only; no FK to any canonical Certificate."""

    __tablename__ = "business_eligibility_gxp_reference_evidence"

    source_group_id: Mapped[str] = mapped_column(
        ForeignKey("business_eligibility_gxp_source_group.id", name="fk_begxp_reference_group"),
        nullable=False, index=True,
    )
    token_index: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_token: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_legacy_certificate_id: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint(
            "source_group_id", "token_index",
            name="uq_begxp_reference_group_token",
        ),
        CheckConstraint("token_index > 0", name="begxp_reference_positive_index"),
        CheckConstraint(
            "parsed_legacy_certificate_id IS NULL OR parsed_legacy_certificate_id > 0",
            name="begxp_reference_positive_legacy_id",
        ),
    )


class ChangeRequest(UUIDPrimaryKeyMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "change_request"

    legacy_change_request_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False, index=True)
    scope_label: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    submitted_on: Mapped[date | None] = mapped_column(Date)
    requester_name: Mapped[str | None] = mapped_column(String(255))
    state: Mapped[ChangeRequestState] = mapped_column(
        Enum(ChangeRequestState, name="change_request_state"),
        nullable=False,
        index=True,
    )


class ChangeRequestDetail(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "change_request_detail"

    legacy_change_detail_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    change_request_id: Mapped[str] = mapped_column(ForeignKey("change_request.id"), nullable=False, index=True)
    classification_id: Mapped[int | None] = mapped_column(Integer)
    classification_label: Mapped[str | None] = mapped_column(String(255))
    approval_status: Mapped[str | None] = mapped_column(String(255))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)


class ChangeRequestAffectedArtifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "change_request_affected_artifact"

    change_request_id: Mapped[str] = mapped_column(
        ForeignKey("change_request.id", name="fk_cr_affected_change"),
        nullable=False,
    )
    certificate_id: Mapped[str | None] = mapped_column(
        ForeignKey("certificate.id", name="fk_cr_affected_cert"),
    )
    business_eligibility_certificate_id: Mapped[str | None] = mapped_column(
        ForeignKey("business_eligibility_certificate.id", name="fk_cr_affected_dkkd"),
    )
    __table_args__ = (
        CheckConstraint(
            "(certificate_id IS NOT NULL AND business_eligibility_certificate_id IS NULL) OR "
            "(certificate_id IS NULL AND business_eligibility_certificate_id IS NOT NULL)",
            name="one_target",
        ),
        UniqueConstraint(
            "change_request_id",
            "certificate_id",
            name="uq_cr_affected_change_cert",
        ),
        UniqueConstraint(
            "change_request_id",
            "business_eligibility_certificate_id",
            name="uq_cr_affected_change_dkkd",
        ),
        Index("ix_cr_affected_change", "change_request_id"),
        Index("ix_cr_affected_cert", "certificate_id"),
        Index("ix_cr_affected_dkkd", "business_eligibility_certificate_id"),
    )


class ChangeRequestIssuedArtifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "change_request_issued_artifact"

    change_request_id: Mapped[str] = mapped_column(
        ForeignKey("change_request.id", name="fk_cr_issued_change"),
        nullable=False,
    )
    source_affected_artifact_id: Mapped[str | None] = mapped_column(
        ForeignKey("change_request_affected_artifact.id", name="fk_cr_issued_source"),
    )
    certificate_id: Mapped[str | None] = mapped_column(
        ForeignKey("certificate.id", name="fk_cr_issued_cert"),
    )
    business_eligibility_certificate_id: Mapped[str | None] = mapped_column(
        ForeignKey("business_eligibility_certificate.id", name="fk_cr_issued_dkkd"),
    )
    __table_args__ = (
        CheckConstraint(
            "(certificate_id IS NOT NULL AND business_eligibility_certificate_id IS NULL) OR "
            "(certificate_id IS NULL AND business_eligibility_certificate_id IS NOT NULL)",
            name="one_target",
        ),
        UniqueConstraint(
            "change_request_id",
            "certificate_id",
            name="uq_cr_issued_change_cert",
        ),
        UniqueConstraint(
            "change_request_id",
            "business_eligibility_certificate_id",
            name="uq_cr_issued_change_dkkd",
        ),
        Index("ix_cr_issued_change", "change_request_id"),
        Index("ix_cr_issued_source", "source_affected_artifact_id"),
        Index("ix_cr_issued_cert", "certificate_id"),
        Index("ix_cr_issued_dkkd", "business_eligibility_certificate_id"),
    )


class ChangeApproval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "change_approval"

    change_request_id: Mapped[str] = mapped_column(ForeignKey("change_request.id"), nullable=False, unique=True)
    handled_on: Mapped[date | None] = mapped_column(Date)
    handled_by_name: Mapped[str | None] = mapped_column(String(255))
    result_label: Mapped[str | None] = mapped_column(Text)
    effective_on: Mapped[date | None] = mapped_column(Date)
    approval_reference: Mapped[str | None] = mapped_column(String(255))


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document"

    legacy_entity_type: Mapped[LegacyEntityType | None] = mapped_column(Enum(LegacyEntityType, name="legacy_entity_type"))
    family_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_type_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str | None] = mapped_column(String(512))
    case_id: Mapped[str | None] = mapped_column(ForeignKey("case.id"), index=True)
    capa_cycle_id: Mapped[str | None] = mapped_column(ForeignKey("capa_cycle.id"), index=True)
    certificate_id: Mapped[str | None] = mapped_column(ForeignKey("certificate.id"), index=True)
    business_eligibility_certificate_id: Mapped[str | None] = mapped_column(
        ForeignKey("business_eligibility_certificate.id"),
        index=True,
    )
    change_request_id: Mapped[str | None] = mapped_column(ForeignKey("change_request.id"), index=True)
    __table_args__ = (
        CheckConstraint(
            "(case_id IS NOT NULL) OR (capa_cycle_id IS NOT NULL) OR (certificate_id IS NOT NULL) OR "
            "(business_eligibility_certificate_id IS NOT NULL) OR (change_request_id IS NOT NULL)",
            name="document_has_parent",
        ),
    )


class DocumentVariant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_variant"

    document_id: Mapped[str] = mapped_column(ForeignKey("document.id"), nullable=False, index=True)
    variant_type: Mapped[DocumentVariantType] = mapped_column(
        Enum(DocumentVariantType, name="document_variant_type"),
        nullable=False,
    )
    language_code: Mapped[str] = mapped_column(String(8), nullable=False, default="vi", server_default="vi")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    __table_args__ = (UniqueConstraint("document_id", "variant_type", "language_code"),)


class DocumentVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_version"

    document_variant_id: Mapped[str] = mapped_column(ForeignKey("document_variant.id"), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_binding_id: Mapped[str | None] = mapped_column(ForeignKey("storage_binding.id"), index=True)
    storage_root: Mapped[str | None] = mapped_column(String(32))
    storage_relative_path: Mapped[str | None] = mapped_column(Text)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    issued_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("document_variant_id", "version_no"),
        CheckConstraint(
            "(storage_root IS NULL AND storage_relative_path IS NULL) OR "
            "(storage_root IS NOT NULL AND storage_relative_path IS NOT NULL)",
            name="document_version_storage_locator_complete",
        ),
    )


class DocumentRelation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_relation"

    source_document_id: Mapped[str] = mapped_column(ForeignKey("document.id"), nullable=False, index=True)
    target_document_id: Mapped[str] = mapped_column(ForeignKey("document.id"), nullable=False, index=True)
    relation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("source_document_id", "target_document_id", "relation_type"),
        CheckConstraint("source_document_id <> target_document_id", name="document_relation_not_self"),
    )


class TemplateDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "template_definition"

    family_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_type_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_application: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_scope: Mapped[str] = mapped_column(String(32), nullable=False)
    legacy_host_procedure: Mapped[str | None] = mapped_column(String(128))
    legacy_case_number: Mapped[int | None] = mapped_column(Integer)
    variant_type: Mapped[DocumentVariantType] = mapped_column(
        Enum(DocumentVariantType, name="template_variant_type"),
        nullable=False,
    )
    template_name: Mapped[str] = mapped_column(String(255), nullable=False)
    template_pattern: Mapped[str | None] = mapped_column(String(255))
    bookmark_contract: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    notes: Mapped[str | None] = mapped_column(Text)
    template_storage_root: Mapped[str | None] = mapped_column(String(32))
    template_storage_relative_path: Mapped[str | None] = mapped_column(Text)
    template_original_filename: Mapped[str | None] = mapped_column(String(255))
    template_checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("family_code", "template_name"),
        CheckConstraint(
            "(template_storage_root IS NULL AND template_storage_relative_path IS NULL) OR "
            "(template_storage_root IS NOT NULL AND template_storage_relative_path IS NOT NULL)",
            name="template_definition_storage_locator_complete",
        ),
    )


class TemplateBinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "template_binding"

    family_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    template_definition_id: Mapped[str] = mapped_column(ForeignKey("template_definition.id"), nullable=False, index=True)
    gxp_type: Mapped[str | None] = mapped_column(String(32), index=True)
    legacy_mode: Mapped[str | None] = mapped_column(String(64), index=True)
    storage_scope: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("family_code", "template_definition_id", "gxp_type", "legacy_mode", "storage_scope"),
    )


class DocumentGenerationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_generation_run"

    document_id: Mapped[str] = mapped_column(ForeignKey("document.id"), nullable=False, index=True)
    # Nullable for historical rows without provable variant lineage at migration time.
    document_variant_id: Mapped[str | None] = mapped_column(ForeignKey("document_variant.id"), index=True)
    template_binding_id: Mapped[str | None] = mapped_column(ForeignKey("template_binding.id"), index=True)
    template_definition_id: Mapped[str | None] = mapped_column(ForeignKey("template_definition.id"), index=True)
    output_document_version_id: Mapped[str | None] = mapped_column(ForeignKey("document_version.id"), index=True)
    status: Mapped[DocumentGenerationStatus] = mapped_column(
        Enum(DocumentGenerationStatus, name="document_generation_status"),
        nullable=False,
        index=True,
    )
    source_application: Mapped[str | None] = mapped_column(String(32))
    requested_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    input_payload_redacted: Mapped[str | None] = mapped_column(Text)
    error_summary: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True)


class DocumentSourceDependency(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_source_dependency"

    document_generation_run_id: Mapped[str] = mapped_column(
        ForeignKey("document_generation_run.id"),
        nullable=False,
        index=True,
    )
    source_document_id: Mapped[str] = mapped_column(ForeignKey("document.id"), nullable=False, index=True)
    source_document_version_id: Mapped[str | None] = mapped_column(ForeignKey("document_version.id"), index=True)
    dependency_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_bookmarks: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint(
            "document_generation_run_id",
            "source_document_id",
            "source_document_version_id",
            "dependency_type",
        ),
    )


class StorageBinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "storage_binding"

    case_id: Mapped[str | None] = mapped_column(ForeignKey("case.id"), index=True)
    year: Mapped[int | None] = mapped_column(Integer)
    site_legacy_id: Mapped[int | None] = mapped_column(Integer)
    inspection_legacy_code: Mapped[str | None] = mapped_column(String(64))
    relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    observed_folder_label: Mapped[str | None] = mapped_column(String(512))
    storage_class: Mapped[str] = mapped_column(String(64), nullable=False, default="synology_legacy", server_default="synology_legacy")
    __table_args__ = (
        UniqueConstraint("year", "site_legacy_id", "inspection_legacy_code"),
        CheckConstraint(
            "(year IS NULL AND site_legacy_id IS NULL AND inspection_legacy_code IS NULL) OR "
            "(year IS NOT NULL AND site_legacy_id IS NOT NULL AND inspection_legacy_code IS NOT NULL)",
            name="storage_binding_key_triplet_complete",
        ),
    )


class StorageResolutionLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "storage_resolution_log"

    case_id: Mapped[str | None] = mapped_column(ForeignKey("case.id"), index=True)
    year: Mapped[int | None] = mapped_column(Integer)
    site_legacy_id: Mapped[int | None] = mapped_column(Integer)
    inspection_legacy_code: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[StorageResolutionStatus] = mapped_column(
        Enum(StorageResolutionStatus, name="storage_resolution_status"),
        nullable=False,
        index=True,
    )
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    resolved_relative_path: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)


class RbacRole(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rbac_role"

    role_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class AppUser(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "app_user"

    username: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    external_email: Mapped[str | None] = mapped_column(String(255), unique=True)
    external_subject: Mapped[str | None] = mapped_column(String(255), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class AppUserRole(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "app_user_role"

    app_user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id"), nullable=False, index=True)
    rbac_role_id: Mapped[str] = mapped_column(ForeignKey("rbac_role.id"), nullable=False, index=True)
    __table_args__ = (UniqueConstraint("app_user_id", "rbac_role_id"),)


class RbacPermission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rbac_permission"

    permission_code: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class RbacRolePermission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rbac_role_permission"

    rbac_role_id: Mapped[str] = mapped_column(ForeignKey("rbac_role.id"), nullable=False, index=True)
    rbac_permission_id: Mapped[str] = mapped_column(ForeignKey("rbac_permission.id"), nullable=False, index=True)
    __table_args__ = (UniqueConstraint("rbac_role_id", "rbac_permission_id"),)


class AuditEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "audit_event"

    actor_type: Mapped[AuditActorType] = mapped_column(
        Enum(AuditActorType, name="audit_actor_type"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(128), index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    changed_fields_json: Mapped[str | None] = mapped_column(Text)
    old_values_json: Mapped[str | None] = mapped_column(Text)
    new_values_json: Mapped[str | None] = mapped_column(Text)
    payload_redacted: Mapped[str | None] = mapped_column(Text)


class MigrationAnomaly(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "migration_anomaly"

    source_sheet: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_row_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    legacy_row_id: Mapped[str | None] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    required_field: Mapped[str | None] = mapped_column(String(128))
    raw_fk_value: Mapped[str | None] = mapped_column(String(255))
    override_value: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", server_default="open")
    detail_json: Mapped[str | None] = mapped_column(Text)


class CurrentProjectionConflict(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "current_projection_conflict"

    projection_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_sheet: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    classification: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    resolution_policy: Mapped[str] = mapped_column(String(64), nullable=False, default="manual_review_required", server_default="manual_review_required")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", server_default="open")
    detected_on: Mapped[date] = mapped_column(Date, nullable=False)
    adjudicated_on: Mapped[date | None] = mapped_column(Date)
    adjudicated_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    candidate_legacy_ids_json: Mapped[str] = mapped_column(Text, nullable=False)
    adjudication_payload_json: Mapped[str | None] = mapped_column(Text)
    detail_json: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("projection_type", "source_sheet", "business_key", name="uq_current_projection_conflict_open_key"),
    )


class LegacyIdMap(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "legacy_id_map"

    entity_type: Mapped[LegacyEntityType] = mapped_column(
        Enum(LegacyEntityType, name="legacy_id_map_entity_type"),
        nullable=False,
    )
    legacy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_table: Mapped[str] = mapped_column(String(128), nullable=False)
    target_entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("entity_type", "legacy_id"),)


Index("ix_case_site_state", Case.site_id, Case.state)
Index("ix_certificate_case_type", Certificate.case_id, Certificate.certificate_type)
Index("ix_storage_resolution_lookup", StorageResolutionLog.year, StorageResolutionLog.site_legacy_id, StorageResolutionLog.inspection_legacy_code)
Index(
    "ux_document_version_current_per_variant",
    DocumentVersion.document_variant_id,
    unique=True,
    postgresql_where=text("is_current IS TRUE"),
).ddl_if(dialect="postgresql")


class GmpCoverageReviewEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only version/Site/Case review event; not a live coverage grant."""

    __tablename__ = "gmp_coverage_review_event"

    certificate_version_id: Mapped[str] = mapped_column(
        ForeignKey("certificate_version.id"), nullable=False,
    )
    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("case.id"))
    decision_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    decision_status: Mapped[str] = mapped_column(String(16), nullable=False)
    source_snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_page_reference: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id"), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id"), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"),
    )
    __table_args__ = (
        Index("ix_gmp_coverage_review_version_site", "certificate_version_id", "site_id"),
        Index("ix_gmp_coverage_review_case", "case_id"),
        CheckConstraint("decision_kind IN ('SITE_COVERAGE', 'CASE_LINK')", name="gmp_coverage_review_kind"),
        CheckConstraint("decision_status IN ('VERIFIED', 'REJECTED', 'UNRESOLVED')", name="gmp_coverage_review_status"),
        CheckConstraint(
            "(decision_kind = 'SITE_COVERAGE' AND case_id IS NULL) OR "
            "(decision_kind = 'CASE_LINK' AND case_id IS NOT NULL)",
            name="gmp_coverage_review_case_shape",
        ),
        CheckConstraint("length(source_snapshot_sha256) = 64 AND length(source_document_sha256) = 64",
                        name="gmp_coverage_review_digest_lengths"),
        CheckConstraint("length(trim(source_page_reference)) > 0 AND length(trim(rationale)) > 0",
                        name="gmp_coverage_review_source_nonblank"),
    )
