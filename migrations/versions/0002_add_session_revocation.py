"""Add a per-user session version so logout revokes previously issued tokens."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # A constant server default preserves existing rows and remains compatible
    # with the previous backend while this additive migration is rolled out.
    op.add_column(
        "users",
        sa.Column("auth_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_check_constraint("ck_user_auth_version", "users", "auth_version >= 0")


def downgrade():
    op.drop_constraint("ck_user_auth_version", "users", type_="check")
    op.drop_column("users", "auth_version")
