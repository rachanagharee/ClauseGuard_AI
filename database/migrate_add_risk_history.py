"""Safely create the risk finding history table in the SQLite database."""

import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parent / "clauseguard.db"

EXPECTED_COLUMNS = (
    ("id", "INTEGER", 1, None, 1),
    ("risk_id", "INTEGER", 1, None, 0),
    ("previous_status", "VARCHAR", 1, None, 0),
    ("new_status", "VARCHAR", 1, None, 0),
    ("previous_suggested_action", "TEXT", 0, None, 0),
    ("new_suggested_action", "TEXT", 0, None, 0),
    ("actor_id", "VARCHAR", 1, None, 0),
    ("changed_at", "DATETIME", 1, None, 0),
)

EXPECTED_FOREIGN_KEYS = {
    ("risk_id", "risk_findings", "id", "NO ACTION", "RESTRICT"),
}
EXPECTED_CHECKS = (
    "constraintck_risk_finding_history_previous_statuscheck"
    "(previous_statusin('open','accepted','resolved'))",
    "constraintck_risk_finding_history_new_statuscheck"
    "(new_statusin('open','accepted','resolved'))",
)
INDEX_NAME = "ix_risk_finding_history_risk_id"

CREATE_RISK_FINDING_HISTORY_SQL = """
CREATE TABLE risk_finding_history (
    id INTEGER NOT NULL PRIMARY KEY,
    risk_id INTEGER NOT NULL,
    previous_status VARCHAR NOT NULL,
    new_status VARCHAR NOT NULL,
    previous_suggested_action TEXT,
    new_suggested_action TEXT,
    actor_id VARCHAR NOT NULL,
    changed_at DATETIME NOT NULL,
    CONSTRAINT ck_risk_finding_history_previous_status
        CHECK (previous_status IN ('Open', 'Accepted', 'Resolved')),
    CONSTRAINT ck_risk_finding_history_new_status
        CHECK (new_status IN ('Open', 'Accepted', 'Resolved')),
    FOREIGN KEY (risk_id) REFERENCES risk_findings (id) ON DELETE RESTRICT
)
"""


def _get_schema_mismatches(cursor):
    """Return descriptions of differences from the history model schema."""
    mismatches = []

    cursor.execute("PRAGMA table_info(risk_finding_history)")
    actual_columns = tuple(
        (row[1], row[2].upper(), row[3], row[4], row[5])
        for row in cursor.fetchall()
    )
    if actual_columns != EXPECTED_COLUMNS:
        mismatches.append(
            "columns, types, nullability, defaults, or primary key differ"
        )

    cursor.execute("PRAGMA foreign_key_list(risk_finding_history)")
    actual_foreign_keys = {
        (
            row[3],
            row[2],
            row[4],
            row[5].upper(),
            row[6].upper(),
        )
        for row in cursor.fetchall()
    }
    if actual_foreign_keys != EXPECTED_FOREIGN_KEYS:
        mismatches.append("foreign key or delete action differs")

    cursor.execute("PRAGMA index_list(risk_finding_history)")
    actual_indexes = {row[1] for row in cursor.fetchall()}
    if actual_indexes != {INDEX_NAME}:
        mismatches.append("risk ID index differs")

    cursor.execute(
        "SELECT sql FROM sqlite_master "
        "WHERE type = 'table' AND name = ?",
        ("risk_finding_history",),
    )
    table_row = cursor.fetchone()
    if table_row is None or table_row[0] is None:
        mismatches.append("table definition could not be inspected")
    else:
        normalized_sql = (
            "".join(table_row[0].lower().split())
            .replace('"', "")
            .replace("`", "")
            .replace("[", "")
            .replace("]", "")
        )
        if any(check not in normalized_sql for check in EXPECTED_CHECKS):
            mismatches.append("one or more status constraints differ")
        if normalized_sql.count("check(") != len(EXPECTED_CHECKS):
            mismatches.append("the number of check constraints differs")

    return mismatches


def migrate_add_risk_history(database_path=DATABASE_PATH):
    """Create risk_finding_history if missing, or verify its schema."""
    database_path = Path(database_path)

    if not database_path.is_file():
        print("Error: Database file not found: {}".format(database_path))
        return False

    connection = None

    try:
        connection = sqlite3.connect(str(database_path))
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.cursor()

        cursor.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = ?",
            ("risk_findings",),
        )
        if cursor.fetchone() is None:
            connection.rollback()
            print("Error: Required table 'risk_findings' was not found.")
            return False

        cursor.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = ?",
            ("risk_finding_history",),
        )
        if cursor.fetchone() is None:
            cursor.execute(CREATE_RISK_FINDING_HISTORY_SQL)
            cursor.execute(
                "CREATE INDEX {} ON risk_finding_history (risk_id)".format(
                    INDEX_NAME
                )
            )

        mismatches = _get_schema_mismatches(cursor)
        if mismatches:
            connection.rollback()
            print(
                "Error: The 'risk_finding_history' table does not match its "
                "expected schema: {}.".format("; ".join(mismatches))
            )
            return False

        connection.commit()
        print(
            "The 'risk_finding_history' table is present and matches its "
            "expected schema."
        )
        return True

    except sqlite3.Error as error:
        if connection is not None:
            connection.rollback()
        print(
            "Error while creating the 'risk_finding_history' table: "
            "{}".format(error)
        )
        return False

    finally:
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    if not migrate_add_risk_history():
        raise SystemExit(1)
