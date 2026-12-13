# DevGuard AI database

This repository contains Alembic migrations for PostgreSQL 18. Database records live in the managed PostgreSQL service. Run migrations as a one-off job from this repository against that service.

1. Create a PostgreSQL database, a migration role with schema changes allowed, and a runtime role for the FastAPI service.
2. Provide the migration-role connection string as the secret `DATABASE_URL` to the migration job. Use `postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE` and the hosting provider’s TLS parameters.
3. Apply the migration, then grant the backend runtime role access to read and write `users` and `assessments`. Review role grants when future migrations add tables.
4. Configure the backend with the runtime role’s connection URL and a network route to PostgreSQL.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current --check-heads
```

The Dockerfile packages the same command as a one-time migration job. Run it with the migration URL set in the job environment. Use the original revision `0001` for databases initialized by the DevGuard AI source project. The revision ID is preserved so an existing installation can continue to use its database. Assess schema compatibility before pointing the job at any other existing database.

The migration workflow verifies a fresh PostgreSQL database and reruns the upgrade to check that it succeeds at head. Run production migration jobs serially before releasing a backend version that requires the new schema. Keep credentials, query results, backups, and data dumps outside the repository.
