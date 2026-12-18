"""Create edits audit-trail table if not already present."""
from alembic import op
from app.db.store import edits

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    edits.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('Destructive downgrade unsupported; restore a backup.')
