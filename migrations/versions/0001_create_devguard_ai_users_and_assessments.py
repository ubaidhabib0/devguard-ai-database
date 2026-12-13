"""Create DevGuard AI users and assessments"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('users',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('password_hash', sa.String(length=100), nullable=False),
        sa.Column('role', sa.String(length=10), nullable=False),
        sa.Column('subscription_tier', sa.String(length=10), nullable=False),
        sa.Column('scans_used', sa.Integer(), nullable=False),
        sa.Column('quota_window_started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('stripe_customer', sa.String(length=100), nullable=True),
        sa.Column('pro_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('user', 'admin')", name='ck_user_role'),
        sa.CheckConstraint("subscription_tier IN ('free', 'pro')", name='ck_user_tier'),
        sa.CheckConstraint('scans_used >= 0', name='ck_user_usage'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
        sa.UniqueConstraint('stripe_customer')
    )
    op.create_table('assessments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('source_type', sa.String(length=10), nullable=False),
        sa.Column('project_name', sa.String(length=160), nullable=False),
        sa.Column('source_reference', sa.String(length=2048), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('progress', sa.Integer(), nullable=False),
        sa.Column('options', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
        sa.Column('archive', sa.LargeBinary(), nullable=True),
        sa.Column('results', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
        sa.Column('error_message', sa.String(length=255), nullable=True),
        sa.Column('claim', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("source_type IN ('zip','github','website','phishing')", name='ck_assessment_type'),
        sa.CheckConstraint("status IN ('pending','processing','completed','failed')", name='ck_assessment_status'),
        sa.CheckConstraint('progress BETWEEN 0 AND 100', name='ck_assessment_progress'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_assessment_queue', 'assessments', ['status', 'created_at'], unique=False)
    op.create_index('ix_assessment_user_created', 'assessments', ['user_id', 'created_at'], unique=False)

def downgrade():
    op.drop_index('ix_assessment_user_created', table_name='assessments')
    op.drop_index('ix_assessment_queue', table_name='assessments')
    op.drop_table('assessments')
    op.drop_table('users')
