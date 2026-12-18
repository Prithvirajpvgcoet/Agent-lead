"""Create initial tables or adopt existing prototype tables without deleting data."""
from alembic import op
from app.db.store import metadata
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    metadata.create_all(op.get_bind())

def downgrade():
    raise RuntimeError('Destructive downgrade unsupported; restore a backup.')
