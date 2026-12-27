"""Safely add the nullable preamble column to the contracts table."""

import sqlite3
from pathlib import Path


# Locate the database file beside this script without creating a new one.
DATABASE_PATH = Path(__file__).resolve().parent / "clauseguard.db"


def migrate_add_preamble():
    """Add the preamble column if it is missing; return whether migration succeeded."""
    if not DATABASE_PATH.is_file():
        print("Error: Database file not found: {}".format(DATABASE_PATH))
        return False

    connection = None

    try:
        # Connect only after confirming the database file already exists.
        connection = sqlite3.connect(str(DATABASE_PATH))
        cursor = connection.cursor()

        # Stop if the expected table is missing instead of altering another table.
        cursor.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = ?",
            ("contracts",),
        )
        if cursor.fetchone() is None:
            print("Error: The 'contracts' table was not found in the database.")
            return False

        # Read the current column names so the migration can safely be repeated.
        cursor.execute("PRAGMA table_info(contracts)")
        column_names = {row[1] for row in cursor.fetchall()}

        if "preamble" in column_names:
            print("The 'preamble' column already exists; no migration is needed.")
            return True

        cursor.execute("ALTER TABLE contracts ADD COLUMN preamble TEXT")
        connection.commit()
        print("Successfully added the 'preamble' column to the 'contracts' table.")
        return True

    except sqlite3.Error as error:
        print("Error while adding the 'preamble' column: {}".format(error))
        return False

    finally:
        # Always attempt to close the connection, including on early returns.
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    if not migrate_add_preamble():
        raise SystemExit(1)
