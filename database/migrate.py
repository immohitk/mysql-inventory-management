"""Run SQL migrations against isolated test databases only."""

import argparse
import os
import re
import subprocess
import tempfile
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = ROOT / "database" / "migrations"

MYSQL = Path(
    os.environ.get(
        "MYSQL_CLIENT",
        r"C:\Program Files\MySQL\MySQL Server 9.7\bin\mysql.exe",
    )
)

def run_mysql(database, sql=None, file=None):
    """Run SQL against the explicitly selected test database."""
    if not isinstance(database, str) or not re.fullmatch(
        r"inventory_migration_[A-Za-z0-9_]+", database
    ):
        raise ValueError(
            "Use an isolated inventory_migration_<test_name> database."
        )
    username = os.environ.get("INVENTORY_TEST_DB_USER", "").strip()
    if username.casefold() in {"root", "admin", "administrator"}:
        raise RuntimeError(
            "Refusing a known administrative database account."
        )
    password = os.environ.get("INVENTORY_TEST_DB_PASSWORD", "")
    host = os.environ.get("INVENTORY_TEST_DB_HOST", "localhost").strip()
    port = os.environ.get("INVENTORY_TEST_DB_PORT", "").strip()

    if (sql is None) == (file is None):
        raise ValueError("Provide exactly one of sql or file.")

    if not username or not password:
        raise RuntimeError(
            "Set INVENTORY_TEST_DB_USER and INVENTORY_TEST_DB_PASSWORD."
        )

    if not host:
        raise RuntimeError("INVENTORY_TEST_DB_HOST cannot be empty.")

    # Prevent option-file injection through environment values.
    def quote_option(value):
        if any(char in value for char in ("\r", "\n", "\x00")):
            raise RuntimeError(
                "MySQL connection settings cannot contain control characters."
            )
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

    option_lines = [
        "[client]",
        f"user={quote_option(username)}",
        f"password={quote_option(password)}",
        f"host={quote_option(host)}",
        "default-character-set=utf8mb4",
    ]

    if port:
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            raise RuntimeError("INVENTORY_TEST_DB_PORT must be a valid port.")
        option_lines.append(f"port={int(port)}")

    option_file = None

    try:
        # Create an empty file first; do not write the password until
        # Windows permissions have been restricted.
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".cnf",
            prefix="inventory-migration-",
            delete=False,
        ) as credentials:
            option_file = Path(credentials.name)

        # Protect the credential file using the current Windows identity.
        identity_result = subprocess.run(
            ["whoami"],
            text=True,
            capture_output=True,
            check=False,
        )
        if identity_result.returncode != 0:
            raise RuntimeError("Could not determine the Windows account.")

        identity = identity_result.stdout.strip()
        if not identity:
            raise RuntimeError("Windows returned an empty account identity.")

        acl_result = subprocess.run(
            [
                "icacls",
                str(option_file),
                "/inheritance:r",
                "/grant:r",
                f"{identity}:(F)",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if acl_result.returncode != 0:
            raise RuntimeError(
                "Could not restrict temporary credentials-file permissions: "
                + acl_result.stderr.strip()
            )

        # Only write the password after the ACL command succeeds.
        option_file.write_text(
            "\n".join(option_lines) + "\n",
            encoding="utf-8",
        )

        command = [
            str(MYSQL),
            f"--defaults-extra-file={option_file}",
            "--no-login-paths",
            "--default-character-set=utf8mb4",
            "--database",
            database,
            "--batch",
            "--skip-column-names",
        ]

        if file is not None:
            with file.open("r", encoding="utf-8") as sql_file:
                return subprocess.run(
                    command,
                    stdin=sql_file,
                    text=True,
                    capture_output=True,
                    check=False,
                )

        command.extend(["--execute", sql])

        return subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
        )
    finally:
        if option_file is not None:
            try:
                option_file.unlink(missing_ok=True)
            except OSError as exc:
                warnings.warn(
                    "Could not remove the temporary MySQL credentials file "
                    f"{option_file}. It may contain database credentials; "
                    f"delete it manually. Reason: {exc}",
                    RuntimeWarning,
                    stacklevel=2,
                )


def check_unit_conversion_preflight(database):
    """Reject unsafe data or partial migration 005 state before DDL."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM unit_conversions uc
             LEFT JOIN units uf ON uf.id = uc.from_unit_id
             LEFT JOIN units ut ON ut.id = uc.to_unit_id
             WHERE uf.id IS NULL
                OR ut.id IS NULL
                OR uf.unit_type <> ut.unit_type
            ) AS invalid_rows,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'unit_conversions'
               AND COLUMN_NAME IN ('from_unit_type', 'to_unit_type')
            ) AS dimension_columns,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'units'
               AND INDEX_NAME = 'uq_units_id_type'
            ) AS composite_index_parts,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA = DATABASE()
               AND TABLE_NAME = 'unit_conversions'
               AND CONSTRAINT_NAME = 'chk_unit_conversion_types_match'
            ) AS check_constraints,
            (SELECT COUNT(*)
             FROM (
                 SELECT k.CONSTRAINT_NAME
                 FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS k
                 JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS AS r
                   ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
                  AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                  AND r.TABLE_NAME = k.TABLE_NAME
                 WHERE k.CONSTRAINT_SCHEMA = DATABASE()
                   AND k.TABLE_NAME = 'unit_conversions'
                   AND k.REFERENCED_TABLE_NAME = 'units'
                   AND r.DELETE_RULE = 'RESTRICT'
                   AND r.UPDATE_RULE = 'CASCADE'
                 GROUP BY k.CONSTRAINT_NAME
                 HAVING (
                     k.CONSTRAINT_NAME = 'fk_unit_conversions_from'
                     AND COUNT(*) = 1
                     AND SUM(CASE
                         WHEN k.COLUMN_NAME = 'from_unit_id'
                          AND k.ORDINAL_POSITION = 1
                          AND k.REFERENCED_COLUMN_NAME = 'id'
                         THEN 1 ELSE 0 END) = 1
                 ) OR (
                     k.CONSTRAINT_NAME = 'fk_unit_conversions_to'
                     AND COUNT(*) = 1
                     AND SUM(CASE
                         WHEN k.COLUMN_NAME = 'to_unit_id'
                          AND k.ORDINAL_POSITION = 1
                          AND k.REFERENCED_COLUMN_NAME = 'id'
                         THEN 1 ELSE 0 END) = 1
                 )
             ) AS expected_legacy_foreign_keys
            ) AS valid_legacy_foreign_keys
    """
    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 005 preflight inspection failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 5:
        raise RuntimeError(
            "Migration 005 preflight returned an unexpected result."
        )

    (
        invalid_rows,
        dimension_columns,
        composite_index_parts,
        check_constraints,
        valid_legacy_foreign_keys,
    ) = map(int, values)

    if invalid_rows:
        raise RuntimeError(
            f"Migration 005 preflight found {invalid_rows} invalid "
            "unit conversion row(s). No migration was started."
        )

    if (
        dimension_columns
        or composite_index_parts
        or check_constraints
        or valid_legacy_foreign_keys != 2
    ):
        raise RuntimeError(
            "Migration 005 schema objects already exist or the legacy foreign-key "
            "state is unexpected. Expected both legacy single-column foreign keys "
            "and no migration-005 schema objects. Inspect the database before retrying."
        )

def validate_unit_conversion_migration(database):
    """Verify migration 005's required schema and data integrity."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM (
                    SELECT INDEX_NAME
                    FROM INFORMATION_SCHEMA.STATISTICS
                    WHERE TABLE_SCHEMA = DATABASE()
                      AND TABLE_NAME = 'units'
                      AND INDEX_NAME = 'uq_units_id_type'
                      AND NON_UNIQUE = 0
                    GROUP BY INDEX_NAME
                    HAVING COUNT(*) = 2
                       AND SUM(CASE WHEN SEQ_IN_INDEX = 1
                                    AND COLUMN_NAME = 'id'
                                    THEN 1 ELSE 0 END) = 1
                       AND SUM(CASE WHEN SEQ_IN_INDEX = 2
                                    AND COLUMN_NAME = 'unit_type'
                                    THEN 1 ELSE 0 END) = 1
                ) AS exact_index
            ) AS valid_index,
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'unit_conversions'
                  AND COLUMN_NAME IN ('from_unit_type', 'to_unit_type')
                  AND IS_NULLABLE = 'NO'
                  AND DATA_TYPE = 'varchar'
                  AND CHARACTER_MAXIMUM_LENGTH = 30
            ) AS valid_dimension_columns,
            (
                SELECT COUNT(*)
                FROM (
                    SELECT k.CONSTRAINT_NAME
                    FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE k
                    JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS r
                      ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
                     AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                     AND r.TABLE_NAME = k.TABLE_NAME
                    WHERE k.CONSTRAINT_SCHEMA = DATABASE()
                      AND k.TABLE_NAME = 'unit_conversions'
                      AND k.REFERENCED_TABLE_NAME = 'units'
                      AND r.UPDATE_RULE = 'RESTRICT'
                      AND r.DELETE_RULE = 'RESTRICT'
                    GROUP BY k.CONSTRAINT_NAME
                    HAVING
                        (
                            k.CONSTRAINT_NAME = 'fk_unit_conversions_from_dimension'
                            AND COUNT(*) = 2
                            AND SUM(CASE WHEN k.ORDINAL_POSITION = 1
                                          AND k.COLUMN_NAME = 'from_unit_id'
                                          AND k.REFERENCED_COLUMN_NAME = 'id'
                                         THEN 1 ELSE 0 END) = 1
                            AND SUM(CASE WHEN k.ORDINAL_POSITION = 2
                                          AND k.COLUMN_NAME = 'from_unit_type'
                                          AND k.REFERENCED_COLUMN_NAME = 'unit_type'
                                         THEN 1 ELSE 0 END) = 1
                        )
                        OR
                        (
                            k.CONSTRAINT_NAME = 'fk_unit_conversions_to_dimension'
                            AND COUNT(*) = 2
                            AND SUM(CASE WHEN k.ORDINAL_POSITION = 1
                                          AND k.COLUMN_NAME = 'to_unit_id'
                                          AND k.REFERENCED_COLUMN_NAME = 'id'
                                         THEN 1 ELSE 0 END) = 1
                            AND SUM(CASE WHEN k.ORDINAL_POSITION = 2
                                          AND k.COLUMN_NAME = 'to_unit_type'
                                          AND k.REFERENCED_COLUMN_NAME = 'unit_type'
                                         THEN 1 ELSE 0 END) = 1
                        )
                ) AS exact_foreign_keys
            ) AS valid_foreign_keys,
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'unit_conversions'
                  AND CONSTRAINT_NAME = 'chk_unit_conversion_types_match'
                  AND CONSTRAINT_TYPE = 'CHECK'
            ) AS check_constraint_exists,
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.CHECK_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND CONSTRAINT_NAME = 'chk_unit_conversion_types_match'
                  AND LOWER(
                      REPLACE(
                          REPLACE(
                              REPLACE(CHECK_CLAUSE, '`', ''),
                              ' ', ''
                          ),
                          '(', ''
                      )
                  ) LIKE '%from_unit_type=to_unit_type%'
            ) AS valid_check_expression,
            (
                SELECT COUNT(*)
                FROM unit_conversions uc
                LEFT JOIN units uf ON uf.id = uc.from_unit_id
                LEFT JOIN units ut ON ut.id = uc.to_unit_id
                WHERE uf.id IS NULL
                   OR ut.id IS NULL
                   OR uc.from_unit_type IS NULL
                   OR uc.to_unit_type IS NULL
                   OR uc.from_unit_type <> uf.unit_type
                   OR uc.to_unit_type <> ut.unit_type
                   OR uc.from_unit_type <> uc.to_unit_type
            ) AS invalid_rows
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 005 post-migration validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 6:
        raise RuntimeError(
            "Migration 005 validation returned an unexpected result."
        )

    (
        valid_index,
        valid_dimension_columns,
        valid_foreign_keys,
        check_constraint_exists,
        valid_check_expression,
        invalid_rows,
    ) = map(int, values)

    if (
        valid_index != 1
        or valid_dimension_columns != 2
        or valid_foreign_keys != 2
        or check_constraint_exists != 1
        or valid_check_expression != 1
    ):
        raise RuntimeError(
            "Migration 005 schema validation failed. "
            "Inspect the test database; migration history was not updated."
        )

    if invalid_rows:
        raise RuntimeError(
            f"Migration 005 validation found {invalid_rows} invalid "
            "unit conversion row(s). Migration history was not updated."
        )


def check_nested_package_migration_preflight(database):
    """Reject existing migration-007 objects before applying its DDL."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'package_contents'
                  AND COLUMN_NAME = 'nested_package_specification_id'
            ) AS nested_columns,

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'package_contents'
                  AND CONSTRAINT_NAME =
                      'fk_package_contents_nested_specification'
                  AND CONSTRAINT_TYPE = 'FOREIGN KEY'
            ) AS nested_foreign_keys,

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.STATISTICS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'package_contents'
                  AND INDEX_NAME =
                      'idx_package_contents_nested_specification'
            ) AS nested_indexes
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 007 preflight inspection failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 3:
        raise RuntimeError(
            "Migration 007 preflight returned an unexpected result."
        )

    nested_columns, nested_foreign_keys, nested_indexes = map(int, values)

    if nested_columns or nested_foreign_keys or nested_indexes:
        raise RuntimeError(
            "Migration 007 schema objects already exist. "
            "Expected no migration-007 objects before DDL. "
            "Inspect the database manually before retrying."
        )


def validate_nested_package_migration(database):
    """Verify migration 007's nested package schema definitions."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'package_contents'
                  AND COLUMN_NAME = 'nested_package_specification_id'
                  AND DATA_TYPE = 'int'
                  AND COLUMN_TYPE = 'int unsigned'
                  AND IS_NULLABLE = 'YES'
            ) AS valid_column,

            (
                SELECT COUNT(*)
                FROM (
                    SELECT k.CONSTRAINT_NAME
                    FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE k
                    JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS r
                      ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
                     AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                     AND r.TABLE_NAME = k.TABLE_NAME
                    WHERE k.CONSTRAINT_SCHEMA = DATABASE()
                      AND k.TABLE_NAME = 'package_contents'
                      AND k.CONSTRAINT_NAME =
                          'fk_package_contents_nested_specification'
                      AND k.COLUMN_NAME =
                          'nested_package_specification_id'
                      AND k.ORDINAL_POSITION = 1
                      AND k.REFERENCED_TABLE_NAME = 'package_specifications'
                      AND k.REFERENCED_TABLE_SCHEMA = DATABASE()
                      AND k.REFERENCED_COLUMN_NAME = 'id'
                      AND r.UPDATE_RULE = 'CASCADE'
                      AND r.DELETE_RULE = 'RESTRICT'
                    GROUP BY k.CONSTRAINT_NAME
                    HAVING COUNT(*) = 1
                ) AS exact_fk
            ) AS valid_foreign_key,

            (
                SELECT COUNT(*)
                FROM (
                    SELECT INDEX_NAME
                    FROM INFORMATION_SCHEMA.STATISTICS
                    WHERE TABLE_SCHEMA = DATABASE()
                      AND TABLE_NAME = 'package_contents'
                      AND INDEX_NAME =
                          'idx_package_contents_nested_specification'
                      AND NON_UNIQUE = 1
                    GROUP BY INDEX_NAME
                    HAVING COUNT(*) = 1
                       AND SUM(
                           CASE
                               WHEN SEQ_IN_INDEX = 1
                                AND COLUMN_NAME =
                                    'nested_package_specification_id'
                               THEN 1 ELSE 0
                           END
                       ) = 1
                ) AS exact_index
            ) AS valid_index
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 007 post-migration validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 3:
        raise RuntimeError(
            "Migration 007 validation returned an unexpected result."
        )

    valid_column, valid_foreign_key, valid_index = map(int, values)

    if (
        valid_column != 1
        or valid_foreign_key != 1
        or valid_index != 1
    ):
        raise RuntimeError(
            "Migration 007 schema validation failed. "
            "Inspect the test database; migration history was not updated."
        )


def check_product_inventory_unit_preflight(database):
    """Require the exact legacy product columns before migration 008 DDL."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND COLUMN_NAME = 'inventory_unit_id'
            ) AS inventory_unit_column,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND COLUMN_NAME = 'quantity'
               AND DATA_TYPE = 'int'
               AND COLUMN_TYPE = 'int unsigned'
               AND IS_NULLABLE = 'NO'
               AND COLUMN_DEFAULT = '0'
            ) AS legacy_quantity,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND COLUMN_NAME = 'reorder_level'
               AND DATA_TYPE = 'int'
               AND COLUMN_TYPE = 'int unsigned'
               AND IS_NULLABLE = 'NO'
               AND COLUMN_DEFAULT = '0'
            ) AS legacy_reorder_level,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND CONSTRAINT_NAME = 'fk_products_inventory_unit'
               AND CONSTRAINT_TYPE = 'FOREIGN KEY'
            ) AS inventory_unit_foreign_key,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND INDEX_NAME = 'idx_products_inventory_unit_id'
            ) AS inventory_unit_index
    """

    result = run_mysql(database, sql)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 008 preflight inspection failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 5:
        raise RuntimeError(
            "Migration 008 preflight returned an unexpected result."
        )

    unit_column, quantity, reorder_level, foreign_key, index = map(int, values)
    if (unit_column, quantity, reorder_level, foreign_key, index) != (0, 1, 1, 0, 0):
        raise RuntimeError(
            "Migration 008 preflight found an unexpected or partial products "
            "schema. Expected no inventory-unit column/FK/index and the exact "
            "legacy integer quantity columns. Inspect manually before retrying."
        )


def validate_product_inventory_unit_migration(database):
    """Verify migration 008 columns, FK and index before recording history."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND COLUMN_NAME = 'inventory_unit_id'
               AND DATA_TYPE = 'int'
               AND COLUMN_TYPE = 'int unsigned'
               AND IS_NULLABLE = 'YES'
            ) AS valid_inventory_unit_column,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND COLUMN_NAME = 'quantity'
               AND DATA_TYPE = 'decimal'
               AND COLUMN_TYPE = 'decimal(14,4) unsigned'
               AND NUMERIC_PRECISION = 14
               AND NUMERIC_SCALE = 4
               AND IS_NULLABLE = 'NO'
               AND COLUMN_DEFAULT = '0.0000'
            ) AS valid_quantity,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'products'
               AND COLUMN_NAME = 'reorder_level'
               AND DATA_TYPE = 'decimal'
               AND COLUMN_TYPE = 'decimal(14,4) unsigned'
               AND NUMERIC_PRECISION = 14
               AND NUMERIC_SCALE = 4
               AND IS_NULLABLE = 'NO'
               AND COLUMN_DEFAULT = '0.0000'
            ) AS valid_reorder_level,
            (SELECT COUNT(*)
             FROM (
                 SELECT k.CONSTRAINT_NAME
                 FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE k
                 JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS r
                   ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
                  AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                  AND r.TABLE_NAME = k.TABLE_NAME
                 WHERE k.CONSTRAINT_SCHEMA = DATABASE()
                   AND k.TABLE_NAME = 'products'
                   AND k.CONSTRAINT_NAME = 'fk_products_inventory_unit'
                   AND k.COLUMN_NAME = 'inventory_unit_id'
                   AND k.ORDINAL_POSITION = 1
                   AND k.REFERENCED_TABLE_SCHEMA = DATABASE()
                   AND k.REFERENCED_TABLE_NAME = 'units'
                   AND k.REFERENCED_COLUMN_NAME = 'id'
                   AND r.UPDATE_RULE = 'CASCADE'
                   AND r.DELETE_RULE = 'RESTRICT'
                 GROUP BY k.CONSTRAINT_NAME
                 HAVING COUNT(*) = 1
             ) AS exact_fk
            ) AS valid_foreign_key,
            (SELECT COUNT(*)
             FROM (
                 SELECT INDEX_NAME
                 FROM INFORMATION_SCHEMA.STATISTICS
                 WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME = 'products'
                   AND INDEX_NAME = 'idx_products_inventory_unit_id'
                   AND NON_UNIQUE = 1
                 GROUP BY INDEX_NAME
                 HAVING COUNT(*) = 1
                    AND SUM(
                        CASE
                            WHEN SEQ_IN_INDEX = 1
                             AND COLUMN_NAME = 'inventory_unit_id'
                            THEN 1 ELSE 0
                        END
                    ) = 1
             ) AS exact_index
            ) AS valid_index
    """

    result = run_mysql(database, sql)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 008 post-migration validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 5:
        raise RuntimeError(
            "Migration 008 validation returned an unexpected result."
        )

    if tuple(map(int, values)) != (1, 1, 1, 1, 1):
        raise RuntimeError(
            "Migration 008 schema validation failed. Migration history was "
            "not updated; inspect the database manually."
        )

def main():
    parser = argparse.ArgumentParser(
        description="Apply migrations to an isolated test database."
    )
    parser.add_argument("--database", required=True)
    args = parser.parse_args()

    database = args.database.strip()

    expected_database = os.environ.get(
        "INVENTORY_TEST_DATABASE", ""
    ).strip()
    confirmed_database = os.environ.get(
        "INVENTORY_TEST_DATABASE_CONFIRM", ""
    ).strip()
    disposable_database = os.environ.get(
        "INVENTORY_TEST_DATABASE_DISPOSABLE", ""
    ).strip()

    if not (
        expected_database == database
        and confirmed_database == database
        and disposable_database == database
    ):
        parser.error(
            "Database must exactly match INVENTORY_TEST_DATABASE, "
            "INVENTORY_TEST_DATABASE_CONFIRM, and "
            "INVENTORY_TEST_DATABASE_DISPOSABLE."
        )

    if not re.fullmatch(
        r"inventory_migration_[A-Za-z0-9_]+",
        database,
    ):
        parser.error(
            "Database must match inventory_migration_<test_name>."
        )

    if database.lower() == "inventory_db":
        parser.error(
            "Refusing to run migrations against the original inventory_db."
        )

    username = os.environ.get("INVENTORY_TEST_DB_USER", "").strip()
    password = os.environ.get("INVENTORY_TEST_DB_PASSWORD", "")

    if not username or not password:
        parser.error(
            "Set INVENTORY_TEST_DB_USER and INVENTORY_TEST_DB_PASSWORD "
            "for the dedicated integration-test account."
        )

    if username.casefold() in {"root", "admin", "administrator"}:
        parser.error("Refusing a known administrative database account.")

    if not MYSQL.is_file():
        parser.error(f"MySQL client not found: {MYSQL}")

    # Verify both the selected database and the authenticated MySQL account.
    result = run_mysql(database, "SELECT DATABASE(), CURRENT_USER()")

    if result.returncode != 0:
        parser.error(
            "Cannot connect to the selected test database:\n"
            + result.stderr.strip()
        )

    identity_parts = result.stdout.rstrip("\r\n").split("\t")
    if len(identity_parts) != 2:
        parser.error(
            "Connection check returned an unexpected database/account identity."
        )

    connected_database, connected_account = identity_parts
    expected_account = username + "@"

    if connected_database != database:
        parser.error(
            f"Connected to unexpected database {connected_database!r}; "
            f"expected {database!r}."
        )

    if not connected_account.startswith(expected_account):
        parser.error(
            f"Connected as unexpected MySQL account {connected_account!r}; "
            f"expected account username {username!r}."
        )


    # Inspect existing tables before making any database changes.
    inspection_sql = """
        SELECT TABLE_NAME
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
        ORDER BY TABLE_NAME
    """
    result = run_mysql(database, inspection_sql)

    if result.returncode != 0:
        parser.error(
            "Cannot inspect the selected test database schema:\n"
            + result.stderr.strip()
        )

    existing_tables = {
        table.strip()
        for table in result.stdout.splitlines()
        if table.strip()
    }

    base_tables = {
        "categories",
        "suppliers",
        "products",
        "purchases",
        "purchase_items",
        "sales",
        "sale_items",
    }

    if not base_tables.issubset(existing_tables):
        missing_tables = sorted(base_tables - existing_tables)
        parser.error(
            "Database is missing required base tables: "
            + ", ".join(missing_tables)
        )

    migrations = sorted(MIGRATIONS_DIR.glob("*.sql"))

    if not migrations:
        raise RuntimeError(
            f"No migration files found in {MIGRATIONS_DIR}"
        )

    migration_table_groups = {
        "001_create_base_procurement_tables.sql": {
            "units",
            "unit_conversions",
            "package_forms",
        },
        "002_create_package_and_supplier_tables.sql": {
            "package_specifications",
            "package_contents",
            "supplier_offers",
        },
        "003_create_legacy_product_mapping.sql": {
            "legacy_product_mapping",
        },
        "004_supplier_offer_evidence.sql": {
            "supplier_offer_reviews",
        },
        "005_unit_conversion_dimension_integrity.sql": set(),
        "006_create_product_brand_variant_catalogue.sql": {
            "brands",
            "product_brands",
            "product_variants",
        },
        "007_nested_package_specifications.sql": set(),
        "008_product_inventory_units.sql": set(),
        "009_purchase_commercial_snapshots.sql": {
            "purchase_item_offer_snapshots",
            "purchase_item_package_snapshots",
            "purchase_item_package_content_snapshots",
            "purchase_financial_components",
            "purchase_financial_component_allocations",
        },
    }

    migration_versions = {migration.name for migration in migrations}
    unmapped_migrations = migration_versions - set(migration_table_groups)

    if unmapped_migrations:
        parser.error(
            "Migration files have no expected-table mapping: "
            + ", ".join(sorted(unmapped_migrations))
        )

    for migration_name, expected_tables in migration_table_groups.items():
        present_tables = expected_tables & existing_tables

        if not present_tables or present_tables == expected_tables:
            continue

        # Migration 006 is recoverable only from the exact partial state
        # previously inspected: brands and product_brands exist, while
        # product_variants has not yet been created.
        recoverable_006_state = (
            migration_name == "006_create_product_brand_variant_catalogue.sql"
            and present_tables == {"brands", "product_brands"}
            and "product_variants" not in existing_tables
        )

        if recoverable_006_state:
            continue

        missing_tables = sorted(expected_tables - present_tables)
        parser.error(
            f"Partial migration state detected for {migration_name}; "
            "missing tables: "
            + ", ".join(missing_tables)
        )

    history_table_exists = "schema_migrations" in existing_tables

    if history_table_exists:
        columns_sql = """
            SELECT
                COLUMN_NAME,
                DATA_TYPE,
                CHARACTER_MAXIMUM_LENGTH,
                IS_NULLABLE,
                COLUMN_KEY,
                COLUMN_DEFAULT
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME = 'schema_migrations'
            ORDER BY ORDINAL_POSITION
        """
        result = run_mysql(database, columns_sql)

        if result.returncode != 0:
            parser.error(
                "Cannot inspect migration history columns:\n"
                + result.stderr.strip()
            )

        history_columns = {}

        for line in result.stdout.splitlines():
            parts = line.split("\t")

            if len(parts) != 6:
                parser.error(
                    "Migration history table has an invalid column definition."
                )

            (
                name,
                data_type,
                length,
                nullable,
                column_key,
                column_default,
            ) = parts

            history_columns[name.strip()] = {
                "data_type": data_type.strip().lower(),
                "length": length.strip(),
                "nullable": nullable.strip().upper(),
                "column_key": column_key.strip().upper(),
                "default": column_default.strip().lower(),
            }

        version_column = history_columns.get("version")
        applied_at_column = history_columns.get("applied_at")

        if version_column is None or applied_at_column is None:
            missing_columns = sorted(
                {"version", "applied_at"} - set(history_columns)
            )
            parser.error(
                "Migration history table is missing required columns: "
                + ", ".join(missing_columns)
            )

        if (
            version_column["data_type"] != "varchar"
            or version_column["length"] != "255"
            or version_column["nullable"] != "NO"
            or version_column["column_key"] != "PRI"
        ):
            parser.error(
                "Migration history column 'version' must be "
                "VARCHAR(255) NOT NULL PRIMARY KEY."
            )

        if (
            applied_at_column["data_type"] != "timestamp"
            or applied_at_column["nullable"] != "NO"
            or applied_at_column["default"].replace("()", "").strip()
            != "current_timestamp"
        ):
            parser.error(
                "Migration history column 'applied_at' must be "
                "TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP."
            )

        result = run_mysql(
            database,
            "SELECT version FROM schema_migrations ORDER BY version",
        )

        if result.returncode != 0:
            parser.error(
                "Cannot inspect existing migration history:\n"
                + result.stderr.strip()
            )

        recorded_versions = {
            version.strip()
            for version in result.stdout.splitlines()
            if version.strip()
        }

        unknown_versions = recorded_versions - migration_versions

        if unknown_versions:
            parser.error(
                "Unknown migration versions recorded: "
                + ", ".join(sorted(unknown_versions))
            )

        for version in recorded_versions:
            expected_tables = migration_table_groups.get(version)

            if expected_tables is None:
                parser.error(
                    f"Migration {version} has no expected-table mapping."
                )

            if not expected_tables.issubset(existing_tables):
                missing_tables = sorted(
                    expected_tables - existing_tables
                )
                parser.error(
                    f"Migration {version} is recorded, but tables are missing: "
                    + ", ".join(missing_tables)
                )
            if version == "007_nested_package_specifications.sql":
                try:
                    validate_nested_package_migration(database)
                except RuntimeError as exc:
                    parser.error(str(exc))
            elif version == "008_product_inventory_units.sql":
                try:
                    validate_product_inventory_unit_migration(database)
                except RuntimeError as exc:
                    parser.error(str(exc))

        for version, expected_tables in migration_table_groups.items():
            if (
                expected_tables
                and expected_tables.issubset(existing_tables)
                and version not in recorded_versions
            ):
                parser.error(
                    f"Migration tables exist without a history record for {version}. "
                    "Inspect the database manually before retrying."
                )
    else:
        migration_tables = set().union(*migration_table_groups.values())
        present_migration_tables = existing_tables & migration_tables

        if present_migration_tables:
            parser.error(
                "Migration-created tables exist but schema_migrations is missing. "
                "Inspect the database manually before retrying."
            )

    # Create the migration history table only after consistency checks pass.
    history_sql = """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version VARCHAR(255) PRIMARY KEY,
            applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """
    result = run_mysql(database, history_sql)

    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())

    for migration in migrations:
        version = migration.name
        safe_version = version.replace("'", "''")

        result = run_mysql(
            database,
            "SELECT COUNT(*) FROM schema_migrations "
            f"WHERE version = '{safe_version}'",
        )

        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())

        if result.stdout.strip() == "1":
            print(f"SKIP: {version} already recorded")
            continue

        if version == "005_unit_conversion_dimension_integrity.sql":
            check_unit_conversion_preflight(database)
        elif version == "007_nested_package_specifications.sql":
            check_nested_package_migration_preflight(database)
        elif version == "008_product_inventory_units.sql":
            check_product_inventory_unit_preflight(database)

        print(f"Applying: {version}")
        result = run_mysql(database, file=migration)

        if result.returncode != 0:
            print(result.stderr.strip())
            raise RuntimeError(
                f"{version} failed. MySQL may retain partial DDL. "
                "Inspect the test database before retrying."
            )

        if version == "005_unit_conversion_dimension_integrity.sql":
            validate_unit_conversion_migration(database)
        elif version == "007_nested_package_specifications.sql":
            validate_nested_package_migration(database)
        elif version == "008_product_inventory_units.sql":
            validate_product_inventory_unit_migration(database)

        # Record success only after the complete SQL file succeeds.
        result = run_mysql(
            database,
            "INSERT INTO schema_migrations (version) "
            f"VALUES ('{safe_version}')",
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"{version} executed but tracking failed. "
                "Inspect the database before retrying.\n"
                + result.stderr.strip()
            )

        print(f"SUCCESS: {version}")

    print("Migration run finished.")


if __name__ == "__main__":
    main()
