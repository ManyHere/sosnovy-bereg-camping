import pytest

import app as camp_app
from db.init_db import get_connection, init_database


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test_camp.db")
    init_database(reset=True, db_path=path)
    return path


@pytest.fixture
def db_conn(db_path):
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def client(db_path):
    camp_app.app.config.update(TESTING=True, DATABASE=db_path)
    return camp_app.app.test_client()
