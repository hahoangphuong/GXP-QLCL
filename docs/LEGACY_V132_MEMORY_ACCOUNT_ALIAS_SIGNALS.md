# V132 — Account alias signals are not identity attestations

V131 exact baseline `69d68c279efc8b7ae79f603e94b7f47d3e1518d7` was qualified by full GitHub Actions run [48281163647](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48281163647): 10/10 job SUCCESS, including 32 V131 in-memory canonical actor/RBAC checks.

V132 adds `backend/app/services/legacy_reconciliation_v132_memory_alias_audit.py`: **non-routed, SQLite `:memory:` only**, invoking V131’s strict memory DB guard and returning a completely deny-only redacted diagnostic. It searches active provisioned `AppUser` records for account pairs sharing the same normalized email or username, even when the users have different canonical IDs and different OIDC subjects. Such alias pairs are **suspicious signals, not proof that two accounts belong to one person**. Conversely, absence of visible alias pairs does NOT prove natural-person or organizational independence.

The diagnostic never returns source identity strings, actor IDs, emails or usernames. Neither identical email, matching username, four different subjects nor four explicit DB grants enables a writer or an approval. No actual trusted OIDC request, document custody, organization-specific conflict-of-interest assessment or verified supervisor is present.

`tests/test_legacy_reconciliation_v132_memory_alias_audit.py` contains **46** synthetic offline scenarios: baseline (1), secondary aliases for four roles including inactive aliases (12), pairwise role-account aliases across email and username (12), all 16 forged per-actor `verified_claim` vectors (16), wrong subject per role (4), and denial of disk-backed SQLite (1). No real databases or deployment. The CI gate requires **46 PASS, 0 SKIP**, additive to V128/V129/V130/V131 and full required CI.

**Operational hold:** PR #755 remains Draft; no Alembic 0035 application to rehearsal, no PostgreSQL role changes, no ledger writer, no StorageBinding, no Synology, no merge, no deployment.
