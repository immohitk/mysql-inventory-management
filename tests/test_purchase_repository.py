
import unittest
from unittest.mock import MagicMock

from app.db.purchase_repository import PurchaseRepository


class TestPurchaseRepository(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.repository = PurchaseRepository(self.db)
        self.cursor = self.db.execute.return_value

    def test_get_products_by_purchase_returns_rows(self):
        expected = [
            (1, "SKU-001", "Product A", 2, 10.00, 20.00),
            (2, "SKU-002", "Product B", 1, 15.00, 15.00),
        ]
        self.cursor.fetchall.return_value = expected

        result = self.repository.get_products_by_purchase(42)

        self.assertEqual(result, expected)
        self.cursor.close.assert_called_once()

    def test_get_products_by_purchase_uses_parameterized_query(self):
        self.repository.get_products_by_purchase(42)

        query, params = self.db.execute.call_args.args

        self.assertIn("WHERE pi.purchase_id = %s", query)
        self.assertEqual(params, (42,))

    def test_get_products_by_purchase_orders_by_product_name(self):
        self.repository.get_products_by_purchase(42)

        query = self.db.execute.call_args.args[0]

        self.assertIn("ORDER BY p.name", query)

    def test_cursor_closes_when_fetch_fails(self):
        self.cursor.fetchall.side_effect = RuntimeError("fetch failed")

        with self.assertRaisesRegex(RuntimeError, "fetch failed"):
            self.repository.get_products_by_purchase(42)

        self.cursor.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
