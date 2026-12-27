
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, call, patch

from app.services.purchase_service import PurchaseService


class TestPurchaseServiceTransaction(unittest.TestCase):
    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)

        self.service.db = MagicMock()
        self.service.repository = MagicMock()
        self.service.inventory = MagicMock()

        self.purchase = {
            "supplier_id": 1,
            "purchase_date": "2026-12-15",
            "total_amount": Decimal("25.00"),
            "items": [
                {
                    "product_id": 10,
                    "quantity": 2,
                    "unit_cost": Decimal("12.50"),
                    "subtotal": Decimal("25.00"),
                }
            ],
        }

        self.service.create_purchase = MagicMock(
            return_value=self.purchase
        )
        self.service.repository.create_purchase.return_value = 101

    def test_success_starts_transaction_and_commits_once(self):
        result = self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
        )

        self.assertEqual(result, 101)
        self.service.db.start_transaction.assert_called_once_with()
        self.service.db.commit.assert_called_once_with()
        self.service.db.rollback.assert_not_called()

        self.service.create_purchase.assert_called_once()
        self.service.repository.create_purchase.assert_called_once()
        self.service.repository.create_purchase_item.assert_called_once()
        self.service.inventory.stock_in.assert_called_once_with(
            product_id=10,
            quantity=2,
        )

    def test_transaction_starts_before_purchase_validation(self):
        events = []

        self.service.db.start_transaction.side_effect = (
            lambda: events.append("start")
        )
        self.service.create_purchase.side_effect = (
            lambda *args, **kwargs: (
                events.append("validate"),
                self.purchase,
            )[1]
        )

        self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
        )

        self.assertEqual(events[:2], ["start", "validate"])

    def test_purchase_validation_failure_rolls_back(self):
        self.service.create_purchase.side_effect = ValueError(
            "Supplier does not exist."
        )

        with self.assertRaisesRegex(
            ValueError,
            "Supplier does not exist",
        ):
            self.service.save_purchase(999, "2026-12-15", [])

        self.service.db.start_transaction.assert_called_once_with()
        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()
        self.service.repository.create_purchase.assert_not_called()

    def test_purchase_header_failure_rolls_back(self):
        self.service.repository.create_purchase.side_effect = RuntimeError(
            "header insert failed"
        )

        with self.assertRaisesRegex(RuntimeError, "header insert failed"):
            self.service.save_purchase(1, "2026-12-15", [{}])

        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()

    def test_purchase_item_failure_rolls_back(self):
        self.service.repository.create_purchase_item.side_effect = RuntimeError(
            "item insert failed"
        )

        with self.assertRaisesRegex(RuntimeError, "item insert failed"):
            self.service.save_purchase(1, "2026-12-15", [{}])

        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()
        self.service.inventory.stock_in.assert_not_called()

    def test_inventory_failure_rolls_back(self):
        self.service.inventory.stock_in.side_effect = RuntimeError(
            "stock update failed"
        )

        with self.assertRaisesRegex(RuntimeError, "stock update failed"):
            self.service.save_purchase(1, "2026-12-15", [{}])

        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()

    def test_commit_failure_attempts_rollback_and_preserves_error(self):
        self.service.db.commit.side_effect = RuntimeError(
            "commit failed"
        )

        with self.assertRaisesRegex(RuntimeError, "commit failed"):
            self.service.save_purchase(1, "2026-12-15", [{}])

        self.service.db.commit.assert_called_once_with()
        self.service.db.rollback.assert_called_once_with()

    def test_start_transaction_failure_does_not_rollback(self):
        self.service.db.start_transaction.side_effect = RuntimeError(
            "already has an active transaction"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "already has an active transaction",
        ):
            self.service.save_purchase(1, "2026-12-15", [{}])

        self.service.db.rollback.assert_not_called()
        self.service.db.commit.assert_not_called()
        self.service.create_purchase.assert_not_called()

    def test_rollback_failure_does_not_mask_original_error(self):
        self.service.create_purchase.side_effect = ValueError(
            "validation failed"
        )
        self.service.db.rollback.side_effect = RuntimeError(
            "rollback failed"
        )

        with self.assertRaisesRegex(
            ValueError, "validation failed"
        ) as context:
            self.service.save_purchase(1, "2026-12-15", [{}])

        self.assertIsInstance(context.exception.__cause__, RuntimeError)
        self.assertEqual(
            str(context.exception.__cause__),
            "rollback failed",
        )
        self.service.db.rollback.assert_called_once_with()

    def test_later_stock_failure_rolls_back_entire_purchase(self):
        purchase = {
            "supplier_id": 1,
            "purchase_date": "2026-12-15",
            "total_amount": Decimal("35.00"),
            "items": [
                {
                    "product_id": 10,
                    "quantity": 2,
                    "unit_cost": Decimal("10.00"),
                    "subtotal": Decimal("20.00"),
                },
                {
                    "product_id": 20,
                    "quantity": 3,
                    "unit_cost": Decimal("5.00"),
                    "subtotal": Decimal("15.00"),
                },
            ],
        }
        self.service.create_purchase.return_value = purchase
        self.service.inventory.stock_in.side_effect = [
            Decimal("12.0000"),
            RuntimeError("second stock update failed"),
        ]

        with self.assertRaisesRegex(
            RuntimeError,
            "second stock update failed",
        ):
            self.service.save_purchase(
                1,
                "2026-12-15",
                [
                    {"product_id": 10, "quantity": 2, "unit_cost": "10.00"},
                    {"product_id": 20, "quantity": 3, "unit_cost": "5.00"},
                ],
            )

        self.service.db.start_transaction.assert_called_once_with()
        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()
        self.assertEqual(
            self.service.repository.create_purchase_item.call_count,
            2,
        )
        self.assertEqual(
            self.service.inventory.stock_in.call_count,
            2,
        )


class TestPurchaseServiceIntegerValidation(unittest.TestCase):
    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)
        self.service.db = MagicMock()

    def test_supplier_id_rejects_booleans_without_querying_database(self):
        for value in (True, False):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    ValueError,
                    "Supplier ID must be a positive integer",
                ):
                    self.service._validate_supplier(value)

        self.service.db.execute.assert_not_called()

    def test_product_id_rejects_booleans_without_querying_database(self):
        for value in (True, False):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    ValueError,
                    "Product ID must be a positive integer",
                ):
                    self.service._validate_product(value)

        self.service.db.execute.assert_not_called()

    def test_quantity_rejects_booleans(self):
        for value in (True, False):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    ValueError,
                    "Quantity must be a positive integer",
                ):
                    self.service._validate_quantity(value)


class TestPurchaseServiceInitialization(unittest.TestCase):

    @patch("app.services.purchase_service.SupplierOfferService")
    @patch("app.services.purchase_service.InventoryService")
    @patch("app.services.purchase_service.PurchaseRepository")
    def test_injected_database_is_shared(
        self,
        repository_class,
        inventory_class,
        supplier_offer_class,
    ):
        db = MagicMock()

        service = PurchaseService(db=db)

        self.assertIs(service.db, db)
        self.assertFalse(service._owns_connection)

        repository_class.assert_called_once_with(db)
        inventory_class.assert_called_once_with(db)
        supplier_offer_class.assert_called_once_with(db)

        service.close()
        db.close.assert_not_called()

    @patch("app.services.purchase_service.SupplierOfferService")
    @patch("app.services.purchase_service.DatabaseConnection")
    @patch("app.services.purchase_service.InventoryService")
    @patch("app.services.purchase_service.PurchaseRepository")
    def test_service_closes_database_it_owns(
        self,
        repository_class,
        inventory_class,
        database_class,
        supplier_offer_class,
    ):
        db = MagicMock()
        database_class.return_value = db

        service = PurchaseService()

        self.assertIs(service.db, db)
        self.assertTrue(service._owns_connection)
        supplier_offer_class.assert_called_once_with(db)

        service.close()

        db.close.assert_called_once_with()


class TestSupplierOfferValidation(unittest.TestCase):

    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)
        self.service.supplier_offers = MagicMock()

        self.valid_offer = (
            101,  # offer ID
            1,    # supplier ID
            10,   # product ID
            20,   # package specification ID
            Decimal("1.0000"),
            Decimal("12.50"),
            1,    # active
            None,
            None,
        )

        self.service.supplier_offers.get_offer_for_update.return_value = (
            self.valid_offer
        )

        self.service.supplier_offers.get_effective_review_status.return_value = (
            "APPROVED"
        )

    def _validate(self, **overrides):
        values = {
            "supplier_offer_id": 101,
            "supplier_id": 1,
            "product_id": 10,
            "package_specification_id": 20,
        }
        values.update(overrides)

        return self.service._validate_supplier_offer(**values)

    def test_valid_offer_is_returned(self):
        result = self._validate()

        self.assertEqual(result, self.valid_offer)
        self.service.supplier_offers.get_offer_for_update.assert_called_once_with(101)

    def test_missing_offer_is_rejected(self):
        self.service.supplier_offers.get_offer_for_update.return_value = None

        with self.assertRaisesRegex(
            ValueError,
            "Supplier offer does not exist",
        ):
            self._validate()

    def test_supplier_mismatch_is_rejected(self):
        with self.assertRaisesRegex(
            ValueError,
            "does not belong to the selected supplier",
        ):
            self._validate(supplier_id=2)

    def test_product_mismatch_is_rejected(self):
        with self.assertRaisesRegex(
            ValueError,
            "does not belong to the selected product",
        ):
            self._validate(product_id=11)

    def test_package_specification_mismatch_is_rejected(self):
        with self.assertRaisesRegex(
            ValueError,
            "does not match the selected package specification",
        ):
            self._validate(package_specification_id=21)

    def test_inactive_offer_is_rejected(self):
        inactive_offer = list(self.valid_offer)
        inactive_offer[6] = 0

        self.service.supplier_offers.get_offer_for_update.return_value = (
            tuple(inactive_offer)
        )

        with self.assertRaisesRegex(
            ValueError,
            "Supplier offer is inactive",
        ):
            self._validate()

    def test_current_approved_review_allows_offer(self):
        result = self._validate()

        self.assertEqual(result, self.valid_offer)
        self.service.supplier_offers.get_effective_review_status.assert_called_once_with(
            101
        )

    def test_missing_review_is_rejected(self):
        self.service.supplier_offers.get_effective_review_status.return_value = None

        with self.assertRaisesRegex(
            ValueError,
            "current approved review",
        ):
            self._validate()

    def test_pending_review_is_rejected(self):
        self.service.supplier_offers.get_effective_review_status.return_value = (
            "PENDING"
        )

        with self.assertRaisesRegex(
            ValueError,
            "current approved review",
        ):
            self._validate()

    def test_rejected_review_is_rejected(self):
        self.service.supplier_offers.get_effective_review_status.return_value = (
            "REJECTED"
        )

        with self.assertRaisesRegex(
            ValueError,
            "current approved review",
        ):
            self._validate()

    def test_stale_review_is_rejected(self):
        # No current-version review is returned by the repository.
        self.service.supplier_offers.get_effective_review_status.return_value = None

        with self.assertRaisesRegex(
            ValueError,
            "current approved review",
        ):
            self._validate()

    def test_boolean_identifiers_are_rejected_without_lookup(self):
        identifiers = (
            "supplier_offer_id",
            "supplier_id",
            "product_id",
            "package_specification_id",
        )

        for identifier in identifiers:
            with self.subTest(identifier=identifier):
                self.service.supplier_offers.get_offer_for_update.reset_mock()

                with self.assertRaisesRegex(
                    ValueError,
                    "must be a positive integer",
                ):
                    self._validate(**{identifier: True})

                self.service.supplier_offers.get_offer_for_update.assert_not_called()

    def test_non_positive_identifiers_are_rejected_without_lookup(self):
        identifiers = (
            "supplier_offer_id",
            "supplier_id",
            "product_id",
            "package_specification_id",
        )

        for identifier in identifiers:
            with self.subTest(identifier=identifier):
                self.service.supplier_offers.get_offer_for_update.reset_mock()

                with self.assertRaisesRegex(
                    ValueError,
                    "must be a positive integer",
                ):
                    self._validate(**{identifier: 0})

                self.service.supplier_offers.get_offer_for_update.assert_not_called()

    def test_duplicate_offer_package_and_variant_are_rejected(self):
        items = [
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": 5,
            },
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": 5,
            },
        ]

        with self.assertRaisesRegex(
            ValueError,
            "Duplicate purchase line detected",
        ):
            self.service._validate_duplicate_purchase_lines(items)

    def test_duplicate_lines_without_variant_are_rejected(self):
        items = [
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": None,
            },
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": None,
            },
        ]

        with self.assertRaisesRegex(
            ValueError,
            "Duplicate purchase line detected",
        ):
            self.service._validate_duplicate_purchase_lines(items)

    def test_different_variants_are_allowed(self):
        items = [
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": 5,
            },
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": 6,
            },
        ]

        self.service._validate_duplicate_purchase_lines(items)

    def test_different_offers_are_allowed(self):
        items = [
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": None,
            },
            {
                "supplier_offer_id": 102,
                "package_specification_id": 20,
                "variant_id": None,
            },
        ]

        self.service._validate_duplicate_purchase_lines(items)

    def test_different_package_specifications_are_allowed(self):
        items = [
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": None,
            },
            {
                "supplier_offer_id": 101,
                "package_specification_id": 21,
                "variant_id": None,
            },
        ]

        self.service._validate_duplicate_purchase_lines(items)

    def test_invalid_variant_id_is_rejected(self):
        invalid_variant_ids = (True, 0, -1, "5")

        for variant_id in invalid_variant_ids:
            with self.subTest(variant_id=variant_id):
                items = [
                    {
                        "supplier_offer_id": 101,
                        "package_specification_id": 20,
                        "variant_id": variant_id,
                    }
                ]

                with self.assertRaisesRegex(
                    ValueError,
                    "Variant ID must be a positive integer",
                ):
                    self.service._validate_duplicate_purchase_lines(
                        items
                    )

    def test_invalid_purchase_line_is_rejected(self):
        with self.assertRaisesRegex(
            ValueError,
            "Each purchase item must be a dictionary",
        ):
            self.service._validate_duplicate_purchase_lines(
                ["invalid"]
            )


class TestPurchaseServicePreparation(unittest.TestCase):
    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)
        self.service.db = MagicMock()

    def test_prepare_purchase_items_rejects_duplicate_lines(self):
        items = [
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": None,
                "product_id": 10,
                "quantity": 1,
                "unit_cost": "12.50",
            },
            {
                "supplier_offer_id": 101,
                "package_specification_id": 20,
                "variant_id": None,
                "product_id": 10,
                "quantity": 2,
                "unit_cost": "12.50",
            },
        ]

        with self.assertRaisesRegex(
            ValueError, "Duplicate purchase line detected"
        ):
            self.service.prepare_purchase_items(items, supplier_id=1)

        self.service.db.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
