"""Compare the original and restored synthetic CI database without printing rows."""
import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

def main():
    source_url = make_url(os.environ["DATABASE_URL"])
    if (
        os.environ.get("DEVGUARD_MIGRATION_TEST") != "1"
        or source_url.database != "devguard_test"
        or source_url.host != "127.0.0.1"
        or source_url.port != 5432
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
    finally:
        source.dispose()
        restored.dispose()

if __name__ == "__main__":
    main()
