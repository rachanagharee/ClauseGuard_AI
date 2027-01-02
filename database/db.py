"""Set up the SQLite database engine and SQLAlchemy session factory."""

from pathlib import Path

from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


# Keep the SQLite database file beside this module in the database directory.
DATABASE_PATH = Path(__file__).resolve().parent / "clauseguard.db"

# URL.create safely builds a database URL for the current operating system.
DATABASE_URL = URL.create("sqlite", database=str(DATABASE_PATH))

# SQLite normally restricts a connection to one thread. Disabling that check
# is suitable for a local application that may access the database by thread.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    """Enable SQLite foreign-key enforcement for every application connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


class Base(DeclarativeBase):
    """Base class that registers all SQLAlchemy model tables."""


# Use this factory to create a new database session when the application needs one.
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


def create_tables() -> None:
    """Create all tables declared by the database models if they are missing."""
    # Import the models so their table definitions are registered with Base.
    from . import models

    Base.metadata.create_all(bind=engine)
