from pathlib import Path
import re
import unittest


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "database"
    / "migrations"
    / "014_purchase_inline_snapshot_immutability.sql"
)


class TestPurchaseInlineSnapshotImmutabilityMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION_PATH.read_text(encoding="utf-8")

    def test_protects_purchase_header_and_line_inline_snapshot_rows(self):
        triggers = re.findall(
            r"CREATE\s+TRIGGER\s+(\w+)\s+BEFORE\s+(UPDATE|INSERT|DELETE)\s+ON\s+(\w+)",
            self.sql,
            flags=re.IGNORECASE,
        )
        self.assertEqual(
            set(triggers),
            {
                ("trg_purchases_inline_snapshot_immutable", "UPDATE", "purchases"),
                ("trg_purchase_items_inline_snapshot_immutable", "UPDATE", "purchase_items"),
                ("trg_purchase_financial_allocations_header_only", "INSERT", "purchase_financial_component_allocations"),
                ("trg_purchases_inline_snapshot_no_delete", "DELETE", "purchases"),
                ("trg_purchase_items_inline_snapshot_no_delete", "DELETE", "purchase_items"),
            },
        )

    def test_protects_all_captured_purchase_item_identity_fields(self):
        for field in (
            "supplier_offer_id", "package_specification_id", "ordered_package_count",
            "invoice_line_amount", "price_basis", "product_sku_snapshot",
            "product_name_snapshot", "variant_id", "variant_name_snapshot",
            "variant_sku_snapshot", "variant_barcode_snapshot",
            "variant_brand_id_snapshot", "variant_brand_name_snapshot",
            "variant_content_quantity_snapshot", "variant_content_unit_id_snapshot",
            "variant_content_unit_name_snapshot", "variant_content_unit_code_snapshot",
            "variant_content_unit_type_snapshot",
        ):
            self.assertIn(f"OLD.{field} <=> NEW.{field}", self.sql)

    def test_allows_only_one_time_package_snapshot_version_link(self):
        self.assertIn("OLD.selected_package_snapshot_version IS NOT NULL", self.sql)
        self.assertIn("OLD.purchase_workflow_type = 'PACKAGE_AWARE'", self.sql)
        for field in ("supplier_id", "purchase_date", "total_amount"):
            self.assertIn(f"OLD.{field} <=> NEW.{field}", self.sql)
        for field in ("purchase_id", "product_id", "quantity", "unit_cost", "subtotal"):
            self.assertIn(f"OLD.{field} <=> NEW.{field}", self.sql)

    def test_triggers_signal_on_forbidden_mutation(self):
        self.assertEqual(
            len(re.findall(r"SIGNAL\s+SQLSTATE\s+'45000'", self.sql, re.IGNORECASE)),
            7,
        )

    def test_operational_status_fields_remain_outside_header_immutability_guard(self):
        header_trigger = self.sql.split("CREATE TRIGGER trg_purchase_items_inline_snapshot_immutable", 1)[0]
        self.assertNotIn("OLD.status <=> NEW.status", header_trigger)

    def test_financial_allocation_insert_requires_header_component(self):
        self.assertIn("BEFORE INSERT ON purchase_financial_component_allocations", self.sql)
        self.assertIn("parent_component_level <> 'HEADER'", self.sql)
