# DevGuard AI database

This repository contains Alembic migrations for PostgreSQL 18. Database records live in the managed PostgreSQL service. Run migrations as a one-off job from this repository against that service.

1. Create a PostgreSQL database, a migration role with schema changes allowed, and a runtime role for the FastAPI service.
2. Provide the migration-role connection string as the secret `DATABASE_URL` to the migration job. Use `postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE` and the hosting provider’s TLS parameters.
3. Apply the migration, then grant the backend runtime role access to read and write `users` and `assessments`. Review role grants when future migrations add tables.
4. Configure the backend with the runtime role’s connection URL and a network route to PostgreSQL.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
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

## Migration regression checks

The CI test runs on the disposable `devguard_test` PostgreSQL database. It creates
revision `0001`, inserts an existing account and assessment, upgrades to `0002`,
and verifies row preservation, the new default, the nonnegative constraint, and
repeated upgrades. It refuses to run unless `DEVGUARD_MIGRATION_TEST=1` and the
database name is exactly `devguard_test`. Never point test commands at production.

Deployments and CI install the audited `requirements.lock` on Python 3.12.
`requirements.txt` records supported direct-dependency ranges; the Alembic minimum
includes the `current --check-heads` command used by the release checks. Update the
lockfile and run the migration tests and `pip-audit` together when dependencies
change.
