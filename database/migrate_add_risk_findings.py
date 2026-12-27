"""Safely create the risk_findings table in the existing SQLite database."""

import sqlite3
from pathlib import Path


# Locate the existing database file beside this script.
DATABASE_PATH = Path(__file__).resolve().parent / "clauseguard.db"

# SQLite types, nullability, server defaults, and primary-key flags for the model.
# The status and created_at defaults in RiskFinding are Python-side SQLAlchemy
# defaults, so they are applied by the ORM and are not SQLite column defaults.
EXPECTED_COLUMNS = (
    ("id", "INTEGER", 1, None, 1),
    ("contract_id", "INTEGER", 1, None, 0),
    ("clause_id", "INTEGER", 0, None, 0),
    ("risk_category", "VARCHAR", 1, None, 0),
    ("severity", "VARCHAR", 1, None, 0),
    ("risk_title", "VARCHAR", 1, None, 0),
    ("risk_description", "TEXT", 1, None, 0),
    ("evidence", "TEXT", 0, None, 0),
    ("reason", "TEXT", 1, None, 0),
    ("suggested_action", "TEXT", 0, None, 0),
    ("confidence", "FLOAT", 0, None, 0),
    ("status", "VARCHAR", 1, None, 0),
    ("created_at", "DATETIME", 1, None, 0),
)

EXPECTED_FOREIGN_KEYS = {
    ("contract_id", "contracts", "id", "NO ACTION", "NO ACTION"),
    ("clause_id", "clauses", "id", "NO ACTION", "NO ACTION"),
}

EXPECTED_CHECKS = (
    "constraintck_risk_finding_severitycheck"
    "(severityin('low','medium','high','critical'))",
    "constraintck_risk_finding_statuscheck"
    "(statusin('open','accepted','resolved'))",
    "constraintck_risk_finding_confidencecheck"
    "(confidenceisnullorconfidencebetween0.0and1.0)",
)

CREATE_RISK_FINDINGS_SQL = """
CREATE TABLE risk_findings (
    id INTEGER NOT NULL PRIMARY KEY,
    contract_id INTEGER NOT NULL,
    clause_id INTEGER,
    risk_category VARCHAR NOT NULL,
    severity VARCHAR NOT NULL,
    risk_title VARCHAR NOT NULL,
    risk_description TEXT NOT NULL,
    evidence TEXT,
    reason TEXT NOT NULL,
    suggested_action TEXT,
    confidence FLOAT,
    status VARCHAR NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT ck_risk_finding_severity
        CHECK (severity IN ('Low', 'Medium', 'High', 'Critical')),
    CONSTRAINT ck_risk_finding_status
        CHECK (status IN ('Open', 'Accepted', 'Resolved')),
    CONSTRAINT ck_risk_finding_confidence
        CHECK (confidence IS NULL OR confidence BETWEEN 0.0 AND 1.0),
    FOREIGN KEY (contract_id) REFERENCES contracts (id),
    FOREIGN KEY (clause_id) REFERENCES clauses (id)
)
"""


def _get_schema_mismatches(cursor):
    """Return descriptions of differences from the RiskFinding model schema."""
    mismatches = []

    cursor.execute("PRAGMA table_info(risk_findings)")
    actual_columns = tuple(
        (
            row[1],
            row[2].upper(),
            row[3],
            row[4],
            row[5],
        )
        for row in cursor.fetchall()
    )
    if actual_columns != EXPECTED_COLUMNS:
        mismatches.append(
            "columns, types, nullability, defaults, or primary key differ"
        )

    cursor.execute("PRAGMA foreign_key_list(risk_findings)")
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
        mismatches.append("foreign keys or delete/update actions differ")

    # The model does not define indexes or unique constraints for this table.
    cursor.execute("PRAGMA index_list(risk_findings)")
    if cursor.fetchall():
        mismatches.append("unexpected indexes or unique constraints are present")

    cursor.execute(
        "SELECT sql FROM sqlite_master "
        "WHERE type = 'table' AND name = ?",
        ("risk_findings",),
    )
    table_row = cursor.fetchone()
    if table_row is None or table_row[0] is None:
        mismatches.append("table definition could not be inspected")
    else:
        # Ignore whitespace and identifier quotes when checking named constraints.
        normalized_sql = (
            "".join(table_row[0].lower().split())
            .replace('"', "")
            .replace("`", "")
            .replace("[", "")
            .replace("]", "")
        )
        if any(check not in normalized_sql for check in EXPECTED_CHECKS):
            mismatches.append("one or more named check constraints differ")
        if normalized_sql.count("check(") != len(EXPECTED_CHECKS):
            mismatches.append("the number of check constraints differs")

    return mismatches


def migrate_add_risk_findings(database_path=DATABASE_PATH):
    """Create risk_findings if missing, or verify its schema if it exists."""
    database_path = Path(database_path)

    if not database_path.is_file():
        print("Error: Database file not found: {}".format(database_path))
        return False

    connection = None

    try:
        # Connect only after confirming the database file already exists.
        connection = sqlite3.connect(str(database_path))

        # Enable foreign-key checking for this migration connection.
        connection.execute("PRAGMA foreign_keys = ON")

        # Lock for writing so another process cannot change the schema mid-migration.
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.cursor()

        # Both referenced tables must exist before the new table can be created.
        for table_name in ("contracts", "clauses"):
            cursor.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name = ?",
                (table_name,),
            )
            if cursor.fetchone() is None:
                connection.rollback()
                print(
                    "Error: Required table {!r} was not found in the database."
                    .format(table_name)
                )
                return False

        # The current model expects contracts.preamble to exist already.
        cursor.execute("PRAGMA table_info(contracts)")
        contract_columns = {row[1] for row in cursor.fetchall()}
        if "preamble" not in contract_columns:
            connection.rollback()
            print(
                "Error: The 'contracts.preamble' column is missing. "
                "Run the preamble migration first."
            )
            return False

        cursor.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = ?",
            ("risk_findings",),
        )
        if cursor.fetchone() is not None:
            mismatches = _get_schema_mismatches(cursor)
            if mismatches:
                connection.rollback()
                print(
                    "Error: The existing 'risk_findings' table does not match "
                    "the RiskFinding model: {}.".format("; ".join(mismatches))
                )
                return False

            connection.commit()
            print(
                "The 'risk_findings' table already exists and matches the "
                "RiskFinding model; no migration is needed."
            )
            return True

        # Create only the new table; existing contracts and clauses are untouched.
        cursor.execute(CREATE_RISK_FINDINGS_SQL)

        mismatches = _get_schema_mismatches(cursor)
        if mismatches:
            raise sqlite3.DatabaseError(
                "New table schema verification failed: {}.".format(
                    "; ".join(mismatches)
                )
            )

        connection.commit()
        print("Successfully created the 'risk_findings' table.")
        return True

    except sqlite3.Error as error:
        if connection is not None:
            connection.rollback()
        print("Error while creating the 'risk_findings' table: {}".format(error))
        return False

    finally:
        # Always attempt to close the connection, including on early returns.
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    if not migrate_add_risk_findings():
        raise SystemExit(1)
