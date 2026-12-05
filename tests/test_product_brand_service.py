
import unittest
from unittest.mock import MagicMock

from mysql.connector import Error

from app.services.product_brand_service import ProductBrandService


class TestProductBrandService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = ProductBrandService(self.db)

    def test_associate_brand_commits(self):
        self.db.execute.return_value.fetchone.return_value = (True,)

        result = self.service.associate_brand(2, 5)

        self.assertTrue(result)
        self.assertEqual(self.db.execute.call_count, 2)
        self.assertEqual(
            self.db.execute.call_args.args[1],
            (2, 5),
        )
        self.db.commit.assert_called_once()

    def test_associate_brand_rejects_invalid_ids(self):
        for value in (0, -1, True, "1"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service.associate_brand(value, 5)

                with self.assertRaises(ValueError):
                    self.service.associate_brand(2, value)

        self.db.execute.assert_not_called()

    def test_associate_brand_rejects_missing_brand(self):
        self.db.execute.return_value.fetchone.return_value = None

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.service.associate_brand(2, 5)

        self.db.commit.assert_not_called()

    def test_associate_brand_rejects_inactive_brand(self):
        self.db.execute.return_value.fetchone.return_value = (False,)

        with self.assertRaisesRegex(ValueError, "Inactive"):
            self.service.associate_brand(2, 5)

        self.assertEqual(self.db.execute.call_count, 1)
        self.db.commit.assert_not_called()

    def test_associate_brand_rejects_duplicate(self):
        self.db.execute.return_value.fetchone.return_value = (True,)
        self.db.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(True,))),
            Error(errno=1062, msg="Duplicate entry"),
        ]

        with self.assertRaisesRegex(ValueError, "already associated"):
            self.service.associate_brand(2, 5)

        self.db.rollback.assert_called_once()

    def test_associate_brand_maps_missing_foreign_key(self):
        self.db.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(True,))),
            Error(errno=1452, msg="Foreign key failure"),
        ]

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.service.associate_brand(2, 5)

        self.db.rollback.assert_called_once()

    def test_remove_brand_commits(self):
        self.db.execute.return_value.rowcount = 1

        result = self.service.remove_brand(2, 5)

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()

    def test_remove_brand_rejects_missing_association(self):
        self.db.execute.return_value.rowcount = 0

        with self.assertRaisesRegex(ValueError, "not found"):
            self.service.remove_brand(2, 5)

        self.db.rollback.assert_called_once()

    def test_remove_brand_rejects_association_with_variants(self):
        self.db.execute.side_effect = Error(
            errno=1451,
            msg="Referenced row",
        )

        with self.assertRaisesRegex(ValueError, "variants depend"):
            self.service.remove_brand(2, 5)

        self.db.rollback.assert_called_once()

    def test_list_brands_for_product(self):
        cursor = self.db.execute.return_value
        cursor.fetchall.return_value = [(5, "India Gate", True, None)]

        result = self.service.list_brands_for_product(2)

        self.assertEqual(result[0][1], "India Gate")
        self.assertEqual(
            self.db.execute.call_args.args[1],
            (2,),
        )
        cursor.close.assert_called_once()

        def test_list_products_for_brand(self):
            cursor = self.db.execute.return_value
            cursor.fetchall.return_value = [
                (2, 1, "RICE-01", "Basmati Rice", None)
            ]

            result = self.service.list_products_for_brand(5)

            self.assertEqual(result[0][0], 2)

            query, params = self.db.execute.call_args.args

            self.assertIn("WHERE pb.brand_id = %s", query)
            self.assertEqual(params, (5,))
            cursor.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
