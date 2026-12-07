"""Opt-in MySQL integration tests for unit conversion calculations."""

import os
import uuid
from decimal import Decimal

import pytest

from app.services.unit_conversion_service import UnitConversionService
from tests.integration.test_database import (
    DatabaseAdapter,
    connect_test_database,
)


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MYSQL_INTEGRATION_TESTS") != "1",
    reason="MySQL integration tests require explicit opt-in.",
)


@pytest.fixture
def conversion_environment():
    """Create isolated units and conversion records with scoped cleanup."""
    connection = connect_test_database()
    db = DatabaseAdapter(connection)
    service = UnitConversionService(db)

    cursor = None
    created = {
        "unit_ids": [],
        "conversion_ids": [],
    }

    token = uuid.uuid4().hex[:12]

    def insert_one(query, params):
        nonlocal cursor
        cursor = db.execute(query, params)
        inserted_id = cursor.lastrowid
        cursor.close()
        cursor = None
        return inserted_id

    try:
        units = {}

        for label, unit_type in (
            ("A", "MASS"),
            ("B", "MASS"),
            ("C", "MASS"),
            ("D", "COUNT"),
        ):
            unit_id = insert_one(
                """
                INSERT INTO units (name, code, unit_type)
                VALUES (%s, %s, %s)
                """,
                (
                    f"IT Conversion {label} {token}",
                    f"ITCV_{label}_{token}",
                    unit_type,
                ),
            )
            created["unit_ids"].append(unit_id)
            units[label] = unit_id

        def add_conversion(from_label, to_label, factor):
            from_id = units[from_label]
            to_id = units[to_label]

            conversion_id = insert_one(
                """
                INSERT INTO unit_conversions (
                    from_unit_id,
                    to_unit_id,
                    conversion_factor,
                    from_unit_type,
                    to_unit_type
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    from_id,
                    to_id,
                    Decimal(factor),
                    "MASS",
                    "MASS",
                ),
            )
            created["conversion_ids"].append(conversion_id)

        add_conversion("A", "B", "1000")
        add_conversion("B", "C", "1000")

        db.commit()

        yield {
            "service": service,
            "units": units,
        }

    finally:
        if cursor is not None:
            cursor.close()

        try:
            cleanup = connection.cursor()
            try:
                for conversion_id in created["conversion_ids"]:
                    cleanup.execute(
                        "DELETE FROM unit_conversions WHERE id = %s",
                        (conversion_id,),
                    )

                for unit_id in created["unit_ids"]:
                    cleanup.execute(
                        "DELETE FROM units WHERE id = %s",
                        (unit_id,),
                    )

                connection.commit()
            finally:
                cleanup.close()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()


def test_direct_reverse_and_multi_step_conversions(conversion_environment):
    service = conversion_environment["service"]
    units = conversion_environment["units"]

    assert service.convert(
        Decimal("2"),
        units["A"],
        units["B"],
    ) == Decimal("2000")

    assert service.convert(
        Decimal("2000"),
        units["B"],
        units["A"],
    ) == Decimal("2")

    assert service.convert(
        Decimal("2"),
        units["A"],
        units["C"],
    ) == Decimal("2000000")


def test_incompatible_dimensions_are_rejected(conversion_environment):
    service = conversion_environment["service"]
    units = conversion_environment["units"]

    with pytest.raises(ValueError, match="incompatible"):
        service.convert(
            Decimal("1"),
            units["A"],
            units["D"],
        )


def test_same_unit_conversion_does_not_require_conversion_records(
    conversion_environment,
):
    service = conversion_environment["service"]
    units = conversion_environment["units"]

    assert service.convert(
        Decimal("12.5"),
        units["A"],
        units["A"],
    ) == Decimal("12.5")
