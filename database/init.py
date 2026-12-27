"""Command-line entry point for creating the local database tables."""

from .db import create_tables


if __name__ == "__main__":
    # Run this module with ``python -m database.init`` to create the tables.
    create_tables()
