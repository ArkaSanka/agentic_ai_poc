import os

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models import Account, Entry, Transfer, User

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://simplebank:simplebank@localhost:5432/simplebank_test",
)


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DATABASE_URL)
    SQLModel.metadata.create_all(eng)
    yield eng


@pytest.fixture()
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture(autouse=True)
def _clean_tables(engine):
    yield
    with Session(engine) as s:
        for model in (Entry, Transfer, Account, User):
            s.exec(model.__table__.delete())
        s.commit()
