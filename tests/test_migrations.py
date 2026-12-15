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
            )).scalar_one(), "0002")


if __name__ == "__main__":
    unittest.main()
