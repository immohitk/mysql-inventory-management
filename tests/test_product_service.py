import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from app.services.product_service import ProductService


class TestProductService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = ProductService(self.db)

    @staticmethod
    def valid_product_values(**overrides):
        values = {
            "category_id": 1,
            "supplier_id": 2,
            "sku": "SKU-001",
            "name": "Test product",
            "description": "Test",
            "cost_price": "2.50",
            "selling_price": "3.50",
            "quantity": Decimal("1.2500"),
            "reorder_level": Decimal("0.5000"),
            "inventory_unit_id": 7,
        }
        values.update(overrides)
        return values

    def test_create_product_requires_inventory_unit(self):
        values = self.valid_product_values(inventory_unit_id=None)
        with self.assertRaisesRegex(ValueError, "inventory unit is required"):
            self.service.create_product(**values)
        self.db.execute.assert_not_called()

    def test_create_product_persists_explicit_unit_and_decimal_quantities(self):
        unit_cursor = MagicMock()
        unit_cursor.fetchone.return_value = (7,)
        insert_cursor = MagicMock()
        insert_cursor.lastrowid = 42
        self.db.execute.side_effect = [unit_cursor, insert_cursor]

        result = self.service.create_product(**self.valid_product_values())

        self.assertEqual(result, 42)
        self.assertEqual(self.db.execute.call_count, 2)
        insert_sql, insert_params = self.db.execute.call_args_list[1].args
        self.assertIn("inventory_unit_id", insert_sql)
        self.assertEqual(insert_params[2], 7)
        self.assertEqual(insert_params[8], Decimal("1.2500"))
        self.assertEqual(insert_params[9], Decimal("0.5000"))
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()
        unit_cursor.close.assert_called_once()
        insert_cursor.close.assert_called_once()

    def test_create_product_rejects_unknown_inventory_unit(self):
        unit_cursor = MagicMock()
        unit_cursor.fetchone.return_value = None
        self.db.execute.return_value = unit_cursor

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.service.create_product(**self.valid_product_values())

        self.assertEqual(self.db.execute.call_count, 1)
        self.db.commit.assert_not_called()

    def test_quantity_accepts_four_decimal_places(self):
        self.assertEqual(
            self.service._validate_quantity("1.2345", "Quantity"),
            Decimal("1.2345"),
        )

    def test_quantity_rejects_more_than_four_decimal_places(self):
        with self.assertRaisesRegex(ValueError, "4 decimal places"):
            self.service._validate_quantity("1.23456", "Quantity")

    def test_quantity_rejects_nan_and_infinity(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service._validate_quantity(value, "Quantity")

    def test_legacy_product_stock_cannot_change_without_verified_unit(self):
        current_cursor = MagicMock()
        current_cursor.fetchone.return_value = (None, Decimal("5.0000"), Decimal("0.5000"))
        self.db.execute.return_value = current_cursor
        values = self.valid_product_values(
            quantity=Decimal("6.0000"),
            inventory_unit_id=None,
        )

        with self.assertRaisesRegex(ValueError, "verified inventory unit"):
            self.service.update_product(product_id=9, **values)

        self.db.execute.assert_called_once()
        self.db.commit.assert_not_called()

    def test_inventory_unit_cannot_change_while_stock_is_nonzero(self):
        current_cursor = MagicMock()
        current_cursor.fetchone.return_value = (3, Decimal("5.0000"), Decimal("0.5000"))
        unit_cursor = MagicMock()
        unit_cursor.fetchone.return_value = (7,)
        self.db.execute.side_effect = [current_cursor, unit_cursor]

        with self.assertRaisesRegex(ValueError, "cannot be changed while stock"):
            self.service.update_product(
                product_id=9,
                **self.valid_product_values(inventory_unit_id=7),
            )

        self.assertEqual(self.db.execute.call_count, 2)
        self.db.commit.assert_not_called()

    def test_update_preserves_existing_unit_when_no_new_unit_is_selected(self):
        current_cursor = MagicMock()
        current_cursor.fetchone.return_value = (3, Decimal("5.0000"), Decimal("0.5000"))
        update_cursor = MagicMock()
        update_cursor.rowcount = 1
        self.db.execute.side_effect = [current_cursor, update_cursor]

        result = self.service.update_product(
            product_id=9,
            **self.valid_product_values(
                quantity=Decimal("5.0000"),
                inventory_unit_id=None,
            ),
        )

        self.assertEqual(result, 1)
        update_sql, update_params = self.db.execute.call_args_list[1].args
        self.assertIn("inventory_unit_id = COALESCE(%s, inventory_unit_id)", update_sql)
        self.assertIsNone(update_params[2])
        self.db.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
