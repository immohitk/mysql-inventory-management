from pathlib import Path
import re
import unittest


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "database"
    / "migrations"
    / "013_purchase_snapshot_immutability.sql"
)


class TestPurchaseSnapshotImmutabilityMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION_PATH.read_text(encoding="utf-8")

    def test_protects_all_twelve_snapshot_tables_from_update_and_delete(self):
        expected_tables = {
            "purchase_item_offer_snapshots",
            "purchase_item_package_snapshots",
            "purchase_item_package_content_snapshots",
            "purchase_financial_components",
            "purchase_financial_component_allocations",
            "purchase_item_receipt_snapshots",
            "purchase_item_delivery_discrepancy_snapshots",
            "purchase_item_condition_classification_snapshots",
            "purchase_item_condition_snapshots",
            "purchase_item_content_snapshots",
            "purchase_item_conversion_chains",
            "purchase_item_conversion_snapshots",
        }
        triggers = re.findall(
            r"CREATE\s+TRIGGER\s+(\w+)\s+BEFORE\s+(UPDATE|DELETE)\s+ON\s+(\w+)",
            self.sql,
            flags=re.IGNORECASE,
        )
        self.assertEqual(len(triggers), 24)
        self.assertEqual({table for _, _, table in triggers}, expected_tables)
        self.assertEqual(
            {(table, event.upper()) for _, event, table in triggers},
            {(table, event) for table in expected_tables for event in ("UPDATE", "DELETE")},
        )

    def test_trigger_bodies_use_mysql_client_delimiters(self):
        self.assertIn("\nDELIMITER $$\n", self.sql)
        self.assertEqual(len(re.findall(r"(?m)^END\$\$\s*$", self.sql)), 24)
        self.assertTrue(self.sql.rstrip().endswith("DELIMITER ;"))
        self.assertNotRegex(self.sql, r"(?m)^END;\s*$")

    def test_every_trigger_rejects_in_place_mutation(self):
        self.assertEqual(
            len(re.findall(r"SIGNAL\s+SQLSTATE\s+'45000'", self.sql, re.IGNORECASE)),
            24,
        )
        self.assertIn("Purchase historical snapshots are immutable", self.sql)
