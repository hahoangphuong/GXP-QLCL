"""Pinned source expression audit tests. Hypothesis != import execution proof."""
import copy
import json
import pytest

from tools import audit_inspection_period_historic_import_expression as audit
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture():
    source = [
        {"__source_ktra": {"ID": "1", "Ngày K.tra": "20-21/10/2011",
                           "B. bản": "21/10/2011"}},
        {"__source_ktra": {"ID": "2", "Ngày K.tra": "20-21/10/2011",
                           "B. bản": ""}},
        {"__source_ktra": {"ID": "3", "Ngày K.tra": "20-21/10/2011",
                           "B. bản": "30/10/2011"}},
    ]
    def row(ident, observed, morph):
        return {"legacy_inspection_id": ident,
                "source_visits": [{"ordinal": 1,
                                   "started_on": "2011-10-20",
                                   "ended_on": "2011-10-21"}],
                "observed_scalar_start": observed, "observed_scalar_end": None,
                "scalar_conflict_morphology": morph,
                "decision": "DO_NOT_MIGRATE"}
    manifest = {"records": [
        row(1, "2011-10-21", "SCALAR_START_EQUALS_SOURCE_END"),
        row(2, "2011-10-21", "SCALAR_START_EQUALS_SOURCE_END"),
        row(3, "2011-10-30", "SCALAR_START_DIFFERENT_END_NULL"),
    ]}
    receipt = {
        "source_rows": 3, "blocked_count": 3,
        "private_manifest_canonical_sha256": _hash(manifest),
    }
    verified = {"private_dossier_integrity": "VERIFIED",
                "baseline_check": "MATCHED",
                "trusted_manifest_sha256": _hash(manifest)}
    return source, manifest, receipt, verified


def test_historic_expression_can_match_one_end_as_start_without_proving_cause():
    args = fixture()
    raw = copy.deepcopy(args)
    result = audit.compare_historical_import_expression(*args)
    assert raw == args
    assert result["source_rows"] == 3
    assert result["category_counts"] == {"END_AS_START": 2, "OTHER_START": 1}
    assert result["end_as_start_bbkt_relation"] == {
        "BBKT_NOT_PARSEABLE": 1,
        "BBKT_PARSE_MATCHES_SOURCE_END": 1,
    }
    assert result["expression_comparison_counts"] == {
        "END_AS_START:OLD_EXPRESSION_DIFFERENT": 1,
        "END_AS_START:OLD_EXPRESSION_MATCH": 1,
        "OTHER_START:OLD_EXPRESSION_MATCH": 1,
    }
    assert result["historical_import_execution_confirmed"] is False
    assert result["historical_root_cause_confirmed"] is False
    assert result["migration_authorized"] is False
    assert result["database_mutated"] is False
    assert "records" not in result and "legacy_inspection_id" not in result


@pytest.mark.parametrize("tamper,expected", [
    ("hash", "UNVERIFIED_MANIFEST"),
    ("duplicate_source", "SOURCE_IDENTITY"),
    ("missing_source", "SOURCE_POPULATION_DRIFT"),
    ("wrong_scalar", "END_AS_START_SOURCE_DRIFT"),
    ("different_source_owner", "SOURCE_MISSING"),
])
def test_historical_expression_rejects_drift(tamper, expected):
    source, manifest, receipt, verified = fixture()
    if tamper == "hash":
        verified["trusted_manifest_sha256"] = "a" * 64
    elif tamper == "duplicate_source":
        source[1]["__source_ktra"]["ID"] = "1"
    elif tamper == "missing_source":
        source.pop()
    elif tamper == "wrong_scalar":
        manifest["records"][0]["observed_scalar_start"] = "2011-10-20"
    elif tamper == "different_source_owner":
        source[0]["__source_ktra"]["ID"] = "4"
    with pytest.raises(DossierIntegrityError, match=expected):
        audit.compare_historical_import_expression(
            source, manifest, receipt, verified)


def test_historical_expression_cannot_write_shared_or_existing_output(tmp_path):
    public = tmp_path / "shared"
    public.mkdir(mode=0o755)
    public.chmod(0o755)
    with pytest.raises(DossierIntegrityError, match="OUTPUT_NOT_PRIVATE_NEW"):
        audit.create_report(
            tmp_path / "snapshot", tmp_path / "manifest",
            tmp_path / "receipt", tmp_path / "baseline",
            public / "out.json")


def test_historical_expression_cli_suppresses_private_errors(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(audit, "create_report",
        lambda *a: (_ for _ in ()).throw(RuntimeError("PRIVATE_ID_123")))
    monkeypatch.setattr(sys, "argv", [
        "historic", "--snapshot", "s", "--private-manifest", "m",
        "--receipt", "r", "--baseline", "b", "--output", "o",
    ])
    with pytest.raises(SystemExit) as err:
        audit.main()
    assert err.value.code == 2
    assert "PRIVATE_ID_123" not in capsys.readouterr().err
