
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from app.services.inventory_service import InventoryService


class TestInventoryService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = InventoryService(self.db)

    def test_stock_in_accepts_fractional_quantity(self):
        self.db.execute.return_value.fetchone.return_value = (
            Decimal("10.0000"),
        )
        self.db.execute.return_value.rowcount = 1

        result = self.service.stock_in(1, Decimal("1.2500"))

        self.assertEqual(result, Decimal("11.2500"))
        self.assertEqual(self.db.execute.call_count, 2)

        select_call = self.db.execute.call_args_list[0]
        self.assertIn("FOR UPDATE", select_call.args[0])
        self.assertEqual(select_call.args[1], (1,))

    def test_stock_in_accepts_integer_quantity(self):
        self.db.execute.return_value.fetchone.return_value = (
            Decimal("10.0000"),
        )
        self.db.execute.return_value.rowcount = 1

        result = self.service.stock_in(1, 2)

        self.assertEqual(result, Decimal("12.0000"))

    def test_stock_in_rejects_zero_quantity(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(1, 0)

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_negative_quantity(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(1, Decimal("-1.5"))

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_boolean_quantity(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(1, True)

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_invalid_product_id(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(0, 1)

        self.db.execute.assert_not_called()

    def test_get_product_stock_rejects_missing_product(self):
        self.db.execute.return_value.fetchone.return_value = None

        with self.assertRaisesRegex(ValueError, "Product does not exist"):
            self.service.get_product_stock(999)

    def test_stock_in_rejects_missing_product(self):
        self.db.execute.return_value.fetchone.return_value = None

        with self.assertRaisesRegex(ValueError, "Product does not exist"):
            self.service.stock_in(999, 1)

        self.assertEqual(self.db.execute.call_count, 1)

    def test_stock_in_rejects_more_than_four_decimal_places(self):
        with self.assertRaisesRegex(ValueError, "4 decimal places"):
            self.service.stock_in(1, Decimal("1.12345"))

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_nan(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(1, Decimal("NaN"))

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_infinity(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(1, Decimal("Infinity"))

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_oversized_quantity(self):
        with self.assertRaisesRegex(ValueError, "supported range"):
            self.service.stock_in(1, Decimal("10000000000"))

        self.db.execute.assert_not_called()

    def test_stock_in_rejects_boolean_product_id(self):
        with self.assertRaises(ValueError):
            self.service.stock_in(True, 1)

        self.db.execute.assert_not_called()

    def test_stock_in_accepts_maximum_resulting_stock(self):
        self.db.execute.return_value.fetchone.return_value = (
            Decimal("9999999999.0000"),
        )
        self.db.execute.return_value.rowcount = 1

        result = self.service.stock_in(1, Decimal("0.9999"))

        self.assertEqual(result, Decimal("9999999999.9999"))
        self.assertEqual(self.db.execute.call_count, 2)

        update_call = self.db.execute.call_args_list[1]
        self.assertIn("quantity <= %s", update_call.args[0])
        self.assertEqual(
            update_call.args[1],
            (
                Decimal("0.9999"),
                1,
                Decimal("9999999999.0000"),
            ),
        )

    def test_stock_in_rejects_resulting_stock_above_maximum(self):
        self.db.execute.return_value.fetchone.return_value = (
            Decimal("9999999999.9999"),
        )

        with self.assertRaisesRegex(ValueError, "Resulting stock"):
            self.service.stock_in(1, Decimal("0.0001"))

        self.assertEqual(self.db.execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
