from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app import db


@contextmanager
def temporary_test_sessions():
    with db.engine.connect() as connection, connection.begin() as transaction:
        try:
            schema = f"test_{uuid4().hex}"
            connection.execute(text(f"CREATE SCHEMA {schema}"))
            connection.execute(text(f"SET LOCAL search_path TO {schema}"))
            with patch.object(db, "engine", connection):
                db.init_db()

            # Operation commits release savepoints inside the test transaction.
            sessions = sessionmaker(bind=connection, join_transaction_mode="create_savepoint")
            yield sessions
        finally:
            transaction.rollback()
