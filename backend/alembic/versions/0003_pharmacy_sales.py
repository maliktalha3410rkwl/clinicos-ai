"""Add auditable pharmacy sales and sale lines.

Revision ID: 0003_pharmacy_sales
Revises: 0002_tenant_role_permission_grants
"""
from alembic import op
from app.models import Base

revision = '0003_pharmacy_sales'
down_revision = '0002_tenant_role_permission_grants'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    metadata = Base.metadata
    metadata.tables['sales'].create(bind=bind, checkfirst=True)
    metadata.tables['sale_items'].create(bind=bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    Base.metadata.tables['sale_items'].drop(bind=bind, checkfirst=True)
    Base.metadata.tables['sales'].drop(bind=bind, checkfirst=True)
