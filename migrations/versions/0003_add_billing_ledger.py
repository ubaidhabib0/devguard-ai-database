"""Add owned subscription checkouts and a deduplicated payment-event ledger."""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "billing_subscriptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("provider_subscription_id", sa.String(128), nullable=True),
        sa.Column("plan_id", sa.String(128), nullable=False),
        sa.Column("term", sa.String(10), nullable=False),
        sa.Column("unit_amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("paid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_event_created_ns", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("last_event_id", sa.String(128), nullable=True),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("length(provider) > 0 AND length(environment) > 0", name="ck_billing_subscription_provider"),
        sa.CheckConstraint("term IN ('monthly', 'yearly')", name="ck_billing_subscription_term"),
        sa.CheckConstraint("unit_amount > 0", name="ck_billing_subscription_amount"),
        sa.CheckConstraint("currency IN ('USD', 'PKR')", name="ck_billing_subscription_currency"),
        sa.CheckConstraint("status IN ('pending','active','payment_failed','cancelled','paused','unpaid','ended')", name="ck_billing_subscription_status"),
        sa.CheckConstraint("last_event_created_ns >= 0", name="ck_billing_subscription_event_time"),
        sa.UniqueConstraint("provider", "environment", "provider_subscription_id", name="uq_billing_subscription_provider_id"),
    )
    op.create_index("ix_billing_subscription_user_created", "billing_subscriptions", ["user_id", "created_at"])
    op.create_table(
        "billing_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("event_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("subscription_id", sa.String(36), sa.ForeignKey("billing_subscriptions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("transaction_id", sa.String(128), nullable=True),
        sa.Column("event_created_ns", sa.BigInteger(), nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("length(provider) > 0 AND length(environment) > 0", name="ck_billing_event_provider"),
        sa.CheckConstraint("event_created_ns >= 0", name="ck_billing_event_time"),
        sa.CheckConstraint("length(payload_sha256) = 64", name="ck_billing_event_digest"),
        sa.CheckConstraint("(period_start IS NULL AND period_end IS NULL) OR (period_start IS NOT NULL AND period_end IS NOT NULL AND period_end > period_start)", name="ck_billing_event_period"),
        sa.UniqueConstraint("provider", "environment", "event_id", name="uq_billing_event_provider_id"),
        sa.UniqueConstraint("provider", "environment", "transaction_id", name="uq_billing_event_transaction_id"),
    )
    op.create_index("ix_billing_event_subscription_created", "billing_events", ["subscription_id", "created_at"])


def downgrade():
    # Operator-only rollback: this removes billing history, so do not use it on
    # an account that has accepted payments without a separate retention plan.
    op.drop_index("ix_billing_event_subscription_created", table_name="billing_events")
    op.drop_table("billing_events")
    op.drop_index("ix_billing_subscription_user_created", table_name="billing_subscriptions")
    op.drop_table("billing_subscriptions")
