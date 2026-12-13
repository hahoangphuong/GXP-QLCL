"""V118 offline intake-command boundary for an eventual trusted review-writer.

No SQL/HTTP/NAS, no identity provider, no RBAC grant, no verified documents.
All runtime persistence is denied; validated commands are NOT authorization.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Literal

from backend.app.db.models.legacy_reconciliation import (
    EVENT_TYPES, EVIDENCE_KINDS, REVIEW_ROUTE_CODES,
)

SCHEMA = "gxp-legacy-v118-intake-command-contract/v1"
SNAPSHOT_SHA = "b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
UUID36 = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z"
)
SAFE_SOURCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}\Z")
NO_WRITE = "DENY_NO_AUTHENTICATED_REVIEW_WRITER"
NO_APPROVAL = "DENY_NO_VERIFIED_EVIDENCE_OR_INDEPENDENT_APPROVAL"


@dataclass(frozen=True, slots=True)
class DraftIntakeCommand:
    """An untrusted proposed intake. IDs and role are caller-supplied claims."""

    case_id: str
    site_id: str
    source_snapshot_sha256: str
    evidence_route: str
    actor_claim: str
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class DraftEvidenceCommand:
    """Source reference and claimed digest do not authenticate source bytes."""

    review_id: str
    evidence_kind: str
    claimed_content_sha256: str
    source_system: str
    source_reference: str
    actor_claim: str
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class DraftReviewEventCommand:
    """Proposed append-only event; caller cannot claim any approval state."""

    review_id: str
    sequence_no: int
    previous_event_id: str | None
    event_type: str
    rationale: str
    actor_claim: str
    idempotency_key: str


def _require(value: bool, reason: str) -> None:
    if not value:
        raise ValueError("BLOCKED=V118_" + reason)


def _uuid(value: str, reason: str) -> None:
    _require(type(value) is str and UUID36.fullmatch(value) is not None, reason)


def _key(value: str) -> None:
    _require(type(value) is str and SAFE_SOURCE.fullmatch(value) is not None,
             "IDEMPOTENCY_KEY_SHAPE")


def _actor(value: str) -> None:
    _uuid(value, "UNTRUSTED_ACTOR_CLAIM_SHAPE")


def _digest(value: str, reason: str) -> None:
    _require(type(value) is str and HEX64.fullmatch(value) is not None, reason)


def _text(value: str, max_chars: int, reason: str) -> None:
    _require(type(value) is str and bool(value.strip())
             and len(value) <= max_chars and "\x00" not in value, reason)


def validate_draft(command: object) -> dict:
    """Return a redacted, stable summary of syntax only; never persist it."""
    kind: str
    if type(command) is DraftIntakeCommand:
        kind = "INTAKE"
        _uuid(command.case_id, "CASE_ID_SHAPE")
        _uuid(command.site_id, "SITE_ID_SHAPE")
        _digest(command.source_snapshot_sha256, "SNAPSHOT_DIGEST")
        _require(command.source_snapshot_sha256 == SNAPSHOT_SHA,
                 "FROZEN_SNAPSHOT")
        _require(command.evidence_route in REVIEW_ROUTE_CODES, "ROUTE")
    elif type(command) is DraftEvidenceCommand:
        kind = "EVIDENCE"
        _uuid(command.review_id, "REVIEW_ID_SHAPE")
        _require(command.evidence_kind in EVIDENCE_KINDS, "EVIDENCE_KIND")
        _digest(command.claimed_content_sha256, "CLAIMED_DIGEST")
        _text(command.source_system, 64, "SOURCE_SYSTEM")
        _require(SAFE_SOURCE.fullmatch(command.source_system) is not None,
                 "SOURCE_SYSTEM_IDENTIFIER")
        _text(command.source_reference, 512, "SOURCE_REFERENCE")
        # An opaque reference only, never a URL/path with a filesystem purpose.
        _require("/" not in command.source_reference
                 and "\\" not in command.source_reference
                 and "\n" not in command.source_reference,
                 "SOURCE_REFERENCE_OPAQUE")
    elif type(command) is DraftReviewEventCommand:
        kind = "REVIEW_EVENT"
        _uuid(command.review_id, "REVIEW_ID_SHAPE")
        _require(type(command.sequence_no) is int
                 and 1 <= command.sequence_no <= 100_000,
                 "EVENT_SEQUENCE")
        _require(command.event_type in EVENT_TYPES, "EVENT_TYPE")
        _require(
            (command.sequence_no == 1
             and command.previous_event_id is None
             and command.event_type == "INTAKE_RECORDED")
            or (command.sequence_no > 1
                and command.previous_event_id is not None
                and command.event_type != "INTAKE_RECORDED"),
            "EVENT_PREDECESSOR_SHAPE",
        )
        if command.previous_event_id is not None:
            _uuid(command.previous_event_id, "PREVIOUS_EVENT_ID_SHAPE")
        _text(command.rationale, 1024, "REVIEW_RATIONALE")
    else:
        raise ValueError("BLOCKED=V118_UNKNOWN_COMMAND")

    _actor(command.actor_claim)
    _key(command.idempotency_key)
    return {
        "schema": SCHEMA,
        "command_kind": kind,
        "syntax_valid": True,
        "actor_authenticated": False,
        "source_document_verified": False,
        "case_site_lineage_verified": False,
        "rbac_verified": False,
        "idempotency_persisted": False,
        "ready_for_persistence": False,
        "authorized_write_count": 0,
        "storage_binding_write_allowed": False,
    }


def fingerprint_draft(command: object) -> str:
    """Deterministic *untrusted* replay detection hint, not an auth token.

    This can only detect byte-identical claimed inputs; real idempotency
    requires a durable transactionally reserved command key and actor binding.
    """
    summary = validate_draft(command)
    payload = {key: getattr(command, key)
               for key in command.__dataclass_fields__}
    payload["_kind"] = summary["command_kind"]
    return sha256(json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()


def review_write_decision(command: object, requested_operation: str) -> str:
    """Fail closed even with forged reviewer/admin approval or valid syntax."""
    validate_draft(command)
    _require(type(requested_operation) is str, "OPERATION_SHAPE")
    if requested_operation in (
        "INSERT_REVIEW", "INSERT_EVIDENCE", "INSERT_REVIEW_EVENT",
        "UPDATE", "DELETE", "TRUNCATE", "ALTER_OWNER",
    ):
        return NO_WRITE
    if requested_operation in (
        "APPROVE", "MIGRATE", "CREATE_STORAGE_BINDING",
        "APPROVED_FOR_STORAGE_WRITE",
    ):
        return NO_APPROVAL
    raise ValueError("BLOCKED=V118_UNKNOWN_OPERATION")


def design_contract_report() -> dict:
    """Fixed aggregate, no caller IDs, file paths, secrets or db credentials."""
    example = DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim="33333333-3333-4333-8333-333333333333",
        idempotency_key="synthetic-v118",
    )
    decision_count = 0
    for operation in (
        "INSERT_REVIEW", "INSERT_EVIDENCE", "INSERT_REVIEW_EVENT",
        "UPDATE", "DELETE", "TRUNCATE", "ALTER_OWNER",
        "APPROVE", "MIGRATE", "CREATE_STORAGE_BINDING",
        "APPROVED_FOR_STORAGE_WRITE",
    ):
        assert review_write_decision(example, operation).startswith("DENY_")
        decision_count += 1
    return {
        "schema": SCHEMA,
        "denied_operation_count": decision_count,
        "accepted_draft_operations": 0,
        "trusted_principal_provider": False,
        "trusted_source_document_verifier": False,
        "independent_approval_service": False,
        "idempotency_reservation_service": False,
        "event_writer_api": False,
        "authorization_to_write": False,
        "database_writes": 0,
        "storage_binding_writes": 0,
        "migration_applied": False,
    }
