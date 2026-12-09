"""V111 frozen V110→draft ledger fail-closed report regression."""
from __future__ import annotations

from pathlib import Path
import runpy

import pytest

from tools.audit_legacy_storage_ledger_v111_readonly import (
    SCHEMA, draft_ledger_report, LEDGER_TABLES_DRAFTED,
)
from tools.audit_legacy_storage_workflow_v110_readonly import workflow_design_report
from tools.audit_legacy_storage_acceptance_v109_readonly import acceptance_policy_report
from tools.audit_legacy_storage_reconciliation_v108_readonly import (
    reconciliation_disposition, REVIEW_ROUTE,
)


def baseline():
    filename = Path(__file__).with_name(
        "test_audit_legacy_storage_reconciliation_v108_readonly.py"
    )
    raw = runpy.run_path(str(filename))["baseline"]()
    return workflow_design_report(
        acceptance_policy_report(reconciliation_disposition(raw))
    )


def test_v111_144_proposals_are_draft_only():
    r = draft_ledger_report(baseline())
    assert r["schema"] == SCHEMA
    assert r["draft_ledger_schema_revision"] == "20261209_0035"
    assert r["draft_ledger_tables"] == list(LEDGER_TABLES_DRAFTED)
    assert r["draft_ledger_table_count"] == 3
    assert r["ledger_state_is_intake_only"] is True
    assert r["verified_document_status_supported_by_draft"] is False
    assert r["approval_or_migration_event_supported_by_draft"] is False
    assert r["append_only_mutation_guards_drafted"] is True
    assert r["ledger_revision_applied_by_this_run"] is False
    assert r["ledger_tables_written_by_this_run"] == 0
    assert r["ledger_rows_inserted_by_this_run"] == 0
    assert r["live_database_schema_checked_by_this_run"] is False
    assert r["migration_execution_path_enabled"] is False
    assert r["reviewer_approver_separation_enforced_live"] is False
    assert r["reconciliation_approval_permissions_installed"] is False
    assert r["storage_binding_write_gate_enabled"] is False
    assert r["document_content_hash_verified"] is False
    assert r["additional_sql_queries_after_v110"] == 0
    assert r["additional_smb_calls_after_v110"] == 0
    assert r["additional_document_content_reads_after_v110"] == 0
    assert r["database_writes"] == r["storage_bindings_written"] == 0
    assert r["review_workflow_intake_proposals_disjoint"] == dict(sorted(REVIEW_ROUTE.items()))


@pytest.mark.parametrize("key,bad", [
    ("schema", "gxp-legacy-v109-acceptance-policy-gate/v1"),
    ("source_cases", 1495),
    ("scoped_cases", 145),
    ("p3_not_probed", 747),
    ("review_workflow_proposals_total", 145),
    ("review_workflow_records_persisted", 1),
    ("review_state_transitions_persisted", 1),
    ("writable_state_transitions_denied", 11),
    ("manual_review_design_only", False),
    ("writable_states_enabled", True),
    ("trusted_evidence_verifier_implemented", True),
    ("independent_supervisory_approval_implemented", True),
    ("audit_event_log_implemented", True),
    ("production_write_gate_implemented", True),
    ("database_schema_migrated", True),
    ("api_routes_created", True),
    ("storage_binding_mutations_authorized", 1),
    ("database_writes", 1),
    ("storage_bindings_written", 1),
    ("document_binaries_opened", True),
    ("additional_sql_queries_after_v109", 1),
    ("additional_smb_calls_after_v109", 1),
    ("additional_document_content_reads_after_v109", 1),
    ("decision_metadata_rows_scanned", 1221),
])
def test_v111_rejects_unsafe_state_promotion(key, bad):
    r = baseline()
    r[key] = bad
    with pytest.raises(ValueError, match="BLOCKED=V102_V111_"):
        draft_ledger_report(r)


def test_v111_route_change_same_total_cannot_pass():
    r = baseline()
    r["review_workflow_intake_proposals_disjoint"]["EXACT_IDENTITY_FOLDER_METADATA_ONLY"] -= 1
    r["review_workflow_intake_proposals_disjoint"]["NO_SITE_TOKEN_IN_APPROVED_YEARS"] += 1
    with pytest.raises(ValueError, match="BLOCKED=V102_V111_REVIEW_ROUTE_BASELINE"):
        draft_ledger_report(r)
