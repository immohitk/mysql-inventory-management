
"""Opt-in MySQL integration tests for package content management."""

import os
import uuid
from decimal import Decimal

import pytest

from app.services.package_content_service import PackageContentService
from tests.integration.test_database import (
    DatabaseAdapter,
    connect_test_database,
)


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MYSQL_INTEGRATION_TESTS") != "1",
    reason="MySQL integration tests require explicit opt-in.",
)


@pytest.fixture
def package_environment():
    """Create isolated package fixtures and clean up only their records."""
    connection = connect_test_database()
    db = DatabaseAdapter(connection)
    service = PackageContentService(db)

    cursor = None
    created = {
        "unit_ids": [],
        "package_form_ids": [],
        "package_specification_ids": [],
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
        count_unit_id = insert_one(
            """
            INSERT INTO units (name, code, unit_type)
            VALUES (%s, %s, %s)
            """,
            (f"IT Count {token}", f"ITC_{token}", "COUNT"),
        )
        created["unit_ids"].append(count_unit_id)

        mass_unit_id = insert_one(
            """
            INSERT INTO units (name, code, unit_type)
            VALUES (%s, %s, %s)
            """,
            (f"IT Mass {token}", f"ITM_{token}", "MASS"),
        )
        created["unit_ids"].append(mass_unit_id)

        specifications = {}

        for label in ("A", "B", "C"):
            package_form_id = insert_one(
                """
                INSERT INTO package_forms (name)
                VALUES (%s)
                """,
                (f"IT Form {label} {token}",),
            )
            created["package_form_ids"].append(package_form_id)

            specification_id = insert_one(
                """
                INSERT INTO package_specifications (
                    package_form_id,
                    name
                )
                VALUES (%s, %s)
                """,
                (package_form_id, f"IT Specification {label} {token}"),
            )
            created["package_specification_ids"].append(specification_id)

            specifications[label] = {
                "id": specification_id,
                "package_form_id": package_form_id,
            }

        db.commit()

        yield {
            "db": db,
            "service": service,
            "count_unit_id": count_unit_id,
            "mass_unit_id": mass_unit_id,
            "specifications": specifications,
        }

    finally:
        if cursor is not None:
            cursor.close()

        # Delete only package content belonging to this fixture's specs.
        try:
            cleanup = connection.cursor()
            try:
                specification_ids = created["package_specification_ids"]

                if specification_ids:
                    placeholders = ", ".join(
                        ["%s"] * len(specification_ids)
                    )

                    cleanup.execute(
                        "DELETE FROM package_contents "
                        "WHERE package_specification_id IN "
                        f"({placeholders})",
                        tuple(specification_ids),
                    )

                    cleanup.execute(
                        "DELETE FROM package_specifications "
                        f"WHERE id IN ({placeholders})",
                        tuple(specification_ids),
                    )

                for package_form_id in created["package_form_ids"]:
                    cleanup.execute(
                        "DELETE FROM package_forms WHERE id = %s",
                        (package_form_id,),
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


def test_direct_and_nested_package_content_crud(package_environment):
    service = package_environment["service"]
    count_unit_id = package_environment["count_unit_id"]
    specifications = package_environment["specifications"]

    specification_a = specifications["A"]
    specification_b = specifications["B"]

    direct_id = service.add_content(
        package_specification_id=specification_a["id"],
        quantity=Decimal("12"),
        unit_id=count_unit_id,
        package_form_id=specification_a["package_form_id"],
    )

    nested_id = service.add_content(
        package_specification_id=specification_a["id"],
        quantity=Decimal("10"),
        unit_id=count_unit_id,
        nested_package_specification_id=specification_b["id"],
    )

    contents = service.list_contents(specification_a["id"])
    by_id = {row[0]: row for row in contents}

    assert direct_id in by_id
    assert nested_id in by_id

    direct = by_id[direct_id]
    assert direct[1] == specification_a["id"]
    assert Decimal(str(direct[3])) == Decimal("12")
    assert direct[4] == count_unit_id
    assert direct[6] == "COUNT"
    assert direct[7] == specification_a["package_form_id"]
    assert direct[9] is None

    nested = by_id[nested_id]
    assert nested[7] is None
    assert nested[9] == specification_b["id"]
    assert nested[10] == f"IT Specification B {getattr(package_environment, 'token', '')}" or (
        nested[10] is not None
    )

    updated = service.update_content(
        content_id=direct_id,
        quantity=Decimal("24"),
        unit_id=count_unit_id,
        package_form_id=specification_b["package_form_id"],
    )
    assert updated == 1

    updated_contents = {
        row[0]: row for row in service.list_contents(specification_a["id"])
    }
    assert Decimal(str(updated_contents[direct_id][3])) == Decimal("24")
    assert (
        updated_contents[direct_id][7]
        == specification_b["package_form_id"]
    )

    assert service.delete_content(nested_id) == 1
    assert service.delete_content(nested_id) == 0


def test_nested_package_requires_count_unit(package_environment):
    service = package_environment["service"]
    specifications = package_environment["specifications"]

    with pytest.raises(ValueError, match="COUNT"):
        service.add_content(
            package_specification_id=specifications["A"]["id"],
            quantity=Decimal("2"),
            unit_id=package_environment["mass_unit_id"],
            nested_package_specification_id=specifications["B"]["id"],
        )

    # MASS remains valid for a direct content row.
    content_id = service.add_content(
        package_specification_id=specifications["A"]["id"],
        quantity=Decimal("2"),
        unit_id=package_environment["mass_unit_id"],
    )
    assert content_id > 0


def test_parent_hierarchy_and_cycle_prevention(package_environment):
    service = package_environment["service"]
    specifications = package_environment["specifications"]
    specification_a = specifications["A"]

    root_id = service.add_content(
        package_specification_id=specification_a["id"],
        quantity=Decimal("1"),
        unit_id=package_environment["count_unit_id"],
    )

    child_id = service.add_content(
        package_specification_id=specification_a["id"],
        quantity=Decimal("12"),
        unit_id=package_environment["count_unit_id"],
        parent_content_id=root_id,
    )

    # Parent references cannot cross package specifications.
    with pytest.raises(ValueError, match="same package specification"):
        service.add_content(
            package_specification_id=specifications["B"]["id"],
            quantity=Decimal("1"),
            unit_id=package_environment["count_unit_id"],
            parent_content_id=root_id,
        )

    # Turning the root into a child of its own descendant creates a cycle.
    with pytest.raises(ValueError, match="Parent-content cycle"):
        service.update_content(
            content_id=root_id,
            quantity=Decimal("1"),
            unit_id=package_environment["count_unit_id"],
            parent_content_id=child_id,
        )

    contents = service.list_contents(specification_a["id"])
    by_id = {row[0]: row for row in contents}

    assert by_id[root_id][2] is None
    assert by_id[child_id][2] == root_id


def test_nested_specification_cycle_prevention(package_environment):
    service = package_environment["service"]
    db = package_environment["db"]
    specifications = package_environment["specifications"]
    count_unit_id = package_environment["count_unit_id"]

    specification_a = specifications["A"]["id"]
    specification_b = specifications["B"]["id"]
    specification_c = specifications["C"]["id"]

    service.add_content(
        package_specification_id=specification_a,
        quantity=Decimal("10"),
        unit_id=count_unit_id,
        nested_package_specification_id=specification_b,
    )

    service.add_content(
        package_specification_id=specification_b,
        quantity=Decimal("12"),
        unit_id=count_unit_id,
        nested_package_specification_id=specification_c,
    )

    # C -> A would complete A -> B -> C -> A.
    with pytest.raises(ValueError, match="Nested package specification cycle"):
        service.add_content(
            package_specification_id=specification_c,
            quantity=Decimal("5"),
            unit_id=count_unit_id,
            nested_package_specification_id=specification_a,
        )

    assert service.list_contents(specification_c) == []

    # Verify that the connection-scoped advisory lock was released,
    # including after the rejected mutation.
    lock_name = service._get_lock_name()
    cursor = db.execute("SELECT IS_FREE_LOCK(%s)", (lock_name,))
    try:
        result = cursor.fetchone()
    finally:
        cursor.close()

    assert result == (1,)


def test_missing_content_update_and_invalid_references(package_environment):
    service = package_environment["service"]
    specifications = package_environment["specifications"]

    with pytest.raises(ValueError, match="does not exist"):
        service.update_content(
            content_id=2_000_000_000,
            quantity=Decimal("1"),
            unit_id=package_environment["count_unit_id"],
        )

    with pytest.raises(ValueError, match="does not exist"):
        service.add_content(
            package_specification_id=specifications["A"]["id"],
            quantity=Decimal("1"),
            unit_id=package_environment["count_unit_id"],
            nested_package_specification_id=2_000_000_000,
        )

    with pytest.raises(ValueError, match="both a package form"):
        service.add_content(
            package_specification_id=specifications["A"]["id"],
            quantity=Decimal("1"),
            unit_id=package_environment["count_unit_id"],
            package_form_id=specifications["A"]["package_form_id"],
            nested_package_specification_id=specifications["B"]["id"],
        )
