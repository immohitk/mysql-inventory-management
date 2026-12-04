
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from mysql.connector import Error

from app.services.product_variant_service import ProductVariantService


class TestProductVariantService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = ProductVariantService(self.db)

    def prepare_valid_creation(self):
        self.db.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(True,))),
            MagicMock(fetchone=MagicMock(return_value=(1,))),
            MagicMock(lastrowid=7),
        ]

    def test_create_variant_with_verified_content(self):
        self.prepare_valid_creation()

        result = self.service.create_variant(
            2,
            5,
            "India Gate Basmati Rice 15 kg",
            "IG-BASMATI-15KG",
            "8901234567890",
            Decimal("15.0000"),
            3,
        )

        self.assertEqual(result, 7)
        self.assertEqual(self.db.execute.call_count, 3)
        insert_params = self.db.execute.call_args_list[2].args[1]
        self.assertEqual(
            insert_params,
            (
                2,
                5,
                "India Gate Basmati Rice 15 kg",
                "IG-BASMATI-15KG",
                "8901234567890",
                Decimal("15.0000"),
                3,
            ),
        )
        self.db.commit.assert_called_once()

    def test_create_variant_without_content_metadata(self):
        self.db.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(True,))),
            MagicMock(lastrowid=8),
        ]

        result = self.service.create_variant(
            2, 5, "Unspecified presentation", "SKU-001"
        )

        self.assertEqual(result, 8)
        self.assertEqual(
            self.db.execute.call_args_list[1].args[1][-2:],
            (None, None),
        )

    def test_create_variant_rejects_invalid_ids(self):
        for value in (0, -1, True, "1"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service.create_variant(
                        value, 5, "Rice 15 kg", "SKU-15"
                    )

                with self.assertRaises(ValueError):
                    self.service.create_variant(
                        2, value, "Rice 15 kg", "SKU-15"
                    )

        self.db.execute.assert_not_called()

    def test_content_quantity_rejects_invalid_values(self):
        for value in (
            0,
            -1,
            True,
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("1.12345"),
            "invalid",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service.create_variant(
                        2,
                        5,
                        "Rice 15 kg",
                        "SKU-15",
                        content_quantity=value,
                        content_unit_id=3,
                    )

        self.db.execute.assert_not_called()

    def test_content_quantity_accepts_boundaries(self):
        self.prepare_valid_creation()

        result = self.service.create_variant(
            2,
            5,
            "Rice",
            "SKU-15",
            content_quantity=Decimal("0.0001"),
            content_unit_id=3,
        )

        self.assertEqual(result, 7)

    def test_content_pair_requires_both_values(self):
        for quantity, unit_id in (
            (Decimal("15"), None),
            (None, 3),
        ):
            with self.subTest(quantity=quantity, unit_id=unit_id):
                with self.assertRaisesRegex(
                    ValueError, "provided together"
                ):
                    self.service.create_variant(
                        2,
                        5,
                        "Rice",
                        "SKU-15",
                        content_quantity=quantity,
                        content_unit_id=unit_id,
                    )

        self.db.execute.assert_not_called()

    def test_create_variant_rejects_missing_association(self):
        self.db.execute.return_value.fetchone.return_value = None

        with self.assertRaisesRegex(ValueError, "not associated"):
            self.service.create_variant(2, 5, "Rice", "SKU-15")

        self.db.commit.assert_not_called()

    def test_create_variant_rejects_inactive_brand(self):
        self.db.execute.return_value.fetchone.return_value = (False,)

        with self.assertRaisesRegex(ValueError, "Inactive"):
            self.service.create_variant(2, 5, "Rice", "SKU-15")

        self.db.commit.assert_not_called()

    def test_create_variant_rejects_missing_content_unit(self):
        self.db.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(True,))),
            MagicMock(fetchone=MagicMock(return_value=None)),
        ]

        with self.assertRaisesRegex(ValueError, "unit does not exist"):
            self.service.create_variant(
                2,
                5,
                "Rice",
                "SKU-15",
                content_quantity=15,
                content_unit_id=3,
            )

        self.db.commit.assert_not_called()

    def test_create_variant_maps_duplicate_sku_or_barcode(self):
        self.db.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(True,))),
            Error(errno=1062, msg="Duplicate entry"),
        ]

        with self.assertRaisesRegex(ValueError, "SKU or barcode"):
            self.service.create_variant(2, 5, "Rice", "SKU-15")

        self.db.rollback.assert_called_once()

    def test_list_variants_filters(self):
        cursor = self.db.execute.return_value
        cursor.fetchall.return_value = []

        self.service.list_variants(
            product_id=2,
            brand_id=5,
            active_only=True,
        )

        query, params = self.db.execute.call_args.args
        self.assertIn("product_id = %s", query)
        self.assertIn("brand_id = %s", query)
        self.assertIn("is_active = TRUE", query)
        self.assertEqual(params, (2, 5))
        cursor.close.assert_called_once()

    def test_search_variants_uses_parameterized_query(self):
        cursor = self.db.execute.return_value
        cursor.fetchall.return_value = []

        self.service.search_variants("15KG", active_only=True)

        query, params = self.db.execute.call_args.args

        self.assertIn("name LIKE %s", query)
        self.assertIn("sku LIKE %s", query)
        self.assertIn("barcode LIKE %s", query)

        # All search conditions must be grouped before active filtering.
        self.assertIn(
            "WHERE (",
            query,
        )
        normalized_query = " ".join(query.split())

        self.assertIn(
            ") AND is_active = TRUE",
            normalized_query,
        )

        self.assertEqual(params, ("%15KG%",) * 3)
        cursor.close.assert_called_once()

    
    def test_update_variant_commits(self):
        unit_cursor = MagicMock()
        unit_cursor.fetchone.return_value = (3,)

        update_cursor = MagicMock()
        update_cursor.rowcount = 1

        self.db.execute.side_effect = [unit_cursor, update_cursor]

        result = self.service.update_variant(
            7,
            "India Gate Basmati Rice 15 kg",
            "IG-BASMATI-15KG",
            content_quantity=15,
            content_unit_id=3,
        )

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()

        unit_cursor.close.assert_called_once()
        update_cursor.close.assert_called_once()


    def test_set_variant_active_requires_boolean(self):
        with self.assertRaises(ValueError):
            self.service.set_variant_active(7, 1)

        self.db.execute.assert_not_called()


    def test_set_variant_active_commits(self):
        cursor = self.db.execute.return_value
        cursor.rowcount = 1

        result = self.service.set_variant_active(7, False)

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()
        cursor.close.assert_called_once()


    def test_set_variant_active_rolls_back_on_database_error(self):
        self.db.execute.side_effect = Error(
            errno=1064,
            msg="Database error",
        )

        with self.assertRaises(Error):
            self.service.set_variant_active(7, False)

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

if __name__ == "__main__":
    unittest.main()
