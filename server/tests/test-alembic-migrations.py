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
