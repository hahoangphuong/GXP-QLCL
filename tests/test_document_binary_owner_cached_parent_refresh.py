"""Two-session owner revalidation for canonical Document binary locators.

A locator is a sensitive read, even without opening the underlying bytes.
Never authorize it from Document or CAPA owner identities cached before
another committed business-owner change.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
import pytest

from backend.app.db.base import Base
from backend.app.db.enums import CaseState, DocumentVariantType, DocumentGenerationStatus, DocumentGenerationStatus, DocumentGenerationStatus
from backend.app.db.models.phase1 import (
    CapaCycle, Case, Company, Document, DocumentVariant, DocumentVersion, DocumentGenerationRun, DocumentSourceDependency, Site,
)
from backend.app.services.document_api import DocumentWorkflowService
import backend.app.document.output_version as output_version_module
from backend.app.document.output_version import OutputVersionAllocationError


def _seed_binary(tmp_path, *, scope: str):
    engine = create_engine(f"sqlite:///{tmp_path / 'binary_owner.sqlite'}", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(legal_name="Two-session binary owner regression")
        db.add(company)
        db.flush()
        site = Site(company_id=company.id, site_name="Synthetic owner Site")
        db.add(site)
        db.flush()
        original = Case(site_id=site.id, gxp_type="GMP", state=CaseState.PLANNED)
        other = Case(site_id=site.id, gxp_type="GMP", state=CaseState.PLANNED)
        db.add_all([original, other])
        db.flush()
        cycle_id = None
        if scope == "capa_cycle":
            cycle = CapaCycle(
                case_id=original.id, round_no=1, status="requested",
                requested_on=None, submitted_on=None, assessed_on=None,
                assessor_name=None, result=None,
            )
            db.add(cycle)
            db.flush()
            cycle_id = cycle.id
        doc = Document(
            case_id=original.id if scope == "case" else None,
            capa_cycle_id=cycle_id,
            family_code="SYNTHETIC_BINARY_OWNER",
            document_type_code="SYNTHETIC_BINARY_OWNER",
        )
        db.add(doc)
        db.flush()
        variant = DocumentVariant(
            document_id=doc.id, variant_type=DocumentVariantType.EDITABLE_DOCX,
            is_active=True,
        )
        db.add(variant)
        db.flush()
        version = DocumentVersion(
            document_variant_id=variant.id, version_no=1, is_current=True,
            storage_root="inspection", storage_relative_path="synthetic/owner.docx",
            original_filename="owner.docx", checksum_sha256="a" * 64,
        )
        db.add(version)
        db.commit()
        return engine, original.id, other.id, doc.id, cycle_id


def test_locator_rechecks_document_exclusive_case_owner_after_other_session_commit(tmp_path):
    engine, old_case, new_case, doc_id, _ = _seed_binary(tmp_path, scope="case")
    service = DocumentWorkflowService()
    try:
        with Session(engine, expire_on_commit=False) as cached_session:
            old_document = cached_session.get(Document, doc_id)
            assert old_document.case_id == old_case

            with Session(engine) as writer:
                canonical = writer.get(Document, doc_id)
                canonical.case_id = new_case
                writer.commit()

            with pytest.raises(HTTPException) as exc:
                service.get_current_document_binary_locator_for_parent(
                    cached_session, document_id=doc_id,
                    expected_parent_scope="case", expected_parent_id=old_case,
                )
            assert exc.value.status_code == 404
            assert "requested business owner" in str(exc.value.detail)
            cached_session.rollback()
        with Session(engine) as verify:
            assert verify.get(Document, doc_id).case_id == new_case
    finally:
        engine.dispose()


def test_locator_rechecks_capa_case_owner_after_other_session_commit(tmp_path):
    engine, old_case, new_case, doc_id, cycle_id = _seed_binary(tmp_path, scope="capa_cycle")
    assert cycle_id is not None
    service = DocumentWorkflowService()
    try:
        with Session(engine, expire_on_commit=False) as cached_session:
            old_cycle = cached_session.get(CapaCycle, cycle_id)
            assert old_cycle.case_id == old_case

            with Session(engine) as writer:
                canonical = writer.get(CapaCycle, cycle_id)
                canonical.case_id = new_case
                writer.commit()

            with pytest.raises(HTTPException) as exc:
                service.get_current_document_binary_locator_for_parent(
                    cached_session, document_id=doc_id,
                    expected_parent_scope="capa_cycle", expected_parent_id=cycle_id,
                    expected_case_id=old_case,
                )
            assert exc.value.status_code == 404
            assert "requested case" in str(exc.value.detail)
            cached_session.rollback()
        with Session(engine) as verify:
            assert verify.get(CapaCycle, cycle_id).case_id == new_case
    finally:
        engine.dispose()


@pytest.mark.parametrize("draft_owner", ["variant", "version"])
def test_locator_uses_committed_binary_snapshot_without_discarding_local_draft(tmp_path, draft_owner):
    """Sensitive read must not autoflush or refresh operator's variant/version draft."""
    engine, case_id, _, doc_id, _ = _seed_binary(tmp_path, scope="case")
    service = DocumentWorkflowService()
    try:
        with Session(engine, autoflush=True, expire_on_commit=False) as db:
            variant = db.query(DocumentVariant).filter_by(document_id=doc_id).one()
            version = db.query(DocumentVersion).filter_by(document_variant_id=variant.id).one()
            if draft_owner == "variant":
                variant.is_active = False
            else:
                version.storage_relative_path = "draft/not-yet-saved.docx"
            pending = Company(legal_name="Unrelated pending company")
            db.add(pending)

            statements, flushes = [], []

            def on_sql(_conn, _cursor, statement, _params, _context, _many):
                statements.append(statement.lstrip().split(None, 1)[0].upper())

            def on_flush(*_args):
                flushes.append(True)
                raise AssertionError("Binary locator GET must not flush operator drafts")

            event.listen(engine, "before_cursor_execute", on_sql)
            event.listen(db, "before_flush", on_flush)
            try:
                locator = service.get_current_document_binary_locator_for_parent(
                    db, document_id=doc_id,
                    expected_parent_scope="case", expected_parent_id=case_id,
                )
            finally:
                event.remove(engine, "before_cursor_execute", on_sql)
                event.remove(db, "before_flush", on_flush)
            assert locator.storage_relative_path == "synthetic/owner.docx"
            assert not flushes
            assert statements and set(statements) <= {"SELECT"}
            assert pending in db.new
            if draft_owner == "variant":
                assert variant.is_active is False
                assert variant in db.dirty
            else:
                assert version.storage_relative_path == "draft/not-yet-saved.docx"
                assert version in db.dirty
            db.rollback()
        with Session(engine) as check:
            assert check.query(Company).count() == 1
            assert check.query(DocumentVariant).one().is_active is True
            assert check.query(DocumentVersion).one().storage_relative_path == "synthetic/owner.docx"
    finally:
        engine.dispose()


def test_locator_rechecks_committed_version_after_cached_identity(tmp_path):
    """A cached clean Version must not authorize a stale storage location."""
    engine, case_id, _, doc_id, _ = _seed_binary(tmp_path, scope="case")
    try:
        with Session(engine, expire_on_commit=False) as cached:
            variant = cached.query(DocumentVariant).filter_by(document_id=doc_id).one()
            version = cached.query(DocumentVersion).filter_by(document_variant_id=variant.id).one()
            assert version.storage_relative_path == "synthetic/owner.docx"
            with Session(engine) as writer:
                committed = writer.get(DocumentVersion, version.id)
                committed.storage_relative_path = "synthetic/updated.docx"
                writer.commit()
            locator = DocumentWorkflowService().get_current_document_binary_locator_for_parent(
                cached, document_id=doc_id,
                expected_parent_scope="case", expected_parent_id=case_id,
            )
            assert locator.storage_relative_path == "synthetic/updated.docx"
            # The established clean-cache contract refreshes a version that
            # has no local draft; dirty cached versions remain untouched.
            assert version.storage_relative_path == "synthetic/updated.docx"
            cached.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "draft",
    ["document_title", "document_owner", "variant", "version", "run_status", "dependency"],
)
def test_document_get_reports_persisted_scalar_metadata_without_losing_draft(tmp_path, draft):
    """GET must not leak or write any locally edited document/variant/run metadata."""
    engine, case_id, other_case_id, doc_id, _ = _seed_binary(tmp_path, scope="case")
    service = DocumentWorkflowService()
    try:
        with Session(engine) as setup:
            run = DocumentGenerationRun(
                document_id=doc_id, status=DocumentGenerationStatus.PENDING,
                source_application="Word", idempotency_key=None,
            )
            setup.add(run)
            setup.flush()
            dep = DocumentSourceDependency(
                document_generation_run_id=run.id, source_document_id=doc_id,
                dependency_type="copy_forward", source_bookmarks='["A"]',
                notes="committed source",
            )
            setup.add(dep)
            setup.commit()
            run_id, dep_id = run.id, dep.id

        with Session(engine, autoflush=True, expire_on_commit=False) as db:
            document = db.get(Document, doc_id)
            variant = db.query(DocumentVariant).filter_by(document_id=doc_id).one()
            version = db.query(DocumentVersion).filter_by(document_variant_id=variant.id).one()
            run = db.get(DocumentGenerationRun, run_id)
            dep = db.get(DocumentSourceDependency, dep_id)
            if draft == "document_title":
                document.title = "UNSAVED-DOCUMENT-TITLE"
            elif draft == "document_owner":
                document.case_id = other_case_id
            elif draft == "variant":
                variant.is_active = False
            elif draft == "version":
                version.original_filename = "UNSAVED-OUTPUT.docx"
            elif draft == "run_status":
                run.status = DocumentGenerationStatus.FAILED
            else:
                dep.notes = "UNSAVED-DEPENDENCY"
            pending = Company(legal_name="UNSAVED-GET-OTHER-ENTITY")
            db.add(pending)

            flushes = []
            def forbid_flush(*_args):
                flushes.append(True)
                raise AssertionError("Document GET cannot flush a staged operator draft")

            event.listen(db, "before_flush", forbid_flush)
            try:
                result = service.get_document(db, doc_id)
                run_result = service.get_generation_run(db, run_id)
            finally:
                event.remove(db, "before_flush", forbid_flush)

            assert result["document_id"] == doc_id
            assert result["title"] is None
            assert result["case_id"] == case_id
            assert result["variants"][0]["is_active"] is True
            assert result["variants"][0]["versions"][0]["original_filename"] == "owner.docx"
            assert result["generation_runs"][0]["status"] == "pending"
            assert run_result["status"] == "pending"
            assert run_result["source_dependencies"] == [{
                "source_family_code": "SYNTHETIC_BINARY_OWNER",
                "dependency_type": "copy_forward",
                "required_bookmarks": ["A"],
                "condition": "committed source",
            }]
            assert not flushes
            assert pending in db.new
            assert any(db.is_modified(obj, include_collections=False)
                       for obj in (document, variant, version, run, dep))
            db.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize("changed", ["document_title", "variant", "version", "run_status"])
def test_document_get_rechecks_committed_metadata_after_cached_identity(tmp_path, changed):
    """A clean cached entity must not substitute for another writer's committed change."""
    engine, _case_id, _other, doc_id, _ = _seed_binary(tmp_path, scope="case")
    service = DocumentWorkflowService()
    try:
        with Session(engine) as setup:
            run = DocumentGenerationRun(
                document_id=doc_id, status=DocumentGenerationStatus.PENDING,
            )
            setup.add(run)
            setup.commit()
            run_id = run.id
        with Session(engine, expire_on_commit=False) as cached:
            doc = cached.get(Document, doc_id)
            variant = cached.query(DocumentVariant).filter_by(document_id=doc_id).one()
            version = cached.query(DocumentVersion).filter_by(document_variant_id=variant.id).one()
            run = cached.get(DocumentGenerationRun, run_id)
            with Session(engine) as writer:
                if changed == "document_title":
                    writer.get(Document, doc_id).title = "committed-new-title"
                elif changed == "variant":
                    writer.get(DocumentVariant, variant.id).is_active = False
                elif changed == "version":
                    writer.get(DocumentVersion, version.id).original_filename = "new-current.docx"
                else:
                    writer.get(DocumentGenerationRun, run_id).status = DocumentGenerationStatus.SUCCEEDED
                writer.commit()

            detail = service.get_document(cached, doc_id)
            status = service.get_generation_run(cached, run_id)
            if changed == "document_title":
                assert detail["title"] == "committed-new-title"
                assert doc.title is None
            elif changed == "variant":
                assert detail["variants"][0]["is_active"] is False
                assert variant.is_active is True
            elif changed == "version":
                assert detail["variants"][0]["versions"][0]["original_filename"] == "new-current.docx"
                assert version.original_filename == "owner.docx"
            else:
                assert status["status"] == "succeeded"
                assert detail["generation_runs"][0]["status"] == "succeeded"
                assert run.status == DocumentGenerationStatus.PENDING
            cached.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "lock_kind",
    ["allocation_run", "finalization_run", "output_variant"],
)
@pytest.mark.parametrize("draft_kind", ["dirty", "deleted"])
def test_output_identity_refresh_rejects_target_draft_before_flush(tmp_path, lock_kind, draft_kind):
    """A lock-refresh may never silently replace or autoflush its target draft."""
    engine, _case_id, _other_case_id, doc_id, _ = _seed_binary(tmp_path, scope="case")
    try:
        with Session(engine) as setup:
            variant = setup.query(DocumentVariant).filter_by(document_id=doc_id).one()
            run = DocumentGenerationRun(
                document_id=doc_id,
                document_variant_id=variant.id,
                status=DocumentGenerationStatus.PENDING,
                source_application="Word",
            )
            setup.add(run)
            setup.commit()
            run_id, variant_id = run.id, variant.id

        with Session(engine, autoflush=True, expire_on_commit=False) as session:
            if lock_kind == "output_variant":
                target = session.get(DocumentVariant, variant_id)
                original = target.is_active
                if draft_kind == "dirty":
                    target.is_active = False
                owner = output_version_module._lock_document_variant_for_output_version
                target_id = variant_id
            else:
                target = session.get(DocumentGenerationRun, run_id)
                original = target.error_summary
                if draft_kind == "dirty":
                    target.error_summary = "UNSAVED-RENDER-DRAFT"
                owner = (
                    output_version_module._lock_generation_run_for_output_allocation
                    if lock_kind == "allocation_run"
                    else output_version_module._lock_generation_run_for_output_finalization
                )
                target_id = run_id
            if draft_kind == "deleted":
                session.delete(target)

            unrelated = Company(legal_name="UNSAVED-OUTPUT-LOCK-OTHER")
            session.add(unrelated)
            flushes = []

            def forbid_flush(*_args):
                flushes.append(True)
                raise AssertionError("Output identity guard must not autoflush drafts")

            event.listen(session, "before_flush", forbid_flush)
            try:
                with pytest.raises(OutputVersionAllocationError, match="uncommitted changes"):
                    owner(session, target_id)
            finally:
                event.remove(session, "before_flush", forbid_flush)

            assert flushes == []
            assert unrelated in session.new
            if draft_kind == "deleted":
                assert target in session.deleted
            else:
                assert session.is_modified(target, include_collections=False)
                if lock_kind == "output_variant":
                    assert target.is_active is False
                else:
                    assert target.error_summary == "UNSAVED-RENDER-DRAFT"
            session.rollback()
        with Session(engine) as verification:
            if lock_kind == "output_variant":
                assert verification.get(DocumentVariant, variant_id).is_active == original
            else:
                assert verification.get(DocumentGenerationRun, run_id).error_summary == original
    finally:
        engine.dispose()


@pytest.mark.parametrize("lock_kind", ["allocation_run", "finalization_run", "output_variant"])
def test_output_identity_refresh_with_unrelated_pending_draft_never_autoflush(tmp_path, lock_kind):
    """A valid clean identity lock can proceed without writing another draft."""
    engine, _case_id, _other_case_id, doc_id, _ = _seed_binary(tmp_path, scope="case")
    try:
        with Session(engine) as setup:
            variant = setup.query(DocumentVariant).filter_by(document_id=doc_id).one()
            run = DocumentGenerationRun(
                document_id=doc_id, document_variant_id=variant.id,
                status=DocumentGenerationStatus.PENDING,
            )
            setup.add(run)
            setup.commit()
            run_id, variant_id = run.id, variant.id

        with Session(engine, autoflush=True, expire_on_commit=False) as session:
            if lock_kind == "output_variant":
                target_id = variant_id
                owner = output_version_module._lock_document_variant_for_output_version
            else:
                target_id = run_id
                owner = (
                    output_version_module._lock_generation_run_for_output_allocation
                    if lock_kind == "allocation_run"
                    else output_version_module._lock_generation_run_for_output_finalization
                )
            staged = Company(legal_name="UNSAVED-CLEAN-OUTPUT-LOCK-OTHER")
            session.add(staged)
            flushes = []

            def forbid_flush(*_args):
                flushes.append(True)
                raise AssertionError("Output identity lock autoflushed unrelated draft")

            event.listen(session, "before_flush", forbid_flush)
            try:
                locked = owner(session, target_id)
            finally:
                event.remove(session, "before_flush", forbid_flush)

            assert locked.id == target_id
            assert staged in session.new
            assert flushes == []
            session.rollback()
        with Session(engine) as verify:
            assert verify.query(Company).count() == 1
    finally:
        engine.dispose()


def _seed_pending_finalization(tmp_path):
    from backend.app.document.output_version import OutputVersionAllocation

    engine, case_id, _other_case_id, document_id, _ = _seed_binary(
        tmp_path, scope="case",
    )
    with Session(engine) as setup:
        version = setup.query(DocumentVersion).join(DocumentVariant).filter(
            DocumentVariant.document_id == document_id
        ).one()
        version.is_current = False
        version.checksum_sha256 = None
        run = DocumentGenerationRun(
            document_id=document_id,
            document_variant_id=version.document_variant_id,
            output_document_version_id=version.id,
            status=DocumentGenerationStatus.PENDING,
            source_application="Word",
        )
        setup.add(run)
        setup.commit()
        allocation = OutputVersionAllocation(
            document_id=document_id,
            document_variant_id=version.document_variant_id,
            document_version_id=version.id,
            generation_run_id=run.id,
            version_no=version.version_no,
            storage_root=version.storage_root,
            storage_relative_path=version.storage_relative_path,
            original_filename=version.original_filename,
            storage_binding_id=None,
        )
    return engine, allocation


@pytest.mark.parametrize("draft_kind", ["dirty_locator", "dirty_current", "deleted"])
def test_finalization_rejects_version_draft_before_storage_write(tmp_path, draft_kind):
    """Version target drafts survive a rejected finalize without accidental I/O."""
    from types import SimpleNamespace
    from backend.app.document.output_version import (
        OutputVersionAllocationError, finalize_output_document_version_write,
    )

    engine, allocation = _seed_pending_finalization(tmp_path)
    try:
        with Session(engine, autoflush=True, expire_on_commit=False) as db:
            version = db.get(DocumentVersion, allocation.document_version_id)
            if draft_kind == "dirty_locator":
                version.storage_relative_path = "UNSAVED/local-draft.docx"
            elif draft_kind == "dirty_current":
                version.is_current = True
            else:
                db.delete(version)
            unrelated = Company(legal_name="UNSAVED-FINALIZE-OTHER")
            db.add(unrelated)
            flushes = []
            writes = []

            def forbid_flush(*_args):
                flushes.append(True)
                raise AssertionError("Finalization may not flush a draft during admission")

            def forbid_write(*_args, **_kwargs):
                writes.append(True)
                raise AssertionError("Finalization must not write before draft admission")

            event.listen(db, "before_flush", forbid_flush)
            try:
                with pytest.raises(OutputVersionAllocationError, match="Document version has uncommitted changes"):
                    finalize_output_document_version_write(
                        db, SimpleNamespace(write_stream=forbid_write),
                        allocation, binary_payload=b"must-not-write",
                    )
            finally:
                event.remove(db, "before_flush", forbid_flush)
            assert flushes == []
            assert writes == []
            assert unrelated in db.new
            if draft_kind == "deleted":
                assert version in db.deleted
            elif draft_kind == "dirty_locator":
                assert version.storage_relative_path == "UNSAVED/local-draft.docx"
            else:
                assert version.is_current is True
            db.rollback()
        with Session(engine) as verify:
            persisted = verify.get(DocumentVersion, allocation.document_version_id)
            assert persisted is not None
            assert persisted.storage_relative_path == allocation.storage_relative_path
            assert persisted.is_current is False
    finally:
        engine.dispose()


def test_finalization_rechecks_committed_version_after_cached_identity(tmp_path):
    """A concurrent persisted locator change must reject stale allocation before I/O."""
    from types import SimpleNamespace
    from backend.app.document.output_version import (
        OutputVersionAllocationError, finalize_output_document_version_write,
    )

    engine, allocation = _seed_pending_finalization(tmp_path)
    try:
        with Session(engine, expire_on_commit=False) as cached:
            version = cached.get(DocumentVersion, allocation.document_version_id)
            assert version.storage_relative_path == allocation.storage_relative_path
            cached.commit()  # Release the read transaction; preserve cached identity.

            with Session(engine) as writer:
                updated = writer.get(DocumentVersion, allocation.document_version_id)
                updated.storage_relative_path = "synthetic/committed-new-target.docx"
                writer.commit()

            writes = []
            def forbid_write(*_args, **_kwargs):
                writes.append(True)
                raise AssertionError("Stale allocation must fail before storage I/O")

            with pytest.raises(OutputVersionAllocationError, match="finalization allocation identity mismatch"):
                finalize_output_document_version_write(
                    cached, SimpleNamespace(write_stream=forbid_write),
                    allocation, binary_payload=b"must-not-write",
                )
            assert writes == []
            assert version.storage_relative_path == "synthetic/committed-new-target.docx"
            cached.rollback()
    finally:
        engine.dispose()
