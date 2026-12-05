
"""Opt-in MySQL integration tests for brand and product variant lifecycles."""

import os
import uuid
from decimal import Decimal

import pytest

from app.services.brand_service import BrandService
from app.services.product_brand_service import ProductBrandService
from app.services.product_variant_service import ProductVariantService
from tests.integration.test_database import (
    DatabaseAdapter,
    connect_test_database,
)


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MYSQL_INTEGRATION_TESTS") != "1",
    reason="MySQL integration tests require explicit opt-in.",
)


@pytest.fixture
def brand_variant_environment():
    """Create isolated records and clean up only fixture-owned records."""
    connection = connect_test_database()
    db = DatabaseAdapter(connection)

    brands = BrandService(db)
    product_brands = ProductBrandService(db)
    variants = ProductVariantService(db)

    cursor = None
    created = {
        "category_id": None,
        "supplier_id": None,
        "product_ids": [],
        "unit_id": None,
        "brand_ids": [],
    }

    token = uuid.uuid4().hex[:12]

    try:
        cursor = db.execute(
            """
            INSERT INTO categories (name, description)
            VALUES (%s, %s)
            """,
            (f"IT Category {token}", "Integration-test fixture"),
        )
        created["category_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        cursor = db.execute(
            """
            INSERT INTO suppliers (name)
            VALUES (%s)
            """,
            (f"IT Supplier {token}",),
        )
        created["supplier_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        for index in range(2):
            cursor = db.execute(
                """
                INSERT INTO products (
                    category_id,
                    supplier_id,
                    sku,
                    name,
                    description,
                    cost_price,
                    selling_price,
                    quantity,
                    reorder_level
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    created["category_id"],
                    created["supplier_id"],
                    f"IT_{token}_{index}",
                    f"Integration Test Product {token} {index}",
                    "Integration-test fixture",
                    Decimal("1.00"),
                    Decimal("2.00"),
                    0,
                    0,
                ),
            )
            created["product_ids"].append(cursor.lastrowid)
            cursor.close()
            cursor = None

        cursor = db.execute(
            """
            INSERT INTO units (name, code, unit_type)
            VALUES (%s, %s, %s)
            """,
            (f"IT Unit {token}", f"IT_{token}", "COUNT"),
        )
        created["unit_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        db.commit()

        for index in range(2):
            brand_id = brands.create_brand(
                f"IT Brand {token} {index}"
            )
            created["brand_ids"].append(brand_id)

        yield {
            "db": db,
            "brands": brands,
            "product_brands": product_brands,
            "variants": variants,
            "created": created,
            "token": token,
        }

    finally:
        if cursor is not None:
            cursor.close()

        try:
            cleanup = connection.cursor()
            try:
                product_ids = created["product_ids"]
                brand_ids = created["brand_ids"]

                # Delete variants only for this fixture's products and brands.
                if product_ids and brand_ids:
                    product_placeholders = ", ".join(
                        ["%s"] * len(product_ids)
                    )
                    brand_placeholders = ", ".join(
                        ["%s"] * len(brand_ids)
                    )

                    cleanup.execute(
                        """
                        DELETE FROM product_variants
                        WHERE product_id IN (
                            """
                        + product_placeholders
                        + """
                        )
                        AND brand_id IN (
                            """
                        + brand_placeholders
                        + """
                        )
                        """,
                        tuple(product_ids + brand_ids),
                    )

                    cleanup.execute(
                        """
                        DELETE FROM product_brands
                        WHERE product_id IN (
                            """
                        + product_placeholders
                        + """
                        )
                        AND brand_id IN (
                            """
                        + brand_placeholders
                        + """
                        )
                        """,
                        tuple(product_ids + brand_ids),
                    )

                if brand_ids:
                    placeholders = ", ".join(
                        ["%s"] * len(brand_ids)
                    )
                    cleanup.execute(
                        "DELETE FROM brands WHERE id IN ("
                        + placeholders
                        + ")",
                        tuple(brand_ids),
                    )

                for product_id in product_ids:
                    cleanup.execute(
                        """
                        DELETE FROM legacy_product_mapping
                        WHERE product_id = %s
                        """,
                        (product_id,),
                    )
                    cleanup.execute(
                        "DELETE FROM products WHERE id = %s",
                        (product_id,),
                    )

                if created["supplier_id"] is not None:
                    cleanup.execute(
                        "DELETE FROM suppliers WHERE id = %s",
                        (created["supplier_id"],),
                    )

                if created["unit_id"] is not None:
                    cleanup.execute(
                        "DELETE FROM units WHERE id = %s",
                        (created["unit_id"],),
                    )

                if created["category_id"] is not None:
                    cleanup.execute(
                        "DELETE FROM categories WHERE id = %s",
                        (created["category_id"],),
                    )

                connection.commit()
            finally:
                cleanup.close()

        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def test_brand_lifecycle(brand_variant_environment):
    """Verify brand creation, lookup, search, update and activation."""
    service = brand_variant_environment["brands"]
    brand_id = brand_variant_environment["created"]["brand_ids"][0]
    token = brand_variant_environment["token"]

    brand = service.get_brand(brand_id)
    assert brand is not None
    assert brand[0] == brand_id

    assert any(
        row[0] == brand_id
        for row in service.list_brands()
    )

    assert any(
        row[0] == brand_id
        for row in service.search_brands(token)
    )

    updated_name = f"IT Updated Brand {token}"
    service.update_brand(brand_id, updated_name)

    updated = service.get_brand(brand_id)
    assert updated is not None
    assert updated[1] == updated_name

    service.set_brand_active(brand_id, False)

    inactive = service.get_brand(brand_id)
    assert inactive is not None
    assert inactive[2] in (False, 0)

    service.set_brand_active(brand_id, True)

    active = service.get_brand(brand_id)
    assert active is not None
    assert active[2] in (True, 1)


def test_product_brand_associations_and_brand_filtering(
    brand_variant_environment,
):
    """Verify multiple associations and product filtering by brand."""
    service = brand_variant_environment["product_brands"]
    created = brand_variant_environment["created"]

    product_one, product_two = created["product_ids"]
    brand_one, brand_two = created["brand_ids"]

    assert service.associate_brand(product_one, brand_one) is True
    assert service.associate_brand(product_one, brand_two) is True
    assert service.associate_brand(product_two, brand_one) is True

    product_one_brands = service.list_brands_for_product(product_one)
    assert {row[0] for row in product_one_brands} == {
        brand_one,
        brand_two,
    }

    brand_one_products = service.list_products_for_brand(brand_one)
    assert {row[0] for row in brand_one_products} == {
        product_one,
        product_two,
    }

    brand_two_products = service.list_products_for_brand(brand_two)
    assert {row[0] for row in brand_two_products} == {
        product_one,
    }

    with pytest.raises(ValueError, match="already associated"):
        service.associate_brand(product_one, brand_one)

    brand_variant_environment["brands"].set_brand_active(
        brand_two, False
    )

    with pytest.raises(ValueError, match="Inactive"):
        service.associate_brand(product_two, brand_two)


def test_product_variant_lifecycle_and_constraints(
    brand_variant_environment,
):
    """Verify variant persistence, validation and FK protection."""
    created = brand_variant_environment["created"]
    token = brand_variant_environment["token"]

    db = brand_variant_environment["db"]
    brands = brand_variant_environment["brands"]
    product_brands = brand_variant_environment["product_brands"]
    service = brand_variant_environment["variants"]

    product_id = created["product_ids"][0]
    brand_id = created["brand_ids"][0]
    unit_id = created["unit_id"]

    product_brands.associate_brand(product_id, brand_id)

    variant_id = service.create_variant(
        product_id=product_id,
        brand_id=brand_id,
        name=f"IT Variant {token}",
        sku=f"ITV_{token}",
        barcode=f"ITB_{token}",
        content_quantity=Decimal("500.0000"),
        content_unit_id=unit_id,
    )

    variant = service.get_variant(variant_id)
    assert variant is not None
    assert variant[0] == variant_id
    assert variant[1] == product_id
    assert variant[2] == brand_id
    assert variant[3] == f"IT Variant {token}"
    assert variant[4] == f"ITV_{token}"
    assert variant[5] == f"ITB_{token}"
    assert Decimal(str(variant[6])) == Decimal("500.0000")
    assert variant[7] == unit_id
    assert variant[8] in (True, 1)

    assert variant_id in {
        row[0] for row in service.list_variants(product_id=product_id)
    }
    assert variant_id in {
        row[0] for row in service.list_variants(brand_id=brand_id)
    }
    assert variant_id in {
        row[0] for row in service.search_variants(token)
    }

    updated_name = f"IT Updated Variant {token}"
    updated_sku = f"ITVU_{token}"

    service.update_variant(
        variant_id=variant_id,
        name=updated_name,
        sku=updated_sku,
        barcode=f"ITB_{token}",
        content_quantity=Decimal("750.0000"),
        content_unit_id=unit_id,
    )

    updated = service.get_variant(variant_id)
    assert updated is not None
    assert updated[3] == updated_name
    assert updated[4] == updated_sku
    assert updated[5] == f"ITB_{token}"
    assert Decimal(str(updated[6])) == Decimal("750.0000")
    assert updated[7] == unit_id

    service.set_variant_active(variant_id, False)

    inactive = service.get_variant(variant_id)
    assert inactive is not None
    assert inactive[8] in (False, 0)

    assert variant_id not in {
        row[0]
        for row in service.list_variants(
            product_id=product_id,
            active_only=True,
        )
    }

    service.set_variant_active(variant_id, True)

    active = service.get_variant(variant_id)
    assert active is not None
    assert active[8] in (True, 1)

    with pytest.raises(ValueError):
        service.create_variant(
            product_id=product_id,
            brand_id=brand_id,
            name=f"IT Duplicate SKU {token}",
            sku=updated_sku,
        )

    with pytest.raises(ValueError):
        service.create_variant(
            product_id=product_id,
            brand_id=brand_id,
            name=f"IT Duplicate Barcode {token}",
            sku=f"IT_OTHER_{token}",
            barcode=f"ITB_{token}",
        )

    with pytest.raises(ValueError):
        service.create_variant(
            product_id=product_id,
            brand_id=brand_id,
            name=f"IT Missing Unit {token}",
            sku=f"IT_MISSING_UNIT_{token}",
            content_quantity=Decimal("10"),
        )

    with pytest.raises(ValueError):
        service.create_variant(
            product_id=product_id,
            brand_id=brand_id,
            name=f"IT Missing Quantity {token}",
            sku=f"IT_MISSING_QUANTITY_{token}",
            content_unit_id=unit_id,
        )

    with pytest.raises(ValueError):
        service.create_variant(
            product_id=product_id,
            brand_id=brand_id,
            name=f"IT Invalid Quantity {token}",
            sku=f"IT_INVALID_QUANTITY_{token}",
            content_quantity=Decimal("0"),
            content_unit_id=unit_id,
        )

    # The association cannot be removed while a variant depends on it.
    with pytest.raises(ValueError, match="variants depend"):
        product_brands.remove_brand(product_id, brand_id)

    # The referenced unit cannot be deleted while the variant uses it.
    with pytest.raises(Exception) as error:
        cursor = db.execute(
            "DELETE FROM units WHERE id = %s",
            (unit_id,),
        )
        cursor.close()
        db.commit()

    assert getattr(error.value, "errno", None) == 1451
    db.rollback()
