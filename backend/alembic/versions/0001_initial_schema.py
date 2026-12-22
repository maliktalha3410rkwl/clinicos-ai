"""Initial ClinicOS AI relational schema (78 connected tables).

Revision ID: 0001_initial
Revises:
"""
from alembic import op
from app.models import Base
revision='0001_initial'
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    # Baseline creation is metadata-driven to keep the initial migration aligned
    # with the generated admin schemas. Follow-up schema changes should be normal
    # explicit Alembic revisions.
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)

def downgrade():
    Base.metadata.drop_all(bind=op.get_bind(), checkfirst=True)
