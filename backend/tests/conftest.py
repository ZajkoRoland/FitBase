# FitBase - Pytest közös konfiguráció és teszt fixture-ök
# SQLite in-memory adatbázis beállítása

import os
import sys

# Backend gyökérkönyvtár hozzáadása az import útvonalakhoz
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Teszt környezeti változók garantálása
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_SECRET"] = "teszt-nagyon-hosszu-es-biztonsagos-titkos-kulcs-123456789"
os.environ["ENVIRONMENT"] = "test"

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# PostgreSQL ARRAY típus támogatása SQLite alatt (JSON-ként fordítva)
if not hasattr(SQLiteTypeCompiler, "visit_ARRAY"):
    SQLiteTypeCompiler.visit_ARRAY = lambda self, type_, **kw: "JSON"

# SQLite-hoz hiányzó PostgreSQL függvények (pl. char_length) regisztrálása
@event.listens_for(Engine, "connect")
def _set_sqlite_custom_functions(dbapi_connection, connection_record):
    if hasattr(dbapi_connection, "create_function"):
        dbapi_connection.create_function("char_length", 1, len)

from app.db import Base
import app.models
import app.models_catalog

# In-memory SQLite motor StaticPool-la
test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    #Létrehozza az összes táblát a tesztelés idejére
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db():
    #Izolált adatbázis-munkamenet minden teszthez
    connection = test_engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()
