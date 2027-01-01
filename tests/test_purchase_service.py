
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
            "supplier_name_snapshot": "Test Supplier",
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
        self.service.repository.update_purchase_commercial_identity.return_value = 1
        self.service.repository.update_purchase_item_identity_snapshots.return_value = 1
        self.service.repository.persist_purchase_item_inline_snapshots.return_value = 1
        self.service.repository.persist_purchase_item_inline_snapshots.return_value = 1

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
        self.service.repository.update_purchase_commercial_identity.assert_called_once_with(
            purchase_id=101,
            supplier_name_snapshot=self.purchase["supplier_name_snapshot"],
            currency_code=None,
        )
        self.service.repository.create_purchase_item.assert_called_once()
        self.service.inventory.stock_in.assert_called_once_with(
            product_id=10,
            quantity=2,
        )

    def test_explicit_currency_code_is_persisted_on_purchase_header(self):
        self.purchase["currency_code"] = "INR"
        self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            currency_code="INR",
        )

        self.service.create_purchase.assert_called_once_with(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            currency_code="INR",
        )
        self.service.repository.update_purchase_commercial_identity.assert_called_once_with(
            purchase_id=101,
            supplier_name_snapshot="Test Supplier",
            currency_code="INR",
        )

    def test_currency_code_validation_rejects_ambiguous_values(self):
        for invalid_code in ("inr", "IN", "INR1", "₹INR", 356, "I N"):
            with self.subTest(currency_code=invalid_code):
                with self.assertRaises(ValueError):
                    self.service._validate_currency_code(invalid_code)

    def test_currency_code_validation_allows_legacy_missing_value(self):
        self.assertIsNone(self.service._validate_currency_code(None))

    def test_create_purchase_carries_explicit_currency_code(self):
        service = PurchaseService.__new__(PurchaseService)
        service._validate_supplier = MagicMock()
        service._get_supplier_name_snapshot = MagicMock(
            return_value="Test Supplier"
        )
        service.prepare_purchase_items = MagicMock(return_value=[])
        service.calculate_total = MagicMock(
            return_value=Decimal("0.00")
        )

        result = service.create_purchase(
            1, "2026-12-15", [{"product_id": 10}], currency_code="USD"
        )

        self.assertEqual(result["currency_code"], "USD")

    def test_create_purchase_rejects_invalid_currency_before_preparation(self):
        service = PurchaseService.__new__(PurchaseService)
        service._validate_supplier = MagicMock()

        with self.assertRaises(ValueError):
            service.create_purchase(
                1, "2026-12-15", [], currency_code="usd"
            )

        service._validate_supplier.assert_not_called()

    def test_invoice_financial_components_reconcile_and_persist_atomically(self):
        self.service.repository.create_purchase_item.return_value = 202
        components = [
            {
                "component_level": "LINE",
                "component_type": "TAX",
                "component_name_snapshot": "IGST",
                "component_code_snapshot": "IGST",
                "calculation_method": "PERCENTAGE",
                "rate_snapshot": Decimal("18"),
                "tax_code_snapshot": "GST18",
                "tax_name_snapshot": "Integrated GST",
                "taxable_basis": Decimal("100.00"),
                "amount": Decimal("18.00"),
                "component_sequence": 1,
                "purchase_item_index": 0,
            },
            {
                "component_level": "HEADER",
                "component_type": "CHARGE",
                "component_name_snapshot": "Freight",
                "component_code_snapshot": "FREIGHT",
                "calculation_method": "FIXED",
                "rate_snapshot": None,
                "amount": Decimal("2.00"),
                "component_sequence": 1,
                "allocations": [
                    {
                        "purchase_item_index": 0,
                        "allocation_basis": "NET_MERCHANDISE",
                        "allocation_basis_amount": Decimal("25.00"),
                        "allocated_amount": Decimal("2.00"),
                    }
                ],
            },
        ]

        result = self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            financial_components=components,
            supplied_invoice_total=Decimal("45.00"),
        )

        self.assertEqual(result, 101)
        self.service.repository.create_purchase.assert_called_once_with(
            supplier_id=1,
            purchase_date="2026-12-15",
            total_amount=Decimal("45.00"),
        )
        self.service.repository.persist_purchase_financial_snapshots.assert_called_once_with(
            purchase_id=101,
            components=[
                {
                    **{
                        key: value for key, value in components[0].items()
                        if key != "purchase_item_index"
                    },
                    "purchase_item_id": 202,
                },
                {
                    **{
                        key: value for key, value in components[1].items()
                        if key != "allocations"
                    },
                    "allocations": [
                        {
                            "allocation_basis": "NET_MERCHANDISE",
                            "allocation_basis_amount": Decimal("25.00"),
                            "allocated_amount": Decimal("2.00"),
                            "purchase_item_id": 202,
                        }
                    ],
                },
            ],
        )
        self.service.db.commit.assert_called_once_with()

    def test_invoice_financial_reconciliation_rejects_total_mismatch_before_insert(self):
        with self.assertRaisesRegex(ValueError, "does not match calculated"):
            self.service.save_purchase(
                1,
                "2026-12-15",
                [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
                financial_components=[],
                supplied_invoice_total=Decimal("26.00"),
            )

        self.service.repository.create_purchase.assert_not_called()
        self.service.db.rollback.assert_called_once_with()

    def test_invoice_financial_reconciliation_rejects_fractional_cent_component(self):
        with self.assertRaisesRegex(ValueError, "at most 2 decimal places"):
            self.service._prepare_invoice_financials(
                self.purchase["items"],
                financial_components=[
                    {
                        "component_level": "LINE",
                        "component_type": "TAX",
                        "amount": Decimal("1.001"),
                        "purchase_item_index": 0,
                    }
                ],
            )

    def test_invoice_financial_components_reject_invalid_line_index(self):
        with self.assertRaisesRegex(ValueError, "valid purchase_item_index"):
            self.service._prepare_invoice_financials(
                self.purchase["items"],
                financial_components=[
                    {
                        "component_level": "LINE",
                        "component_type": "TAX",
                        "amount": Decimal("1.00"),
                        "purchase_item_index": 3,
                    }
                ],
            )

    def test_header_percentage_tax_can_be_persisted_without_fake_allocations(self):
        self.service.repository.create_purchase_item.return_value = 202
        component = {
            "component_level": "HEADER",
            "component_type": "TAX",
            "component_name_snapshot": "IGST",
            "component_code_snapshot": "IGST",
            "calculation_method": "PERCENTAGE",
            "rate_snapshot": Decimal("18"),
            "tax_code_snapshot": "GST18",
            "tax_name_snapshot": "Integrated GST",
            "taxable_basis": Decimal("25.00"),
            "amount": Decimal("4.50"),
            "component_sequence": 1,
            "allocations": [],
        }

        self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            financial_components=[component],
        )

        self.service.repository.persist_purchase_financial_snapshots.assert_called_once_with(
            purchase_id=101,
            components=[component],
        )
        self.assertEqual(
            self.service.repository.create_purchase.call_args.kwargs["total_amount"],
            Decimal("29.50"),
        )

    def test_invoice_review_inputs_calculate_and_persist_components_atomically(self):
        self.service.repository.create_purchase_item.return_value = 202
        invoice_financials = {
            "lines": [
                {
                    "discounts": [
                        {"name": "Trade discount", "type": "fixed", "value": "5.00"}
                    ]
                }
            ],
            "header_charges": [
                {"name": "Freight", "type": "freight", "amount": "2.00"}
            ],
            "supplied_invoice_total": "22.00",
        }

        result = self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            invoice_financials=invoice_financials,
        )

        self.assertEqual(result, 101)
        self.service.repository.create_purchase.assert_called_once_with(
            supplier_id=1,
            purchase_date="2026-12-15",
            total_amount=Decimal("22.00"),
        )
        persisted = self.service.repository.persist_purchase_financial_snapshots.call_args.kwargs
        self.assertEqual(persisted["purchase_id"], 101)
        self.assertEqual(len(persisted["components"]), 2)
        self.assertEqual(
            {component["component_type"] for component in persisted["components"]},
            {"DISCOUNT", "CHARGE"},
        )
        self.assertTrue(
            all(
                component.get("purchase_item_id") == 202
                or all(a["purchase_item_id"] == 202 for a in component.get("allocations", []))
                for component in persisted["components"]
            )
        )
        self.service.db.commit.assert_called_once_with()

    def test_prepare_invoice_review_uses_purchase_item_amounts(self):
        result = self.service.prepare_invoice_review(
            self.purchase["items"],
            invoice_financials={
                "lines": [{
                    "discounts": [
                        {"name": "Trade discount", "type": "percentage", "value": "10"}
                    ]
                }]
            },
        )

        self.assertEqual(result["summary"]["merchandise_subtotal"], Decimal("25.00"))
        self.assertEqual(result["summary"]["line_discounts"], Decimal("2.50"))
        self.assertEqual(result["summary"]["invoice_total"], Decimal("22.50"))
        self.assertEqual(result["components"][0]["purchase_item_index"], 0)

    def test_invoice_review_rejects_line_count_mismatch(self):
        with self.assertRaisesRegex(ValueError, "match the purchase item count"):
            self.service.prepare_invoice_review(
                self.purchase["items"],
                invoice_financials={"lines": []},
            )

    def test_invoice_review_rejects_attempt_to_override_line_amount(self):
        with self.assertRaisesRegex(ValueError, "must come from purchase items"):
            self.service.prepare_invoice_review(
                self.purchase["items"],
                invoice_financials={"lines": [{"invoice_amount": "999.00"}]},
            )

    def test_invoice_review_and_legacy_component_inputs_are_mutually_exclusive(self):
        with self.assertRaisesRegex(ValueError, "not both"):
            self.service.save_purchase(
                1,
                "2026-12-15",
                [],
                financial_components=[],
                invoice_financials={},
            )
        self.service.db.start_transaction.assert_not_called()

    def test_package_aware_purchase_does_not_stock_in_ordered_quantity(self):
        self.purchase["items"][0].update({
            "supplier_offer_id": 55,
            "package_specification_id": 77,
            "package_snapshot_data": {"contents": []},
            "invoice_line_amount": Decimal("25.00"),
            "offer_price_snapshot": Decimal("125.00"),
            "offer_moq_snapshot": Decimal("2.0000"),
            "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
        })
        self.service.repository.create_purchase_item.return_value = 202
        self.service.repository.update_purchase_item_package_identity.return_value = 1
        self.service.repository.persist_purchase_item_inline_snapshots.return_value = 1
        self.service.repository.persist_purchase_item_package_snapshot.return_value = 1
        self.service.repository.update_purchase_item_identity_snapshots.return_value = 1
        self.service.repository.persist_purchase_item_inline_snapshots.return_value = 1

        self.service.save_purchase(
            1, "2026-12-15", [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}]
        )

        self.service.inventory.stock_in.assert_not_called()

    def test_selected_offer_terms_are_persisted_for_purchase_line(self):
        self.purchase["items"][0].update(
            {
                "supplier_offer_id": 55,
                "offer_price_snapshot": Decimal("125.00"),
                "offer_moq_snapshot": Decimal("2.0000"),
                "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
                "offer_terms_version": 3,
            }
        )
        self.service.repository.create_purchase_item.return_value = 202

        self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
        )

        self.service.repository.create_purchase_item_offer_snapshot.assert_called_once_with(
            purchase_item_id=202,
            source_supplier_offer_id=55,
            offer_price_snapshot=Decimal("125.00"),
            offer_moq_snapshot=Decimal("2.0000"),
            offer_price_basis_snapshot="PACKAGE_SPECIFICATION",
            offer_terms_version_snapshot=3,
        )
        self.service.db.commit.assert_called_once_with()

    def test_offer_and_product_identity_are_written_in_one_inline_snapshot_update(self):
        self.purchase["items"][0].update(
            {
                "supplier_offer_id": 55,
                "offer_price_snapshot": Decimal("125.00"),
                "offer_moq_snapshot": Decimal("2.0000"),
                "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
                "product_sku_snapshot": "SKU-10",
                "product_name_snapshot": "Test Product",
            }
        )
        self.service.repository.create_purchase_item.return_value = 202

        self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
        )

        call_kwargs = self.service.repository.persist_purchase_item_inline_snapshots.call_args.kwargs
        self.assertEqual(call_kwargs["purchase_item_id"], 202)
        self.assertEqual(call_kwargs["product_sku_snapshot"], "SKU-10")
        self.assertEqual(call_kwargs["product_name_snapshot"], "Test Product")
        self.assertEqual(call_kwargs["supplier_offer_id"], 55)
        self.service.repository.persist_purchase_item_inline_snapshots.assert_called_once()
        self.service.repository.update_purchase_item_identity_snapshots.assert_not_called()

    def test_package_identity_and_snapshot_are_persisted_for_purchase_line(self):
        snapshot_data = {
            "source_package_specification_id": 20,
            "package_name": "Carton",
            "package_form_id": 3,
            "package_form_name": "Carton",
            "content_nodes": [],
        }
        self.purchase["items"][0].update(
            {
                "supplier_offer_id": 55,
                "package_specification_id": 20,
                "offer_price_snapshot": Decimal("125.00"),
                "offer_moq_snapshot": Decimal("2.0000"),
                "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
                "invoice_line_amount": Decimal("24.00"),
                "package_snapshot_data": snapshot_data,
            }
        )
        self.service.repository.create_purchase_item.return_value = 202
        self.service.repository.update_purchase_item_package_identity.return_value = 1
        self.service.repository.persist_purchase_item_inline_snapshots.return_value = 1

        self.service.save_purchase(
            1,
            "2026-12-15",
            [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
        )

        call_kwargs = self.service.repository.persist_purchase_item_inline_snapshots.call_args.kwargs
        self.assertEqual(call_kwargs["purchase_item_id"], 202)
        self.assertEqual(call_kwargs["supplier_offer_id"], 55)
        self.assertEqual(call_kwargs["package_specification_id"], 20)
        self.assertEqual(call_kwargs["ordered_package_count"], Decimal("2"))
        self.assertEqual(call_kwargs["invoice_line_amount"], Decimal("24.00"))
        self.assertTrue(call_kwargs["package_aware"])
        self.service.repository.persist_purchase_item_package_snapshot.assert_called_once_with(
            purchase_item_id=202,
            snapshot_version=1,
            snapshot_data=snapshot_data,
        )
        self.service.repository.persist_purchase_item_inline_snapshots.assert_called_once()
        self.service.repository.update_purchase_item_identity_snapshots.assert_not_called()

    def test_package_snapshot_failure_rolls_back_purchase(self):
        self.purchase["items"][0].update(
            {
                "supplier_offer_id": 55,
                "package_specification_id": 20,
                "offer_price_snapshot": Decimal("125.00"),
                "offer_moq_snapshot": Decimal("2.0000"),
                "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
                "invoice_line_amount": Decimal("25.00"),
                "package_snapshot_data": {
                    "source_package_specification_id": 20,
                    "package_name": "Carton",
                    "package_form_id": 3,
                    "package_form_name": "Carton",
                    "content_nodes": [],
                },
            }
        )
        self.service.repository.update_purchase_item_package_identity.return_value = 1
        self.service.repository.persist_purchase_item_inline_snapshots.return_value = 1
        self.service.repository.persist_purchase_item_package_snapshot.side_effect = (
            RuntimeError("package snapshot insert failed")
        )

        with self.assertRaisesRegex(RuntimeError, "package snapshot insert failed"):
            self.service.save_purchase(
                1,
                "2026-12-15",
                [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            )

        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()
        self.service.inventory.stock_in.assert_not_called()

    def test_offer_snapshot_failure_rolls_back_purchase(self):
        self.purchase["items"][0].update(
            {
                "supplier_offer_id": 55,
                "offer_price_snapshot": Decimal("125.00"),
                "offer_moq_snapshot": Decimal("2.0000"),
                "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
            }
        )
        self.service.repository.create_purchase_item_offer_snapshot.side_effect = (
            RuntimeError("offer snapshot insert failed")
        )

        with self.assertRaisesRegex(RuntimeError, "offer snapshot insert failed"):
            self.service.save_purchase(
                1,
                "2026-12-15",
                [{"product_id": 10, "quantity": 2, "unit_cost": "12.50"}],
            )

        self.service.db.rollback.assert_called_once_with()
        self.service.db.commit.assert_not_called()
        self.service.inventory.stock_in.assert_not_called()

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
            "supplier_name_snapshot": "Test Supplier",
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

    @patch("app.services.purchase_service.UnitConversionService")
    @patch("app.services.purchase_service.PackageContentService")
    @patch("app.services.purchase_service.SupplierOfferService")
    @patch("app.services.purchase_service.InventoryService")
    @patch("app.services.purchase_service.PurchaseRepository")
    def test_injected_database_is_shared(
        self,
        repository_class,
        inventory_class,
        supplier_offer_class,
        package_content_class,
        unit_conversion_class,
    ):
        db = MagicMock()

        service = PurchaseService(db=db)

        self.assertIs(service.db, db)
        self.assertFalse(service._owns_connection)

        repository_class.assert_called_once_with(db)
        inventory_class.assert_called_once_with(db)
        supplier_offer_class.assert_called_once_with(db)
        package_content_class.assert_called_once_with(db)
        unit_conversion_class.assert_called_once_with(db)

        service.close()
        db.close.assert_not_called()

    @patch("app.services.purchase_service.UnitConversionService")
    @patch("app.services.purchase_service.PackageContentService")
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
        package_content_class,
        unit_conversion_class,
    ):
        db = MagicMock()
        database_class.return_value = db

        service = PurchaseService()

        self.assertIs(service.db, db)
        self.assertTrue(service._owns_connection)
        supplier_offer_class.assert_called_once_with(db)
        package_content_class.assert_called_once_with(db)
        unit_conversion_class.assert_called_once_with(db)

        service.close()

        db.close.assert_called_once_with()


class TestPurchasePackageQuantityPreview(unittest.TestCase):
    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)
        self.service.db = MagicMock()
        self.service.package_contents = MagicMock()
        self.service.unit_conversions = MagicMock()
        self.cursor = self.service.db.execute.return_value
        self.cursor.fetchone.return_value = (9, "Each", "ea")
        self.service.unit_conversions.convert_with_trace.return_value = {
            "target_quantity": Decimal("12")
        }
        self.snapshot = {
            "source_package_specification_id": 31,
            "content_nodes": [
                {
                    "parent_index": None,
                    "quantity": Decimal("2"),
                    "unit_id": 5,
                    "nested_package_specification_id": 20,
                },
                {
                    "parent_index": 0,
                    "quantity": Decimal("6"),
                    "unit_id": 7,
                    "nested_package_specification_id": None,
                },
            ]
        }

    def test_preview_multiplies_nested_contents_and_calculates_package_cost(self):
        result = self.service.calculate_package_quantity_preview(
            product_id=11,
            package_specification_id=31,
            package_count=3,
            unit_cost=Decimal("24.50"),
            package_snapshot_data=self.snapshot,
        )

        self.assertEqual(result["base_quantity"], Decimal("36.0000"))
        self.assertEqual(result["base_unit_name"], "Each")
        self.assertEqual(result["conversion_status"], "RESOLVED")
        self.assertEqual(result["quantity_basis"], "CATALOGUE_NOMINAL")
        self.assertEqual(result["content_verification_status"], "UNVERIFIED")
        self.assertEqual(result["price_basis"], "PACKAGE_SPECIFICATION")
        self.assertEqual(result["subtotal"], Decimal("73.50"))
        self.service.unit_conversions.convert_with_trace.assert_called_once_with(
            Decimal("12"), 7, 9
        )
        self.cursor.close.assert_called_once_with()

    def test_preview_marks_missing_inventory_unit_unresolved(self):
        self.cursor.fetchone.return_value = (None, None, None)

        result = self.service.calculate_package_quantity_preview(
            11, 31, 2, "24.50", self.snapshot
        )

        self.assertEqual(result["conversion_status"], "UNRESOLVED")
        self.assertIsNone(result["base_quantity"])
        self.assertIn("no configured inventory unit", result["unresolved_reason"])
        self.service.unit_conversions.convert_with_trace.assert_not_called()

    def test_preview_does_not_return_partial_total_when_one_leaf_is_unresolved(self):
        self.snapshot["content_nodes"].append({
            "parent_index": None,
            "quantity": Decimal("1"),
            "unit_id": 8,
            "nested_package_specification_id": None,
        })
        self.service.unit_conversions.convert_with_trace.side_effect = [
            {"target_quantity": Decimal("12")},
            ValueError("No conversion path exists between these units."),
        ]

        result = self.service.calculate_package_quantity_preview(
            11, 31, 2, "24.50", self.snapshot
        )

        self.assertEqual(result["conversion_status"], "UNRESOLVED")
        self.assertIsNone(result["base_quantity"])
        self.assertIn("No conversion path", result["unresolved_reason"])

    def test_preview_marks_empty_package_definition_unresolved(self):
        result = self.service.calculate_package_quantity_preview(
            11, 31, 2, "24.50", {
                "source_package_specification_id": 31,
                "content_nodes": [],
            }
        )

        self.assertEqual(result["conversion_status"], "UNRESOLVED")
        self.assertIsNone(result["base_quantity"])
        self.assertIn("no defined contents", result["unresolved_reason"])

    def test_preview_rejects_invalid_package_count(self):
        with self.assertRaisesRegex(ValueError, "positive integer"):
            self.service.calculate_package_quantity_preview(
                11, 31, 0, "24.50", self.snapshot
            )

    def test_preview_rejects_snapshot_for_another_package_specification(self):
        mismatched_snapshot = dict(self.snapshot)
        mismatched_snapshot["source_package_specification_id"] = 99

        with self.assertRaisesRegex(ValueError, "does not match"):
            self.service.calculate_package_quantity_preview(
                11, 31, 2, "24.50", mismatched_snapshot
            )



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
            3,    # terms version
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

    def test_missing_terms_version_is_rejected(self):
        self.service.supplier_offers.get_offer_for_update.return_value = (
            self.valid_offer[:9]
        )

        with self.assertRaisesRegex(
            ValueError,
            "missing its terms version",
        ):
            self._validate()

    def test_invalid_terms_versions_are_rejected(self):
        for version in (None, 0, -1, True, "3"):
            with self.subTest(version=version):
                offer = list(self.valid_offer)
                offer[9] = version
                self.service.supplier_offers.get_offer_for_update.return_value = (
                    tuple(offer)
                )

                with self.assertRaisesRegex(
                    ValueError,
                    "terms version must be a positive integer",
                ):
                    self._validate()

    def test_positive_terms_version_is_preserved(self):
        result = self._validate()

        self.assertEqual(result[9], 3)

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


class TestPurchaseServiceMOQ(unittest.TestCase):

    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)
        self.service.db = MagicMock()
        self.service._validate_product = MagicMock()
        self.service.package_contents = MagicMock()
        self.service.package_contents.get_package_snapshot_data.return_value = {
            "source_package_specification_id": 20,
            "package_name": "Carton",
            "package_form_id": 3,
            "package_form_name": "Carton",
            "content_nodes": [],
        }
        self.service._validate_supplier_offer = MagicMock(
            return_value=(
                101, 1, 10, 20,
                Decimal("5.0000"),
                Decimal("12.50"),
                1, None, None, 3,
            )
        )

    def test_purchase_quantity_below_supplier_moq_is_rejected(self):
        items = [{
            "supplier_offer_id": 101,
            "package_specification_id": 20,
            "product_id": 10,
            "quantity": 4,
            "unit_cost": "12.50",
            "invoice_line_amount": "50.00",
        }]

        with self.assertRaisesRegex(ValueError, "minimum order quantity"):
            self.service.prepare_purchase_items(items, supplier_id=1)

    def test_purchase_quantity_equal_to_supplier_moq_is_allowed(self):
        items = [{
            "supplier_offer_id": 101,
            "package_specification_id": 20,
            "product_id": 10,
            "quantity": 5,
            "unit_cost": "12.50",
            "invoice_line_amount": "62.50",
        }]

        result = self.service.prepare_purchase_items(items, supplier_id=1)

        self.assertEqual(result[0]["quantity"], 5)
        self.assertEqual(result[0]["subtotal"], Decimal("62.50"))
        self.assertEqual(result[0]["invoice_line_amount"], Decimal("62.50"))
        self.assertEqual(result[0]["supplier_offer_id"], 101)
        self.assertEqual(result[0]["package_specification_id"], 20)
        self.assertEqual(
            result[0]["offer_price_snapshot"], Decimal("12.50")
        )
        self.assertEqual(
            result[0]["offer_moq_snapshot"], Decimal("5.0000")
        )
        self.assertEqual(
            result[0]["offer_price_basis_snapshot"],
            "PACKAGE_SPECIFICATION",
        )
        self.assertEqual(result[0]["offer_terms_version"], 3)

    def test_package_aware_purchase_requires_explicit_invoice_line_amount(self):
        items = [{
            "supplier_offer_id": 101,
            "package_specification_id": 20,
            "product_id": 10,
            "quantity": 5,
            "unit_cost": "12.50",
        }]

        with self.assertRaisesRegex(ValueError, "explicit invoice_line_amount"):
            self.service.prepare_purchase_items(items, supplier_id=1)

    def test_explicit_invoice_amount_is_not_replaced_by_offer_price_or_legacy_subtotal(self):
        items = [{
            "quantity": 5,
            "unit_cost": "12.50",
            "invoice_line_amount": "137.456",
        }]

        self.assertEqual(
            self.service.calculate_total(items), Decimal("137.46")
        )

    def test_calculate_total_rejects_non_finite_invoice_amount(self):
        with self.assertRaisesRegex(ValueError, "finite and non-negative"):
            self.service.calculate_total([{
                "quantity": 1,
                "unit_cost": "10.00",
                "invoice_line_amount": "NaN",
            }])



if __name__ == "__main__":
    unittest.main()


class TestPurchaseIdentitySnapshots(unittest.TestCase):
    def setUp(self):
        self.service = PurchaseService.__new__(PurchaseService)
        self.service.db = MagicMock()

    def test_product_without_variant_captures_only_product_identity(self):
        product_cursor = MagicMock()
        product_cursor.fetchone.return_value = ("SKU-1", "Product One")
        self.service.db.execute.return_value = product_cursor

        result = self.service._get_identity_snapshot_data(10)

        self.assertEqual(
            result,
            {
                "product_sku_snapshot": "SKU-1",
                "product_name_snapshot": "Product One",
            },
        )
        product_cursor.close.assert_called_once_with()

    def test_variant_snapshot_captures_brand_and_complete_content_unit(self):
        product_cursor = MagicMock()
        product_cursor.fetchone.return_value = ("SKU-1", "Product One")
        variant_cursor = MagicMock()
        variant_cursor.fetchone.return_value = (
            10, 3, "Large", "SKU-1-L", "123456", Decimal("500.0000"),
            2, "Brand One", "Millilitre", "ml", "VOLUME",
        )
        self.service.db.execute.side_effect = [product_cursor, variant_cursor]

        result = self.service._get_identity_snapshot_data(10, 7)

        self.assertEqual(result["variant_id"], 7)
        self.assertEqual(result["variant_name_snapshot"], "Large")
        self.assertEqual(result["variant_brand_name_snapshot"], "Brand One")
        self.assertEqual(result["variant_content_quantity_snapshot"], Decimal("500.0000"))
        self.assertEqual(result["variant_content_unit_code_snapshot"], "ml")
        self.assertEqual(result["variant_content_unit_type_snapshot"], "VOLUME")
        product_cursor.close.assert_called_once_with()
        variant_cursor.close.assert_called_once_with()

    def test_variant_from_another_product_is_rejected(self):
        product_cursor = MagicMock()
        product_cursor.fetchone.return_value = ("SKU-1", "Product One")
        variant_cursor = MagicMock()
        variant_cursor.fetchone.return_value = (
            99, 3, "Large", "SKU-99-L", None, None, None,
            "Brand One", None, None, None,
        )
        self.service.db.execute.side_effect = [product_cursor, variant_cursor]

        with self.assertRaisesRegex(ValueError, "does not belong"):
            self.service._get_identity_snapshot_data(10, 7)

    def test_incomplete_variant_content_pair_is_rejected(self):
        product_cursor = MagicMock()
        product_cursor.fetchone.return_value = ("SKU-1", "Product One")
        variant_cursor = MagicMock()
        variant_cursor.fetchone.return_value = (
            10, 3, "Large", "SKU-1-L", None, Decimal("500.0000"), None,
            "Brand One", None, None, None,
        )
        self.service.db.execute.side_effect = [product_cursor, variant_cursor]

        with self.assertRaisesRegex(ValueError, "supplied together"):
            self.service._get_identity_snapshot_data(10, 7)
