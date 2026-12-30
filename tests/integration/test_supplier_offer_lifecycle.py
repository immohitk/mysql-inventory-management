
"""Opt-in MySQL integration tests for the supplier offer lifecycle."""

import os
import uuid
from decimal import Decimal

import mysql.connector
import pytest

from app.services.supplier_offer_service import SupplierOfferService
from tests.integration.test_database import (
    DatabaseAdapter,
    connect_test_database,
)


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MYSQL_INTEGRATION_TESTS") != "1",
    reason="MySQL integration tests require explicit opt-in.",
)


@pytest.fixture
def offer_environment():
    """Create isolated fixture records and clean up only those records."""
    connection = connect_test_database()
    db = DatabaseAdapter(connection)
    service = SupplierOfferService(db)

    cursor = None
    created = {
        "category_id": None,
        "supplier_id": None,
        "product_id": None,
        "unit_id": None,
        "package_form_id": None,
        "package_specification_id": None,
        "offer_ids": [],
    }

    token = uuid.uuid4().hex[:12]

    try:
        cursor = db.execute(
            """
            INSERT INTO categories (name, description)
            VALUES (%s, %s)
            """,
            (f"it_category_{token}", "Integration-test fixture"),
        )
        created["category_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        cursor = db.execute(
            """
            INSERT INTO suppliers (name)
            VALUES (%s)
            """,
            (f"it_supplier_{token}",),
        )
        created["supplier_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        cursor = db.execute(
            """
            INSERT INTO products (
                category_id, supplier_id, sku, name,
                description, cost_price, selling_price,
                quantity, reorder_level
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                created["category_id"],
                created["supplier_id"],
                f"IT_{token}",
                f"Integration Test Product {token}",
                "Integration-test fixture",
                Decimal("1.00"),
                Decimal("2.00"),
                0,
                0,
            ),
        )
        created["product_id"] = cursor.lastrowid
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

        cursor = db.execute(
            """
            INSERT INTO package_forms (name)
            VALUES (%s)
            """,
            (f"IT Package Form {token}",),
        )
        created["package_form_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        cursor = db.execute(
            """
            INSERT INTO package_specifications (package_form_id, name)
            VALUES (%s, %s)
            """,
            (
                created["package_form_id"],
                f"IT Package Specification {token}",
            ),
        )
        created["package_specification_id"] = cursor.lastrowid
        cursor.close()
        cursor = None

        db.commit()

        yield {
            "service": service,
            "db": db,
            "created": created,
        }

    finally:
        if cursor is not None:
            cursor.close()

        # Every DELETE is restricted to an ID created by this fixture.
        try:
            cleanup = connection.cursor()

            try:
                offer_ids = created["offer_ids"]

                # Discover offers attached to this fixture's exact IDs.
                # This also catches offers created before their IDs were recorded.
                if (
                    created["supplier_id"] is not None
                    and created["product_id"] is not None
                    and created["package_specification_id"] is not None
                ):
                    cleanup.execute(
                        """
                        SELECT id
                        FROM supplier_offers
                        WHERE supplier_id = %s
                          AND product_id = %s
                          AND package_specification_id = %s
                        """,
                        (
                            created["supplier_id"],
                            created["product_id"],
                            created["package_specification_id"],
                        ),
                    )
                    discovered_offer_ids = [
                        row[0] for row in cleanup.fetchall()
                    ]
                else:
                    discovered_offer_ids = []

                offer_ids = sorted(
                    set(offer_ids) | set(discovered_offer_ids)
                )

                has_review_history = False

                if offer_ids:
                    placeholders = ", ".join(["%s"] * len(offer_ids))
                    cleanup.execute(
                        "SELECT 1 FROM supplier_offer_review_history "
                        f"WHERE supplier_offer_id IN ({placeholders}) LIMIT 1",
                        tuple(offer_ids),
                    )
                    has_review_history = cleanup.fetchone() is not None

                # Review history is append-only. Preserve the complete fixture
                # dependency graph whenever an offer has historical reviews.
                if not has_review_history:
                    if offer_ids:
                        placeholders = ", ".join(
                            ["%s"] * len(offer_ids)
                        )

                        cleanup.execute(
                            "DELETE FROM supplier_offer_reviews "
                            f"WHERE supplier_offer_id IN ({placeholders})",
                            tuple(offer_ids),
                        )

                        cleanup.execute(
                            "DELETE FROM supplier_offers "
                            f"WHERE id IN ({placeholders})",
                            tuple(offer_ids),
                        )

                    if created["package_specification_id"] is not None:
                        cleanup.execute(
                            """
                            DELETE FROM package_specifications
                            WHERE id = %s
                            """,
                            (created["package_specification_id"],),
                        )

                    if created["product_id"] is not None:
                        cleanup.execute(
                            """
                            DELETE FROM legacy_product_mapping
                            WHERE product_id = %s
                            """,
                            (created["product_id"],),
                        )

                        cleanup.execute(
                            "DELETE FROM products WHERE id = %s",
                            (created["product_id"],),
                        )

                    if created["supplier_id"] is not None:
                        cleanup.execute(
                            "DELETE FROM suppliers WHERE id = %s",
                            (created["supplier_id"],),
                        )

                    if created["package_form_id"] is not None:
                        cleanup.execute(
                            "DELETE FROM package_forms WHERE id = %s",
                            (created["package_form_id"],),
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


def test_supplier_offer_create_update_and_activation_lifecycle(
    offer_environment,
):
    service = offer_environment["service"]
    created = offer_environment["created"]

    supplier_id = created["supplier_id"]
    product_id = created["product_id"]
    package_id = created["package_specification_id"]

    offer_id = service.create_offer(
        supplier_id=supplier_id,
        product_id=product_id,
        package_specification_id=package_id,
        minimum_order_quantity=Decimal("2.0000"),
        purchase_price=Decimal("19.95"),
    )
    created["offer_ids"].append(offer_id)

    offer = service.get_offer(offer_id)

    assert offer is not None
    assert offer[0] == offer_id
    assert offer[1:4] == (supplier_id, product_id, package_id)
    assert Decimal(str(offer[4])) == Decimal("2.0000")
    assert Decimal(str(offer[5])) == Decimal("19.95")
    assert offer[6] in (True, 1)

    assert any(
        row[0] == offer_id
        for row in service.get_offers_by_supplier(supplier_id)
    )

    assert any(
        row[0] == offer_id
        for row in service.get_offers_by_product(product_id)
    )

    with pytest.raises(ValueError, match="already exists"):
        service.create_offer(
            supplier_id=supplier_id,
            product_id=product_id,
            package_specification_id=package_id,
            minimum_order_quantity=Decimal("2.0000"),
            purchase_price=Decimal("19.95"),
        )

    service.update_offer(
        offer_id=offer_id,
        supplier_id=supplier_id,
        product_id=product_id,
        package_specification_id=package_id,
        minimum_order_quantity=Decimal("3.0000"),
        purchase_price=Decimal("21.50"),
        is_active=True,
    )

    updated = service.get_offer(offer_id)

    assert updated is not None
    assert Decimal(str(updated[4])) == Decimal("3.0000")
    assert Decimal(str(updated[5])) == Decimal("21.50")

    service.deactivate_offer(offer_id)

    inactive = service.get_offer(offer_id)

    assert inactive is not None
    assert inactive[6] in (False, 0)

    assert offer_id not in {
        row[0] for row in service.get_all_offers(active_only=True)
    }

    assert offer_id in {
        row[0] for row in service.get_all_offers(active_only=False)
    }

    service.activate_offer(offer_id)

    active = service.get_offer(offer_id)

    assert active is not None
    assert active[6] in (True, 1)

    assert offer_id in {
        row[0] for row in service.get_all_offers(active_only=True)
    }


def test_missing_supplier_offer_behavior(offer_environment):
    service = offer_environment["service"]

    assert service.get_offer(2_000_000_000) is None

    with pytest.raises(ValueError, match="does not exist"):
        service.deactivate_offer(2_000_000_000)

    with pytest.raises(ValueError, match="does not exist"):
        service.update_offer(
            offer_id=2_000_000_000,
            supplier_id=offer_environment["created"]["supplier_id"],
            product_id=offer_environment["created"]["product_id"],
            package_specification_id=offer_environment["created"][
                "package_specification_id"
            ],
            minimum_order_quantity=Decimal("1.0000"),
            purchase_price=Decimal("1.00"),
        )


def test_supplier_offer_review_persistence(offer_environment):
    """Verify append-only review persistence and SQL text handling."""
    from database.supplier_offer_approval import (
        SupplierOfferEvidence,
        SupplierOfferReview,
    )
    from database.supplier_offer_review_service import save_review

    created = offer_environment["created"]
    database = os.environ["INVENTORY_TEST_DATABASE"]

    offer_id = offer_environment["service"].create_offer(
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("1.0000"),
        purchase_price=Decimal("10.00"),
    )
    created["offer_ids"].append(offer_id)

    review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Package: supplier's sample \\ carton",
            price_evidence="Price: 10 - vendor's quote",
            moq_evidence="MOQ: 1 unit",
        ),
        decision="APPROVED",
        reviewer="O'Brien",
        review_notes="Verified: vendor's file \\ checked - verified",
    )

    def read_reviews():
        connection = connect_test_database()

        try:
            cursor = connection.cursor()

            try:
                cursor.execute(
                    """
                    SELECT terms_version,
                           package_evidence,
                           price_evidence,
                           moq_evidence,
                           review_status,
                           reviewer,
                           review_notes
                    FROM supplier_offer_review_history
                    WHERE supplier_offer_id = %s
                    ORDER BY id ASC
                    """,
                    (offer_id,),
                )
                return cursor.fetchall()

            finally:
                cursor.close()

        finally:
            connection.close()

    save_review(database, offer_id, review)

    reviews = read_reviews()

    assert len(reviews) == 1

    original = reviews[0]

    assert original[0] == 1
    assert original[1] == review.evidence.package_evidence
    assert original[2] == review.evidence.price_evidence
    assert original[3] == review.evidence.moq_evidence
    assert original[4] == "APPROVED"
    assert original[5] == review.reviewer
    assert original[6] == review.review_notes

    # A second review appends a new row; it must not replace the first.
    save_review(database, offer_id, review)

    reviews = read_reviews()

    assert len(reviews) == 2
    assert reviews[0] == original
    assert reviews[1] == original
    assert reviews[1][0] == original[0]

    with pytest.raises(ValueError, match="does not exist"):
        save_review(database, 2_000_000_000, review)


def test_material_term_update_stales_previous_approval(offer_environment):
    """Material changes invalidate approval without deleting review history."""
    from database.supplier_offer_approval import (
        SupplierOfferEvidence,
        SupplierOfferReview,
    )
    from database.supplier_offer_review_service import save_review

    created = offer_environment["created"]
    database = os.environ["INVENTORY_TEST_DATABASE"]

    offer_id = offer_environment["service"].create_offer(
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("1.0000"),
        purchase_price=Decimal("10.00"),
    )
    created["offer_ids"].append(offer_id)

    review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Verified package specification",
            price_evidence="Verified supplier quotation",
            moq_evidence="Verified minimum order quantity",
        ),
        decision="APPROVED",
        reviewer="Integration Test",
        review_notes="Initial terms approved.",
    )

    def read_offer_state():
        connection = connect_test_database()

        try:
            cursor = connection.cursor()

            try:
                cursor.execute(
                    """
                    SELECT terms_version, is_active
                    FROM supplier_offers
                    WHERE id = %s
                    """,
                    (offer_id,),
                )
                return cursor.fetchone()

            finally:
                cursor.close()

        finally:
            connection.close()

    def read_review_versions():
        connection = connect_test_database()

        try:
            cursor = connection.cursor()

            try:
                cursor.execute(
                    """
                    SELECT terms_version, review_status
                    FROM supplier_offer_review_history
                    WHERE supplier_offer_id = %s
                    ORDER BY id ASC
                    """,
                    (offer_id,),
                )
                return cursor.fetchall()

            finally:
                cursor.close()

        finally:
            connection.close()

    def read_effective_review_status():
        # Use a fresh connection to avoid an old REPEATABLE READ snapshot.
        connection = connect_test_database()

        try:
            reader = SupplierOfferService(DatabaseAdapter(connection))
            return reader.get_effective_review_status(offer_id)

        finally:
            connection.close()

    # Initial terms are version 1.
    initial_state = read_offer_state()

    assert initial_state is not None
    assert initial_state[0] == 1

    # Approve the initial terms.
    save_review(database, offer_id, review)

    assert read_effective_review_status() == "APPROVED"
    assert read_review_versions() == [(1, "APPROVED")]

    # Change a material term: the database trigger must increment the version.
    offer_environment["service"].update_offer(
        offer_id=offer_id,
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("2.0000"),
        purchase_price=Decimal("10.00"),
        is_active=True,
    )

    updated_state = read_offer_state()

    assert updated_state is not None
    assert updated_state[0] == 2

    # The old approval remains stored but is no longer effective.
    assert read_review_versions() == [(1, "APPROVED")]
    assert read_effective_review_status() is None

    # A new approval for the changed terms restores eligibility.
    updated_review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Reverified package specification",
            price_evidence="Reverified supplier quotation",
            moq_evidence="Reverified minimum order quantity",
        ),
        decision="APPROVED",
        reviewer="Integration Test",
        review_notes="Updated terms approved.",
    )

    save_review(database, offer_id, updated_review)

    assert read_effective_review_status() == "APPROVED"
    assert read_review_versions() == [
        (1, "APPROVED"),
        (2, "APPROVED"),
    ]

    # Activation changes are not material terms and must not increment version.
    offer_environment["service"].deactivate_offer(offer_id)

    inactive_state = read_offer_state()

    assert inactive_state is not None
    assert inactive_state[0] == 2
    assert inactive_state[1] in (False, 0)

    offer_environment["service"].activate_offer(offer_id)

    active_state = read_offer_state()

    assert active_state is not None
    assert active_state[0] == 2
    assert active_state[1] in (True, 1)

    # Both historical reviews remain present and unchanged.
    versions = read_review_versions()

    assert versions == [
        (1, "APPROVED"),
        (2, "APPROVED"),
    ]


def test_purchase_persists_supplier_offer_terms_version(offer_environment):
    """Persist the approved offer version in the purchase-line snapshot."""
    from app.services.purchase_service import PurchaseService
    from database.supplier_offer_approval import (
        SupplierOfferEvidence,
        SupplierOfferReview,
    )
    from database.supplier_offer_review_service import save_review

    created = offer_environment["created"]
    database = os.environ["INVENTORY_TEST_DATABASE"]

    offer_id = offer_environment["service"].create_offer(
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("1.0000"),
        purchase_price=Decimal("10.00"),
    )
    created["offer_ids"].append(offer_id)

    review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Verified package specification",
            price_evidence="Verified supplier quotation",
            moq_evidence="Verified minimum order quantity",
        ),
        decision="APPROVED",
        reviewer="Integration Test",
        review_notes="Terms version 1 approved for purchase.",
    )
    save_review(database, offer_id, review)

    class RollbackOnlyDatabaseAdapter(DatabaseAdapter):
        """Keep purchase writes uncommitted for verification and rollback."""

        def commit(self):
            pass

    connection = connect_test_database()
    connection.commit()  # Close the read-only preflight transaction.
    db = RollbackOnlyDatabaseAdapter(connection)

    try:
        service = PurchaseService(db)

        purchase_id = service.save_purchase(
            supplier_id=created["supplier_id"],
            purchase_date="2026-12-15",
            items=[
                {
                    "product_id": created["product_id"],
                    "quantity": 1,
                    "unit_cost": Decimal("10.00"),
                    "supplier_offer_id": offer_id,
                    "package_specification_id": (
                        created["package_specification_id"]
                    ),
                    "invoice_line_amount": Decimal("10.00"),
                }
            ],
        )

        cursor = db.execute(
            """
            SELECT snapshot.offer_terms_version_snapshot
            FROM purchase_item_offer_snapshots AS snapshot
            INNER JOIN purchase_items AS item
                ON item.id = snapshot.purchase_item_id
            WHERE item.purchase_id = %s
              AND snapshot.source_supplier_offer_id = %s
            """,
            (purchase_id, offer_id),
        )

        try:
            rows = cursor.fetchall()
        finally:
            cursor.close()

        assert rows == [(1,)]

    finally:
        db.rollback()
        db.close()


def test_purchase_preserves_historical_offer_terms_after_price_change(
    offer_environment,
):
    """A later offer revision must not alter an existing purchase snapshot."""
    from app.services.purchase_service import PurchaseService
    from database.supplier_offer_approval import (
        SupplierOfferEvidence,
        SupplierOfferReview,
    )
    from database.supplier_offer_review_service import save_review

    created = offer_environment["created"]
    database = os.environ["INVENTORY_TEST_DATABASE"]

    offer_id = offer_environment["service"].create_offer(
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("1.0000"),
        purchase_price=Decimal("10.00"),
    )
    created["offer_ids"].append(offer_id)

    initial_review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Verified package specification",
            price_evidence="Verified original supplier quotation",
            moq_evidence="Verified original minimum order quantity",
        ),
        decision="APPROVED",
        reviewer="Integration Test",
        review_notes="Original terms approved.",
    )
    save_review(database, offer_id, initial_review)

    class RollbackOnlyDatabaseAdapter(DatabaseAdapter):
        """Keep purchase writes uncommitted for snapshot verification."""

        def commit(self):
            pass

    connection = connect_test_database()
    connection.commit()
    db = RollbackOnlyDatabaseAdapter(connection)

    try:
        service = PurchaseService(db)
        purchase_id = service.save_purchase(
            supplier_id=created["supplier_id"],
            purchase_date="2026-12-15",
            items=[
                {
                    "product_id": created["product_id"],
                    "quantity": 1,
                    "unit_cost": Decimal("10.00"),
                    "supplier_offer_id": offer_id,
                    "package_specification_id": (
                        created["package_specification_id"]
                    ),
                    "invoice_line_amount": Decimal("10.00"),
                }
            ],
        )

        # Change both material commercial terms. The original approval
        # becomes stale and the offer advances to terms version 2.
        SupplierOfferService(db).update_offer(
            offer_id=offer_id,
            supplier_id=created["supplier_id"],
            product_id=created["product_id"],
            package_specification_id=created["package_specification_id"],
            minimum_order_quantity=Decimal("2.0000"),
            purchase_price=Decimal("12.50"),
            is_active=True,
        )

        cursor = db.execute(
            """
            SELECT
                snapshot.offer_terms_version_snapshot,
                snapshot.offer_price_snapshot,
                snapshot.offer_moq_snapshot,
                snapshot.offer_price_basis_snapshot
            FROM purchase_item_offer_snapshots AS snapshot
            INNER JOIN purchase_items AS item
                ON item.id = snapshot.purchase_item_id
            WHERE item.purchase_id = %s
              AND snapshot.source_supplier_offer_id = %s
            """,
            (purchase_id, offer_id),
        )
        try:
            rows = cursor.fetchall()
        finally:
            cursor.close()

        assert len(rows) == 1
        version, price, moq, price_basis = rows[0]

        assert version == 1
        assert Decimal(str(price)) == Decimal("10.00")
        assert Decimal(str(moq)) == Decimal("1.0000")
        assert price_basis == "PACKAGE_SPECIFICATION"

    finally:
        db.rollback()
        db.close()


def test_purchase_failure_rolls_back_header_and_items(offer_environment):
    """A post-snapshot failure must roll back the complete purchase."""
    from app.services.purchase_service import PurchaseService
    from database.supplier_offer_approval import (
        SupplierOfferEvidence,
        SupplierOfferReview,
    )
    from database.supplier_offer_review_service import save_review

    created = offer_environment["created"]
    database = os.environ["INVENTORY_TEST_DATABASE"]

    offer_id = offer_environment["service"].create_offer(
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("1.0000"),
        purchase_price=Decimal("10.00"),
    )
    created["offer_ids"].append(offer_id)

    review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Verified package specification",
            price_evidence="Verified supplier quotation",
            moq_evidence="Verified minimum order quantity",
        ),
        decision="APPROVED",
        reviewer="Integration Test",
        review_notes="Approved for atomic rollback test.",
    )
    save_review(database, offer_id, review)

    connection = connect_test_database()
    connection.commit()
    db = DatabaseAdapter(connection)

    captured = {"purchase_id": None}

    try:
        service = PurchaseService(db)

        original_create_purchase = service.repository.create_purchase

        def capture_purchase_id(**kwargs):
            purchase_id = original_create_purchase(**kwargs)
            captured["purchase_id"] = purchase_id
            return purchase_id

        service.repository.create_purchase = capture_purchase_id

        original_offer_snapshot = (
            service.repository.create_purchase_item_offer_snapshot
        )

        def fail_after_offer_snapshot(**kwargs):
            original_offer_snapshot(**kwargs)
            raise RuntimeError("Injected post-snapshot failure")

        service.repository.create_purchase_item_offer_snapshot = (
            fail_after_offer_snapshot
        )

        with pytest.raises(
            RuntimeError,
            match="Injected post-snapshot failure",
        ):
            service.save_purchase(
                supplier_id=created["supplier_id"],
                purchase_date="2026-12-15",
                items=[
                    {
                        "product_id": created["product_id"],
                        "quantity": 1,
                        "unit_cost": Decimal("10.00"),
                        "supplier_offer_id": offer_id,
                        "package_specification_id": (
                            created["package_specification_id"]
                        ),
                        "invoice_line_amount": Decimal("10.00"),
                    }
                ],
            )

        purchase_id = captured["purchase_id"]
        assert purchase_id is not None

    finally:
        db.close()

    # Verify from a separate connection, not the failed transaction.
    verification_connection = connect_test_database()

    try:
        verification_connection.commit()
        cursor = verification_connection.cursor()

        try:
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*)
                     FROM purchases
                     WHERE id = %s),
                    (SELECT COUNT(*)
                     FROM purchase_items
                     WHERE purchase_id = %s)
                """,
                (purchase_id, purchase_id),
            )
            counts = cursor.fetchone()
        finally:
            cursor.close()
    finally:
        verification_connection.close()

    assert counts == (0, 0)


@pytest.fixture

def package_aware_purchase(offer_environment):
    """Create a rollback-only package-aware purchase with captured snapshots."""
    from app.services.purchase_service import PurchaseService
    from database.supplier_offer_approval import (
        SupplierOfferEvidence,
        SupplierOfferReview,
    )
    from database.supplier_offer_review_service import save_review

    created = offer_environment["created"]
    database = os.environ["INVENTORY_TEST_DATABASE"]

    # Ensure the package graph contains a content snapshot as well as its root.
    package_db = offer_environment["db"]
    content_cursor = package_db.execute(
        """
        INSERT INTO package_contents (
            package_specification_id, quantity, unit_id
        )
        VALUES (%s, %s, %s)
        """,
        (
            created["package_specification_id"],
            Decimal("2.0000"),
            created["unit_id"],
        ),
    )
    content_cursor.close()
    package_db.commit()

    offer_id = offer_environment["service"].create_offer(
        supplier_id=created["supplier_id"],
        product_id=created["product_id"],
        package_specification_id=created["package_specification_id"],
        minimum_order_quantity=Decimal("1.0000"),
        purchase_price=Decimal("10.00"),
    )
    created["offer_ids"].append(offer_id)

    review = SupplierOfferReview(
        evidence=SupplierOfferEvidence(
            package_evidence="Verified package specification",
            price_evidence="Verified supplier quotation",
            moq_evidence="Verified minimum order quantity",
        ),
        decision="APPROVED",
        reviewer="Integration Test",
        review_notes="Approved for snapshot immutability verification.",
    )
    save_review(database, offer_id, review)

    class RollbackOnlyDatabaseAdapter(DatabaseAdapter):
        """Keep purchase and snapshot writes uncommitted for rollback."""

        def commit(self):
            pass

    connection = connect_test_database()
    connection.commit()  # Close the read-only preflight transaction.
    db = RollbackOnlyDatabaseAdapter(connection)

    try:
        service = PurchaseService(db)
        purchase_id = service.save_purchase(
            supplier_id=created["supplier_id"],
            purchase_date="2026-12-15",
            items=[
                {
                    "product_id": created["product_id"],
                    "quantity": 1,
                    "unit_cost": Decimal("10.00"),
                    "supplier_offer_id": offer_id,
                    "package_specification_id": (
                        created["package_specification_id"]
                    ),
                    "invoice_line_amount": Decimal("10.00"),
                }
            ],
        )

        cursor = db.execute(
            "SELECT id FROM purchase_items WHERE purchase_id = %s",
            (purchase_id,),
        )
        try:
            item_row = cursor.fetchone()
        finally:
            cursor.close()

        assert item_row is not None
        yield {
            "db": db,
            "purchase_id": purchase_id,
            "purchase_item_id": item_row[0],
        }
    finally:
        db.rollback()
        db.close()


def _snapshot_row_id(db, table, purchase_item_id):
    """Return the fixture-owned snapshot row ID for a known snapshot table."""
    allowed_tables = {
        "purchase_item_offer_snapshots",
        "purchase_item_package_snapshots",
        "purchase_item_package_content_snapshots",
    }
    if table not in allowed_tables:
        raise ValueError("Unsupported snapshot table.")

    if table == "purchase_item_package_content_snapshots":
        query = """
            SELECT content.id
            FROM purchase_item_package_content_snapshots AS content
            INNER JOIN purchase_item_package_snapshots AS package
                ON package.id = content.package_snapshot_id
            WHERE package.purchase_item_id = %s
            ORDER BY content.id
            LIMIT 1
        """
    else:
        query = f"SELECT id FROM {table} WHERE purchase_item_id = %s LIMIT 1"

    cursor = db.execute(query, (purchase_item_id,))
    try:
        row = cursor.fetchone()
    finally:
        cursor.close()
    assert row is not None, f"Expected a captured row in {table}."
    return row[0]


def _assert_snapshot_trigger_rejects(db, query, params):
    with pytest.raises(mysql.connector.Error) as error:
        cursor = db.execute(query, params)
        cursor.close()
    assert error.value.errno == 1644


def test_purchase_snapshot_rows_reject_update_and_delete(
    package_aware_purchase,
):
    """Migrations 013 triggers reject in-place edits and deletion in MySQL."""
    db = package_aware_purchase["db"]
    item_id = package_aware_purchase["purchase_item_id"]

    offer_snapshot_id = _snapshot_row_id(
        db, "purchase_item_offer_snapshots", item_id
    )
    package_snapshot_id = _snapshot_row_id(
        db, "purchase_item_package_snapshots", item_id
    )
    content_snapshot_id = _snapshot_row_id(
        db, "purchase_item_package_content_snapshots", item_id
    )

    protected_rows = (
        (
            "UPDATE purchase_item_offer_snapshots "
            "SET offer_price_snapshot = %s WHERE id = %s",
            (Decimal("11.00"), offer_snapshot_id),
            "DELETE FROM purchase_item_offer_snapshots WHERE id = %s",
            (offer_snapshot_id,),
        ),
        (
            "UPDATE purchase_item_package_snapshots "
            "SET package_name_snapshot = %s WHERE id = %s",
            ("Tampered package", package_snapshot_id),
            "DELETE FROM purchase_item_package_snapshots WHERE id = %s",
            (package_snapshot_id,),
        ),
        (
            "UPDATE purchase_item_package_content_snapshots "
            "SET quantity = %s WHERE id = %s",
            (Decimal("9.0000"), content_snapshot_id),
            "DELETE FROM purchase_item_package_content_snapshots WHERE id = %s",
            (content_snapshot_id,),
        ),
    )

    for update_sql, update_params, delete_sql, delete_params in protected_rows:
        _assert_snapshot_trigger_rejects(db, update_sql, update_params)
        _assert_snapshot_trigger_rejects(db, delete_sql, delete_params)


def test_inline_purchase_snapshots_are_immutable_but_status_is_mutable(
    package_aware_purchase,
):
    """Migration 014 protects captured facts while retaining workflow updates."""
    db = package_aware_purchase["db"]
    purchase_id = package_aware_purchase["purchase_id"]
    item_id = package_aware_purchase["purchase_item_id"]

    cursor = db.execute(
        "UPDATE purchases SET status = %s WHERE id = %s",
        ("REVIEWED", purchase_id),
    )
    try:
        assert cursor.rowcount == 1
    finally:
        cursor.close()

    _assert_snapshot_trigger_rejects(
        db,
        "UPDATE purchases SET total_amount = total_amount + %s WHERE id = %s",
        (Decimal("1.00"), purchase_id),
    )
    _assert_snapshot_trigger_rejects(
        db,
        "UPDATE purchase_items SET quantity = quantity + %s WHERE id = %s",
        (1, item_id),
    )
    _assert_snapshot_trigger_rejects(
        db,
        "DELETE FROM purchase_items WHERE id = %s",
        (item_id,),
    )
    _assert_snapshot_trigger_rejects(
        db,
        "DELETE FROM purchases WHERE id = %s",
        (purchase_id,),
    )
