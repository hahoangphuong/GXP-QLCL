"""V139 direct SQL integrity on disposable SQLite only."""
from __future__ import annotations

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from backend.app.db.models.legacy_reconciliation import LegacyReconciliationReview
from backend.app.db.models.phase1 import Case
from test_legacy_reconciliation_ledger_v111_schema import db, _review


@pytest.mark.parametrize("case_no", range(4))
@pytest.mark.parametrize("site_no", range(4))
def test_v139_existing_case_site_matrix(db, case_no, site_no):
    with db.begin() as conn:
        for i in range(4):
            conn.execute(sa.text("INSERT INTO site(id) VALUES (:id)"), {"id": f"s{i}"})
            conn.execute(sa.text('INSERT INTO "case"(id,site_id) VALUES (:id,:site)'),
                         {"id": f"c{i}", "site": f"s{i}"})
    if case_no == site_no:
        _review(db, case=f"c{case_no}", site=f"s{site_no}")
    else:
        with pytest.raises(IntegrityError):
            _review(db, case=f"c{case_no}", site=f"s{site_no}")
    with db.connect() as conn:
        assert conn.scalar(sa.text("SELECT count(*) FROM legacy_reconciliation_review")) == int(case_no == site_no)


@pytest.mark.parametrize("target", ["other-site", "site-id", "missing"])
@pytest.mark.parametrize("has_review", [False, True])
def test_v139_reparenting(db, target, has_review):
    with db.begin() as conn:
        conn.execute(sa.text("INSERT INTO site(id) VALUES ('other-site')"))
    if has_review:
        _review(db)
    # Parent fixture does not have its own site FK. With a review, the
    # composite FK still rejects both a different existing and missing Site.
    stmt = sa.text('UPDATE "case" SET site_id=:site WHERE id=\'case-id\'')
    if has_review and target != "site-id":
        with pytest.raises(IntegrityError):
            with db.begin() as conn:
                conn.execute(stmt, {"site": target})
        expected = "site-id"
    else:
        with db.begin() as conn:
            conn.execute(stmt, {"site": target})
        expected = target
    with db.connect() as conn:
        assert conn.scalar(sa.text('SELECT site_id FROM "case" WHERE id=\'case-id\'')) == expected


def test_v139_model_declares_same_composite_fk_and_unique_parent_index():
    fk = next(x for x in LegacyReconciliationReview.__table__.foreign_key_constraints
              if x.name == "fk_legacy_review_case_site")
    assert list(fk.column_keys) == ["case_id", "site_id"]
    assert [x.target_fullname for x in fk.elements] == ["case.id", "case.site_id"]
    assert fk.onupdate == fk.ondelete == "RESTRICT"
    idx = next(x for x in Case.__table__.indexes if x.name == "uq_case_id_site_legacy_review")
    assert idx.unique and list(idx.columns.keys()) == ["id", "site_id"]
