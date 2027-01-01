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

        return subprocess.run(
            command,
            input=sql,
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

def check_purchase_commercial_snapshot_preflight(database):
    """Reject existing or partial migration-009 schema objects."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLES
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME IN (
                   'purchase_item_offer_snapshots',
                   'purchase_item_package_snapshots',
                   'purchase_item_package_content_snapshots',
                   'purchase_financial_components',
                   'purchase_financial_component_allocations'
               )
            ) AS existing_tables,

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND (
                   (TABLE_NAME = 'purchases' AND COLUMN_NAME IN (
                       'supplier_name_snapshot',
                       'currency_code',
                       'purchase_workflow_type'
                   ))
                   OR
                   (TABLE_NAME = 'purchase_items' AND COLUMN_NAME IN (
                       'purchase_workflow_type',
                       'variant_id',
                       'supplier_offer_id',
                       'package_specification_id',
                       'ordered_package_count',
                       'invoice_line_amount',
                       'price_basis',
                       'product_sku_snapshot',
                       'product_name_snapshot',
                       'selected_package_snapshot_version',
                       'variant_name_snapshot',
                       'variant_sku_snapshot',
                       'variant_barcode_snapshot',
                       'variant_brand_id_snapshot',
                       'variant_brand_name_snapshot',
                       'variant_content_quantity_snapshot',
                       'variant_content_unit_id_snapshot',
                       'variant_content_unit_name_snapshot',
                       'variant_content_unit_code_snapshot',
                       'variant_content_unit_type_snapshot'
                   ))
               )
            ) AS existing_columns,

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA = DATABASE()
               AND CONSTRAINT_NAME IN (
                   'chk_purchases_workflow_type',
                   'chk_purchase_items_workflow_type',
                   'uq_purchase_offer_snapshot_item',
                   'fk_purchase_offer_snapshot_item',
                   'chk_purchase_offer_snapshot_price',
                   'chk_purchase_offer_snapshot_moq',
                   'uq_purchase_package_snapshot_version',
                   'uq_purchase_package_snapshot_owner',
                   'fk_purchase_package_snapshot_item',
                   'chk_purchase_package_snapshot_version',
                   'uq_package_content_snapshot_owner',
                   'uq_package_content_snapshot_sequence',
                   'fk_package_content_snapshot_package',
                   'fk_package_content_snapshot_parent',
                   'chk_package_content_snapshot_quantity',
                   'chk_package_content_snapshot_ordering',
                   'fk_purchase_item_selected_package_snapshot',
                   'uq_purchase_items_id_purchase',
                   'uq_purchase_financial_component_owner',
                   'uq_purchase_financial_header_sequence',
                   'uq_purchase_financial_line_sequence',
                   'fk_purchase_financial_component_purchase',
                   'fk_purchase_financial_component_item',
                   'chk_purchase_financial_component_level',
                   'chk_purchase_financial_component_sequence',
                   'chk_purchase_financial_component_type',
                   'chk_purchase_financial_component_method',
                   'chk_purchase_financial_component_rate',
                   'chk_purchase_financial_component_amount',
                   'chk_purchase_financial_component_taxable_basis',
                   'uq_purchase_component_allocation_line',
                   'fk_purchase_allocation_component',
                   'fk_purchase_allocation_item',
                   'chk_purchase_allocation_amount',
                   'chk_purchase_allocation_basis_amount'
               )
            ) AS existing_constraints
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 009 preflight inspection failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 3:
        raise RuntimeError(
            "Migration 009 preflight returned an unexpected result."
        )

    try:
        existing_tables, existing_columns, existing_constraints = map(
            int, values
        )
    except ValueError as exc:
        raise RuntimeError(
            "Migration 009 preflight returned invalid counts."
        ) from exc

    if existing_tables or existing_columns or existing_constraints:
        raise RuntimeError(
            "Migration 009 schema objects already exist. "
            "Expected no migration-009 objects before DDL. "
            "Inspect the database manually before retrying."
        )

def check_purchase_receipt_snapshot_preflight(database):
    """Reject existing or partial migration-010 schema objects."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLES
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_TYPE = 'BASE TABLE'
               AND TABLE_NAME IN (
                   'purchase_item_receipt_snapshots',
                   'purchase_item_delivery_discrepancy_snapshots',
                   'purchase_item_condition_classification_snapshots',
                   'purchase_item_condition_snapshots',
                   'purchase_item_content_snapshots',
                   'purchase_item_conversion_chains',
                   'purchase_item_conversion_snapshots'
               )) AS existing_tables,
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA = DATABASE()
               AND CONSTRAINT_NAME IN (
                   'uq_purchase_receipt_revision',
                   'uq_purchase_receipt_owner',
                   'uq_purchase_receipt_sequence_owner',
                   'uq_purchase_receipt_successor',
                   'uq_purchase_discrepancy_revision',
                   'uq_purchase_discrepancy_owner',
                   'uq_purchase_discrepancy_successor',
                   'uq_purchase_condition_classification_revision',
                   'uq_purchase_condition_classification_owner',
                   'uq_purchase_condition_classification_successor',
                   'uq_purchase_condition_snapshot_code',
                   'uq_purchase_condition_snapshot_owner',
                   'uq_purchase_content_revision',
                   'uq_purchase_content_owner',
                   'uq_purchase_content_successor',
                   'uq_purchase_conversion_chain_revision',
                   'uq_purchase_conversion_chain_owner',
                   'uq_purchase_conversion_chain_sequence_owner',
                   'uq_purchase_conversion_chain_successor',
                   'uq_purchase_conversion_step',
                   'uq_purchase_conversion_step_owner',
                   'fk_purchase_receipt_item',
                   'fk_purchase_receipt_correction',
                   'fk_purchase_discrepancy_item',
                   'fk_purchase_discrepancy_receipt',
                   'fk_purchase_discrepancy_correction',
                   'fk_purchase_condition_classification_receipt',
                   'fk_purchase_condition_classification_supersession',
                   'fk_purchase_condition_snapshot_classification',
                   'fk_purchase_content_item',
                   'fk_purchase_content_receipt',
                   'fk_purchase_content_condition',
                   'fk_purchase_content_package',
                   'fk_purchase_content_source_node',
                   'fk_purchase_content_correction',
                   'fk_purchase_conversion_chain_item',
                   'fk_purchase_conversion_chain_receipt',
                   'fk_purchase_conversion_chain_supersession',
                   'fk_purchase_conversion_step_chain',
                   'chk_purchase_receipt_sequence',
                   'chk_purchase_receipt_revision',
                   'chk_purchase_receipt_quantity',
                   'chk_purchase_discrepancy_sequence',
                   'chk_purchase_discrepancy_revision',
                   'chk_purchase_discrepancy_expected',
                   'chk_purchase_discrepancy_received',
                   'chk_purchase_discrepancy_quantity',
                   'chk_purchase_condition_classification_revision',
                   'chk_purchase_condition_snapshot_quantity',
                   'chk_purchase_content_identity_sequence',
                   'chk_purchase_content_revision',
                   'chk_purchase_content_quantity',
                   'chk_purchase_content_unit_identity',
                   'chk_purchase_content_source_package',
                   'chk_purchase_conversion_chain_sequence',
                   'chk_purchase_conversion_chain_revision',
                   'chk_purchase_conversion_step_sequence',
                   'chk_purchase_conversion_step_factor'
               )) AS existing_constraints
    """

    result = run_mysql(database, sql)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 010 preflight inspection failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 2:
        raise RuntimeError(
            "Migration 010 preflight returned an unexpected result."
        )
    try:
        existing_tables, existing_constraints = map(int, values)
    except ValueError as exc:
        raise RuntimeError(
            "Migration 010 preflight returned invalid counts."
        ) from exc

    if existing_tables or existing_constraints:
        raise RuntimeError(
            "Migration 010 schema objects already exist. Expected no tables "
            "or named constraints before DDL. Inspect the database manually "
            "before retrying."
        )

def validate_purchase_commercial_snapshot_migration(database):
    """Verify the complete migration 009 schema before recording history."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLES
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_TYPE = 'BASE TABLE'
               AND TABLE_NAME IN (
                   'purchase_item_offer_snapshots',
                   'purchase_item_package_snapshots',
                   'purchase_item_package_content_snapshots',
                   'purchase_financial_components',
                   'purchase_financial_component_allocations'
               )
            ) AS valid_tables,

            (SELECT COUNT(*)
             FROM (
                 SELECT 'purchases' AS table_name,
                        'supplier_name_snapshot' AS column_name,
                        'varchar(150)' AS column_type,
                        'YES' AS nullable, NULL AS default_value
                 UNION ALL SELECT 'purchases', 'currency_code',
                        'char(3)', 'YES', NULL
                 UNION ALL SELECT 'purchases', 'purchase_workflow_type',
                        'varchar(20)', 'NO', 'LEGACY'
                 UNION ALL SELECT 'purchase_items', 'purchase_workflow_type',
                        'varchar(20)', 'NO', 'LEGACY'
                 UNION ALL SELECT 'purchase_items', 'variant_id',
                        'int unsigned', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'supplier_offer_id',
                        'int unsigned', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'package_specification_id',
                        'int unsigned', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'ordered_package_count',
                        'decimal(14,4)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'invoice_line_amount',
                        'decimal(12,2)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'price_basis',
                        'varchar(40)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'product_sku_snapshot',
                        'varchar(100)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'product_name_snapshot',
                        'varchar(150)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items',
                        'selected_package_snapshot_version',
                        'int unsigned', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'variant_name_snapshot',
                        'varchar(150)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'variant_sku_snapshot',
                        'varchar(50)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'variant_barcode_snapshot',
                        'varchar(100)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'variant_brand_id_snapshot',
                        'int unsigned', 'YES', NULL
                 UNION ALL SELECT 'purchase_items', 'variant_brand_name_snapshot',
                        'varchar(150)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items',
                        'variant_content_quantity_snapshot',
                        'decimal(14,4)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items',
                        'variant_content_unit_id_snapshot',
                        'int unsigned', 'YES', NULL
                 UNION ALL SELECT 'purchase_items',
                        'variant_content_unit_name_snapshot',
                        'varchar(100)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items',
                        'variant_content_unit_code_snapshot',
                        'varchar(30)', 'YES', NULL
                 UNION ALL SELECT 'purchase_items',
                        'variant_content_unit_type_snapshot',
                        'varchar(30)', 'YES', NULL
             ) expected
             JOIN INFORMATION_SCHEMA.COLUMNS actual
               ON actual.TABLE_SCHEMA = DATABASE()
              AND actual.TABLE_NAME = expected.table_name
              AND actual.COLUMN_NAME = expected.column_name
              AND LOWER(actual.COLUMN_TYPE) = expected.column_type
              AND actual.IS_NULLABLE = expected.nullable
              AND actual.COLUMN_DEFAULT <=> expected.default_value
            ) AS valid_columns,

            (SELECT COUNT(*)
             FROM (
                 SELECT
                     'purchase_item_package_content_snapshots'
                         AS table_name,
                     'parent_scope_id' AS column_name,
                     'int unsigned' AS column_type,
                     'coalesce(parent_snapshot_id,0)' AS expression
                 UNION ALL SELECT
                     'purchase_financial_components',
                     'header_sequence_scope',
                     'int unsigned',
                     'case when purchase_item_id is null then component_sequence else null end'
                 UNION ALL SELECT
                     'purchase_financial_components',
                     'line_sequence_scope',
                     'int unsigned',
                     'case when purchase_item_id is not null then purchase_item_id else null end'
             ) expected
             JOIN INFORMATION_SCHEMA.COLUMNS actual
               ON actual.TABLE_SCHEMA = DATABASE()
              AND actual.TABLE_NAME = expected.table_name
              AND actual.COLUMN_NAME = expected.column_name
              AND LOWER(actual.COLUMN_TYPE) = expected.column_type
              AND actual.EXTRA LIKE '%STORED GENERATED%'
              AND LOWER(REPLACE(REPLACE(REPLACE(REPLACE(
                  actual.GENERATION_EXPRESSION, ' ', ''), '`', ''),
                  '(', ''), ')', '')) =
                  LOWER(REPLACE(REPLACE(REPLACE(REPLACE(
                  expected.expression, ' ', ''), '`', ''),
                  '(', ''), ')', ''))
            ) AS valid_generated_columns,

            (SELECT COUNT(*)
             FROM (
                 SELECT 1
                 FROM (
                 SELECT
                     'purchase_item_offer_snapshots' AS table_name,
                     'PRIMARY' AS index_name,
                     1 AS expected_columns,
                     'id' AS col1, NULL AS col2, NULL AS col3
                 UNION ALL SELECT
                     'purchase_item_package_snapshots',
                     'PRIMARY', 1, 'id', NULL, NULL
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'PRIMARY', 1, 'id', NULL, NULL
                 UNION ALL SELECT
                     'purchase_financial_components',
                     'PRIMARY', 1, 'id', NULL, NULL
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'PRIMARY', 1, 'id', NULL, NULL
                 UNION ALL SELECT
                     'purchase_item_offer_snapshots',
                     'uq_purchase_offer_snapshot_item',
                     1, 'purchase_item_id', NULL, NULL
                 UNION ALL SELECT
                     'purchase_item_package_snapshots',
                     'uq_purchase_package_snapshot_version',
                     2, 'purchase_item_id', 'snapshot_version', NULL
                 UNION ALL SELECT
                     'purchase_item_package_snapshots',
                     'uq_purchase_package_snapshot_owner',
                     2, 'id', 'purchase_item_id', NULL
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'uq_package_content_snapshot_owner',
                     2, 'id', 'package_snapshot_id', NULL
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'uq_package_content_snapshot_sequence',
                     3, 'package_snapshot_id',
                     'parent_scope_id', 'sequence_number'
                 UNION ALL SELECT
                     'purchase_items',
                     'uq_purchase_items_id_purchase',
                     2, 'id', 'purchase_id', NULL
                 UNION ALL SELECT
                     'purchase_financial_components',
                     'uq_purchase_financial_component_owner',
                     2, 'id', 'purchase_id', NULL
                 UNION ALL SELECT
                     'purchase_financial_components',
                     'uq_purchase_financial_header_sequence',
                     2, 'purchase_id', 'header_sequence_scope', NULL
                 UNION ALL SELECT
                     'purchase_financial_components',
                     'uq_purchase_financial_line_sequence',
                     3, 'purchase_id',
                     'line_sequence_scope', 'component_sequence'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'uq_purchase_component_allocation_line',
                     2, 'financial_component_id', 'purchase_item_id', NULL
             ) expected
             JOIN INFORMATION_SCHEMA.STATISTICS actual
               ON actual.TABLE_SCHEMA = DATABASE()
              AND actual.TABLE_NAME = expected.table_name
              AND actual.INDEX_NAME = expected.index_name
              AND actual.NON_UNIQUE = 0
             GROUP BY expected.table_name, expected.index_name,
                      expected.expected_columns,
                      expected.col1, expected.col2, expected.col3
             HAVING COUNT(*) = expected.expected_columns
                AND SUM(CASE
                    WHEN actual.SEQ_IN_INDEX = 1
                     AND actual.COLUMN_NAME = expected.col1 THEN 1
                    WHEN actual.SEQ_IN_INDEX = 2
                     AND actual.COLUMN_NAME = expected.col2 THEN 1
                    WHEN actual.SEQ_IN_INDEX = 3
                     AND actual.COLUMN_NAME = expected.col3 THEN 1
                    ELSE 0
                END) = expected.expected_columns
) AS matched_key_groups
            ) AS valid_keys,

            (SELECT COUNT(*)
             FROM (
                 SELECT 1
                 FROM (
                 SELECT 'purchase_item_offer_snapshots' AS table_name,
                     'fk_purchase_offer_snapshot_item' AS constraint_name,
                     1 AS expected_columns, 1 AS ordinal_position,
                     'purchase_item_id' AS column_name,
                     'purchase_items' AS referenced_table,
                     'id' AS referenced_column
                 UNION ALL SELECT 'purchase_item_package_snapshots',
                     'fk_purchase_package_snapshot_item',
                     1, 1, 'purchase_item_id', 'purchase_items', 'id'
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'fk_package_content_snapshot_package',
                     1, 1, 'package_snapshot_id',
                     'purchase_item_package_snapshots', 'id'
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'fk_package_content_snapshot_parent',
                     2, 1, 'parent_snapshot_id',
                     'purchase_item_package_content_snapshots', 'id'
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'fk_package_content_snapshot_parent',
                     2, 2, 'package_snapshot_id',
                     'purchase_item_package_content_snapshots',
                     'package_snapshot_id'
                 UNION ALL SELECT 'purchase_items',
                     'fk_purchase_item_selected_package_snapshot',
                     2, 1, 'id',
                     'purchase_item_package_snapshots', 'purchase_item_id'
                 UNION ALL SELECT 'purchase_items',
                     'fk_purchase_item_selected_package_snapshot',
                     2, 2, 'selected_package_snapshot_version',
                     'purchase_item_package_snapshots', 'snapshot_version'
                 UNION ALL SELECT 'purchase_financial_components',
                     'fk_purchase_financial_component_purchase',
                     1, 1, 'purchase_id', 'purchases', 'id'
                 UNION ALL SELECT 'purchase_financial_components',
                     'fk_purchase_financial_component_item',
                     2, 1, 'purchase_item_id', 'purchase_items', 'id'
                 UNION ALL SELECT 'purchase_financial_components',
                     'fk_purchase_financial_component_item',
                     2, 2, 'purchase_id', 'purchase_items', 'purchase_id'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'fk_purchase_allocation_component',
                     2, 1, 'financial_component_id',
                     'purchase_financial_components', 'id'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'fk_purchase_allocation_component',
                     2, 2, 'purchase_id',
                     'purchase_financial_components', 'purchase_id'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'fk_purchase_allocation_item',
                     2, 1, 'purchase_item_id', 'purchase_items', 'id'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'fk_purchase_allocation_item',
                     2, 2, 'purchase_id', 'purchase_items', 'purchase_id'
             ) expected
             JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE actual
               ON actual.CONSTRAINT_SCHEMA = DATABASE()
              AND actual.TABLE_NAME = expected.table_name
              AND actual.CONSTRAINT_NAME = expected.constraint_name
              AND actual.ORDINAL_POSITION = expected.ordinal_position
             JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS rules
               ON rules.CONSTRAINT_SCHEMA = actual.CONSTRAINT_SCHEMA
              AND rules.TABLE_NAME = actual.TABLE_NAME
              AND rules.CONSTRAINT_NAME = actual.CONSTRAINT_NAME
             GROUP BY expected.table_name, expected.constraint_name,
                      expected.expected_columns
             HAVING COUNT(*) = expected.expected_columns
                AND (
                    SELECT COUNT(*)
                    FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE fk_actual
                    WHERE fk_actual.CONSTRAINT_SCHEMA = DATABASE()
                      AND fk_actual.TABLE_NAME = expected.table_name
                      AND fk_actual.CONSTRAINT_NAME =
                          expected.constraint_name
                      AND fk_actual.REFERENCED_TABLE_NAME IS NOT NULL
                ) = expected.expected_columns
                AND SUM(CASE
                    WHEN actual.COLUMN_NAME = expected.column_name
                     AND actual.REFERENCED_TABLE_SCHEMA = DATABASE()
                     AND actual.REFERENCED_TABLE_NAME =
                         expected.referenced_table
                     AND actual.REFERENCED_COLUMN_NAME =
                         expected.referenced_column
                     AND rules.UPDATE_RULE = CASE
                         WHEN expected.constraint_name IN (
                             'fk_package_content_snapshot_parent',
                             'fk_purchase_financial_component_item'
                         )
                         THEN 'RESTRICT'
                         ELSE 'CASCADE'
                     END
                     AND rules.DELETE_RULE = 'RESTRICT'
                    THEN 1 ELSE 0
                END) = expected.expected_columns
) AS matched_foreign_key_groups
            ) AS valid_foreign_keys,

            (SELECT COUNT(*)
             FROM (
                 SELECT 'purchases' AS table_name,
                     'chk_purchases_workflow_type' AS constraint_name,
                     'purchase_workflow_typein(''LEGACY'',''PACKAGE_AWARE'')'
                         AS expression
                 UNION ALL SELECT 'purchase_items',
                     'chk_purchase_items_workflow_type',
                     'purchase_workflow_typein(''LEGACY'',''PACKAGE_AWARE'')'
                 UNION ALL SELECT 'purchase_item_offer_snapshots',
                     'chk_purchase_offer_snapshot_price',
                     'offer_price_snapshot>=0'
                 UNION ALL SELECT 'purchase_item_offer_snapshots',
                     'chk_purchase_offer_snapshot_moq',
                     'offer_moq_snapshot>0'
                 UNION ALL SELECT 'purchase_item_package_snapshots',
                     'chk_purchase_package_snapshot_version',
                     'snapshot_version>0'
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'chk_package_content_snapshot_quantity',
                     'quantity>0'
                 UNION ALL SELECT
                     'purchase_item_package_content_snapshots',
                     'chk_package_content_snapshot_ordering',
                     '((sequence_numberisnull)and(ordering_sourceisnull))or((sequence_numberisnotnull)and(ordering_source=''CAPTURE''))'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_level',
                     '((component_level=''HEADER'')and(purchase_item_idisnull))or((component_level=''LINE'')and(purchase_item_idisnotnull))'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_sequence',
                     'component_sequence>0'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_type',
                     'component_typein(''DISCOUNT'',''CHARGE'',''TAX'')'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_method',
                     'calculation_methodin(''FIXED'',''PERCENTAGE'')'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_rate',
                     '((calculation_method=''FIXED'')and(rate_snapshotisnull))or((calculation_method=''PERCENTAGE'')and(rate_snapshotisnotnull))'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_amount',
                     'amount>=0'
                 UNION ALL SELECT 'purchase_financial_components',
                     'chk_purchase_financial_component_taxable_basis',
                     '(taxable_basisisnull)or(taxable_basis>=0)'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'chk_purchase_allocation_amount',
                     'allocated_amount>=0'
                 UNION ALL SELECT
                     'purchase_financial_component_allocations',
                     'chk_purchase_allocation_basis_amount',
                     '(allocation_basis_amountisnull)or(allocation_basis_amount>=0)'
             ) expected
             JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
               ON tc.CONSTRAINT_SCHEMA = DATABASE()
              AND tc.TABLE_NAME = expected.table_name
              AND tc.CONSTRAINT_NAME = expected.constraint_name
              AND tc.CONSTRAINT_TYPE = 'CHECK'
             JOIN INFORMATION_SCHEMA.CHECK_CONSTRAINTS cc
               ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
              AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
             WHERE LEFT(LOWER(REPLACE(REPLACE(REPLACE(REPLACE(
                       cc.CHECK_CLAUSE, CHAR(92), ''), ' ', ''), '`', ''),
                       '_utf8mb4', '')), 1) = '('
               AND RIGHT(LOWER(REPLACE(REPLACE(REPLACE(REPLACE(
                       cc.CHECK_CLAUSE, CHAR(92), ''), ' ', ''), '`', ''),
                       '_utf8mb4', '')), 1) = ')'
               AND SUBSTRING(
                   LOWER(REPLACE(REPLACE(REPLACE(REPLACE(
                       cc.CHECK_CLAUSE, CHAR(92), ''), ' ', ''), '`', ''),
                       '_utf8mb4', '')),
                   2,
                   CHAR_LENGTH(LOWER(REPLACE(REPLACE(REPLACE(REPLACE(
                       cc.CHECK_CLAUSE, CHAR(92), ''), ' ', ''), '`', ''),
                       '_utf8mb4', ''))) - 2
               ) = LOWER(expected.expression)
            ) AS valid_check_constraints
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 009 post-migration validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")

    if len(values) != 6:
        raise RuntimeError(
            "Migration 009 validation returned an unexpected result."
        )

    try:
        actual = tuple(map(int, values))
    except ValueError as exc:
        raise RuntimeError(
            "Migration 009 validation returned invalid counts."
        ) from exc

    expected = (5, 23, 3, 15, 9, 16)
    if actual != expected:
        labels = (
            "tables", "columns", "generated_columns", "indexes",
            "foreign_keys", "check_constraints",
        )
        details = ", ".join(
            f"{name}={got} (expected {want})"
            for name, got, want in zip(labels, actual, expected)
            if got != want
        )
        raise RuntimeError(
            "Migration 009 schema validation failed: "
            f"actual={actual}, expected={expected}; {details}. "
            "Migration history was not updated."
        )

def validate_purchase_receipt_snapshot_migration(database):
    """Verify the complete migration 010 schema before recording history."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_TYPE = 'BASE TABLE'
                  AND TABLE_NAME IN (
                      'purchase_item_receipt_snapshots',
                      'purchase_item_delivery_discrepancy_snapshots',
                      'purchase_item_condition_classification_snapshots',
                      'purchase_item_condition_snapshots',
                      'purchase_item_content_snapshots',
                      'purchase_item_conversion_chains',
                      'purchase_item_conversion_snapshots'
                  )
            ) AS valid_tables,

            (
                SELECT COUNT(*)
                FROM (
                    SELECT 'purchase_item_receipt_snapshots' AS table_name,
                           'id' AS column_name,
                           'int unsigned' AS column_type,
                           'NO' AS nullable, NULL AS default_value
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'purchase_item_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'receipt_sequence', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'revision_number', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'corrects_receipt_snapshot_id',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'received_package_count', 'decimal(14,4)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'verification_status', 'varchar(20)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'received_at', 'datetime', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'
                    UNION ALL SELECT 'purchase_item_receipt_snapshots',
                           'notes', 'text', 'YES', NULL

                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'purchase_item_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'receipt_snapshot_id', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'discrepancy_scope_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'discrepancy_sequence', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'revision_number', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'corrects_discrepancy_snapshot_id',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'discrepancy_type', 'varchar(40)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'expected_package_count', 'decimal(14,4)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'received_package_count', 'decimal(14,4)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'discrepancy_package_count', 'decimal(14,4)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'verification_status', 'varchar(20)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'resolution_status', 'varchar(20)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'notes', 'text', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'

                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'receipt_snapshot_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'revision_number', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'supersedes_classification_id',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'classification_status', 'varchar(20)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'notes', 'text', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'

                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'classification_snapshot_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'receipt_snapshot_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'condition_code', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'package_count', 'decimal(14,4)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'notes', 'text', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'

                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'purchase_item_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'receipt_snapshot_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'condition_snapshot_id', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'package_snapshot_id', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'source_package_content_snapshot_id',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_identity_sequence', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'revision_number', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'corrects_content_snapshot_id',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_name_snapshot', 'varchar(150)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_quantity', 'decimal(14,4)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_unit_id_snapshot', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_unit_name_snapshot', 'varchar(100)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_unit_code_snapshot', 'varchar(30)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'content_unit_type_snapshot', 'varchar(30)', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'notes', 'text', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'

                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'purchase_item_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'receipt_snapshot_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'conversion_chain_sequence', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'revision_number', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'supersedes_conversion_chain_id',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'conversion_status', 'varchar(20)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'source_quantity_numerator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'source_quantity_denominator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'target_quantity_numerator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'target_quantity_denominator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'source_unit_id_snapshot', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'source_unit_name_snapshot', 'varchar(100)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'source_unit_code_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'source_unit_type_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'target_unit_id_snapshot', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'target_unit_name_snapshot', 'varchar(100)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'target_unit_code_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'target_unit_type_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'total_factor_numerator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'total_factor_denominator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'notes', 'text', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'

                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'conversion_chain_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'purchase_item_id', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'step_sequence', 'int unsigned', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'source_unit_id_snapshot', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'source_unit_name_snapshot', 'varchar(100)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'source_unit_code_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'source_unit_type_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'target_unit_id_snapshot', 'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'target_unit_name_snapshot', 'varchar(100)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'target_unit_code_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'target_unit_type_snapshot', 'varchar(30)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'conversion_factor', 'decimal(18,8)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'conversion_direction', 'varchar(20)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'source_conversion_id_snapshot',
                           'int unsigned', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'applied_factor_numerator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'applied_factor_denominator', 'varchar(255)', 'NO', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'notes', 'text', 'YES', NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots',
                           'captured_at', 'datetime', 'NO', 'CURRENT_TIMESTAMP'
                ) expected
                JOIN INFORMATION_SCHEMA.COLUMNS actual
                  ON actual.TABLE_SCHEMA = DATABASE()
                 AND actual.TABLE_NAME = expected.table_name
                 AND actual.COLUMN_NAME = expected.column_name
                 AND LOWER(actual.COLUMN_TYPE) = expected.column_type
                 AND actual.IS_NULLABLE = expected.nullable
                 AND actual.COLUMN_DEFAULT <=> expected.default_value
                 AND (SELECT COUNT(*)
                      FROM INFORMATION_SCHEMA.COLUMNS actual_count
                      WHERE actual_count.TABLE_SCHEMA = DATABASE()
                        AND actual_count.TABLE_NAME IN (
                            'purchase_item_receipt_snapshots',
                            'purchase_item_delivery_discrepancy_snapshots',
                            'purchase_item_condition_classification_snapshots',
                            'purchase_item_condition_snapshots',
                            'purchase_item_content_snapshots',
                            'purchase_item_conversion_chains',
                            'purchase_item_conversion_snapshots'
                        )) = 98
            ) AS valid_columns,

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS actual
                WHERE actual.TABLE_SCHEMA = DATABASE()
                  AND actual.TABLE_NAME =
                      'purchase_item_delivery_discrepancy_snapshots'
                  AND actual.COLUMN_NAME = 'discrepancy_scope_id'
                  AND LOWER(actual.COLUMN_TYPE) = 'int unsigned'
                  AND actual.IS_NULLABLE = 'NO'
                  AND actual.EXTRA = 'STORED GENERATED'
                  AND LOWER(REPLACE(REPLACE(
                      actual.GENERATION_EXPRESSION, ' ', ''), '`', ''))
                      = 'coalesce(receipt_snapshot_id,0)'
                  AND (SELECT COUNT(*)
                       FROM INFORMATION_SCHEMA.COLUMNS generated_columns
                       WHERE generated_columns.TABLE_SCHEMA = DATABASE()
                          AND generated_columns.TABLE_NAME IN (
                             'purchase_item_receipt_snapshots',
                             'purchase_item_delivery_discrepancy_snapshots',
                             'purchase_item_condition_classification_snapshots',
                             'purchase_item_condition_snapshots',
                             'purchase_item_content_snapshots',
                             'purchase_item_conversion_chains',
                             'purchase_item_conversion_snapshots'
                         )
                         AND generated_columns.EXTRA IN (
                            'VIRTUAL GENERATED',
                            'STORED GENERATED'
                         )) = 1
            ) AS valid_generated_columns,

            (
                SELECT COUNT(*)
                FROM (
                 SELECT 1
                 FROM (
                    SELECT 'purchase_item_receipt_snapshots' table_name, 'PRIMARY' index_name, 1 expected_columns, 'id' col1, NULL col2, NULL col3, NULL col4
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','PRIMARY',1,'id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','PRIMARY',1,'id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots','PRIMARY',1,'id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots','PRIMARY',1,'id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains','PRIMARY',1,'id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','PRIMARY',1,'id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','uq_purchase_receipt_revision',3,'purchase_item_id','receipt_sequence','revision_number',NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','uq_purchase_receipt_owner',2,'id','purchase_item_id',NULL,NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','uq_purchase_receipt_sequence_owner',3,'id','purchase_item_id','receipt_sequence',NULL
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','uq_purchase_receipt_successor',1,'corrects_receipt_snapshot_id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','uq_purchase_discrepancy_revision',4,'purchase_item_id','discrepancy_scope_id','discrepancy_sequence','revision_number'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','uq_purchase_discrepancy_owner',4,'id','purchase_item_id','discrepancy_scope_id','discrepancy_sequence'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','uq_purchase_discrepancy_successor',1,'corrects_discrepancy_snapshot_id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','uq_purchase_condition_classification_revision',2,'receipt_snapshot_id','revision_number',NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','uq_purchase_condition_classification_owner',2,'id','receipt_snapshot_id',NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','uq_purchase_condition_classification_successor',1,'supersedes_classification_id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots','uq_purchase_condition_snapshot_code',2,'classification_snapshot_id','condition_code',NULL,NULL
                    UNION ALL SELECT 'purchase_item_condition_snapshots','uq_purchase_condition_snapshot_owner',2,'id','receipt_snapshot_id',NULL,NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots','uq_purchase_content_revision',3,'receipt_snapshot_id','content_identity_sequence','revision_number',NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots','uq_purchase_content_owner',3,'id','receipt_snapshot_id','content_identity_sequence',NULL
                    UNION ALL SELECT 'purchase_item_content_snapshots','uq_purchase_content_successor',1,'corrects_content_snapshot_id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains','uq_purchase_conversion_chain_revision',4,'purchase_item_id','receipt_snapshot_id','conversion_chain_sequence','revision_number'
                    UNION ALL SELECT 'purchase_item_conversion_chains','uq_purchase_conversion_chain_owner',2,'id','purchase_item_id',NULL,NULL
                    UNION ALL SELECT 'purchase_item_conversion_chains','uq_purchase_conversion_chain_sequence_owner',4,'id','purchase_item_id','receipt_snapshot_id','conversion_chain_sequence'
                    UNION ALL SELECT 'purchase_item_conversion_chains','uq_purchase_conversion_chain_successor',1,'supersedes_conversion_chain_id',NULL,NULL,NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','uq_purchase_conversion_step',2,'conversion_chain_id','step_sequence',NULL,NULL
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','uq_purchase_conversion_step_owner',2,'id','conversion_chain_id',NULL,NULL
                ) expected
                JOIN INFORMATION_SCHEMA.STATISTICS actual
                  ON actual.TABLE_SCHEMA = DATABASE()
                 AND actual.TABLE_NAME = expected.table_name
                 AND actual.INDEX_NAME = expected.index_name
                 AND actual.NON_UNIQUE = 0
                 AND (
                     SELECT COUNT(DISTINCT CONCAT(
                         all_indexes.TABLE_NAME,
                         ':',
                         all_indexes.INDEX_NAME
                     ))
                     FROM INFORMATION_SCHEMA.STATISTICS all_indexes
                     WHERE all_indexes.TABLE_SCHEMA = DATABASE()
                       AND all_indexes.NON_UNIQUE = 0
                       AND all_indexes.TABLE_NAME IN (
                           'purchase_item_receipt_snapshots',
                           'purchase_item_delivery_discrepancy_snapshots',
                           'purchase_item_condition_classification_snapshots',
                           'purchase_item_condition_snapshots',
                           'purchase_item_content_snapshots',
                           'purchase_item_conversion_chains',
                           'purchase_item_conversion_snapshots'
                       )
                 ) = 28
                GROUP BY expected.table_name, expected.index_name,
                         expected.expected_columns, expected.col1,
                         expected.col2, expected.col3, expected.col4
                HAVING COUNT(*) = expected.expected_columns
                   AND SUM(CASE
                       WHEN actual.SEQ_IN_INDEX = 1 AND actual.COLUMN_NAME = expected.col1 THEN 1
                       WHEN actual.SEQ_IN_INDEX = 2 AND actual.COLUMN_NAME = expected.col2 THEN 1
                       WHEN actual.SEQ_IN_INDEX = 3 AND actual.COLUMN_NAME = expected.col3 THEN 1
                       WHEN actual.SEQ_IN_INDEX = 4 AND actual.COLUMN_NAME = expected.col4 THEN 1
                       ELSE 0 END) = expected.expected_columns
) AS matched_key_groups
            ) AS valid_keys,

            (
                SELECT COUNT(*)
                FROM (
                 SELECT 1
                 FROM (
                    SELECT 'purchase_item_receipt_snapshots' table_name,'fk_purchase_receipt_item' constraint_name,1 expected_columns,1 ordinal_position,'purchase_item_id' column_name,'purchase_items' referenced_table,'id' referenced_column,'CASCADE' update_rule,'RESTRICT' delete_rule
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','fk_purchase_receipt_correction',3,1,'corrects_receipt_snapshot_id','purchase_item_receipt_snapshots','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','fk_purchase_receipt_correction',3,2,'purchase_item_id','purchase_item_receipt_snapshots','purchase_item_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','fk_purchase_receipt_correction',3,3,'receipt_sequence','purchase_item_receipt_snapshots','receipt_sequence','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_item',1,1,'purchase_item_id','purchase_items','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_receipt',2,1,'receipt_snapshot_id','purchase_item_receipt_snapshots','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_receipt',2,2,'purchase_item_id','purchase_item_receipt_snapshots','purchase_item_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_correction',4,1,'corrects_discrepancy_snapshot_id','purchase_item_delivery_discrepancy_snapshots','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_correction',4,2,'purchase_item_id','purchase_item_delivery_discrepancy_snapshots','purchase_item_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_correction',4,3,'discrepancy_scope_id','purchase_item_delivery_discrepancy_snapshots','discrepancy_scope_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','fk_purchase_discrepancy_correction',4,4,'discrepancy_sequence','purchase_item_delivery_discrepancy_snapshots','discrepancy_sequence','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','fk_purchase_condition_classification_receipt',1,1,'receipt_snapshot_id','purchase_item_receipt_snapshots','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','fk_purchase_condition_classification_supersession',2,1,'supersedes_classification_id','purchase_item_condition_classification_snapshots','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','fk_purchase_condition_classification_supersession',2,2,'receipt_snapshot_id','purchase_item_condition_classification_snapshots','receipt_snapshot_id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_condition_snapshots','fk_purchase_condition_snapshot_classification',2,1,'classification_snapshot_id','purchase_item_condition_classification_snapshots','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_condition_snapshots','fk_purchase_condition_snapshot_classification',2,2,'receipt_snapshot_id','purchase_item_condition_classification_snapshots','receipt_snapshot_id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_item',1,1,'purchase_item_id','purchase_items','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_receipt',2,1,'receipt_snapshot_id','purchase_item_receipt_snapshots','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_receipt',2,2,'purchase_item_id','purchase_item_receipt_snapshots','purchase_item_id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_condition',2,1,'condition_snapshot_id','purchase_item_condition_snapshots','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_condition',2,2,'receipt_snapshot_id','purchase_item_condition_snapshots','receipt_snapshot_id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_package',2,1,'package_snapshot_id','purchase_item_package_snapshots','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_package',2,2,'purchase_item_id','purchase_item_package_snapshots','purchase_item_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_source_node',2,1,'source_package_content_snapshot_id','purchase_item_package_content_snapshots','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_source_node',2,2,'package_snapshot_id','purchase_item_package_content_snapshots','package_snapshot_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_correction',3,1,'corrects_content_snapshot_id','purchase_item_content_snapshots','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_correction',3,2,'receipt_snapshot_id','purchase_item_content_snapshots','receipt_snapshot_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_content_snapshots','fk_purchase_content_correction',3,3,'content_identity_sequence','purchase_item_content_snapshots','content_identity_sequence','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_item',1,1,'purchase_item_id','purchase_items','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_receipt',2,1,'receipt_snapshot_id','purchase_item_receipt_snapshots','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_receipt',2,2,'purchase_item_id','purchase_item_receipt_snapshots','purchase_item_id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_supersession',4,1,'supersedes_conversion_chain_id','purchase_item_conversion_chains','id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_supersession',4,2,'purchase_item_id','purchase_item_conversion_chains','purchase_item_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_supersession',4,3,'receipt_snapshot_id','purchase_item_conversion_chains','receipt_snapshot_id','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_chains','fk_purchase_conversion_chain_supersession',4,4,'conversion_chain_sequence','purchase_item_conversion_chains','conversion_chain_sequence','RESTRICT','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','fk_purchase_conversion_step_chain',2,1,'conversion_chain_id','purchase_item_conversion_chains','id','CASCADE','RESTRICT'
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','fk_purchase_conversion_step_chain',2,2,'purchase_item_id','purchase_item_conversion_chains','purchase_item_id','CASCADE','RESTRICT'
                ) expected
                JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE actual
                  ON actual.CONSTRAINT_SCHEMA = DATABASE()
                 AND actual.TABLE_NAME = expected.table_name
                 AND actual.CONSTRAINT_NAME = expected.constraint_name
                 AND actual.ORDINAL_POSITION = expected.ordinal_position
                JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS rules
                  ON rules.CONSTRAINT_SCHEMA = actual.CONSTRAINT_SCHEMA
                 AND rules.TABLE_NAME = actual.TABLE_NAME
                 AND rules.CONSTRAINT_NAME = actual.CONSTRAINT_NAME
                 AND (SELECT COUNT(*)
                      FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS all_fk
                      WHERE all_fk.CONSTRAINT_SCHEMA = DATABASE()
                        AND all_fk.CONSTRAINT_TYPE = 'FOREIGN KEY'
                        AND all_fk.TABLE_NAME IN (
                            'purchase_item_receipt_snapshots',
                            'purchase_item_delivery_discrepancy_snapshots',
                            'purchase_item_condition_classification_snapshots',
                            'purchase_item_condition_snapshots',
                            'purchase_item_content_snapshots',
                            'purchase_item_conversion_chains',
                            'purchase_item_conversion_snapshots'
                        )) = 18
                GROUP BY expected.table_name, expected.constraint_name,
                         expected.expected_columns
                HAVING COUNT(*) = expected.expected_columns
                   AND SUM(CASE WHEN actual.COLUMN_NAME = expected.column_name
                     AND actual.REFERENCED_TABLE_SCHEMA = DATABASE()
                     AND actual.REFERENCED_TABLE_NAME = expected.referenced_table
                     AND actual.REFERENCED_COLUMN_NAME = expected.referenced_column
                     AND rules.UPDATE_RULE = expected.update_rule
                     AND rules.DELETE_RULE = expected.delete_rule
                     THEN 1 ELSE 0 END) = expected.expected_columns
                   AND (SELECT COUNT(*) FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE all_fk
                        WHERE all_fk.CONSTRAINT_SCHEMA = DATABASE()
                          AND all_fk.TABLE_NAME = expected.table_name
                          AND all_fk.CONSTRAINT_NAME = expected.constraint_name
                          AND all_fk.REFERENCED_TABLE_NAME IS NOT NULL) = expected.expected_columns
) AS matched_foreign_key_groups
            ) AS valid_foreign_keys,

            (
                SELECT COUNT(*)
                FROM (
                    SELECT 'purchase_item_receipt_snapshots' table_name,'chk_purchase_receipt_sequence' constraint_name,'receipt_sequence>0' expression
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','chk_purchase_receipt_revision','revision_number>0'
                    UNION ALL SELECT 'purchase_item_receipt_snapshots','chk_purchase_receipt_quantity','received_package_count>0'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','chk_purchase_discrepancy_sequence','discrepancy_sequence>0'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','chk_purchase_discrepancy_revision','revision_number>0'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','chk_purchase_discrepancy_expected','(expected_package_countisnull)or(expected_package_count>=0)'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','chk_purchase_discrepancy_received','(received_package_countisnull)or(received_package_count>=0)'
                    UNION ALL SELECT 'purchase_item_delivery_discrepancy_snapshots','chk_purchase_discrepancy_quantity','(discrepancy_package_countisnull)or(discrepancy_package_count>=0)'
                    UNION ALL SELECT 'purchase_item_condition_classification_snapshots','chk_purchase_condition_classification_revision','revision_number>0'
                    UNION ALL SELECT 'purchase_item_condition_snapshots','chk_purchase_condition_snapshot_quantity','package_count>0'
                    UNION ALL SELECT 'purchase_item_content_snapshots','chk_purchase_content_identity_sequence','content_identity_sequence>0'
                    UNION ALL SELECT 'purchase_item_content_snapshots','chk_purchase_content_revision','revision_number>0'
                    UNION ALL SELECT 'purchase_item_content_snapshots','chk_purchase_content_quantity','(content_quantityisnull)or(content_quantity>=0)'
                    UNION ALL SELECT 'purchase_item_content_snapshots','chk_purchase_content_unit_identity','((content_unit_name_snapshotisnull)and(content_unit_code_snapshotisnull)and(content_unit_type_snapshotisnull))or((content_unit_name_snapshotisnotnull)and(content_unit_code_snapshotisnotnull)and(content_unit_type_snapshotisnotnull))'
                    UNION ALL SELECT 'purchase_item_content_snapshots','chk_purchase_content_source_package','(source_package_content_snapshot_idisnull)or(package_snapshot_idisnotnull)'
                    UNION ALL SELECT 'purchase_item_conversion_chains','chk_purchase_conversion_chain_sequence','conversion_chain_sequence>0'
                    UNION ALL SELECT 'purchase_item_conversion_chains','chk_purchase_conversion_chain_revision','revision_number>0'
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','chk_purchase_conversion_step_sequence','step_sequence>0'
                    UNION ALL SELECT 'purchase_item_conversion_snapshots','chk_purchase_conversion_step_factor','conversion_factor>0'
                ) expected
                JOIN INFORMATION_SCHEMA.CHECK_CONSTRAINTS actual
                  ON actual.CONSTRAINT_SCHEMA = DATABASE()
                 AND actual.CONSTRAINT_NAME = expected.constraint_name
                JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
                  ON tc.CONSTRAINT_SCHEMA = actual.CONSTRAINT_SCHEMA
                 AND tc.CONSTRAINT_NAME = actual.CONSTRAINT_NAME
                 AND tc.TABLE_NAME = expected.table_name
                 AND tc.CONSTRAINT_TYPE = 'CHECK'
                WHERE LEFT(LOWER(REPLACE(REPLACE(REPLACE(
                          actual.CHECK_CLAUSE, ' ', ''), '`', ''), '_utf8mb4', '')), 1) = '('
                  AND RIGHT(LOWER(REPLACE(REPLACE(REPLACE(
                          actual.CHECK_CLAUSE, ' ', ''), '`', ''), '_utf8mb4', '')), 1) = ')'
                  AND SUBSTRING(
                      LOWER(REPLACE(REPLACE(REPLACE(
                          actual.CHECK_CLAUSE, ' ', ''), '`', ''), '_utf8mb4', '')),
                      2,
                      CHAR_LENGTH(LOWER(REPLACE(REPLACE(REPLACE(
                          actual.CHECK_CLAUSE, ' ', ''), '`', ''), '_utf8mb4', ''))) - 2
                  ) = expected.expression
                  AND (SELECT COUNT(*)
                       FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS all_checks
                       WHERE all_checks.CONSTRAINT_SCHEMA = DATABASE()
                         AND all_checks.CONSTRAINT_TYPE = 'CHECK'
                         AND all_checks.TABLE_NAME IN (
                             'purchase_item_receipt_snapshots',
                             'purchase_item_delivery_discrepancy_snapshots',
                             'purchase_item_condition_classification_snapshots',
                             'purchase_item_condition_snapshots',
                             'purchase_item_content_snapshots',
                             'purchase_item_conversion_chains',
                             'purchase_item_conversion_snapshots'
                         )) = 19
            ) AS valid_check_constraints
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 010 post-migration validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")

    if len(values) != 6:
        raise RuntimeError(
            "Migration 010 validation returned an unexpected result."
        )

    try:
        actual = tuple(map(int, values))
    except ValueError as exc:
        raise RuntimeError(
            "Migration 010 validation returned invalid counts."
        ) from exc

    if actual != (7, 98, 1, 28, 18, 19):
        raise RuntimeError(
            "Migration 010 schema validation failed. "
            f"Expected (7, 98, 1, 28, 18, 19), got {actual}. "
            "Migration history must not be updated."
        )

def inspect_supplier_offer_review_history_state(database):
    """Detect clean, complete, or partial Migration 011 schema state."""
    sql = """
        SELECT
            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'supplier_offers'
               AND COLUMN_NAME = 'terms_version'),

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLES
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'supplier_offer_review_history'
               AND TABLE_TYPE = 'BASE TABLE'),

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA = DATABASE()
               AND TABLE_NAME = 'supplier_offers'
               AND CONSTRAINT_NAME =
                   'chk_supplier_offers_terms_version'),

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA = DATABASE()
               AND TABLE_NAME = 'supplier_offer_review_history'
               AND CONSTRAINT_NAME IN (
                   'fk_offer_review_history_offer',
                   'chk_offer_review_history_terms_version',
                   'chk_offer_review_history_status'
               )),

            (SELECT COUNT(DISTINCT INDEX_NAME)
             FROM INFORMATION_SCHEMA.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE()
               AND TABLE_NAME = 'supplier_offer_review_history'
               AND INDEX_NAME = 'idx_offer_review_history_current'),

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TRIGGERS
             WHERE TRIGGER_SCHEMA = DATABASE()
               AND TRIGGER_NAME IN (
                   'trg_supplier_offers_terms_version',
                   'trg_offer_review_history_no_update',
                   'trg_offer_review_history_no_delete'
               )),

            (SELECT COUNT(*)
             FROM INFORMATION_SCHEMA.TRIGGERS
             WHERE TRIGGER_SCHEMA = DATABASE()
               AND (
                   (
                       TRIGGER_NAME =
                           'trg_supplier_offers_terms_version'
                       AND EVENT_OBJECT_TABLE = 'supplier_offers'
                       AND EVENT_MANIPULATION = 'UPDATE'
                       AND ACTION_TIMING = 'BEFORE'
                   )
                   OR
                   (
                       TRIGGER_NAME =
                           'trg_offer_review_history_no_update'
                       AND EVENT_OBJECT_TABLE =
                           'supplier_offer_review_history'
                       AND EVENT_MANIPULATION = 'UPDATE'
                       AND ACTION_TIMING = 'BEFORE'
                   )
                   OR
                   (
                       TRIGGER_NAME =
                           'trg_offer_review_history_no_delete'
                       AND EVENT_OBJECT_TABLE =
                           'supplier_offer_review_history'
                       AND EVENT_MANIPULATION = 'DELETE'
                       AND ACTION_TIMING = 'BEFORE'
                   )
               ))
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 011 artifact inspection failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")

    if len(values) != 7:
        raise RuntimeError(
            "Migration 011 artifact inspection returned "
            "an unexpected result."
        )

    try:
        counts = tuple(int(value) for value in values)
    except ValueError as exc:
        raise RuntimeError(
            "Migration 011 artifact inspection returned invalid counts."
        ) from exc

    expected = (1, 1, 1, 3, 1, 3, 3)
    clean = (0, 0, 0, 0, 0, 0, 0)

    if counts == clean:
        return False

    if counts != expected:
        raise RuntimeError(
            "Partial or conflicting Migration 011 schema state detected. "
            f"Expected no artifacts or {expected}, got {counts}. "
            "Inspect the database manually; do not retry."
        )

    return True



def validate_supplier_offer_review_history_schema(database):
    """Validate Migration 011 schema definitions without checking backfill rows."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'supplier_offers'
                  AND COLUMN_NAME = 'terms_version'
                  AND LOWER(COLUMN_TYPE) = 'int unsigned'
                  AND IS_NULLABLE = 'NO'
                  AND COLUMN_DEFAULT = '1'
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'supplier_offer_review_history'
                  AND TABLE_TYPE = 'BASE TABLE'
                  AND ENGINE = 'InnoDB'
                  AND TABLE_COLLATION LIKE 'utf8mb4_%'
            ),

            (
                SELECT CASE
                    WHEN COUNT(*) = 12
                     AND (
                         SELECT COUNT(*)
                         FROM INFORMATION_SCHEMA.COLUMNS
                         WHERE TABLE_SCHEMA = DATABASE()
                           AND TABLE_NAME =
                               'supplier_offer_review_history'
                     ) = 12
                    THEN 12
                    ELSE 0
                END
                FROM (
                    SELECT 'id' AS column_name,
                           'bigint unsigned' AS column_type,
                           'NO' AS nullable,
                           NULL AS default_value,
                           1 AS auto_increment
                    UNION ALL SELECT 'supplier_offer_id',
                           'int unsigned', 'NO', NULL, 0
                    UNION ALL SELECT 'terms_version',
                           'int unsigned', 'NO', NULL, 0
                    UNION ALL SELECT 'package_evidence',
                           'varchar(500)', 'YES', NULL, 0
                    UNION ALL SELECT 'price_evidence',
                           'varchar(500)', 'YES', NULL, 0
                    UNION ALL SELECT 'moq_evidence',
                           'varchar(500)', 'YES', NULL, 0
                    UNION ALL SELECT 'review_status',
                           'varchar(20)', 'NO', 'PENDING', 0
                    UNION ALL SELECT 'reviewer',
                           'varchar(100)', 'YES', NULL, 0
                    UNION ALL SELECT 'reviewed_at',
                           'timestamp', 'YES', NULL, 0
                    UNION ALL SELECT 'review_notes',
                           'varchar(1000)', 'YES', NULL, 0
                    UNION ALL SELECT 'created_at',
                           'timestamp', 'NO', 'CURRENT_TIMESTAMP', 0
                    UNION ALL SELECT 'updated_at',
                           'timestamp', 'NO', 'CURRENT_TIMESTAMP', 0
                ) AS expected
                JOIN INFORMATION_SCHEMA.COLUMNS AS actual
                  ON actual.TABLE_SCHEMA = DATABASE()
                 AND actual.TABLE_NAME =
                     'supplier_offer_review_history'
                 AND actual.COLUMN_NAME = expected.column_name
                 AND LOWER(actual.COLUMN_TYPE) = expected.column_type
                 AND actual.IS_NULLABLE = expected.nullable
                 AND LOWER(
                     REPLACE(
                         COALESCE(actual.COLUMN_DEFAULT, '<null>'),
                         '()',
                         ''
                     )
                 ) = LOWER(
                     COALESCE(expected.default_value, '<null>')
                 )
                 AND (
                     (
                         expected.auto_increment = 1
                         AND LOWER(actual.EXTRA) LIKE '%auto_increment%'
                     )
                     OR
                     (
                         expected.auto_increment = 0
                         AND LOWER(actual.EXTRA) NOT LIKE '%auto_increment%'
                     )
                 )
                 AND LOWER(actual.EXTRA) NOT LIKE '%on update%'
            ),

            (
                SELECT COUNT(*)
                FROM (
                    SELECT INDEX_NAME
                    FROM INFORMATION_SCHEMA.STATISTICS
                    WHERE TABLE_SCHEMA = DATABASE()
                      AND TABLE_NAME = 'supplier_offer_review_history'
                      AND INDEX_NAME = 'PRIMARY'
                      AND NON_UNIQUE = 0
                    GROUP BY INDEX_NAME
                    HAVING COUNT(*) = 1
                       AND SUM(
                           CASE
                               WHEN SEQ_IN_INDEX = 1
                                AND COLUMN_NAME = 'id'
                                AND SUB_PART IS NULL
                               THEN 1 ELSE 0
                           END
                       ) = 1
                ) AS exact_primary_key
            ),

            (
                SELECT COUNT(*)
                FROM (
                    SELECT INDEX_NAME
                    FROM INFORMATION_SCHEMA.STATISTICS
                    WHERE TABLE_SCHEMA = DATABASE()
                      AND TABLE_NAME = 'supplier_offer_review_history'
                      AND INDEX_NAME = 'idx_offer_review_history_current'
                      AND NON_UNIQUE = 1
                      AND INDEX_TYPE = 'BTREE'
                    GROUP BY INDEX_NAME
                    HAVING COUNT(*) = 3
                       AND SUM(
                           CASE
                               WHEN SEQ_IN_INDEX = 1
                                AND COLUMN_NAME = 'supplier_offer_id'
                                AND SUB_PART IS NULL
                               THEN 1
                               WHEN SEQ_IN_INDEX = 2
                                AND COLUMN_NAME = 'terms_version'
                                AND SUB_PART IS NULL
                               THEN 1
                               WHEN SEQ_IN_INDEX = 3
                                AND COLUMN_NAME = 'id'
                                AND SUB_PART IS NULL
                               THEN 1
                               ELSE 0
                           END
                       ) = 3
                ) AS exact_history_index
            ),

            (
                SELECT COUNT(*)
                FROM (
                    SELECT k.CONSTRAINT_NAME
                    FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS k
                    JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS AS r
                      ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
                     AND r.TABLE_NAME = k.TABLE_NAME
                     AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                    JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc
                      ON tc.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
                     AND tc.TABLE_NAME = k.TABLE_NAME
                     AND tc.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                     AND tc.CONSTRAINT_TYPE = 'FOREIGN KEY'
                    WHERE k.CONSTRAINT_SCHEMA = DATABASE()
                      AND k.TABLE_NAME = 'supplier_offer_review_history'
                      AND k.CONSTRAINT_NAME =
                          'fk_offer_review_history_offer'
                      AND k.REFERENCED_TABLE_SCHEMA = DATABASE()
                      AND k.REFERENCED_TABLE_NAME = 'supplier_offers'
                      AND r.UPDATE_RULE = 'RESTRICT'
                      AND r.DELETE_RULE = 'RESTRICT'
                    GROUP BY k.CONSTRAINT_NAME
                    HAVING COUNT(*) = 1
                       AND SUM(
                           CASE
                               WHEN k.ORDINAL_POSITION = 1
                                AND k.COLUMN_NAME = 'supplier_offer_id'
                                AND k.REFERENCED_COLUMN_NAME = 'id'
                               THEN 1 ELSE 0
                           END
                       ) = 1
                ) AS exact_offer_foreign_key
            ),

            (
                SELECT COUNT(*)
                FROM (
                    SELECT expected.constraint_name
                    FROM (
                        SELECT
                            'supplier_offers' AS table_name,
                            'chk_supplier_offers_terms_version'
                                AS constraint_name,
                            'terms_version>0' AS expected_clause
                        UNION ALL SELECT
                            'supplier_offer_review_history',
                            'chk_offer_review_history_terms_version',
                            'terms_version>0'
                        UNION ALL SELECT
                            'supplier_offer_review_history',
                            'chk_offer_review_history_status',
                            CONCAT(
                                'review_statusin',
                                CHAR(39), 'pending', CHAR(39), ',',
                                CHAR(39), 'approved', CHAR(39), ',',
                                CHAR(39), 'rejected', CHAR(39)
                            )
                    ) AS expected
                    JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc
                      ON tc.CONSTRAINT_SCHEMA = DATABASE()
                     AND tc.TABLE_NAME = expected.table_name
                     AND tc.CONSTRAINT_NAME = expected.constraint_name
                     AND tc.CONSTRAINT_TYPE = 'CHECK'
                    JOIN INFORMATION_SCHEMA.CHECK_CONSTRAINTS AS cc
                      ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
                     AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
                    WHERE REPLACE(
                        REPLACE(
                            REPLACE(
                                REPLACE(
                                    REPLACE(
                                        REPLACE(
                                            LOWER(cc.CHECK_CLAUSE),
                                            '`',
                                            ''
                                        ),
                                        '_utf8mb4',
                                        ''
                                    ),
                                    CHAR(92),
                                    ''
                                ),
                                ' ',
                                ''
                            ),
                            '(',
                            ''
                        ),
                        ')',
                        ''
                    ) = expected.expected_clause
                ) AS exact_check_constraints
            ),

            (
                SELECT COUNT(*)
                FROM (
                    SELECT
                        TRIGGER_NAME,
                        EVENT_OBJECT_TABLE,
                        EVENT_MANIPULATION,
                        ACTION_TIMING,
                        LOWER(
                            REPLACE(
                                REPLACE(
                                    REPLACE(
                                        REPLACE(
                                            REPLACE(ACTION_STATEMENT, ' ', ''),
                                            CHAR(9),
                                            ''
                                        ),
                                        CHAR(10),
                                        ''
                                    ),
                                    CHAR(13),
                                    ''
                                ),
                                '`',
                                ''
                            )
                        ) AS body
                    FROM INFORMATION_SCHEMA.TRIGGERS
                    WHERE TRIGGER_SCHEMA = DATABASE()
                      AND TRIGGER_NAME IN (
                          'trg_supplier_offers_terms_version',
                          'trg_offer_review_history_no_update',
                          'trg_offer_review_history_no_delete'
                      )
                ) AS trigger_rows
                WHERE
                    (
                        TRIGGER_NAME = 'trg_supplier_offers_terms_version'
                        AND EVENT_OBJECT_TABLE = 'supplier_offers'
                        AND EVENT_MANIPULATION = 'UPDATE'
                        AND ACTION_TIMING = 'BEFORE'
                        AND LOCATE(
                            'new.supplier_id<=>old.supplier_id',
                            body
                        ) > 0
                        AND LOCATE(
                            'new.product_id<=>old.product_id',
                            body
                        ) > 0
                        AND LOCATE(
                            'new.package_specification_id<=>old.package_specification_id',
                            body
                        ) > 0
                        AND LOCATE(
                            'new.minimum_order_quantity<=>old.minimum_order_quantity',
                            body
                        ) > 0
                        AND LOCATE(
                            'new.purchase_price<=>old.purchase_price',
                            body
                        ) > 0
                        AND LOCATE(
                            'old.terms_version=4294967295',
                            body
                        ) > 0
                        AND LOCATE(
                            'new.terms_version=old.terms_version+1',
                            body
                        ) > 0
                        AND LOCATE(
                            'new.terms_version=old.terms_version',
                            body
                        ) > 0
                    )
                    OR
                    (
                        TRIGGER_NAME IN (
                            'trg_offer_review_history_no_update',
                            'trg_offer_review_history_no_delete'
                        )
                        AND EVENT_OBJECT_TABLE =
                            'supplier_offer_review_history'
                        AND ACTION_TIMING = 'BEFORE'
                        AND (
                            (
                                TRIGGER_NAME =
                                    'trg_offer_review_history_no_update'
                                AND EVENT_MANIPULATION = 'UPDATE'
                            )
                            OR
                            (
                                TRIGGER_NAME =
                                    'trg_offer_review_history_no_delete'
                                AND EVENT_MANIPULATION = 'DELETE'
                            )
                        )
                        AND LOCATE('signalsqlstate', body) > 0
                        AND LOCATE(
                            'supplierofferreviewhistoryisimmutable',
                            body
                        ) > 0
                    )
            ),

            (
                SELECT COUNT(*)
                FROM supplier_offers
                WHERE terms_version < 1
            )
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 011 schema validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")

    if len(values) != 9:
        raise RuntimeError(
            "Migration 011 schema validation returned an unexpected result."
        )

    try:
        actual = tuple(int(value) for value in values)
    except ValueError as exc:
        raise RuntimeError(
            "Migration 011 schema validation returned invalid counts."
        ) from exc

    expected = (1, 1, 12, 1, 1, 1, 3, 3, 0)

    if actual != expected:
        raise RuntimeError(
            "Migration 011 schema validation failed. "
            f"Expected {expected}, got {actual}. "
            "Migration history must not be updated."
        )


def validate_supplier_offer_review_history_backfill(database):
    """Validate exact one-time preservation of legacy review rows."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM supplier_offer_reviews AS legacy
                WHERE (
                    SELECT COUNT(*)
                    FROM supplier_offer_review_history AS history
                    WHERE history.supplier_offer_id =
                        legacy.supplier_offer_id
                      AND history.terms_version = 1
                      AND history.package_evidence
                          <=> legacy.package_evidence
                      AND history.price_evidence
                          <=> legacy.price_evidence
                      AND history.moq_evidence
                          <=> legacy.moq_evidence
                      AND history.review_status
                          <=> legacy.review_status
                      AND history.reviewer
                          <=> legacy.reviewer
                      AND history.reviewed_at
                          <=> legacy.reviewed_at
                      AND history.review_notes
                          <=> legacy.review_notes
                      AND history.created_at
                          <=> legacy.created_at
                      AND history.updated_at
                          <=> legacy.updated_at
                ) <> 1
            ),

            (
                SELECT COUNT(*)
                FROM supplier_offer_review_history AS history
                LEFT JOIN supplier_offer_reviews AS legacy
                  ON legacy.supplier_offer_id =
                     history.supplier_offer_id
                 AND history.package_evidence
                     <=> legacy.package_evidence
                 AND history.price_evidence
                     <=> legacy.price_evidence
                 AND history.moq_evidence
                     <=> legacy.moq_evidence
                 AND history.review_status
                     <=> legacy.review_status
                 AND history.reviewer
                     <=> legacy.reviewer
                 AND history.reviewed_at
                     <=> legacy.reviewed_at
                 AND history.review_notes
                     <=> legacy.review_notes
                 AND history.created_at
                     <=> legacy.created_at
                 AND history.updated_at
                     <=> legacy.updated_at
                WHERE history.terms_version = 1
                  AND legacy.supplier_offer_id IS NULL
            )
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 011 backfill validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")

    if len(values) != 2:
        raise RuntimeError(
            "Migration 011 backfill validation returned an unexpected result."
        )

    try:
        actual = tuple(int(value) for value in values)
    except ValueError as exc:
        raise RuntimeError(
            "Migration 011 backfill validation returned invalid counts."
        ) from exc

    if actual != (0, 0):
        raise RuntimeError(
            "Migration 011 legacy review backfill is incomplete or contains "
            f"unexpected version-1 rows. Expected (0, 0), got {actual}. "
            "Migration history must not be updated."
        )

def check_supplier_offer_review_history_preflight(database):
    """Reject unsafe source schemas and existing Migration 011 artifacts."""
    migration_complete = inspect_supplier_offer_review_history_state(database)

    if migration_complete:
        raise RuntimeError(
            "Migration 011 schema artifacts already exist. "
            "Expected a clean state before DDL. "
            "Inspect the database manually before retrying."
        )

    validate_supplier_offer_review_history_source_schema(database)

def validate_supplier_offer_review_history_source_schema(database):
    """Validate legacy supplier-offer tables before Migration 011 DDL."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_TYPE = 'BASE TABLE'
                  AND TABLE_NAME IN (
                      'supplier_offers',
                      'supplier_offer_reviews'
                  )
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'supplier_offers'
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'supplier_offer_reviews'
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'supplier_offers'
                  AND (
                      (CONSTRAINT_NAME = 'PRIMARY'
                       AND CONSTRAINT_TYPE = 'PRIMARY KEY')
                      OR
                      (CONSTRAINT_NAME = 'uq_supplier_product_package'
                       AND CONSTRAINT_TYPE = 'UNIQUE')
                      OR
                      (CONSTRAINT_NAME IN (
                          'fk_supplier_offers_supplier',
                          'fk_supplier_offers_product',
                          'fk_supplier_offers_package_specification'
                       ) AND CONSTRAINT_TYPE = 'FOREIGN KEY')
                      OR
                      (CONSTRAINT_NAME IN (
                          'chk_supplier_offers_moq',
                          'chk_supplier_offers_price'
                       ) AND CONSTRAINT_TYPE = 'CHECK')
                  )
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'supplier_offer_reviews'
                  AND (
                      (CONSTRAINT_NAME = 'PRIMARY'
                       AND CONSTRAINT_TYPE = 'PRIMARY KEY')
                      OR
                      (CONSTRAINT_NAME = 'fk_offer_reviews_offer'
                       AND CONSTRAINT_TYPE = 'FOREIGN KEY')
                      OR
                      (CONSTRAINT_NAME = 'chk_offer_review_status'
                       AND CONSTRAINT_TYPE = 'CHECK')
                  )
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND (
                      (
                          TABLE_NAME = 'supplier_offers'
                          AND REFERENCED_TABLE_NAME IS NOT NULL
                          AND (
                              (CONSTRAINT_NAME = 'fk_supplier_offers_supplier'
                               AND REFERENCED_TABLE_NAME = 'suppliers'
                               AND COLUMN_NAME = 'supplier_id')
                              OR
                              (CONSTRAINT_NAME = 'fk_supplier_offers_product'
                               AND REFERENCED_TABLE_NAME = 'products'
                               AND COLUMN_NAME = 'product_id')
                              OR
                              (CONSTRAINT_NAME =
                               'fk_supplier_offers_package_specification'
                               AND REFERENCED_TABLE_NAME =
                                   'package_specifications'
                               AND COLUMN_NAME = 'package_specification_id')
                          )
                      )
                      OR
                      (
                          TABLE_NAME = 'supplier_offer_reviews'
                          AND CONSTRAINT_NAME = 'fk_offer_reviews_offer'
                          AND COLUMN_NAME = 'supplier_offer_id'
                          AND REFERENCED_TABLE_NAME = 'supplier_offers'
                          AND REFERENCED_COLUMN_NAME = 'id'
                      )
                  )
            ),

            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.CHECK_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND CONSTRAINT_NAME IN (
                      'chk_supplier_offers_moq',
                      'chk_supplier_offers_price',
                      'chk_offer_review_status'
                  )
            ),

            (
                SELECT COUNT(*)
                FROM supplier_offer_reviews AS reviews
                LEFT JOIN supplier_offers AS offers
                    ON offers.id = reviews.supplier_offer_id
                WHERE offers.id IS NULL
            )
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 011 source-schema preflight failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")

    if len(values) != 8:
        raise RuntimeError(
            "Migration 011 source-schema preflight returned "
            "an unexpected result."
        )

    try:
        actual = tuple(int(value) for value in values)
    except ValueError as exc:
        raise RuntimeError(
            "Migration 011 source-schema preflight returned invalid counts."
        ) from exc

    expected = (2, 9, 10, 7, 3, 4, 3, 0)

    if actual != expected:
        raise RuntimeError(
            "Migration 011 legacy source schema or data is invalid. "
            f"Expected {expected}, got {actual}. "
            "No migration DDL should be executed."
        )

def recover_supplier_offer_review_history_migration(database, safe_version):
    """Validate and record an already-completed Migration 011."""
    validate_supplier_offer_review_history_schema(database)
    validate_supplier_offer_review_history_backfill(database)

    result = run_mysql(
        database,
        "INSERT INTO schema_migrations (version) "
        f"VALUES ('{safe_version}')",
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Migration 011 recovery validation passed, "
            "but migration tracking failed.\n"
            + result.stderr.strip()
        )

    print(
        "RECOVERED: Migration 011 validated and recorded "
        "without re-executing its SQL."
    )

def validate_purchase_offer_terms_snapshot_migration(database):
    """Verify the Migration 012 column and CHECK constraint before recording."""
    sql = """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'purchase_item_offer_snapshots'
                  AND COLUMN_NAME = 'offer_terms_version_snapshot'
                  AND LOWER(COLUMN_TYPE) = 'int unsigned'
                  AND IS_NULLABLE = 'YES'
            ),
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'purchase_item_offer_snapshots'
                  AND CONSTRAINT_NAME =
                      'chk_purchase_offer_snapshot_terms_version'
                  AND CONSTRAINT_TYPE = 'CHECK'
            )
    """
    result = run_mysql(database, sql)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 012 post-migration validation failed: "
            + result.stderr.strip()
        )

    values = result.stdout.strip().split("\t")
    if len(values) != 2:
        raise RuntimeError(
            "Migration 012 validation returned an unexpected result."
        )
    try:
        actual = tuple(map(int, values))
    except ValueError as exc:
        raise RuntimeError(
            "Migration 012 validation returned invalid counts."
        ) from exc
    if actual != (1, 1):
        raise RuntimeError(
            "Migration 012 schema validation failed: "
            f"column_and_constraint_counts={actual}, expected=(1, 1). "
            "Migration history was not updated."
        )



def validate_purchase_snapshot_immutability_migration(database):
    """Verify both append-only triggers exist for all 12 snapshot tables."""
    expected_triggers = [
        "trg_pi_offer_snapshots_no_update", "trg_pi_offer_snapshots_no_delete",
        "trg_pi_package_snapshots_no_update", "trg_pi_package_snapshots_no_delete",
        "trg_pi_package_content_snapshots_no_update", "trg_pi_package_content_snapshots_no_delete",
        "trg_pf_components_no_update", "trg_pf_components_no_delete",
        "trg_pf_component_allocations_no_update", "trg_pf_component_allocations_no_delete",
        "trg_pi_receipt_snapshots_no_update", "trg_pi_receipt_snapshots_no_delete",
        "trg_pi_delivery_discrepancy_snapshots_no_update", "trg_pi_delivery_discrepancy_snapshots_no_delete",
        "trg_pi_condition_classification_snapshots_no_update", "trg_pi_condition_classification_snapshots_no_delete",
        "trg_pi_condition_snapshots_no_update", "trg_pi_condition_snapshots_no_delete",
        "trg_pi_content_snapshots_no_update", "trg_pi_content_snapshots_no_delete",
        "trg_pi_conversion_chains_no_update", "trg_pi_conversion_chains_no_delete",
        "trg_pi_conversion_snapshots_no_update", "trg_pi_conversion_snapshots_no_delete",
    ]
    names = ", ".join("'" + name + "'" for name in expected_triggers)
    result = run_mysql(database, f"""
        SELECT COUNT(*)
        FROM INFORMATION_SCHEMA.TRIGGERS
        WHERE TRIGGER_SCHEMA = DATABASE()
          AND TRIGGER_NAME IN ({names})
          AND ACTION_TIMING = 'BEFORE'
          AND EVENT_MANIPULATION IN ('UPDATE', 'DELETE')
    """)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 013 trigger validation failed: " + result.stderr.strip()
        )
    try:
        actual = int(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(
            "Migration 013 trigger validation returned an invalid count."
        ) from exc
    if actual != len(expected_triggers):
        raise RuntimeError(
            "Migration 013 schema validation failed: "
            f"trigger_count={actual}, expected={len(expected_triggers)}. "
            "Migration history was not updated."
        )


def validate_purchase_inline_snapshot_immutability_migration(database):
    """Verify header and line inline snapshot protection triggers exist."""
    expected_triggers = {
        "trg_purchases_inline_snapshot_immutable": "UPDATE",
        "trg_purchase_items_inline_snapshot_immutable": "UPDATE",
        "trg_purchase_financial_allocations_header_only": "INSERT",
        "trg_purchases_inline_snapshot_no_delete": "DELETE",
        "trg_purchase_items_inline_snapshot_no_delete": "DELETE",
    }
    names = ", ".join("'" + name + "'" for name in expected_triggers)
    event_checks = " OR ".join(
        f"(TRIGGER_NAME = '{name}' AND EVENT_MANIPULATION = '{event}')"
        for name, event in expected_triggers.items()
    )
    result = run_mysql(database, f"""
        SELECT COUNT(*)
        FROM INFORMATION_SCHEMA.TRIGGERS
        WHERE TRIGGER_SCHEMA = DATABASE()
          AND TRIGGER_NAME IN ({names})
          AND ACTION_TIMING = 'BEFORE'
          AND ({event_checks})
    """)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 014 trigger validation failed: " + result.stderr.strip()
        )
    try:
        actual = int(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(
            "Migration 014 trigger validation returned an invalid count."
        ) from exc
    if actual != len(expected_triggers):
        raise RuntimeError(
            "Migration 014 schema validation failed: "
            f"trigger_count={actual}, expected={len(expected_triggers)}. "
            "Migration history was not updated."
        )




def inspect_indian_gst_purchase_documents_state(database):
    """Inspect Migration 015 artifacts without modifying the database."""
    result = run_mysql(database, """
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME IN (
                      'business_gst_profile',
                      'purchase_tax_documents',
                      'purchase_document_item_tax_details'
                  )
            ),
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TRIGGERS
                WHERE TRIGGER_SCHEMA = DATABASE()
                  AND TRIGGER_NAME IN (
                      'trg_purchase_tax_documents_no_update',
                      'trg_purchase_tax_documents_no_delete',
                      'trg_purchase_document_item_tax_details_no_update',
                      'trg_purchase_document_item_tax_details_no_delete'
                  )
            )
    """)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 015 artifact inspection failed: " + result.stderr.strip()
        )
    try:
        table_count, trigger_count = map(
            int, result.stdout.strip().split("\t")
        )
    except (TypeError, ValueError) as exc:
        raise RuntimeError(
            "Migration 015 artifact inspection returned an invalid result."
        ) from exc

    if table_count not in (0, 3) or trigger_count not in (0, 4):
        raise RuntimeError(
            "Migration 015 has a partial schema state: "
            f"tables={table_count}/3, triggers={trigger_count}/4. "
            "Inspect the database manually before retrying."
        )
    if table_count == 0 and trigger_count != 0:
        raise RuntimeError(
            "Migration 015 has triggers without its tables. "
            "Inspect the database manually before retrying."
        )
    if table_count == 3 and trigger_count not in (0, 4):
        raise RuntimeError(
            "Migration 015 tables exist with incomplete immutability triggers. "
            "Inspect the database manually before retrying."
        )
    return table_count, trigger_count


def validate_indian_gst_purchase_documents_migration(database):
    """Verify the Migration 015 tables, required columns and immutability triggers."""
    required_columns = {
        "business_gst_profile": {
            "gstin", "legal_name", "state_code", "pincode",
        },
        "purchase_tax_documents": {
            "purchase_id", "document_role", "document_type", "issuer_role",
            "document_number", "document_date", "supplier_gstin_snapshot",
            "recipient_gstin_snapshot", "place_of_supply_state_code",
            "reverse_charge_applicable", "rcm_supply_type", "e_invoice_status",
            "irn", "acknowledgement_number", "acknowledgement_date",
            "signed_qr_payload",
        },
        "purchase_document_item_tax_details": {
            "purchase_item_id", "purchase_id", "hsn_sac_code",
            "invoice_description", "invoice_quantity", "invoice_uqc",
            "invoice_unit_price", "taxable_value",
        },
    }
    expected_triggers = {
        "trg_purchase_tax_documents_no_update": "UPDATE",
        "trg_purchase_tax_documents_no_delete": "DELETE",
        "trg_purchase_document_item_tax_details_no_update": "UPDATE",
        "trg_purchase_document_item_tax_details_no_delete": "DELETE",
    }
    table_names = ", ".join("'" + name + "'" for name in required_columns)
    trigger_names = ", ".join("'" + name + "'" for name in expected_triggers)
    column_conditions = " OR ".join(
        f"(TABLE_NAME = '{table}' AND COLUMN_NAME IN ("
        + ", ".join("'" + column + "'" for column in columns)
        + "))"
        for table, columns in required_columns.items()
    )
    trigger_conditions = " OR ".join(
        f"(TRIGGER_NAME = '{name}' AND EVENT_MANIPULATION = '{event}')"
        for name, event in expected_triggers.items()
    )
    result = run_mysql(database, f"""
        SELECT
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME IN ({table_names})
            ),
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND ({column_conditions})
            ),
            (
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.TRIGGERS
                WHERE TRIGGER_SCHEMA = DATABASE()
                  AND TRIGGER_NAME IN ({trigger_names})
                  AND ACTION_TIMING = 'BEFORE'
                  AND ({trigger_conditions})
            )
    """)
    if result.returncode != 0:
        raise RuntimeError(
            "Migration 015 schema validation failed: " + result.stderr.strip()
        )
    try:
        table_count, column_count, trigger_count = map(
            int, result.stdout.strip().split("\t")
        )
    except (TypeError, ValueError) as exc:
        raise RuntimeError(
            "Migration 015 schema validation returned an invalid result."
        ) from exc

    expected_column_count = sum(map(len, required_columns.values()))
    if (
        table_count != len(required_columns)
        or column_count != expected_column_count
        or trigger_count != len(expected_triggers)
    ):
        raise RuntimeError(
            "Migration 015 schema validation failed: "
            f"tables={table_count}/{len(required_columns)}, "
            f"columns={column_count}/{expected_column_count}, "
            f"triggers={trigger_count}/{len(expected_triggers)}. "
            "Migration history was not updated."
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
        "010_purchase_receipt_and_conversion_snapshots.sql": {
            "purchase_item_receipt_snapshots",
            "purchase_item_delivery_discrepancy_snapshots",
            "purchase_item_condition_classification_snapshots",
            "purchase_item_condition_snapshots",
            "purchase_item_content_snapshots",
            "purchase_item_conversion_chains",
            "purchase_item_conversion_snapshots",
        },
        "011_supplier_offer_review_history.sql": {
            "supplier_offer_review_history",
        },
        # Migration 012 alters a table created by migration 009; it does not
        # create a new table and must not participate in table-presence checks.
        "012_purchase_offer_terms_version_snapshot.sql": set(),
        "013_purchase_snapshot_immutability.sql": set(),
        "014_purchase_inline_snapshot_immutability.sql": set(),
        "015_indian_gst_purchase_documents.sql": {
            "business_gst_profile",
            "purchase_tax_documents",
            "purchase_document_item_tax_details",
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

    # Detect complete or partial Migration 011 artifacts before history checks.
    try:
        inspect_supplier_offer_review_history_state(database)
    except RuntimeError as exc:
        parser.error(str(exc))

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

        if (
            "015_indian_gst_purchase_documents.sql" in migration_versions
            and "015_indian_gst_purchase_documents.sql" not in recorded_versions
        ):
            table_count, trigger_count = (
                inspect_indian_gst_purchase_documents_state(database)
            )
            if table_count or trigger_count:
                parser.error(
                    "Migration 015 artifacts exist but its version is not recorded. "
                    "Inspect the database manually before retrying."
                )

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
            elif version == "009_purchase_commercial_snapshots.sql":
                try:
                    validate_purchase_commercial_snapshot_migration(database)
                except RuntimeError as exc:
                    parser.error(str(exc))
            elif version == "010_purchase_receipt_and_conversion_snapshots.sql":
                try:
                    validate_purchase_receipt_snapshot_migration(database)
                except RuntimeError as exc:
                    parser.error(str(exc))

        for version, expected_tables in migration_table_groups.items():
            if (
                expected_tables
                and expected_tables.issubset(existing_tables)
                and version not in recorded_versions
                and not (
                    version == "011_supplier_offer_review_history.sql"
                    and inspect_supplier_offer_review_history_state(database)
                )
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
            if version == "011_supplier_offer_review_history.sql":
                # A recorded migration is validated as an installed schema.
                # The legacy source table is mutable and may have been cleaned
                # up after the one-time backfill, so do not re-run the
                # historical source-to-history comparison on every startup.
                validate_supplier_offer_review_history_schema(database)
            elif version == "012_purchase_offer_terms_version_snapshot.sql":
                validate_purchase_offer_terms_snapshot_migration(database)
            elif version == "013_purchase_snapshot_immutability.sql":
                validate_purchase_snapshot_immutability_migration(database)
            elif version == "014_purchase_inline_snapshot_immutability.sql":
                validate_purchase_inline_snapshot_immutability_migration(database)
            elif version == "015_indian_gst_purchase_documents.sql":
                validate_indian_gst_purchase_documents_migration(database)

            print(f"SKIP: {version} already recorded")
            continue

        if version == "005_unit_conversion_dimension_integrity.sql":
            check_unit_conversion_preflight(database)
        elif version == "007_nested_package_specifications.sql":
            check_nested_package_migration_preflight(database)
        elif version == "008_product_inventory_units.sql":
            check_product_inventory_unit_preflight(database)
        elif version == "009_purchase_commercial_snapshots.sql":
            check_purchase_commercial_snapshot_preflight(database)
        elif version == "010_purchase_receipt_and_conversion_snapshots.sql":
            check_purchase_receipt_snapshot_preflight(database)
        elif version == "011_supplier_offer_review_history.sql":
            migration_complete = inspect_supplier_offer_review_history_state(
                database
            )

            if migration_complete:
                print(
                    "RECOVERY: Migration 011 schema already exists. "
                    "Validating before recording."
                )

                recover_supplier_offer_review_history_migration(
                    database,
                    safe_version,
                )
                continue

            validate_supplier_offer_review_history_source_schema(database)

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
        elif version == "009_purchase_commercial_snapshots.sql":
            validate_purchase_commercial_snapshot_migration(database)
        elif version == "010_purchase_receipt_and_conversion_snapshots.sql":
            validate_purchase_receipt_snapshot_migration(database)
        elif version == "011_supplier_offer_review_history.sql":
            validate_supplier_offer_review_history_schema(database)
            validate_supplier_offer_review_history_backfill(database)
        elif version == "012_purchase_offer_terms_version_snapshot.sql":
            validate_purchase_offer_terms_snapshot_migration(database)
        elif version == "013_purchase_snapshot_immutability.sql":
            validate_purchase_snapshot_immutability_migration(database)
        elif version == "014_purchase_inline_snapshot_immutability.sql":
            validate_purchase_inline_snapshot_immutability_migration(database)
        elif version == "015_indian_gst_purchase_documents.sql":
            validate_indian_gst_purchase_documents_migration(database)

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
