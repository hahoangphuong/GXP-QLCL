"""No-write admission and JSON contracts for legacy rehearsal dossier diagnostics."""
from datetime import date, datetime
from uuid import UUID

import pytest
from sqlalchemy.engine import URL

from tools.audit_legacy_case_parity_readonly import (
    _json_safe,
    validate_database_url,
)


def test_rehearsal_audit_only_accepts_exact_psycopg_target():
    validate_database_url(URL.create("postgresql+psycopg", database="gxp_legacy_rehearsal"))
    for dialect, database in [
        ("postgresql+psycopg", "gxp_qlcl"),
        ("postgresql", "gxp_legacy_rehearsal"),
        ("sqlite", "gxp_legacy_rehearsal"),
    ]:
        with pytest.raises(ValueError, match="BLOCKED=NOT_EXACT_REHEARSAL_DATABASE"):
            validate_database_url(URL.create(dialect, database=database))


def test_source_audit_serialization_preserves_calendar_precision():
    assert _json_safe(date(2025, 10, 15)) == "2025-10-15"
    assert _json_safe(datetime(2025, 10, 17, 16, 30)) == "2025-10-17T16:30:00"
    assert _json_safe(UUID("00000000-0000-4000-8000-000000000001")) == "00000000-0000-4000-8000-000000000001"
    assert _json_safe(None) is None
