"""Add immutable version-scoped elements, representations and original evidence metadata."""

from pathlib import Path

from alembic import op
from sqlalchemy import text

from apps.workbench.postgres.db_migrations import MIGRATION_TOOL_VERSION, migration_checksum

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None
_DIRECTORY = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    """Extend existing version/chunk ownership without copying original bytes to SQL."""
    connection = op.get_bind()
    connection.exec_driver_sql(
        (_DIRECTORY / "0006_document_content.up.sql").read_text(encoding="utf-8"),
        execution_options={"no_parameters": True},
    )
    connection.execute(
        text(
            "INSERT INTO workbench.schema_migrations(revision,checksum,tool_version) VALUES(:revision,:checksum,:tool)"
        ),
        {"revision": revision, "checksum": migration_checksum(revision=revision), "tool": MIGRATION_TOOL_VERSION},
    )


def downgrade() -> None:
    """Remove metadata only under the existing disposable database downgrade guard."""
    op.get_bind().exec_driver_sql((_DIRECTORY / "0006_document_content.down.sql").read_text(encoding="utf-8"))
