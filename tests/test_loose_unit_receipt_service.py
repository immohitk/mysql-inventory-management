import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from app.services.loose_unit_receipt_service import (
    LooseUnitReceiptService,
)


class TestLooseUnitReceiptService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()

        self.conversion_patcher = patch(
            "app.services.loose_unit_receipt_service.UnitConversionService"
        )
        self.inventory_patcher = patch(
            "app.services.loose_unit_receipt_service.InventoryService"
        )

        self.conversion_class = self.conversion_patcher.start()
        self.inventory_class = self.inventory_patcher.start()

        self.conversion = self.conversion_class.return_value
        self.inventory = self.inventory_class.return_value

        self.service = LooseUnitReceiptService(self.db)

        self.db.execute.return_value.fetchone.return_value = (2,)

    def tearDown(self):
        self.conversion_patcher.stop()
        self.inventory_patcher.stop()

    def test_receive_converts_and_commits(self):
        self.conversion.convert.return_value = Decimal("1.2500")

        result = self.service.receive(10, "1250", 1)

        self.assertEqual(result, Decimal("1.2500"))
        self.conversion.convert.assert_called_once_with(
            Decimal("1250"),
            1,
            2,
        )
        self.inventory.stock_in.assert_called_once_with(
            10,
            Decimal("1.2500"),
        )
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

    def test_receive_accepts_same_inventory_unit(self):
        self.conversion.convert.return_value = Decimal("5")

        result = self.service.receive(10, "5", 2)

        self.assertEqual(result, Decimal("5"))
        self.conversion.convert.assert_called_once_with(
            Decimal("5"),
            2,
            2,
        )
        self.db.commit.assert_called_once()

    def test_receive_rejects_missing_product(self):
        self.db.execute.return_value.fetchone.return_value = None

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.service.receive(10, "5", 2)

        self.conversion.convert.assert_not_called()
        self.inventory.stock_in.assert_not_called()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_receive_rejects_product_without_inventory_unit(self):
        self.db.execute.return_value.fetchone.return_value = (None,)

        with self.assertRaisesRegex(ValueError, "no assigned inventory unit"):
            self.service.receive(10, "5", 2)

        self.conversion.convert.assert_not_called()
        self.inventory.stock_in.assert_not_called()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_receive_rolls_back_when_conversion_fails(self):
        self.conversion.convert.side_effect = ValueError(
            "No conversion path exists."
        )

        with self.assertRaisesRegex(ValueError, "conversion path"):
            self.service.receive(10, "5", 1)

        self.inventory.stock_in.assert_not_called()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_receive_rolls_back_when_stock_posting_fails(self):
        self.conversion.convert.return_value = Decimal("5")
        self.inventory.stock_in.side_effect = RuntimeError(
            "Stock update failed"
        )

        with self.assertRaisesRegex(RuntimeError, "Stock update failed"):
            self.service.receive(10, "5", 2)

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_receive_rejects_excess_converted_precision(self):
        self.conversion.convert.return_value = Decimal("1.12345")

        with self.assertRaisesRegex(ValueError, "4 decimal places"):
            self.service.receive(10, "1", 1)

        self.inventory.stock_in.assert_not_called()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_receive_rejects_invalid_ids_before_database_access(self):
        invalid_cases = (
            (0, 1),
            (True, 1),
            (1, 0),
            (1, False),
        )

        for product_id, unit_id in invalid_cases:
            with self.subTest(product_id=product_id, unit_id=unit_id):
                self.db.reset_mock()

                with self.assertRaises(ValueError):
                    self.service.receive(product_id, "1", unit_id)

                self.db.execute.assert_not_called()

    def test_receive_rejects_invalid_quantities_before_database_access(self):
        for quantity in (0, -1, True, None, "invalid", "NaN", "Infinity"):
            with self.subTest(quantity=quantity):
                self.db.reset_mock()

                with self.assertRaises(ValueError):
                    self.service.receive(10, quantity, 2)

                self.db.execute.assert_not_called()

    def test_shared_connection_is_not_closed(self):
        self.service.close()
        self.db.close.assert_not_called()

    def test_receive_rejects_quantity_at_upper_limit(self):
        with self.assertRaisesRegex(ValueError, "supported range"):
            self.service.receive(10, "10000000000", 2)

        self.db.execute.assert_not_called()

    def test_receive_accepts_quantity_just_below_upper_limit(self):
        quantity = Decimal("9999999999.9999")
        self.conversion.convert.return_value = quantity

        result = self.service.receive(10, quantity, 2)

        self.assertEqual(result, quantity)
        self.inventory.stock_in.assert_called_once_with(10, quantity)
        self.db.commit.assert_called_once()

    def test_receive_rejects_invalid_converted_quantities(self):
        invalid_quantities = (
            Decimal("0"),
            Decimal("-1"),
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
            Decimal("10000000000"),
        )

        for converted_quantity in invalid_quantities:
            with self.subTest(converted_quantity=converted_quantity):
                self.db.reset_mock()
                self.inventory.reset_mock()
                self.conversion.reset_mock()

                self.db.execute.return_value.fetchone.return_value = (2,)
                self.conversion.convert.return_value = converted_quantity

                with self.assertRaises(ValueError):
                    self.service.receive(10, "1", 1)

                self.inventory.stock_in.assert_not_called()
                self.db.rollback.assert_called_once()
                self.db.commit.assert_not_called()

    def test_receive_rolls_back_when_commit_fails(self):
        self.conversion.convert.return_value = Decimal("5")
        self.db.commit.side_effect = RuntimeError("Commit failed")

        with self.assertRaisesRegex(RuntimeError, "Commit failed"):
            self.service.receive(10, "5", 2)

        self.inventory.stock_in.assert_called_once_with(
            10,
            Decimal("5"),
        )
        self.db.commit.assert_called_once()
        self.db.rollback.assert_called_once()

    def test_receive_closes_cursor_when_fetchone_fails(self):
        cursor = self.db.execute.return_value
        cursor.fetchone.side_effect = RuntimeError("Fetch failed")

        with self.assertRaisesRegex(RuntimeError, "Fetch failed"):
            self.service.receive(10, "5", 2)

        cursor.close.assert_called_once()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_receive_rejects_converted_quantity_above_upper_limit(self):
        self.conversion.convert.return_value = Decimal("10000000000.0001")

        with self.assertRaisesRegex(ValueError, "supported inventory range"):
            self.service.receive(10, "1", 1)

        self.inventory.stock_in.assert_not_called()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
