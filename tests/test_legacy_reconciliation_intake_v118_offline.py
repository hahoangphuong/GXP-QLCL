"""V118 untrusted draft commands: no database, HTTP, authorization or storage."""
from __future__ import annotations

from dataclasses import replace

import pytest

from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, DraftEvidenceCommand, DraftReviewEventCommand,
    REVIEW_ROUTE_CODES, EVIDENCE_KINDS, EVENT_TYPES, SNAPSHOT_SHA, SCHEMA,
    NO_WRITE, NO_APPROVAL, validate_draft, review_write_decision,
    fingerprint_draft, design_contract_report,
)

ACTOR="33333333-3333-4333-8333-333333333333"
REVIEW="44444444-4444-4444-8444-444444444444"
EVENT="55555555-5555-4555-8555-555555555555"


def intake():
    return DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim=ACTOR,
        idempotency_key="trusted-looking-does-not-make-authority",
    )


def evidence():
    return DraftEvidenceCommand(
        review_id=REVIEW,
        evidence_kind=EVIDENCE_KINDS[0],
        claimed_content_sha256="a"*64,
        source_system="synthetic_register",
        source_reference="synthetic:entry",
        actor_claim=ACTOR,
        idempotency_key="synthetic-evidence-1",
    )


def event():
    return DraftReviewEventCommand(
        review_id=REVIEW, sequence_no=1, previous_event_id=None,
        event_type="INTAKE_RECORDED", rationale="synthetic proposed intake",
        actor_claim=ACTOR, idempotency_key="synthetic-review-event",
    )


@pytest.mark.parametrize("command", [intake(), evidence(), event()])
def test_v118_valid_syntax_never_authorizes(command):
    r=validate_draft(command)
    assert r["schema"] == SCHEMA and r["syntax_valid"] is True
    for key in (
        "actor_authenticated", "source_document_verified",
        "case_site_lineage_verified", "rbac_verified", "idempotency_persisted",
        "ready_for_persistence", "storage_binding_write_allowed",
    ):
        assert r[key] is False
    assert r["authorized_write_count"] == 0
    raw=str(r)
    for forbidden in ("11111111-", "22222222-", REVIEW, ACTOR, "synthetic:entry"):
        assert forbidden not in raw


@pytest.mark.parametrize("operation", [
    "INSERT_REVIEW", "INSERT_EVIDENCE", "INSERT_REVIEW_EVENT",
    "UPDATE", "DELETE", "TRUNCATE", "ALTER_OWNER",
])
@pytest.mark.parametrize("command", [intake(), evidence(), event()])
def test_v118_all_direct_write_requests_denied(command, operation):
    assert review_write_decision(command,operation)==NO_WRITE


@pytest.mark.parametrize("operation", [
    "APPROVE", "MIGRATE", "CREATE_STORAGE_BINDING",
    "APPROVED_FOR_STORAGE_WRITE",
])
@pytest.mark.parametrize("command", [intake(), evidence(), event()])
def test_v118_approval_or_binding_denied(command, operation):
    assert review_write_decision(command,operation)==NO_APPROVAL


@pytest.mark.parametrize("field,value,reason", [
    ("case_id","xx","CASE_ID_SHAPE"),
    ("site_id","xx","SITE_ID_SHAPE"),
    ("source_snapshot_sha256","a"*64,"FROZEN_SNAPSHOT"),
    ("evidence_route","APPROVED","ROUTE"),
    ("actor_claim","admin","UNTRUSTED_ACTOR_CLAIM_SHAPE"),
    ("idempotency_key","../../bypass","IDEMPOTENCY_KEY_SHAPE"),
])
def test_v118_reject_bad_intake(field,value,reason):
    with pytest.raises(ValueError,match="BLOCKED=V118_"+reason):
        validate_draft(replace(intake(),**{field:value}))


@pytest.mark.parametrize("field,value,reason", [
    ("review_id","bad","REVIEW_ID_SHAPE"),
    ("evidence_kind","VERIFIED","EVIDENCE_KIND"),
    ("claimed_content_sha256","FAKE","CLAIMED_DIGEST"),
    ("source_system","file:///root","SOURCE_SYSTEM_IDENTIFIER"),
    ("source_reference","/etc/gxp/runtime.env","SOURCE_REFERENCE_OPAQUE"),
    ("source_reference","secret\\private","SOURCE_REFERENCE_OPAQUE"),
    ("actor_claim","manager","UNTRUSTED_ACTOR_CLAIM_SHAPE"),
])
def test_v118_reject_bad_evidence(field,value,reason):
    with pytest.raises(ValueError,match="BLOCKED=V118_"+reason):
        validate_draft(replace(evidence(),**{field:value}))


@pytest.mark.parametrize("field,value,reason", [
    ("review_id","wrong","REVIEW_ID_SHAPE"),
    ("sequence_no",True,"EVENT_SEQUENCE"),
    ("sequence_no",0,"EVENT_SEQUENCE"),
    ("sequence_no",100001,"EVENT_SEQUENCE"),
    ("event_type","APPROVED","EVENT_TYPE"),
    ("event_type","MIGRATED","EVENT_TYPE"),
    ("event_type","APPROVED_FOR_STORAGE_WRITE","EVENT_TYPE"),
    ("rationale"," ","REVIEW_RATIONALE"),
    ("previous_event_id","wrong","EVENT_PREDECESSOR_SHAPE"),
])
def test_v118_reject_bad_event(field,value,reason):
    with pytest.raises(ValueError,match="BLOCKED=V118_"+reason):
        validate_draft(replace(event(),**{field:value}))


@pytest.mark.parametrize("kind",EVENT_TYPES)
def test_v118_later_event_requires_prior_reference_and_noninitial_kind(kind):
    later=replace(event(),sequence_no=2,previous_event_id=EVENT,event_type=kind)
    if kind=="INTAKE_RECORDED":
        with pytest.raises(ValueError,match="BLOCKED=V118_EVENT_PREDECESSOR_SHAPE"):
            validate_draft(later)
    else:
        assert validate_draft(later)["ready_for_persistence"] is False


def test_v118_fingerprint_is_untrusted_replay_hint_not_durable_lease():
    original=intake()
    digest=fingerprint_draft(original)
    assert len(digest)==64
    assert fingerprint_draft(original)==digest
    assert fingerprint_draft(replace(original,idempotency_key="different-key"))!=digest
    assert fingerprint_draft(replace(original,actor_claim=EVENT))!=digest
    assert validate_draft(original)["idempotency_persisted"] is False


@pytest.mark.parametrize("operation",["GRANT","EXECUTE_SQL","SOURCE_HASH_TRUSTED",1,None])
def test_v118_unrecognized_operation_fails_closed(operation):
    with pytest.raises(ValueError,match="BLOCKED=V118_"):
        review_write_decision(intake(),operation)


def test_v118_summary_never_claims_real_authentication():
    report=design_contract_report()
    assert report["denied_operation_count"]==11
    assert report["accepted_draft_operations"]==0
    assert report["trusted_principal_provider"] is False
    assert report["trusted_source_document_verifier"] is False
    assert report["independent_approval_service"] is False
    assert report["idempotency_reservation_service"] is False
    assert report["event_writer_api"] is False
    assert report["authorization_to_write"] is False
    assert report["database_writes"]==0 and report["storage_binding_writes"]==0
