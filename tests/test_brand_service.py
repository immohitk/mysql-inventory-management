
import unittest
from unittest.mock import MagicMock

from mysql.connector import Error

from app.services.brand_service import BrandService


class TestBrandService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = BrandService(self.db)

    def test_create_brand_commits_and_returns_id(self):
        self.db.execute.return_value.lastrowid = 5

        result = self.service.create_brand("  India Gate  ")

        self.assertEqual(result, 5)
        self.db.execute.assert_called_once()
        self.assertEqual(
            self.db.execute.call_args.args[1],
            ("India Gate",),
        )
        self.db.commit.assert_called_once()

    def test_create_brand_rejects_invalid_names(self):
        for value in (None, "", "  ", 123, "x" * 151):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service.create_brand(value)

        self.db.execute.assert_not_called()

    def test_create_brand_maps_duplicate_name(self):
        self.db.execute.side_effect = Error(
            errno=1062,
            msg="Duplicate entry",
        )

        with self.assertRaisesRegex(ValueError, "already exists"):
            self.service.create_brand("India Gate")

        self.db.rollback.assert_called_once()

    def test_get_brand_validates_id(self):
        for value in (0, -1, True, "1"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service.get_brand(value)

        self.db.execute.assert_not_called()

    def test_get_brand_closes_cursor(self):
        cursor = self.db.execute.return_value
        cursor.fetchone.return_value = (1, "India Gate", True, None, None)

        result = self.service.get_brand(1)

        self.assertEqual(result[1], "India Gate")
        cursor.close.assert_called_once()

    def test_list_brands_filters_active(self):
        cursor = self.db.execute.return_value
        cursor.fetchall.return_value = []

        self.service.list_brands(active_only=True)

        query = self.db.execute.call_args.args[0]
        self.assertIn("WHERE is_active = TRUE", query)
        cursor.close.assert_called_once()

    def test_search_brands_uses_parameterized_query(self):
        cursor = self.db.execute.return_value
        cursor.fetchall.return_value = []

        self.service.search_brands("Gate", active_only=True)

        query, params = self.db.execute.call_args.args
        self.assertIn("name LIKE %s", query)
        self.assertIn("is_active = TRUE", query)
        self.assertEqual(params, ("%Gate%",))
        cursor.close.assert_called_once()

    def test_search_brands_rejects_empty_term(self):
        with self.assertRaises(ValueError):
            self.service.search_brands("  ")

        self.db.execute.assert_not_called()

    def test_update_brand_commits(self):
        cursor = self.db.execute.return_value
        cursor.rowcount = 1

        result = self.service.update_brand(1, "Daawat")

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()
        cursor.close.assert_called_once()

    def test_set_brand_active_requires_boolean(self):
        with self.assertRaises(ValueError):
            self.service.set_brand_active(1, 1)

        self.db.execute.assert_not_called()

    def test_set_brand_active_commits(self):
        cursor = self.db.execute.return_value
        cursor.rowcount = 1

        result = self.service.set_brand_active(1, False)

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()
        cursor.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
