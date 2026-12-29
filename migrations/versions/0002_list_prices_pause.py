"""Shopping list, usual prices, automatic pause. The SQL lives in the file next to this one."""

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    # asyncpg runs a multi-statement script only through its own execute().
    await_only(op.get_bind().connection.driver_connection.execute(sql))


def downgrade() -> None:
    raise NotImplementedError("Financial history is never dropped. Restore a backup instead.")
