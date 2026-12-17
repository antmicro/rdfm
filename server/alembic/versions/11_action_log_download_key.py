"""Store action log object keys instead of presigned download URLs.

Download URLs are now generated on request, so the database stores the
storage object key. Legacy rows contain full URLs; the key is recovered
from the path where possible (local storage, presigned S3 and Azure SAS
URLs all embed the 'rdfm.actions/' subdirectory). Rows whose key cannot
be recovered point at long-expired links; their download URL is dropped.

Revision ID: 11
Revises: 10
Create Date: 2026-12-17 12:00:00.000000

"""
from typing import Sequence, Union
import urllib.parse

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '11'
down_revision: Union[str, None] = '10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACTION_SUBDIR = "rdfm.actions"


def _extract_object_key(value: str) -> str | None:
    """Extract the storage object key from a previously stored download URL.

    Returns None if the key cannot be recovered from the value.
    """
    path = urllib.parse.unquote(urllib.parse.urlparse(value).path)
    index = path.find(f"{ACTION_SUBDIR}/")
    if index == -1:
        return None
    return path[index:]


def upgrade() -> None:
    op.alter_column('action_logs', 'download_url', new_column_name='download_key')
    op.alter_column('generated_files', 'download_url', new_column_name='download_key')

    connection = op.get_bind()

    rows = connection.execute(sa.text(
        "SELECT id, download_key FROM action_logs WHERE download_key IS NOT NULL"
    )).fetchall()
    for row_id, value in rows:
        connection.execute(sa.text(
            "UPDATE action_logs SET download_key = :key WHERE id = :id"
        ), {"key": _extract_object_key(value), "id": row_id})

    # generated_files.download_key is NOT NULL. Rows whose legacy URL cannot
    # be converted reference files behind long-expired links, so remove them;
    # recoverable rows get their object key stored.
    rows = connection.execute(sa.text(
        "SELECT exec_id, filename, download_key FROM generated_files"
    )).fetchall()
    for exec_id, filename, value in rows:
        key = _extract_object_key(value)
        if key is None:
            connection.execute(sa.text(
                "DELETE FROM generated_files "
                "WHERE exec_id = :exec_id AND filename = :filename"
            ), {"exec_id": exec_id, "filename": filename})
        else:
            connection.execute(sa.text(
                "UPDATE generated_files SET download_key = :key "
                "WHERE exec_id = :exec_id AND filename = :filename"
            ), {"key": key, "exec_id": exec_id, "filename": filename})


def downgrade() -> None:
    # Keys cannot be turned back into URLs.
    raise NotImplementedError('Downgrade from 11 to 10 not supported')
