from sqlalchemy import text
from datetime import datetime
import database.db
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

# This tests the whole migration chain down to up.
# It is parametrized to run on PostgreSQL and SQLite.
from pytest_alembic.tests import test_upgrade
from pytest_alembic.tests import test_model_definitions_match_ddl

def test_migration_8(alembic_engine, alembic_runner):
    """
    Migration no. 8 used to fail on SQLite. The whole migration chain
    is now tested using `pytest_alembic.tests.test_upgrade`.

    This additional test makes sure that the behavior for the migration
    no. 8 is consistent across engines (see conditional branching in
    server/alembic/versions8_add_named_permissions.py).
    """
    alembic_runner.migrate_up_before("8")

    alembic_runner.insert_into("permissions", dict(id=1,
                                                   resource="dummy_resource",
                                                   user_id="dummy_user_id",
                                                   resource_id=1,
                                                   permission="dummy_permission",
                                                   created=datetime(2026, 2, 26)))
    alembic_runner.migrate_up_one()

    with alembic_engine.connect() as conn:
        rows = conn.execute(text("SELECT value FROM permissions")).fetchall()

    assert 1 == len(rows), "There should only be one entry in the test database"
    assert "1" == rows[0][0], "Value should be a coalescence of resource_id and resource_name"

    with alembic_engine.connect() as conn:
        conn.execute(text("""UPDATE permissions
                          SET
                          resource_id = NULL,
                          resource_name = 'dummy_name'
                          WHERE id = 1"""))
        conn.commit()
        rows = conn.execute(text("SELECT resource_id, resource_name FROM permissions WHERE id = 1")).fetchall()

    assert None == rows[0][0], "resource_id should have been updated"
    assert "dummy_name" == rows[0][1], "resource_name should have been updated"

    with alembic_engine.connect() as conn:
        rows = conn.execute(text("SELECT value FROM permissions WHERE id = 1")).fetchall()

    assert "dummy_name" == rows[0][0], "Value should be a coalescence of resource_id and resource_name"

def test_migration_11(alembic_engine, alembic_runner):
    """
    Migration no. 11 stores storage object keys instead of presigned
    download URLs: the column is renamed and keys are recovered from
    legacy URLs. Generated-file rows with unrecoverable keys are removed.
    """
    alembic_runner.migrate_up_before("11")

    for action_id, download_url in [
        ("local-log",
         "http://localhost:5000/local_storage_multipart/multipart/"
         "rdfm.actions/uuid-1"),
        ("s3-log",
         "https://bucket.s3.us-east-1.amazonaws.com/rdfm.actions/uuid-2"
         "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires=3600"),
        ("azure-log",
         "https://account.blob.core.windows.net/container/rdfm.actions/uuid-3"
         "?sv=2021-08-29&sig=dummy"),
        ("broken-log", None),
    ]:
        alembic_runner.insert_into("action_logs", dict(
            id=action_id,
            action_id="dummy",
            mac_address="00:00:00:00:00:00",
            created=datetime(2026, 12, 1),
            status="0",
            download_url=download_url,
        ))

    for exec_id, filename, download_url in [
        ("local-log", "file.txt",
         "http://localhost:5000/local_storage_multipart/multipart/"
         "rdfm.actions/uuid-4"),
        ("azure-log", "file2.txt",
         "https://account.blob.core.windows.net/container/rdfm.actions/uuid-5"
         "?sv=2021-08-29&sig=dummy"),
        ("broken-log", "file3.txt", "https://example.com/no-key-here"),
    ]:
        alembic_runner.insert_into("generated_files", dict(
            exec_id=exec_id,
            filename=filename,
            download_url=download_url,
        ))

    alembic_runner.migrate_up_one()

    with alembic_engine.connect() as conn:
        keys = dict(conn.execute(text(
            "SELECT id, download_key FROM action_logs")).fetchall())
        generated = {(row[0], row[1]): row[2] for row in conn.execute(text(
            "SELECT exec_id, filename, download_key FROM generated_files"
        )).fetchall()}

    assert keys["local-log"] == "rdfm.actions/uuid-1"
    assert keys["s3-log"] == "rdfm.actions/uuid-2"
    assert keys["azure-log"] == "rdfm.actions/uuid-3"
    assert keys["broken-log"] is None

    assert generated[("local-log", "file.txt")] == "rdfm.actions/uuid-4"
    assert generated[("azure-log", "file2.txt")] == "rdfm.actions/uuid-5"
    assert ("broken-log", "file3.txt") not in generated

def test_smoke_migrate_on_db_with_coexisting_tables(db, request):
    """Perform a migration on a database with coexisting tables not managed by RDFM.

    This isn't a particularly clean setup that should be relied on, but the
    server should migrate successfully regardless of other tables that may exist
    in the db at that time.
    """
    db = request.getfixturevalue(db)

    engine = create_engine(db, echo=True)
    with Session(engine) as session:
        session.execute(text("""
            CREATE TABLE coexistent_table (
                identifier INTEGER NOT NULL,
                foo INTEGER NOT NULL,
                PRIMARY KEY (identifier)
            )
            """))
        session.commit()

    engine = database.db.create(db)
