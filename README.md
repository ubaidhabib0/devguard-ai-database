# DevGuard AI database

**Related live application:** [Open DevGuard AI](https://devguard-ai-frontend-seven.vercel.app/). This is the public dashboard; the database itself is not a public website.

This repository contains Alembic migrations for PostgreSQL 18. Database records live in the managed PostgreSQL service. Run migrations as a one-off job from this repository against that service.

1. Create a PostgreSQL database, a migration role with schema changes allowed, and a runtime role for the FastAPI service.
2. Provide the migration-role connection string as the secret `DATABASE_URL` to the migration job. Use `postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE` and the hosting provider’s TLS parameters.
3. Apply the migration, then grant the backend runtime role access to read and write `users` and `assessments`. Review role grants when future migrations add tables.
4. Configure the backend with the runtime role’s connection URL and a network route to PostgreSQL.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current --check-heads
```

The Dockerfile packages the same command as a one-time migration job. Run it with the migration URL set in the job environment. Use the original revision `0001` for databases initialized by the DevGuard AI source project. The revision ID is preserved so an existing installation can continue to use its database. Assess schema compatibility before pointing the job at any other existing database.

The migration workflow verifies a fresh PostgreSQL database and reruns the upgrade to check that it succeeds at head. Run production migration jobs serially before releasing a backend version that requires the new schema. Keep credentials, query results, backups, and data dumps outside the repository.

## Session security migration

Revision `0002` adds `users.auth_version`, a nonnegative integer with a database
default of zero. Apply it **before** deploying the backend session-revocation
release. Existing accounts and assessments are retained, and the previous backend
can continue to insert users during the rollout. The new backend requires the
version in each signed token, so users sign in again after this release. Signing
out invalidates all previously issued sessions for that account.

The runtime role needs `SELECT`, `INSERT`, `UPDATE`, and `DELETE` on `users` and
`assessments`. It needs no write permission on `alembic_version`, schema ownership,
`CREATE`, or membership in the migration role. Grant permissions to the two
application tables explicitly instead of granting them to all tables in a schema.

## Payment ledger migration

Revision `0003` adds `billing_subscriptions` and `billing_events`. It does not
modify existing users, assessments, session versions, or subscription access.
Apply it before releasing a backend that uses the new billing tables.

Each checkout has an unpredictable reference tied to its owner and an immutable
snapshot of the selected plan, amount, and currency. The ledger enforces unique
provider event IDs and successful transaction IDs, so duplicate delivery cannot
credit a payment twice. Verified payment periods are recorded as absolute dates.
The tables store identifiers and a payload digest, not card details, provider
secrets, raw webhook payloads, or bank-account details.

After migration, grant the runtime role only the new permissions it needs. Revoke
unused permissions first because existing default privileges can otherwise grant
wider access when the tables are created:

```sql
REVOKE DELETE ON TABLE public.billing_subscriptions FROM devguard_runtime;
REVOKE UPDATE, DELETE ON TABLE public.billing_events FROM devguard_runtime;
GRANT SELECT, INSERT, UPDATE ON TABLE public.billing_subscriptions TO devguard_runtime;
GRANT SELECT, INSERT ON TABLE public.billing_events TO devguard_runtime;
```

Replace `devguard_runtime` with the actual application role in other deployments.
The event ledger needs no runtime `UPDATE` or `DELETE` privilege. Keep the existing
restriction on `alembic_version`. A schema upgrade does not activate payments;
merchant onboarding, provider credentials, matching plans, a verified webhook,
and an end-to-end sandbox test remain required before accepting real payments.
Use a separate database for sandbox and live billing.

Rolling back the application does not require dropping these additive tables.
Downgrading `0003` deletes payment history and must not be used on a system that
has accepted payments without a separate retention and recovery plan.

## Migration regression checks

The CI test runs on the disposable `devguard_test` PostgreSQL database. It creates
revision `0001`, inserts an existing account and assessment, upgrades through
`0002`, adds an existing paid-account fixture, and upgrades to `0003`. It verifies
record/session preservation, negative-version rejection, payment/event uniqueness,
ownership and payment-period constraints, and repeatable upgrades. It refuses to
run unless `DEVGUARD_MIGRATION_TEST=1` and the
database name is exactly `devguard_test`. Never point test commands at production.

Deployments and CI install the audited `requirements.lock` on Python 3.12.
`requirements.txt` records supported direct-dependency ranges; the Alembic minimum
includes the `current --check-heads` command used by the release checks. Update the
lockfile and run the migration tests and `pip-audit` together when dependencies
change.

## Proposed migration 0004 — account lifecycle

This additive migration introduces `password_recovery` (one hashed,
time-limited challenge per account) and `account_closure_requests` (one
reviewable request per account). Existing accounts, sessions, reports and
billing records are unchanged. Both lifecycle records reference their owner
and cascade only if the user is actually deleted by the approved process.

After applying the migration with the migration-owner role, grant the runtime
role the required table-specific privileges:

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.password_recovery TO devguard_runtime;
GRANT SELECT, INSERT, UPDATE ON TABLE public.account_closure_requests TO devguard_runtime;
```

Use only the actual runtime role name. Do not give it schema administration or
billing-ledger deletion privileges. Downgrade removes recovery and closure
request records; review and back up before any operator-approved rollback.
No production migration is authorized by this draft.

## Proposed migration 0005 — identity security

Adds a nullable verification timestamp to existing users, purpose-specific hashed
email challenges, and encrypted authenticator records. Existing users remain
unverified and unenrolled; no identity verification is assumed. The MFA
downgrade refuses to remove active second factors. Apply first in disposable
staging, with a securely backed-up server MFA encryption key.

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.email_verification, public.account_mfa TO devguard_runtime;
```

## Backup and recovery acceptance

CI now creates a PostgreSQL 18 custom-format dump of the disposable migration fixture database, restores it into a separate database on the same disposable service, compares the table set and every synthetic row, and verifies Alembic head. The temporary dump is removed and is never published. This tests the logical restore process, not the actual production backup provider.

Before deploying 0004–0005 to a live database, take a provider snapshot or encrypted logical backup with the migration owner and record its timestamp, checksum and source revision in the operator's private change record. Use a separate, access-restricted restore instance to validate data integrity, ownership, schema and application behavior. Reapply table-specific runtime grants and validate them independently. Securely back up the MFA encryption key separately; restoring the database alone cannot recover encrypted second factors without that key. Never publish a database dump to GitHub. A successful synthetic drill does not establish a production recovery point or recovery time. The owner must approve a retention period, backup cadence and restore target consistent with the service's capabilities before rollout.


## Check runtime permissions after restoring grants

With the approved application login supplied through the protected
`DEVGUARD_RUNTIME_DATABASE_URL` setting, run `python verify_runtime.py`.
Use the existing locked migration environment. The check opens a read-only
transaction and inspects PostgreSQL privileges without reading account rows.
Verify Alembic head separately with the migration login.

This deployment uses a dedicated role without membership that allows switching
roles. The check rejects missing table access, grant options, unwanted column
writes, schema creation, migration writes and administrative permissions. If it
fails, review the role and inherited grants with the database owner. It never
changes permissions. CI exercises both correct and incorrect grants on the
disposable restored copy and rolls them back.
