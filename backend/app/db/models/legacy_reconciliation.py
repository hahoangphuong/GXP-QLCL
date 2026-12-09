"""V111 offline-only legacy reconciliation review ledger schema.

All tables are append-only intake records. No approved/migrated state,
verified-document claim, StorageBinding linkage, RBAC grants, or write API.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text,
    UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base, UUIDPrimaryKeyMixin, UUID_TEXT_SAFE


REVIEW_ROUTE_CODES = (
    "EXACT_IDENTITY_FOLDER_METADATA_ONLY",
    "OTHER_CASE_SAME_SITE_NEEDS_INDEPENDENT_LINEAGE",
    "KT_NOT_IN_FROZEN_OWNER_COHORT",
    "SITE_ONLY_WITHOUT_KT",
    "NO_SITE_TOKEN_IN_APPROVED_YEARS",
    "SOURCE_YEAR_NOT_ACCESSIBLE",
)
EVIDENCE_KINDS = (
    "ORIGINAL_DOCUMENT", "ISSUED_DECISION", "SOURCE_LINEAGE",
    "SOURCE_REGISTRY",
)
EVENT_TYPES = (
    "INTAKE_RECORDED", "EVIDENCE_REFERENCED",
    "REVIEW_REQUESTED", "REVIEW_REJECTED", "REVIEW_NOTE",
)


class LegacyReconciliationReview(UUIDPrimaryKeyMixin, Base):
    """An immutable intake anchor, not a grant of historical folder ownership."""

    __tablename__ = "legacy_reconciliation_review"

    case_id: Mapped[str] = mapped_column(ForeignKey("case.id"), nullable=False)
    site_id: Mapped[str] = mapped_column(ForeignKey("site.id"), nullable=False)
    source_snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_route: Mapped[str] = mapped_column(String(64), nullable=False)
    initial_state: Mapped[str] = mapped_column(
        String(48), nullable=False, server_default="AWAITING_INDEPENDENT_EVIDENCE"
    )
    intake_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1"
    )
    opened_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("app_user.id"), nullable=False
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "site_id"], ["case.id", "case.site_id"],
            name="fk_legacy_review_case_site", onupdate="RESTRICT", ondelete="RESTRICT",
        ),
        UniqueConstraint("case_id", "source_snapshot_sha256",
                         name="uq_legacy_review_case_snapshot"),
        Index("ix_legacy_review_site_route", "site_id", "evidence_route"),
        CheckConstraint("length(source_snapshot_sha256) = 64",
                        name="legacy_review_snapshot_digest_length"),
        CheckConstraint(
            "evidence_route IN (" + ", ".join(repr(x) for x in REVIEW_ROUTE_CODES) + ")",
            name="legacy_review_route_known",
        ),
        CheckConstraint("initial_state = 'AWAITING_INDEPENDENT_EVIDENCE'",
                        name="legacy_review_intake_pending_only"),
        CheckConstraint("intake_version = 1", name="legacy_review_initial_version"),
    )


class LegacyReconciliationEvidence(UUIDPrimaryKeyMixin, Base):
    """An UNVERIFIED evidence *reference*; no binary validation or acceptance."""

    __tablename__ = "legacy_reconciliation_evidence"

    review_id: Mapped[str] = mapped_column(
        ForeignKey("legacy_reconciliation_review.id"), nullable=False
    )
    evidence_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    claimed_content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_system: Mapped[str] = mapped_column(String(128), nullable=False)
    source_reference: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="UNVERIFIED"
    )
    recorded_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("app_user.id"), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        Index("ix_legacy_evidence_review", "review_id"),
        CheckConstraint(
            "evidence_kind IN (" + ", ".join(repr(x) for x in EVIDENCE_KINDS) + ")",
            name="legacy_evidence_kind_known",
        ),
        CheckConstraint(
            "length(claimed_content_sha256) = 64",
            name="legacy_evidence_claimed_digest_shape",
        ),
        CheckConstraint("length(trim(source_system)) > 0",
                        name="legacy_evidence_source_nonblank"),
        CheckConstraint("length(trim(source_reference)) > 0",
                        name="legacy_evidence_reference_nonblank"),
        CheckConstraint("verification_status = 'UNVERIFIED'",
                        name="legacy_evidence_unverified_only"),
    )


class LegacyReconciliationReviewEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only event sequence. No APPROVED or MIGRATED event type."""

    __tablename__ = "legacy_reconciliation_review_event"

    review_id: Mapped[str] = mapped_column(
        ForeignKey("legacy_reconciliation_review.id"), nullable=False
    )
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_event_id: Mapped[str | None] = mapped_column(UUID_TEXT_SAFE, nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[str] = mapped_column(
        ForeignKey("app_user.id"), nullable=False
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        UniqueConstraint("review_id", "sequence_no",
                         name="uq_legacy_review_event_sequence"),
        UniqueConstraint("review_id", "id",
                         name="uq_legacy_review_event_identity_scope"),
        ForeignKeyConstraint(
            ["review_id", "previous_event_id"],
            ["legacy_reconciliation_review_event.review_id",
             "legacy_reconciliation_review_event.id"],
            name="fk_legacy_review_event_same_review_previous",
        ),
        UniqueConstraint("previous_event_id",
                         name="uq_legacy_review_event_successor"),
        Index("ix_legacy_review_event_review", "review_id"),
        CheckConstraint("sequence_no >= 1", name="legacy_review_event_seq_positive"),
        CheckConstraint(
            "(sequence_no = 1 AND previous_event_id IS NULL) OR "
            "(sequence_no > 1 AND previous_event_id IS NOT NULL)",
            name="legacy_review_event_chain_shape",
        ),
        CheckConstraint(
            "event_type IN (" + ", ".join(repr(x) for x in EVENT_TYPES) + ")",
            name="legacy_review_event_type_known",
        ),
        CheckConstraint(
            "(sequence_no = 1 AND event_type = 'INTAKE_RECORDED') OR "
            "(sequence_no > 1 AND event_type <> 'INTAKE_RECORDED')",
            name="legacy_review_event_first_kind",
        ),
        CheckConstraint("length(trim(rationale)) > 0",
                        name="legacy_review_event_rationale_nonblank"),
    )
