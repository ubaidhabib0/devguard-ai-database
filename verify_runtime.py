"""Read-only check of the effective application login on PostgreSQL 18."""
import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


CRUD = {"SELECT", "INSERT", "UPDATE", "DELETE"}
REQUIRED = {
    "users": CRUD,
    "assessments": CRUD,
    "billing_subscriptions": CRUD - {"DELETE"},
    "billing_events": {"SELECT", "INSERT"},
    "password_recovery": CRUD,
    "account_closure_requests": CRUD - {"DELETE"},
    "email_verification": CRUD,
    "account_mfa": CRUD,
    "alembic_version": set(),
}
PRIVILEGES = CRUD | {"TRUNCATE", "TRIGGER", "REFERENCES", "MAINTAIN"}


def check(connection):
    # Check effective privileges, including privileges inherited through PUBLIC.
    isolated = connection.execute(text("""
        SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
           AND has_schema_privilege('public', 'USAGE')
           AND NOT has_schema_privilege('public', 'CREATE')
           AND NOT has_database_privilege(current_database(), 'CREATE')
           AND NOT EXISTS (
               SELECT FROM pg_roles other
               WHERE other.oid <> r.oid AND pg_has_role(other.oid, 'SET')
           )
        FROM pg_roles r WHERE rolname = current_user
    """)).scalar_one()
    if not isolated:
        raise RuntimeError("Runtime requires an isolated role without administration or role switching.")
    for table, required in REQUIRED.items():
        for privilege in sorted(PRIVILEGES):
            column_capable = privilege in {"SELECT", "INSERT", "UPDATE", "REFERENCES"}
            allowed, grantable, partial = connection.execute(text("""
                SELECT has_table_privilege(:relation, :priv),
                       has_table_privilege(:relation, :grant_priv) OR
                       CASE WHEN :columns THEN has_any_column_privilege(:relation, :grant_priv)
                            ELSE false END,
                       CASE WHEN :columns THEN has_any_column_privilege(:relation, :priv)
                            ELSE false END
            """), {"relation": "public." + table, "priv": privilege,
                   "grant_priv": privilege + " WITH GRANT OPTION", "columns": column_capable}).one()
            optional = table == "alembic_version" and privilege == "SELECT"
            if grantable or (privilege in required and not allowed) or (
                not optional and privilege not in required and (allowed or partial)
            ):
                raise RuntimeError(f"Unexpected runtime permission on {table} for {privilege}")


def main():
    url = make_url(os.environ["DEVGUARD_RUNTIME_DATABASE_URL"])
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("Use the PostgreSQL runtime URL.")
    engine = create_engine(url, echo=False, hide_parameters=True, connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            check(connection)
    finally:
        engine.dispose()
    print("Runtime permissions verified for revisions through 0005.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except Exception:
        raise SystemExit("Runtime connection or schema verification failed.") from None
