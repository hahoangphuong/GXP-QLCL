"""V362: recover a persisted document outcome after an uncertain commit ACK.

The lookup is an actor-scoped, read-only observation. It must not create a
second generation run, flush drafts, or suggest physical output ownership.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.enums import DocumentGenerationStatus
from backend.app.db.models.phase1 import AppUser, DocumentGenerationRun
from backend.app.services.document_api import DocumentWorkflowService


def _seed(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'idempotency_v362.sqlite'}", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        alice = AppUser(username="alice-v362", is_active=True)
        bob = AppUser(username="bob-v362", is_active=True)
        db.add_all((alice, bob))
        db.flush()
        succeeded = DocumentGenerationRun(
            document_id="11111111-1111-4111-8111-111111111111",
            requested_by_user_id=alice.id,
            idempotency_key="v362-success-key",
            status=DocumentGenerationStatus.SUCCEEDED,
            source_application="Word",
        )
        pending = DocumentGenerationRun(
            document_id="22222222-2222-4222-8222-222222222222",
            requested_by_user_id=alice.id,
            idempotency_key="v362-pending-key",
            status=DocumentGenerationStatus.PENDING,
            source_application="Word",
        )
        unowned = DocumentGenerationRun(
            document_id="33333333-3333-4333-8333-333333333333",
            requested_by_user_id=None,
            idempotency_key="v362-legacy-unowned",
            status=DocumentGenerationStatus.FAILED,
        )
        db.add_all((succeeded, pending, unowned))
        db.commit()
        return engine, alice.id, bob.id, succeeded.id, pending.id


def _actor(username):
    return SimpleNamespace(username=username)


def test_same_actor_recovers_persisted_succeeded_and_pending_without_write(tmp_path):
    engine, _, _, succeeded_id, pending_id = _seed(tmp_path)
    writes = []
    def observe_write(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE ")):
            writes.append(statement)
    event.listen(engine, "before_cursor_execute", observe_write)
    try:
        with Session(engine) as db:
            service = DocumentWorkflowService()
            succeeded = service.resolve_generation_run_by_idempotency_key(
                db, idempotency_key="v362-success-key", user=_actor("alice-v362"),
            )
            pending = service.resolve_generation_run_by_idempotency_key(
                db, idempotency_key="v362-pending-key", user=_actor("alice-v362"),
            )
            assert succeeded["generation_run_id"] == succeeded_id
            assert succeeded["status"] == "succeeded"
            assert pending["generation_run_id"] == pending_id
            assert pending["status"] == "pending"
            assert writes == []
            assert not db.new and not db.dirty
    finally:
        event.remove(engine, "before_cursor_execute", observe_write)
        engine.dispose()


@pytest.mark.parametrize("key,user", [
    ("not-present", "alice-v362"),
    ("v362-success-key", "bob-v362"),
    ("v362-legacy-unowned", "alice-v362"),
])
def test_missing_foreign_and_unowned_keys_indistinguishable(tmp_path, key, user):
    engine, *_ = _seed(tmp_path)
    try:
        with Session(engine) as db:
            with pytest.raises(HTTPException) as ex:
                DocumentWorkflowService().resolve_generation_run_by_idempotency_key(
                    db, idempotency_key=key, user=_actor(user),
                )
            assert ex.value.status_code == 404
            assert ex.value.detail == "Document generation run not found."
    finally:
        engine.dispose()


@pytest.mark.parametrize("key", ["", "   ", "k" * 129, None, 123])
def test_invalid_key_is_rejected_before_database_access(tmp_path, key):
    engine, *_ = _seed(tmp_path)
    query_count = 0
    def count_query(*_args):
        nonlocal query_count
        query_count += 1
    event.listen(engine, "before_cursor_execute", count_query)
    try:
        with Session(engine) as db:
            with pytest.raises(HTTPException) as ex:
                DocumentWorkflowService().resolve_generation_run_by_idempotency_key(
                    db, idempotency_key=key, user=_actor("alice-v362"),
                )
            assert ex.value.status_code == 422
            assert query_count == 0
    finally:
        event.remove(engine, "before_cursor_execute", count_query)
        engine.dispose()


def test_lookup_does_not_autoflush_uncommitted_draft(tmp_path):
    engine, alice_id, *_ = _seed(tmp_path)
    try:
        with Session(engine, autoflush=True) as db:
            actor = db.get(AppUser, alice_id)
            actor.display_name = "LOCAL UNSAVED DRAFT"
            result = DocumentWorkflowService().resolve_generation_run_by_idempotency_key(
                db, idempotency_key="v362-success-key", user=_actor("alice-v362"),
            )
            assert result["status"] == "succeeded"
            assert actor in db.dirty
            with Session(engine) as verifier:
                assert verifier.get(AppUser, alice_id).display_name is None
            db.rollback()
    finally:
        engine.dispose()


def test_lookup_sees_new_committed_status_despite_stale_cached_run(tmp_path):
    engine, _, _, _, pending_id = _seed(tmp_path)
    try:
        with Session(engine, expire_on_commit=False) as reader:
            old = reader.get(DocumentGenerationRun, pending_id)
            assert old.status == DocumentGenerationStatus.PENDING
            with Session(engine) as writer:
                row = writer.get(DocumentGenerationRun, pending_id)
                row.status = DocumentGenerationStatus.SUCCEEDED
                writer.commit()
            result = DocumentWorkflowService().resolve_generation_run_by_idempotency_key(
                reader, idempotency_key="v362-pending-key", user=_actor("alice-v362"),
            )
            assert result["status"] == "succeeded"
            # Never populate_existing the caller's cached identity.
            assert old.status == DocumentGenerationStatus.PENDING
    finally:
        engine.dispose()


def test_deactivated_actor_cannot_recover_key(tmp_path):
    engine, alice_id, *_ = _seed(tmp_path)
    try:
        with Session(engine) as db:
            actor = db.get(AppUser, alice_id)
            actor.is_active = False
            db.commit()
        with Session(engine) as db:
            with pytest.raises(HTTPException) as ex:
                DocumentWorkflowService().resolve_generation_run_by_idempotency_key(
                    db, idempotency_key="v362-success-key", user=_actor("alice-v362"),
                )
            assert ex.value.status_code == 404
    finally:
        engine.dispose()
