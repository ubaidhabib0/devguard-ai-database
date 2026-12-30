"""Add verified email and encrypted authenticator enrollment storage."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "email_verification",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("token_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("auth_version", sa.Integer(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(token_sha256) = 64", name="ck_verify_digest"),
        sa.CheckConstraint("auth_version >= 0", name="ck_verify_version"),
        sa.CheckConstraint("expires_at > requested_at", name="ck_verify_expiry"),
    )
    op.create_table(
        "account_mfa",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("encrypted_secret", sa.String(512), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("enrollment_version", sa.Integer(), nullable=False),
        sa.Column("enrollment_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_step", sa.BigInteger(), nullable=False, server_default="-1"),
        sa.Column("backup_digests", sa.JSON(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("enrollment_version >= 0 AND last_step >= -1 AND failed_attempts >= 0", name="ck_mfa_counters"),
    )


def downgrade():
    # Removing an active second factor would silently weaken sign-in.
    active = op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM account_mfa WHERE enabled"))
    if active:
        raise RuntimeError("Cannot remove active MFA records; use an approved identity rollback procedure.")
    op.drop_table("account_mfa")
    op.drop_table("email_verification")
    op.drop_column("users", "email_verified_at")
