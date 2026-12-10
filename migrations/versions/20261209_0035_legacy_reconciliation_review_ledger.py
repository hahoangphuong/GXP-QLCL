"""V111 append-only intake/evidence/review-event schema, NO authorization.

Revision ID: 20261209_0035
Revises: 20261125_0034

NO backfill, no approval role, no API write route, no mutation of historic
Case, StorageBinding, Synology, inspection decisions or dates.
This revision is committed as a Draft PR and MUST NOT be applied to rehearsal
or production as part of the V111 read-only qualification.
"""
from alembic import op
import sqlalchemy as sa

from backend.app.db.base import UUID_TEXT_SAFE

revision = "20261209_0035"
down_revision = "20261125_0034"
branch_labels = None
depends_on = None

ROUTES = (
    "EXACT_IDENTITY_FOLDER_METADATA_ONLY",
    "OTHER_CASE_SAME_SITE_NEEDS_INDEPENDENT_LINEAGE",
    "KT_NOT_IN_FROZEN_OWNER_COHORT",
    "SITE_ONLY_WITHOUT_KT",
    "NO_SITE_TOKEN_IN_APPROVED_YEARS",
    "SOURCE_YEAR_NOT_ACCESSIBLE",
)
KINDS = ("ORIGINAL_DOCUMENT", "ISSUED_DECISION", "SOURCE_LINEAGE", "SOURCE_REGISTRY")
EVENTS = (
    "INTAKE_RECORDED", "EVIDENCE_REFERENCED", "REVIEW_REQUESTED",
    "REVIEW_REJECTED", "REVIEW_NOTE",
)
TABLES = (
    "legacy_reconciliation_review",
    "legacy_reconciliation_evidence",
    "legacy_reconciliation_review_event",
)


def _sql_values(values):
    return ", ".join("'" + x + "'" for x in values)



def require_separate_migration_actor(conn):
    """Fail before DDL when the migration actor is the live application role.

    An unprivileged runtime identity must never become owner of new ledger
    tables/functions. The entire legacy rehearsal database is excluded from
    this DRAFT revision, regardless of database role. PostgreSQL DDL is
    restricted to the existing disposable CI database name; this name alone
    is not proof of environment provenance. Never run on a real database.
    """
    if conn.dialect.name == "sqlite":
        return  # Existing disposable SQLite schema tests.
    if conn.dialect.name != "postgresql":
        raise RuntimeError("V138_UNSUPPORTED_MIGRATION_DIALECT")
    database, actor = conn.exec_driver_sql(
        "SELECT current_database(), current_user"
    ).one()
    if database == "gxp_legacy_rehearsal":
        raise RuntimeError("V117_REHEARSAL_MIGRATION_PROHIBITED")
    if actor == "gxp_app":
        raise RuntimeError("V117_RUNTIME_ROLE_CANNOT_OWN_LEDGER")
    if database != "gxp_qlcl_test":
        raise RuntimeError("V138_DRAFT_POSTGRES_DATABASE_NOT_DISPOSABLE")


def upgrade():
    require_separate_migration_actor(op.get_bind())
    # Unique parent index works on PostgreSQL and SQLite without rebuilding Case.
    op.create_index("uq_case_id_site_legacy_review", "case", ["id", "site_id"], unique=True)
    op.create_table(
        "legacy_reconciliation_review",
        sa.Column("id", UUID_TEXT_SAFE, primary_key=True),
        sa.Column("case_id", UUID_TEXT_SAFE, sa.ForeignKey("case.id"),
                  nullable=False),
        sa.Column("site_id", UUID_TEXT_SAFE, sa.ForeignKey("site.id"),
                  nullable=False),
        sa.Column("source_snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("evidence_route", sa.String(64), nullable=False),
        sa.Column("initial_state", sa.String(48), nullable=False,
                  server_default="AWAITING_INDEPENDENT_EVIDENCE"),
        sa.Column("intake_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("opened_by_user_id", UUID_TEXT_SAFE, sa.ForeignKey("app_user.id"),
                  nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["case_id", "site_id"], ["case.id", "case.site_id"],
            name="fk_legacy_review_case_site", onupdate="RESTRICT", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("case_id", "source_snapshot_sha256",
                            name="uq_legacy_review_case_snapshot"),
        sa.CheckConstraint("length(source_snapshot_sha256) = 64",
                           name="legacy_review_snapshot_digest_length"),
        sa.CheckConstraint("evidence_route IN (" + _sql_values(ROUTES) + ")",
                           name="legacy_review_route_known"),
        sa.CheckConstraint("initial_state = 'AWAITING_INDEPENDENT_EVIDENCE'",
                           name="legacy_review_intake_pending_only"),
        sa.CheckConstraint("intake_version = 1",
                           name="legacy_review_initial_version"),
    )
    op.create_index("ix_legacy_review_site_route",
                    "legacy_reconciliation_review", ["site_id", "evidence_route"])

    op.create_table(
        "legacy_reconciliation_evidence",
        sa.Column("id", UUID_TEXT_SAFE, primary_key=True),
        sa.Column("review_id", UUID_TEXT_SAFE,
                  sa.ForeignKey("legacy_reconciliation_review.id"), nullable=False),
        sa.Column("evidence_kind", sa.String(32), nullable=False),
        sa.Column("claimed_content_sha256", sa.String(64), nullable=False),
        sa.Column("source_system", sa.String(128), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False,
                  server_default="UNVERIFIED"),
        sa.Column("recorded_by_user_id", UUID_TEXT_SAFE,
                  sa.ForeignKey("app_user.id"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("evidence_kind IN (" + _sql_values(KINDS) + ")",
                           name="legacy_evidence_kind_known"),
        sa.CheckConstraint("length(claimed_content_sha256) = 64",
                           name="legacy_evidence_claimed_digest_shape"),
        sa.CheckConstraint("length(trim(source_system)) > 0",
                           name="legacy_evidence_source_nonblank"),
        sa.CheckConstraint("length(trim(source_reference)) > 0",
                           name="legacy_evidence_reference_nonblank"),
        sa.CheckConstraint("verification_status = 'UNVERIFIED'",
                           name="legacy_evidence_unverified_only"),
    )
    op.create_index("ix_legacy_evidence_review",
                    "legacy_reconciliation_evidence", ["review_id"])

    op.create_table(
        "legacy_reconciliation_review_event",
        sa.Column("id", UUID_TEXT_SAFE, primary_key=True),
        sa.Column("review_id", UUID_TEXT_SAFE,
                  sa.ForeignKey("legacy_reconciliation_review.id"), nullable=False),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("previous_event_id", UUID_TEXT_SAFE),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("actor_user_id", UUID_TEXT_SAFE,
                  sa.ForeignKey("app_user.id"), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.UniqueConstraint("review_id", "sequence_no",
                            name="uq_legacy_review_event_sequence"),
        sa.UniqueConstraint("review_id", "id",
                            name="uq_legacy_review_event_identity_scope"),
        sa.ForeignKeyConstraint(
            ["review_id", "previous_event_id"],
            ["legacy_reconciliation_review_event.review_id",
             "legacy_reconciliation_review_event.id"],
            name="fk_legacy_review_event_same_review_previous",
        ),
        sa.UniqueConstraint("previous_event_id",
                            name="uq_legacy_review_event_successor"),
        sa.CheckConstraint("sequence_no >= 1",
                           name="legacy_review_event_seq_positive"),
        sa.CheckConstraint("(sequence_no = 1 AND previous_event_id IS NULL) OR "
                           "(sequence_no > 1 AND previous_event_id IS NOT NULL)",
                           name="legacy_review_event_chain_shape"),
        sa.CheckConstraint("event_type IN (" + _sql_values(EVENTS) + ")",
                           name="legacy_review_event_type_known"),
        sa.CheckConstraint(
            "(sequence_no = 1 AND event_type = 'INTAKE_RECORDED') OR "
            "(sequence_no > 1 AND event_type <> 'INTAKE_RECORDED')",
            name="legacy_review_event_first_kind",
        ),
        sa.CheckConstraint("length(trim(rationale)) > 0",
                           name="legacy_review_event_rationale_nonblank"),
    )
    op.create_index("ix_legacy_review_event_review",
                    "legacy_reconciliation_review_event", ["review_id"])

    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql("""
            CREATE FUNCTION legacy_reconciliation_reject_mutation()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'LEGACY_RECONCILIATION_APPEND_ONLY';
            END;
            $$
        """)
        for table in TABLES:
            op.execute(sa.text(
                "CREATE TRIGGER trg_" + table + "_append_only "
                "BEFORE UPDATE OR DELETE ON " + table +
                " FOR EACH ROW EXECUTE FUNCTION legacy_reconciliation_reject_mutation()"
            ))
        # TRUNCATE does not fire row-level DELETE triggers.
        for table in TABLES:
            op.execute(sa.text(
                "CREATE TRIGGER trg_" + table + "_truncate_block "
                "BEFORE TRUNCATE ON " + table +
                " FOR EACH STATEMENT EXECUTE FUNCTION legacy_reconciliation_reject_mutation()"
            ))
        conn.exec_driver_sql("""
            CREATE FUNCTION legacy_reconciliation_check_chain()
            RETURNS trigger LANGUAGE plpgsql AS $$
            DECLARE prior_sequence INTEGER;
            BEGIN
                IF NEW.sequence_no > 1 THEN
                    SELECT e.sequence_no INTO prior_sequence
                    FROM legacy_reconciliation_review_event e
                    WHERE e.id = NEW.previous_event_id AND e.review_id = NEW.review_id;
                    IF prior_sequence IS NULL OR prior_sequence <> NEW.sequence_no - 1 THEN
                        RAISE EXCEPTION 'LEGACY_RECONCILIATION_EVENT_CHAIN_GAP';
                    END IF;
                END IF;
                RETURN NEW;
            END;
            $$
        """)
        op.execute(sa.text("""
            CREATE TRIGGER trg_legacy_review_event_insert_chain
            BEFORE INSERT ON legacy_reconciliation_review_event
            FOR EACH ROW EXECUTE FUNCTION legacy_reconciliation_check_chain()
        """))
    elif conn.dialect.name == "sqlite":
        op.execute(sa.text("""
            CREATE TRIGGER trg_legacy_review_event_insert_chain
            BEFORE INSERT ON legacy_reconciliation_review_event
            WHEN NEW.sequence_no > 1 AND NOT EXISTS (
                SELECT 1 FROM legacy_reconciliation_review_event e
                WHERE e.id = NEW.previous_event_id AND e.review_id = NEW.review_id
                  AND e.sequence_no = NEW.sequence_no - 1
            )
            BEGIN SELECT RAISE(ABORT, 'LEGACY_RECONCILIATION_EVENT_CHAIN_GAP'); END
        """))
        for table in TABLES:
            for action in ("UPDATE", "DELETE"):
                op.execute(sa.text(
                    "CREATE TRIGGER trg_" + table + "_" + action.lower() +
                    "_append_only BEFORE " + action + " ON " + table +
                    " BEGIN SELECT RAISE(ABORT, 'LEGACY_RECONCILIATION_APPEND_ONLY'); END"
                ))


def downgrade():
    conn = op.get_bind()
    require_separate_migration_actor(conn)
    for table in TABLES:
        if conn.execute(sa.text("SELECT 1 FROM " + table + " LIMIT 1")).first():
            raise RuntimeError("V111_LEDGER_DOWNGRADE_REQUIRES_EMPTY_TABLES")

    if conn.dialect.name == "postgresql":
        op.execute(sa.text(
            "DROP TRIGGER trg_legacy_review_event_insert_chain "
            "ON legacy_reconciliation_review_event"
        ))
        op.execute(sa.text("DROP FUNCTION legacy_reconciliation_check_chain()"))
        for table in reversed(TABLES):
            op.execute(sa.text("DROP TRIGGER trg_" + table +
                               "_truncate_block ON " + table))
            op.execute(sa.text("DROP TRIGGER trg_" + table +
                               "_append_only ON " + table))
        op.execute(sa.text("DROP FUNCTION legacy_reconciliation_reject_mutation()"))
    elif conn.dialect.name == "sqlite":
        op.execute(sa.text("DROP TRIGGER trg_legacy_review_event_insert_chain"))
        for table in reversed(TABLES):
            for action in ("UPDATE", "DELETE"):
                op.execute(sa.text("DROP TRIGGER trg_" + table + "_" +
                                   action.lower() + "_append_only"))

    op.drop_index("ix_legacy_review_event_review",
                  table_name="legacy_reconciliation_review_event")
    op.drop_table("legacy_reconciliation_review_event")
    op.drop_index("ix_legacy_evidence_review",
                  table_name="legacy_reconciliation_evidence")
    op.drop_table("legacy_reconciliation_evidence")
    op.drop_index("ix_legacy_review_site_route",
                  table_name="legacy_reconciliation_review")
    op.drop_table("legacy_reconciliation_review")
    op.drop_index("uq_case_id_site_legacy_review", table_name="case")
