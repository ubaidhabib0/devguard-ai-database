"""Add persistent one-time recovery challenges and account closure requests."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "password_recovery",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("token_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("auth_version", sa.Integer(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(token_sha256) = 64", name="ck_recovery_digest"),
        sa.CheckConstraint("auth_version >= 0", name="ck_recovery_auth_version"),
        sa.CheckConstraint("expires_at > requested_at", name="ck_recovery_expiry"),
    )
    op.create_table(
        "account_closure_requests",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending','withdrawn','in_review','resolved')", name="ck_closure_status"),
        sa.CheckConstraint("updated_at >= requested_at", name="ck_closure_update"),
    )
    op.create_index("ix_closure_status_requested", "account_closure_requests", ["status", "requested_at"])


def downgrade():
    # Operator-only rollback removes pending lifecycle request records.
    op.drop_index("ix_closure_status_requested", table_name="account_closure_requests")
    op.drop_table("account_closure_requests")
    op.drop_table("password_recovery")
