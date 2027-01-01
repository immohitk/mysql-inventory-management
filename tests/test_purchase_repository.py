
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from app.db.purchase_repository import PurchaseRepository


class TestPurchaseRepository(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.repository = PurchaseRepository(self.db)
        self.cursor = self.db.execute.return_value

    def test_update_purchase_commercial_identity_persists_header_snapshot(self):
        self.cursor.rowcount = 1

        result = self.repository.update_purchase_commercial_identity(
            purchase_id=42,
            supplier_name_snapshot="Acme Supplies",
            currency_code=None,
        )

        query, params = self.db.execute.call_args.args
        self.assertIn("supplier_name_snapshot = %s", query)
        self.assertIn("purchase_workflow_type = 'PACKAGE_AWARE'", query)
        self.assertEqual(params, ("Acme Supplies", None, 42))
        self.assertEqual(result, 1)
        self.cursor.close.assert_called_once()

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

    def test_historical_snapshot_reads_only_persisted_purchase_facts(self):
        cursors = [MagicMock() for _ in range(14)]
        purchase_row = (42, 8, "Acme at purchase", None, "INR", "251.00", "COMPLETED", "PACKAGE_AWARE")
        cursors[0].fetchall.return_value = [purchase_row]
        cursors[1].fetchall.return_value = [(12, 3, "2.0000", "125.50", "251.00")]
        for cursor in cursors[2:]:
            cursor.fetchall.return_value = []
        self.db.execute.side_effect = cursors

        result = self.repository.get_purchase_historical_snapshot(42)

        self.assertEqual(result["purchase"], purchase_row)
        self.assertEqual(result["items"], [(12, 3, "2.0000", "125.50", "251.00")])
        self.assertEqual(
            set(result),
            {"purchase", "items", "offer_snapshots", "package_snapshots",
             "package_content_snapshots", "financial_components", "financial_allocations",
             "receipt_snapshots", "delivery_discrepancy_snapshots",
             "condition_classification_snapshots", "condition_snapshots",
             "actual_content_snapshots", "conversion_chains", "conversion_steps"},
        )
        self.assertEqual(self.db.execute.call_count, 14)
        for cursor in cursors:
            cursor.close.assert_called_once()
        for call in self.db.execute.call_args_list:
            self.assertEqual(call.args[1], (42,))
            query = call.args[0].lower()
            self.assertNotIn("join products", query)
            self.assertNotIn("join suppliers", query)
            self.assertNotIn("join supplier_offers", query)
            self.assertNotIn("join package_specifications", query)

    def test_historical_snapshot_returns_none_when_purchase_is_missing(self):
        self.cursor.fetchall.return_value = []

        result = self.repository.get_purchase_historical_snapshot(404)

        self.assertIsNone(result)
        self.db.execute.assert_called_once()
        self.assertEqual(self.db.execute.call_args.args[1], (404,))
        self.cursor.close.assert_called_once()

    def test_historical_snapshot_closes_cursor_when_read_fails(self):
        self.cursor.fetchall.side_effect = RuntimeError("snapshot read failed")

        with self.assertRaisesRegex(RuntimeError, "snapshot read failed"):
            self.repository.get_purchase_historical_snapshot(42)

        self.cursor.close.assert_called_once()

    def test_cursor_closes_when_fetch_fails(self):
        self.cursor.fetchall.side_effect = RuntimeError("fetch failed")

        with self.assertRaisesRegex(RuntimeError, "fetch failed"):
            self.repository.get_products_by_purchase(42)

        self.cursor.close.assert_called_once()


    def test_update_purchase_item_identity_snapshots_persists_product_and_variant_fields(self):
        self.cursor.rowcount = 1

        result = self.repository.update_purchase_item_identity_snapshots(
            purchase_item_id=12,
            product_sku_snapshot="PROD-1",
            product_name_snapshot="Product One",
            variant_id=7,
            variant_name_snapshot="Large",
            variant_sku_snapshot="PROD-1-L",
            variant_barcode_snapshot=None,
            variant_brand_id_snapshot=3,
            variant_brand_name_snapshot="Brand One",
            variant_content_quantity_snapshot="500.0000",
            variant_content_unit_id_snapshot=2,
            variant_content_unit_name_snapshot="Millilitre",
            variant_content_unit_code_snapshot="ml",
            variant_content_unit_type_snapshot="VOLUME",
        )

        self.assertEqual(result, 1)
        query, params = self.db.execute.call_args.args
        self.assertIn("product_sku_snapshot = %s", query)
        self.assertIn("variant_content_unit_type_snapshot = %s", query)
        self.assertEqual(
            params,
            ("PROD-1", "Product One", 7, "Large", "PROD-1-L", None,
             3, "Brand One", "500.0000", 2, "Millilitre", "ml",
             "VOLUME", 12),
        )
        self.cursor.close.assert_called_once()


    def test_persist_purchase_item_inline_snapshots_uses_one_update(self):
        self.cursor.rowcount = 1

        result = self.repository.persist_purchase_item_inline_snapshots(
            purchase_item_id=202,
            product_sku_snapshot="SKU-10",
            product_name_snapshot="Test Product",
            supplier_offer_id=55,
            package_specification_id=20,
            ordered_package_count="2.0000",
            invoice_line_amount="24.00",
            price_basis="PACKAGE_SPECIFICATION",
            package_aware=True,
        )

        query, params = self.db.execute.call_args.args
        self.assertEqual(query.count("UPDATE purchase_items"), 1)
        self.assertIn("product_sku_snapshot = %s", query)
        self.assertIn("supplier_offer_id = %s", query)
        self.assertIn("package_specification_id = %s", query)
        self.assertIn("WHEN %s THEN 'PACKAGE_AWARE'", query)
        self.assertEqual(params[0], True)
        self.assertEqual(params[1:6], (55, 20, "2.0000", "24.00", "PACKAGE_SPECIFICATION"))
        self.assertEqual(params[-1], 202)
        self.assertEqual(result, 1)
        self.cursor.close.assert_called_once()

    def test_update_purchase_item_package_identity_marks_package_aware_line(self):
        self.cursor.rowcount = 1

        result = self.repository.update_purchase_item_package_identity(
            purchase_item_id=12,
            supplier_offer_id=7,
            package_specification_id=9,
            ordered_package_count="2.0000",
            invoice_line_amount="251.00",
            price_basis="PACKAGE_SPECIFICATION",
        )

        self.assertEqual(result, 1)
        query, params = self.db.execute.call_args.args
        self.assertIn("purchase_workflow_type = 'PACKAGE_AWARE'", query)
        self.assertIn("ordered_package_count = %s", query)
        self.assertEqual(
            params,
            (7, 9, "2.0000", "251.00", "PACKAGE_SPECIFICATION", 12),
        )
        self.cursor.close.assert_called_once()

    def test_create_purchase_item_offer_snapshot_persists_selected_terms(self):
        self.cursor.lastrowid = 81

        result = self.repository.create_purchase_item_offer_snapshot(
            12, 7, "125.50", "2.0000", "PER_PACKAGE", 4
        )

        self.assertEqual(result, 81)
        query, params = self.db.execute.call_args.args
        self.assertIn("INSERT INTO purchase_item_offer_snapshots", query)
        self.assertIn("offer_terms_version_snapshot", query)
        self.assertEqual(params, (12, 7, 4, "125.50", "2.0000", "PER_PACKAGE"))
        self.cursor.close.assert_called_once()

    def test_create_purchase_financial_component_snapshot_persists_explicit_values(self):
        self.cursor.lastrowid = 91

        result = self.repository.create_purchase_financial_component_snapshot(
            purchase_id=5,
            component_level="LINE",
            component_type="DISCOUNT",
            component_name_snapshot="Trade discount",
            calculation_method="PERCENTAGE",
            amount="12.50",
            component_sequence=1,
            purchase_item_id=12,
            rate_snapshot="5.000000",
        )

        self.assertEqual(result, 91)
        query, params = self.db.execute.call_args.args
        self.assertIn("INSERT INTO purchase_financial_components", query)
        self.assertEqual(
            params,
            (5, 12, "LINE", "DISCOUNT", None, "Trade discount",
             "PERCENTAGE", "5.000000", None, None, None, "12.50", 1, None),
        )
        self.cursor.close.assert_called_once()

    def test_create_purchase_financial_component_allocation_persists_basis_and_amount(self):
        self.cursor.lastrowid = 92

        result = self.repository.create_purchase_financial_component_allocation(
            financial_component_id=31,
            purchase_item_id=12,
            purchase_id=5,
            allocation_basis="NET_VALUE",
            allocation_basis_amount="250.00000000",
            allocated_amount="7.50",
        )

        self.assertEqual(result, 92)
        query, params = self.db.execute.call_args.args
        self.assertIn("INSERT INTO purchase_financial_component_allocations", query)
        self.assertEqual(params, (31, 12, 5, "NET_VALUE", "250.00000000", "7.50"))
        self.cursor.close.assert_called_once()

    def test_persist_financial_snapshots_reconciles_header_allocation(self):
        component_cursor = MagicMock()
        component_cursor.lastrowid = 91
        allocation_cursor = MagicMock()
        allocation_cursor.lastrowid = 92
        self.db.execute.side_effect = [component_cursor, allocation_cursor]

        result = self.repository.persist_purchase_financial_snapshots(
            5,
            [{
                "component_level": "HEADER",
                "component_type": "CHARGE",
                "component_name_snapshot": "Freight",
                "calculation_method": "FIXED",
                "amount": "10.00",
                "component_sequence": 1,
                "allocations": [{
                    "purchase_item_id": 12,
                    "allocation_basis": "NET_VALUE",
                    "allocation_basis_amount": "250.00",
                    "allocated_amount": "10.00",
                }],
            }],
        )

        self.assertEqual(result, [91])
        self.assertEqual(self.db.execute.call_count, 2)
        component_cursor.close.assert_called_once()
        allocation_cursor.close.assert_called_once()
        self.assertIn("INSERT INTO purchase_financial_components", self.db.execute.call_args_list[0].args[0])
        self.assertIn("INSERT INTO purchase_financial_component_allocations", self.db.execute.call_args_list[1].args[0])

    def test_persist_financial_snapshots_allows_unallocated_header_percentage_tax_with_explicit_basis(self):
        component_cursor = MagicMock()
        component_cursor.lastrowid = 91
        self.db.execute.return_value = component_cursor

        result = self.repository.persist_purchase_financial_snapshots(
            5,
            [{
                "component_level": "HEADER",
                "component_type": "TAX",
                "component_name_snapshot": "Aggregate invoice tax",
                "calculation_method": "PERCENTAGE",
                "rate_snapshot": "18.000000",
                "taxable_basis": "250.00",
                "amount": "45.00",
                "component_sequence": 1,
                "allocations": [],
            }],
        )

        self.assertEqual(result, [91])
        self.db.execute.assert_called_once()
        query, params = self.db.execute.call_args.args
        self.assertIn("INSERT INTO purchase_financial_components", query)
        self.assertEqual(params[9:12], (None, Decimal("250.00000000"), Decimal("45.00")))
        component_cursor.close.assert_called_once()

    def test_persist_financial_snapshots_rejects_unreconciled_allocation_before_writes(self):
        component = {
            "component_level": "HEADER",
            "component_type": "DISCOUNT",
            "component_name_snapshot": "Invoice discount",
            "calculation_method": "FIXED",
            "amount": "10.00",
            "component_sequence": 1,
            "allocations": [{
                "purchase_item_id": 12,
                "allocation_basis": "NET_VALUE",
                "allocated_amount": "9.99",
            }],
        }

        with self.assertRaisesRegex(ValueError, "reconcile exactly"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_persist_financial_snapshots_rejects_amount_precision_beyond_schema(self):
        component = {
            "component_level": "HEADER",
            "component_type": "CHARGE",
            "component_name_snapshot": "Freight",
            "calculation_method": "FIXED",
            "amount": "10.001",
            "component_sequence": 1,
            "allocations": [],
        }

        with self.assertRaisesRegex(ValueError, "at most 2 decimal places"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_persist_financial_snapshots_rejects_amount_outside_decimal_column_range(self):
        component = {
            "component_level": "HEADER",
            "component_type": "CHARGE",
            "component_name_snapshot": "Freight",
            "calculation_method": "FIXED",
            "amount": "10000000000.00",
            "component_sequence": 1,
            "allocations": [],
        }

        with self.assertRaisesRegex(ValueError, "exceeds supported decimal precision"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_persist_financial_snapshots_rejects_allocation_basis_precision_overflow(self):
        component = {
            "component_level": "HEADER",
            "component_type": "CHARGE",
            "component_name_snapshot": "Freight",
            "calculation_method": "FIXED",
            "amount": "10.00",
            "component_sequence": 1,
            "allocations": [{
                "purchase_item_id": 12,
                "allocation_basis": "NET_VALUE",
                "allocation_basis_amount": "1.000000001",
                "allocated_amount": "10.00",
            }],
        }

        with self.assertRaisesRegex(ValueError, "at most 8 decimal places"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_persist_financial_snapshots_rejects_component_allocation_basis_precision_overflow(self):
        component = {
            "component_level": "HEADER",
            "component_type": "CHARGE",
            "component_name_snapshot": "Freight",
            "calculation_method": "FIXED",
            "amount": "10.00",
            "component_sequence": 1,
            "allocation_basis_snapshot": "10.000000001",
            "allocations": [],
        }

        with self.assertRaisesRegex(ValueError, "at most 8 decimal places"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_persist_financial_snapshots_rejects_text_exceeding_schema_length(self):
        component = {
            "component_level": "HEADER",
            "component_type": "CHARGE",
            "component_name_snapshot": "F" * 101,
            "calculation_method": "FIXED",
            "amount": "10.00",
            "component_sequence": 1,
            "allocations": [],
        }

        with self.assertRaisesRegex(ValueError, "100-character schema limit"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_persist_financial_snapshots_rejects_line_level_allocations(self):
        component = {
            "component_level": "LINE",
            "component_type": "TAX",
            "component_name_snapshot": "GST",
            "calculation_method": "PERCENTAGE",
            "rate_snapshot": "18.000000",
            "amount": "18.00",
            "component_sequence": 1,
            "purchase_item_id": 12,
            "allocations": [{
                "purchase_item_id": 12,
                "allocation_basis": "LINE_NET",
                "allocated_amount": "18.00",
            }],
        }

        with self.assertRaisesRegex(ValueError, "cannot have allocations"):
            self.repository.persist_purchase_financial_snapshots(5, [component])

        self.db.execute.assert_not_called()

    def test_create_purchase_item_package_snapshot_persists_version(self):
        self.cursor.lastrowid = 82

        result = self.repository.create_purchase_item_package_snapshot(
            12, 1, 9, "Carton of bottles", 3, "Carton"
        )

        self.assertEqual(result, 82)
        query, params = self.db.execute.call_args.args
        self.assertIn("INSERT INTO purchase_item_package_snapshots", query)
        self.assertEqual(params, (12, 1, 9, "Carton of bottles", 3, "Carton"))
        self.cursor.close.assert_called_once()

    def test_select_purchase_item_package_snapshot_version_updates_exact_line(self):
        self.cursor.rowcount = 1

        result = self.repository.select_purchase_item_package_snapshot_version(
            12, 2
        )

        self.assertEqual(result, 1)
        query, params = self.db.execute.call_args.args
        self.assertIn("SET selected_package_snapshot_version = %s", query)
        self.assertEqual(params, (2, 12))
        self.cursor.close.assert_called_once()

    def test_create_package_content_snapshot_preserves_parent_and_ordering(self):
        self.cursor.lastrowid = 83

        result = self.repository.create_purchase_item_package_content_snapshot(
            package_snapshot_id=20,
            parent_snapshot_id=82,
            source_package_content_id=44,
            sequence_number=1,
            quantity="6.0000",
            unit_id_snapshot=2,
            unit_name_snapshot="Bottle",
            unit_code_snapshot="btl",
            unit_type_snapshot="COUNT",
            package_form_id_snapshot=3,
            package_form_name_snapshot="Carton",
            nested_package_specification_id_snapshot=9,
            nested_package_name_snapshot="Six-pack",
            ordering_source="CAPTURE",
        )

        self.assertEqual(result, 83)
        query, params = self.db.execute.call_args.args
        self.assertIn("INSERT INTO purchase_item_package_content_snapshots", query)
        self.assertEqual(
            params,
            (20, 82, 44, 1, "6.0000", 2, "Bottle", "btl", "COUNT",
             3, "Carton", 9, "Six-pack", "CAPTURE"),
        )
        self.cursor.close.assert_called_once()

    def test_persist_package_snapshot_inserts_parent_before_child_and_selects_version(self):
        cursors = []
        for lastrowid, rowcount in ((200, 1), (201, 1), (202, 1), (0, 1)):
            cursor = MagicMock()
            cursor.lastrowid = lastrowid
            cursor.rowcount = rowcount
            cursors.append(cursor)
        self.db.execute.side_effect = cursors

        snapshot_data = {
            "source_package_specification_id": 9,
            "package_name": "Master carton",
            "package_form_id": 3,
            "package_form_name": "Carton",
            "content_nodes": [
                {
                    "parent_index": None,
                    "source_package_content_id": 44,
                    "sequence_number": 1,
                    "quantity": "6.0000",
                    "unit_id": 2,
                    "unit_name": "Bottle",
                    "unit_code": "btl",
                    "unit_type": "COUNT",
                    "package_form_id": 4,
                    "package_form_name": "Inner pack",
                    "nested_package_specification_id": 10,
                    "nested_package_name": "Six-pack",
                    "ordering_source": "CAPTURE",
                },
                {
                    "parent_index": 0,
                    "source_package_content_id": 45,
                    "sequence_number": 1,
                    "quantity": "6.0000",
                    "unit_id": 2,
                    "unit_name": "Bottle",
                    "unit_code": "btl",
                    "unit_type": "COUNT",
                    "package_form_id": None,
                    "package_form_name": None,
                    "nested_package_specification_id": None,
                    "nested_package_name": None,
                    "ordering_source": "CAPTURE",
                },
            ],
        }

        result = self.repository.persist_purchase_item_package_snapshot(
            12, 1, snapshot_data
        )

        self.assertEqual(result, 200)
        self.assertEqual(self.db.execute.call_count, 4)
        parent_params = self.db.execute.call_args_list[1].args[1]
        child_params = self.db.execute.call_args_list[2].args[1]
        self.assertEqual(parent_params[0:3], (200, None, 44))
        self.assertEqual(child_params[0:3], (200, 201, 45))
        self.assertEqual(
            self.db.execute.call_args_list[3].args[1], (1, 12)
        )
        for cursor in cursors:
            cursor.close.assert_called_once()

    def test_persist_package_snapshot_rejects_forward_parent_reference(self):
        snapshot_data = {
            "source_package_specification_id": 9,
            "package_name": "Master carton",
            "package_form_id": 3,
            "package_form_name": "Carton",
            "content_nodes": [
                {
                    "parent_index": 0,
                    "quantity": "1.0000",
                    "unit_name": "Bottle",
                    "unit_code": "btl",
                    "unit_type": "COUNT",
                }
            ],
        }

        with self.assertRaisesRegex(ValueError, "earlier node"):
            self.repository.persist_purchase_item_package_snapshot(
                12, 1, snapshot_data
            )

        self.db.execute.assert_not_called()

    def test_insert_cursor_closes_when_database_write_fails(self):
        self.db.execute.side_effect = RuntimeError("write failed")

        with self.assertRaisesRegex(RuntimeError, "write failed"):
            self.repository.create_purchase_item_offer_snapshot(
                12, 7, "125.50", "2.0000", "PER_PACKAGE"
            )



if __name__ == "__main__":
    unittest.main()
