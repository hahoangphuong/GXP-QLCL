"""V102 offline positive/negative tests; no network, SQL writes or SMB access."""
from datetime import date, timedelta
import json

import pytest

from tools.audit_legacy_storage_candidates_v102_readonly import (
    BoundedProbe, select_probe_cohort, _runtime_storage_env,
)


def selected_cases():
    return [
        {
            "priority": "P1_NO_RECORDED_DECISION" if i < 38
            else "P2_OTHER_SCALAR_OFFSET_WITH_DECISION",
            "site": i + 1, "code": f"KT-{i+1}", "years": (2024, 2025),
        }
        for i in range(144)
    ]


def single_folder_year(year):
    if year == 2024:
        return iter(())
    return ((f"Case (ID-{i+1}) (KT-{i+1})", True) for i in range(144))


def direct_children(year, folder):
    return iter((("signed.pdf", False), ("notes.docx", False), ("subfolder", True)))


def test_v102_success_scoped_and_metadata_only():
    observed_years = []
    seen_folders = []

    def years(y):
        observed_years.append(y)
        return single_folder_year(y)

    def children(y, name):
        seen_folders.append((y, name))
        return direct_children(y, name)

    result = BoundedProbe(years, children).probe(selected_cases())
    assert result["status_disjoint"] == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 144
    }
    assert result["distinct_year_roots_attempted"] == 2
    assert result["year_entries_enumerated"] == 144
    assert result["direct_child_entries_enumerated"] == 432
    assert result["direct_child_types_aggregate"] == {
        "DIRECT_CHILD_DIR": 144, "PDF": 144, "WORD": 144,
    }
    assert len(seen_folders) == 144
    assert sorted(observed_years) == [2024, 2025]
    assert result["p3_not_probed"] == 748
    assert result["storage_bindings_written"] == result["database_writes"] == 0
    assert result["document_binaries_opened"] is False
    assert result["not_found_proves_absence"] is False
    serialized = json.dumps(result)
    assert "signed.pdf" not in serialized
    assert "(ID-" not in serialized
    assert "KT-" not in serialized
    assert "Case " not in serialized


def test_v102_root_unavailable_distinct_from_not_found():
    def unavailable(y):
        raise FileNotFoundError("private root")

    result = BoundedProbe(unavailable, direct_children).probe(selected_cases())
    assert result["status_disjoint"] == {
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 144
    }


def test_v102_checked_year_not_found_does_not_prove_absence():
    result = BoundedProbe(lambda y: iter(()), direct_children).probe(selected_cases())
    assert result["status_disjoint"] == {
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 144
    }
    assert result["not_found_proves_absence"] is False


def test_v102_duplicate_exact_folders_do_not_select_arbitrarily():
    def duplicate(y):
        if y != 2025:
            return iter(())
        return iter((
            (f"ABC (ID-{i+1}) (KT-{i+1})", True)
            for i in range(144)
        ) + (
            (f"DEF (ID-{i+1}) (KT-{i+1})", True)
            for i in range(144)
        ))
    # Materialize test fixture only, NEVER runtime folder collection.
    def rows(y):
        if y != 2025:
            return []
        return [
            (f"{prefix} (ID-{i+1}) (KT-{i+1})", True)
            for prefix in ("ABC", "DEF") for i in range(144)
        ]
    result = BoundedProbe(rows, direct_children).probe(selected_cases())
    assert result["status_disjoint"] == {
        "MULTIPLE_EXACT_IDENTITY_FOLDERS_REVIEW": 144
    }


def test_v102_missing_source_identity_never_scans():
    records = selected_cases()
    for item in records:
        item.update(site=None, code=None, years=())
    result = BoundedProbe(
        lambda year: pytest.fail("unexpected SMB year scan"),
        lambda y, folder: pytest.fail("unexpected child scan"),
    ).probe(records)
    assert result["status_disjoint"] == {
        "INSUFFICIENT_SOURCE_IDENTITY": 144
    }


def test_v102_same_folder_is_counted_once_only():
    records = selected_cases()
    for item in records:
        item.update(site=1, code="KT-1", years=(2025,))
    visits = []
    def children(year, folder):
        visits.append(folder)
        return iter((("a.pdf", False),))
    result = BoundedProbe(lambda y: [("Case (ID-1) (KT-1)", True)], children).probe(records)
    assert result["status_disjoint"] == {
        "ONE_FOLDER_ALREADY_INSPECTED_SAME_IDENTITY": 143,
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 1,
    }
    assert result["direct_child_entries_enumerated"] == 1
    assert len(visits) == 1


def test_v102_fail_closed_year_and_file_budgets():
    records = selected_cases()
    with pytest.raises(ValueError, match="BLOCKED=V102_YEAR_ENTRIES_LIMIT"):
        BoundedProbe(lambda y: (("x", False) for _ in range(3001)),
                     direct_children).probe(records)
    with pytest.raises(ValueError, match="BLOCKED=V102_CHILD_ENTRIES_LIMIT"):
        BoundedProbe(single_folder_year,
                     lambda y, name: (("x", False) for _ in range(121))
                     ).probe(records)


def test_v102_refuse_full_p3_scan_and_incorrect_population():
    records = selected_cases()
    records[0]["priority"] = "P3_END_AS_START_WITH_DECISION"
    with pytest.raises(ValueError, match="BLOCKED=V102_PRIORITY_INPUT"):
        BoundedProbe(single_folder_year, direct_children).probe(records)
    with pytest.raises(ValueError, match="BLOCKED=V102_SELECTED_COUNT"):
        BoundedProbe(single_folder_year, direct_children).probe(records[:-1])


def test_v102_source_canonical_144_eligible_and_748_protected():
    source, owners = {}, []
    for ident in range(1, 1497):
        source[ident] = {
            "inspected_at": "15-17/10/2025",
            "submitted_at": "2025-01-02",
        }
        if ident <= 24:
            start, end, decisions = date(2025, 10, 17), None, 0
        elif ident <= 144:
            # Freeze V93's disjoint real-source bands: 41/53/24/2.
            # The first 14 offset cases have no decision (P1); the
            # remaining 106 have a decision (P2).
            offset_index = ident - 25
            if offset_index < 41:
                days = 1
            elif offset_index < 94:
                days = 8
            elif offset_index < 118:
                days = 32
            else:
                days = 367
            start, end, decisions = (
                date(2025, 10, 15) + timedelta(days=days),
                None,
                0 if ident <= 38 else 1,
            )
        elif ident <= 892:
            start, end, decisions = date(2025, 10, 17), None, 1
        else:
            start, end, decisions = date(2025, 10, 15), date(2025, 10, 17), 1
        owners.append({
            "legacy_id": ident,
            "outcome_id": ident,
            "site_legacy_id": ident,
            "legacy_inspection_code": f"KT-{ident}",
            "inspected_on": start,
            "inspected_to_on": end,
            "inspection_period_state": "KNOWN",
            "segment_count": 0,
            "recorded_decision_count": decisions,
        })
    selection = select_probe_cohort(source, owners)
    assert len(selection) == 144
    assert sum(x["priority"] == "P1_NO_RECORDED_DECISION" for x in selection) == 38
    assert sum(x["priority"] == "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"
               for x in selection) == 106
    assert all(x["years"] == (2025,) for x in selection)
    assert all(x["site"] is not None for x in selection)
    # A SQL projection without outcome_id must fail with its own reason
    # rather than silently making V92 treat all rows as missing owners.
    missing_projection = [dict(row) for row in owners]
    del missing_projection[0]["outcome_id"]
    with pytest.raises(ValueError, match="BLOCKED=V102_OUTCOME_PROJECTION"):
        select_probe_cohort(source, missing_projection)
    owners[0]["segment_count"] = 1
    with pytest.raises(ValueError, match="BLOCKED=V102_SEGMENT_BASELINE"):
        select_probe_cohort(source, owners)


def test_v102_unc_preserved_without_shell_evaluation(tmp_path):
    path = tmp_path / "runtime.env"
    unc = "\\\\nas\\share\\inspection"
    password = "a b='\"\\literal;$() `uname`"
    # Match the repository's canonical Python-literal dotenv quoting contract.
    path.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + f"STORAGE_INSPECTION_ROOT={unc!r}\n"
        + "SMB_USERNAME='viewer'\n"
        + f"SMB_PASSWORD={password!r}\n"
        + "SMB_CONNECTION_TIMEOUT_SECONDS=8\n",
        encoding="utf-8",
    )
    env = _runtime_storage_env(str(path))
    assert env["STORAGE_INSPECTION_ROOT"] == unc
    assert env["SMB_PASSWORD"] == password
    assert env["STORAGE_CLASS"] == "synology_smb"
    path.write_text("STORAGE_CLASS=local_filesystem_fake\n")
    with pytest.raises(ValueError, match="BLOCKED=V102_UNSUPPORTED_STORAGE_ADAPTER"):
        _runtime_storage_env(str(path))


@pytest.mark.parametrize("bad", [
    "SMB_USERNAME='unterminated",
    'SMB_USERNAME="broken"trailing',
    'SMB_USERNAME="unterminated',
])
def test_v102_malformed_quote_is_redacted(tmp_path, capsys, bad):
    path = tmp_path / "runtime.env"
    path.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + "STORAGE_INSPECTION_ROOT='\\\\\\\\nas\\\\share\\\\inspections'\n"
        + bad + "\n", encoding="utf-8")
    with pytest.raises(ValueError) as caught:
        _runtime_storage_env(str(path))
    assert str(caught.value) == "BLOCKED=V102_RUNTIME_ENV_QUOTING"
    assert "SMB_PASSWORD" not in str(caught.value)
    assert not capsys.readouterr().out


@pytest.mark.parametrize("value,expected", [
    ("local_filesystem_fake", "UNSUPPORTED_STORAGE_ADAPTER"),
    ("", "UNSUPPORTED_STORAGE_ADAPTER"),
])
def test_v102_adapter_rejects_unapproved(tmp_path, value, expected):
    p = tmp_path / "runtime.env"
    p.write_text(f"STORAGE_CLASS={value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=f"BLOCKED=V102_{expected}"):
        _runtime_storage_env(str(p))


def test_v102_missing_and_unreadable_env(tmp_path, monkeypatch):
    import pathlib
    p = tmp_path / "missing.env"
    with pytest.raises(ValueError, match="BLOCKED=V102_RUNTIME_ENV_MISSING"):
        _runtime_storage_env(str(p))
    def denied(self, *args, **kwargs):
        raise PermissionError("private credential not for logs")
    monkeypatch.setattr(pathlib.Path, "read_text", denied)
    with pytest.raises(ValueError) as exc:
        _runtime_storage_env(str(p))
    assert str(exc.value) == "BLOCKED=V102_RUNTIME_ENV_PERMISSION"


def test_v102_injection_is_data_and_bad_root_fails_closed(tmp_path):
    p = tmp_path / "runtime.env"
    marker = tmp_path / "must-not-exist"
    payload = f"$(touch {marker})"
    unc = "\\\\server\\share\\inspection"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + f"STORAGE_INSPECTION_ROOT={unc!r}\n"
        + f"SMB_PASSWORD={payload!r}\n", encoding="utf-8")
    assert _runtime_storage_env(str(p))["SMB_PASSWORD"] == payload
    assert not marker.exists()
    p.write_text("STORAGE_CLASS=synology_smb\nSTORAGE_INSPECTION_ROOT=/tmp\n",
                 encoding="utf-8")
    with pytest.raises(ValueError, match="BLOCKED=V102_INSPECTION_ROOT_NOT_UNC"):
        _runtime_storage_env(str(p))


@pytest.mark.parametrize("configured,expected", [
    ("1", "1"), ("8", "8"), ("15", "8"), ("60", "8"), ("120", "8"),
])
def test_v102_operational_timeout_is_capped_in_memory_only(tmp_path, configured, expected):
    p = tmp_path / "runtime.env"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        "STORAGE_INSPECTION_ROOT='\\\\\\\\nas\\\\share\\\\inspections'\n"
        f"SMB_CONNECTION_TIMEOUT_SECONDS={configured}\n", encoding="utf-8")
    before = p.read_bytes()
    assert _runtime_storage_env(str(p))["SMB_CONNECTION_TIMEOUT_SECONDS"] == expected
    assert p.read_bytes() == before


@pytest.mark.parametrize("timeout", ["0", "-1", "word", "9999999999999999999999"])
def test_v102_invalid_operational_timeout_fail_closed(tmp_path, timeout):
    p = tmp_path / "runtime.env"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        "STORAGE_INSPECTION_ROOT='\\\\\\\\nas\\\\share\\\\inspections'\n"
        f"SMB_CONNECTION_TIMEOUT_SECONDS={timeout}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="BLOCKED=V102_SMB_TIMEOUT_INVALID"):
        _runtime_storage_env(str(p))


@pytest.mark.parametrize("port", ["0", "65536", "word", "-445", "999999999999999999"])
def test_v102_invalid_port_fail_closed(tmp_path, port):
    p = tmp_path / "runtime.env"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        "STORAGE_INSPECTION_ROOT='\\\\\\\\nas\\\\share\\\\inspections'\n"
        f"SMB_PORT={port}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="BLOCKED=V102_SMB_PORT_INVALID"):
        _runtime_storage_env(str(p))


def test_v102_list_timeout_classified_unknown():
    result = BoundedProbe(
        lambda _: (_ for _ in ()).throw(TimeoutError("private host")),
        direct_children,
    ).probe(selected_cases())
    assert result["status_disjoint"] == {
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 144,
    }


@pytest.mark.parametrize("raw", [
    "'starts-with-apostrophe",
    '"starts-with-double-quote',
    "a=b c$d;$(id)",
    "a'embedded'quote",
    r"server\path\backslash",
    "",
])
def test_v102_password_unquoted_literal_preserved_by_canonical_contract(tmp_path, raw):
    from tools.env_utils import parse_env_file
    p = tmp_path / "runtime.env"
    unc = "\\\\nas\\share\\inspection"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + f"STORAGE_INSPECTION_ROOT={unc!r}\n"
        + f"SMB_PASSWORD={raw}\n",
        encoding="utf-8",
    )
    expected = parse_env_file(p)["SMB_PASSWORD"]
    config = _runtime_storage_env(str(p))
    assert config["SMB_PASSWORD"] == expected == raw


def test_v102_balanced_malformed_password_fails_without_leaking(tmp_path):
    p = tmp_path / "runtime.env"
    unc = "\\\\nas\\share\\inspection"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + f"STORAGE_INSPECTION_ROOT={unc!r}\n"
        + "SMB_PASSWORD='invalid\\q'\n",
        encoding="utf-8",
    )
    # Canonical parser may accept unknown escape as literal in some Python
    # versions. Either way, V102 must not execute the string or echo it.
    try:
        parsed = _runtime_storage_env(str(p))
        assert parsed["SMB_PASSWORD"] == r"invalid\q"
    except ValueError as exc:
        assert str(exc) == "BLOCKED=V102_RUNTIME_ENV_QUOTING_OR_SHAPE"


@pytest.mark.parametrize("relative_suffix", [
    r"\\inspection",
    r"\\inspection\legacy",
    "/inspection/legacy",
    r"\\inspection/mixed",
])
def test_v102_root_preflight_matches_smb_adapter_subfolder_contract(tmp_path, relative_suffix):
    # Current SmbStorageService validates the UNC prefix and host/share,
    # but permits forward slashes inside a subfolder. This is not a
    # transport conversion and must not mutate the configured path.
    root = "\\\\nas\\share" + relative_suffix
    p = tmp_path / "runtime.env"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + f"STORAGE_INSPECTION_ROOT={root!r}\n",
        encoding="utf-8",
    )
    assert _runtime_storage_env(str(p))["STORAGE_INSPECTION_ROOT"] == root


@pytest.mark.parametrize("bad_root", [
    "/srv/inspection",
    "\\\\nas",
    "\\\\",
    "relative/path",
])
def test_v102_root_missing_smb_server_or_share_fails_closed(tmp_path, bad_root):
    p = tmp_path / "runtime.env"
    p.write_text(
        "STORAGE_CLASS=synology_smb\n"
        + f"STORAGE_INSPECTION_ROOT={bad_root!r}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="BLOCKED=V102_INSPECTION_ROOT_NOT_UNC"):
        _runtime_storage_env(str(p))
