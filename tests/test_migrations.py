"""Upgrade a disposable PostgreSQL database and verify existing data survives."""

import os
from pathlib import Path
import unittest
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError


class MigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        value = os.environ.get("DATABASE_URL", "")
        if os.environ.get("DEVGUARD_MIGRATION_TEST") != "1":
            raise unittest.SkipTest("Set DEVGUARD_MIGRATION_TEST=1 for a disposable test database.")
        if make_url(value).database != "devguard_test":
            raise RuntimeError("Migration tests require the disposable devguard_test database.")
        cls.config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cls.engine = create_engine(value)
        command.upgrade(cls.config, "0001")
        cls.user_id, cls.assessment_id = str(uuid4()), str(uuid4())
        with cls.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO users (
                    id, name, email, password_hash, role, subscription_tier,
                    scans_used, quota_window_started_at, created_at, updated_at
                ) VALUES (
                    :id, 'Migration test', :email, 'test-only-no-login', 'user',
                    'free', 2, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                )
            """), {"id": cls.user_id, "email": cls.user_id + "@example.org"})
            connection.execute(text("""
                INSERT INTO assessments (
                    id, user_id, source_type, project_name, source_reference, status,
                    progress, options, created_at, updated_at
                ) VALUES (
                    :id, :user_id, 'zip', 'Existing assessment', 'fixture.zip',
                    'completed', 100, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                )
            """), {"id": cls.assessment_id, "user_id": cls.user_id})
        command.upgrade(cls.config, "0002")
        cls.legacy_billing_user_id = str(uuid4())
        with cls.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO users (
                    id, name, email, password_hash, auth_version, role,
                    subscription_tier, stripe_customer, pro_until, scans_used,
                    quota_window_started_at, created_at, updated_at
                ) VALUES (
                    :id, 'Existing subscriber', :email, 'test-only-no-login', 9,
                    'user', 'pro', 'cus_migration_fixture', '2080-01-01T00:00:00Z',
                    5, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                )
            """), {"id": cls.legacy_billing_user_id, "email": cls.legacy_billing_user_id + "@example.org"})
        command.upgrade(cls.config, "head")

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def test_existing_rows_and_default_are_preserved(self):
        with self.engine.connect() as connection:
            user = connection.execute(text(
                "SELECT name, scans_used, auth_version FROM users WHERE id=:id"
            ), {"id": self.user_id}).one()
            self.assertEqual(tuple(user), ("Migration test", 2, 0))
            self.assertEqual(connection.execute(text(
                "SELECT project_name FROM assessments WHERE id=:id"
            ), {"id": self.assessment_id}).scalar_one(), "Existing assessment")

    def test_rejects_negative_session_versions(self):
        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                connection.execute(text(
                    "UPDATE users SET auth_version=-1 WHERE id=:id"
                ), {"id": self.user_id})

    def test_repeated_upgrade_and_head(self):
        command.upgrade(self.config, "head")
        command.current(self.config, check_heads=True)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text(
                "SELECT version_num FROM alembic_version"
            )).scalar_one(), "0005")

    def test_billing_upgrade_preserves_existing_subscription_and_sessions(self):
        with self.engine.connect() as connection:
            row = connection.execute(text("""
                SELECT auth_version, subscription_tier, stripe_customer,
                       EXTRACT(YEAR FROM pro_until)::integer, scans_used
                FROM users WHERE id=:id
            """), {"id": self.legacy_billing_user_id}).one()
            self.assertEqual(tuple(row), (9, "pro", "cus_migration_fixture", 2080, 5))

    def new_subscription(self, provider_subscription_id=None, **overrides):
        values = {
            "id": str(uuid4()), "user_id": self.user_id,
            "provider_subscription_id": provider_subscription_id,
            "unit_amount": 599, "currency": "USD", "status": "pending",
        }
        values.update(overrides)
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO billing_subscriptions (
                    id, user_id, provider, environment, provider_subscription_id,
                    plan_id, term, unit_amount, currency, status
                ) VALUES (
                    :id, :user_id, 'safepay', 'sandbox', :provider_subscription_id,
                    'plan_fixture', 'monthly', :unit_amount, :currency, :status
                )
            """), values)
        return values["id"]

    def new_event(self, subscription_id, event_id, transaction_id, **overrides):
        values = {
            "id": str(uuid4()), "subscription_id": subscription_id,
            "event_id": event_id, "transaction_id": transaction_id,
            "period_start": "2026-12-01T00:00:00Z", "period_end": "2027-01-01T00:00:00Z",
        }
        values.update(overrides)
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO billing_events (
                    id, provider, environment, event_id, event_type,
                    subscription_id, transaction_id, event_created_ns,
                    payload_sha256, period_start, period_end
                ) VALUES (
                    :id, 'safepay', 'sandbox', :event_id,
                    'subscription.payment.succeeded', :subscription_id,
                    :transaction_id, 1796083200000000000,
                    repeat('a',64), :period_start, :period_end
                )
            """), values)

    def test_duplicate_events_and_transactions_cannot_be_credited_twice(self):
        subscription = self.new_subscription()
        event_id, transaction_id = "evt_" + str(uuid4()), "txn_" + str(uuid4())
        self.new_event(subscription, event_id, transaction_id)
        with self.assertRaises(IntegrityError):
            self.new_event(subscription, event_id, "txn_" + str(uuid4()))
        with self.assertRaises(IntegrityError):
            self.new_event(subscription, "evt_" + str(uuid4()), transaction_id)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text(
                "SELECT count(*) FROM billing_events WHERE subscription_id=:id"
            ), {"id": subscription}).scalar_one(), 1)

    def test_provider_subscription_cannot_be_bound_twice(self):
        provider_id = "sub_" + str(uuid4())
        self.new_subscription(provider_id)
        with self.assertRaises(IntegrityError):
            self.new_subscription(provider_id, user_id=self.legacy_billing_user_id)

    def test_billing_rejects_invalid_ownership_amounts_and_periods(self):
        for changes in ({"user_id": str(uuid4())}, {"unit_amount": 0}, {"currency": "XXX"}, {"status": "unverified_paid"}):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError):
                self.new_subscription(**changes)
        subscription = self.new_subscription()
        for start, end in ((None, "2027-01-01T00:00:00Z"), ("2027-01-01T00:00:00Z", None), ("2027-01-01T00:00:00Z", "2026-12-01T00:00:00Z")):
            with self.subTest(start=start, end=end), self.assertRaises(IntegrityError):
                self.new_event(subscription, "evt_" + str(uuid4()), "txn_" + str(uuid4()), period_start=start, period_end=end)


    def test_lifecycle_constraints_and_account_cascade(self):
        user_id = str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO users (id,name,email,password_hash,auth_version,role,subscription_tier,
                                   scans_used,quota_window_started_at,created_at,updated_at)
                VALUES (:id,'Lifecycle fixture',:email,'test-only',0,'user','free',0,
                        CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
            """), {"id":user_id, "email":user_id+"@example.org"})
            connection.execute(text("""
                INSERT INTO password_recovery (user_id,token_sha256,auth_version,requested_at,expires_at)
                VALUES (:id,repeat('b',64),0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP + interval '15 minutes')
            """), {"id":user_id})
            connection.execute(text("""
                INSERT INTO account_closure_requests (user_id,status,requested_at,updated_at)
                VALUES (:id,'pending',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
            """), {"id":user_id})
        for sql in (
            "UPDATE password_recovery SET auth_version=-1 WHERE user_id=:id",
            "UPDATE password_recovery SET token_sha256='short' WHERE user_id=:id",
            "UPDATE password_recovery SET expires_at=requested_at WHERE user_id=:id",
            "UPDATE account_closure_requests SET status='deleted' WHERE user_id=:id",
        ):
            with self.subTest(sql=sql), self.assertRaises(IntegrityError):
                with self.engine.begin() as connection:
                    connection.execute(text(sql), {"id":user_id})
        with self.engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE id=:id"), {"id":user_id})
            for table in ("password_recovery","account_closure_requests"):
                self.assertEqual(connection.execute(text(f"SELECT count(*) FROM {table} WHERE user_id=:id"),
                                                   {"id":user_id}).scalar_one(), 0)


    def test_identity_tables_preserve_existing_users_and_reject_bad_counters(self):
        with self.engine.begin() as connection:
            self.assertIsNone(connection.execute(text(
                "SELECT email_verified_at FROM users WHERE id=:id"
            ), {"id": self.user_id}).scalar_one())
        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                connection.execute(text("""
                    INSERT INTO account_mfa (user_id,encrypted_secret,enrollment_version,
                        enrollment_expires_at,backup_digests,failed_attempts)
                    VALUES (:id,'fixture',0,CURRENT_TIMESTAMP,'[]',-1)
                """), {"id":self.user_id})
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO account_mfa (user_id,encrypted_secret,enrollment_version,
                    enrollment_expires_at,backup_digests)
                VALUES (:id,'encrypted-fixture',0,CURRENT_TIMESTAMP,'[]')
            """), {"id":self.user_id})
            self.assertFalse(connection.execute(text(
                "SELECT enabled FROM account_mfa WHERE user_id=:id"
            ), {"id":self.user_id}).scalar_one())
            connection.execute(text("DELETE FROM account_mfa WHERE user_id=:id"), {"id":self.user_id})


if __name__ == "__main__":
    unittest.main()
