"""Create runs telemetry table if not already present."""
from alembic import op
from app.db.store import runs

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    runs.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('Destructive downgrade unsupported; restore a backup.')
