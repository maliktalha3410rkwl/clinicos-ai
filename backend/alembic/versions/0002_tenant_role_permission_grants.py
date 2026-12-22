"""Make role permission grants clinic-scoped.

Revision ID: 0002_tenant_role_permission_grants
Revises: 0001_initial
"""
from alembic import op
from sqlalchemy import inspect

revision = '0002_tenant_role_permission_grants'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    unique_constraints = inspect(bind).get_unique_constraints('role_permissions')
    old = next((x for x in unique_constraints if set(x.get('column_names') or []) == {'role_id', 'permission_id'}), None)
    new = next((x for x in unique_constraints if set(x.get('column_names') or []) == {'role_id', 'permission_id', 'clinic_id'}), None)
    if old or not new:
        with op.batch_alter_table('role_permissions') as batch:
            if old and old.get('name'):
                batch.drop_constraint(old['name'], type_='unique')
            if not new:
                batch.create_unique_constraint('uq_role_permissions_role_permission_clinic', ['role_id', 'permission_id', 'clinic_id'])


def downgrade():
    bind = op.get_bind()
    constraints = inspect(bind).get_unique_constraints('role_permissions')
    scoped = next((x for x in constraints if set(x.get('column_names') or []) == {'role_id', 'permission_id', 'clinic_id'}), None)
    if scoped:
        with op.batch_alter_table('role_permissions') as batch:
            if scoped.get('name'):
                batch.drop_constraint(scoped['name'], type_='unique')
            batch.create_unique_constraint('uq_role_permissions_role_permission', ['role_id', 'permission_id'])
