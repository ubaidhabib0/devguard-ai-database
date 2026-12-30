"""Compare the original and restored synthetic CI database without printing rows."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_runtime import check
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

def verify_permissions(engine):
    # Use the restored disposable copy. Roll back the role and every grant.
    with engine.connect() as connection:
        connection.execute(text("CREATE ROLE devguard_restore_runtime NOLOGIN"))
        connection.execute(text("""
            GRANT SELECT, INSERT, UPDATE, DELETE ON users, assessments, password_recovery,
            email_verification, account_mfa TO devguard_restore_runtime
        """))
        connection.execute(text("""
            GRANT SELECT, INSERT, UPDATE ON billing_subscriptions, account_closure_requests
            TO devguard_restore_runtime
        """))
        connection.execute(text("GRANT SELECT, INSERT ON billing_events TO devguard_restore_runtime"))
        connection.execute(text("SET LOCAL ROLE devguard_restore_runtime"))
        check(connection)
        connection.execute(text("RESET ROLE"))
        for change in (
            "GRANT DELETE ON billing_events TO devguard_restore_runtime",
            "GRANT UPDATE (event_id) ON billing_events TO devguard_restore_runtime",
            "GRANT UPDATE ON alembic_version TO devguard_restore_runtime",
            "GRANT CREATE ON SCHEMA public TO devguard_restore_runtime",
            "GRANT SELECT ON users TO devguard_restore_runtime WITH GRANT OPTION",
            "REVOKE INSERT ON account_mfa FROM devguard_restore_runtime",
        ):
            savepoint = connection.begin_nested()
            connection.execute(text(change))
            connection.execute(text("SET LOCAL ROLE devguard_restore_runtime"))
            try:
                check(connection)
            except RuntimeError:
                pass
            else:
                raise AssertionError("Unsafe or incomplete permissions were accepted")
            finally:
                savepoint.rollback()
        connection.rollback()
    print("Verified restricted runtime permissions and six drift cases.")


def main():
    source_url = make_url(os.environ["DATABASE_URL"])
    if (
        os.environ.get("DEVGUARD_MIGRATION_TEST") != "1"
        or source_url.database != "devguard_test"
        or source_url.host != "127.0.0.1"
        or source_url.port != 5432 or source_url.query or source_url.drivername != "postgresql+psycopg"
    ):
        raise RuntimeError("Restore verification requires the local disposable CI database.")
    source = create_engine(source_url)
    restored = create_engine(source_url.set(database="devguard_restore_test"))
    try:
        with source.connect() as original, restored.connect() as copy:
            names = sorted(inspect(original).get_table_names(schema="public"))
            assert names == sorted(inspect(copy).get_table_names(schema="public"))
            assert {"users", "assessments", "billing_events", "billing_subscriptions",
                    "account_mfa", "alembic_version"}.issubset(names)
            for name in names:
                quoted = source.dialect.identifier_preparer.quote_identifier(name)
                # Sort in Python to avoid relying on the host collation or dump row order.
                sql = text(f"SELECT to_jsonb(t)::text FROM public.{quoted} t")
                before = sorted(original.execute(sql).scalars())
                after = sorted(copy.execute(sql).scalars())
                if before != after:
                    raise AssertionError(f"Restored rows differ for {name}")
                if name in {"users", "assessments"} and not before:
                    raise AssertionError(f"No migration fixtures in {name}")
            assert copy.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0005"
            print(f"Verified restored schema head and row equality across {len(names)} tables.")
        verify_permissions(restored)
    finally:
        source.dispose()
        restored.dispose()

if __name__ == "__main__":
    main()
