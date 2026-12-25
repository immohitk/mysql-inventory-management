
from pathlib import Path
import re
import unittest


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "database"
    / "migrations"
    / "009_purchase_commercial_snapshots.sql"
)


class TestPurchaseCommercialSnapshotMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION_PATH.read_text(encoding="utf-8")

    def _constraint_definition(self, constraint_name):
        pattern = re.compile(
            rf"CONSTRAINT\s+{re.escape(constraint_name)}\b"
            rf"(?P<definition>.*?)"
            rf"(?=,\s*CONSTRAINT\b|\n\s*\);)",
            re.DOTALL | re.IGNORECASE,
        )
        match = pattern.search(self.sql)

        self.assertIsNotNone(
            match,
            f"Constraint definition not found: {constraint_name}",
        )

        return match.group("definition") if match else ""

    def test_creates_all_five_snapshot_tables(self):
        expected_tables = {
            "purchase_item_offer_snapshots",
            "purchase_item_package_snapshots",
            "purchase_item_package_content_snapshots",
            "purchase_financial_components",
            "purchase_financial_component_allocations",
        }

        created_tables = set(
            re.findall(
                r"CREATE\s+TABLE\s+([a-zA-Z0-9_]+)",
                self.sql,
                flags=re.IGNORECASE,
            )
        )

        self.assertEqual(created_tables, expected_tables)

    def test_preserves_legacy_workflow_defaults(self):
        self.assertRegex(
            self.sql,
            re.compile(
                r"ALTER\s+TABLE\s+purchases.*?"
                r"purchase_workflow_type\s+VARCHAR\(20\)\s+"
                r"NOT NULL\s+DEFAULT\s+'LEGACY'",
                re.DOTALL,
            ),
        )
        self.assertRegex(
            self.sql,
            re.compile(
                r"ALTER\s+TABLE\s+purchase_items.*?"
                r"purchase_workflow_type\s+VARCHAR\(20\)\s+"
                r"NOT NULL\s+DEFAULT\s+'LEGACY'",
                re.DOTALL,
            ),
        )

        self.assertIn(
            "CHECK (purchase_workflow_type IN ('LEGACY', 'PACKAGE_AWARE'))",
            self.sql,
        )


    def test_adds_historical_purchase_and_line_snapshots(self):
        expected_columns = {
            "supplier_name_snapshot",
            "currency_code",
            "variant_id",
            "supplier_offer_id",
            "package_specification_id",
            "ordered_package_count",
            "invoice_line_amount",
            "price_basis",
            "product_sku_snapshot",
            "product_name_snapshot",
            "selected_package_snapshot_version",
            "variant_name_snapshot",
            "variant_sku_snapshot",
            "variant_barcode_snapshot",
            "variant_brand_id_snapshot",
            "variant_brand_name_snapshot",
            "variant_content_quantity_snapshot",
            "variant_content_unit_id_snapshot",
            "variant_content_unit_name_snapshot",
            "variant_content_unit_code_snapshot",
            "variant_content_unit_type_snapshot",
        }

        for column in expected_columns:
            with self.subTest(column=column):
                self.assertRegex(
                    self.sql,
                    rf"\b{re.escape(column)}\b",
                )

    def test_offer_snapshot_is_one_to_one_with_purchase_item(self):
        self.assertIn(
            "UNIQUE (purchase_item_id)",
            self.sql,
        )
        self.assertIn(
            "REFERENCES purchase_items(id)",
            self.sql,
        )
        self.assertIn(
            "CHECK (offer_price_snapshot >= 0)",
            self.sql,
        )
        self.assertIn(
            "CHECK (offer_moq_snapshot > 0)",
            self.sql,
        )

    def test_package_snapshot_versions_are_unique_per_purchase_item(self):
        self.assertIn(
            "UNIQUE (purchase_item_id, snapshot_version)",
            self.sql,
        )
        self.assertIn(
            "CHECK (snapshot_version > 0)",
            self.sql,
        )
        self.assertIn(
            "FOREIGN KEY (id, selected_package_snapshot_version)",
            self.sql,
        )
        self.assertIn(
            "(purchase_item_id, snapshot_version)",
            self.sql,
        )

    def test_package_content_preserves_hierarchy_and_ordering(self):
        self.assertIn(
            "GENERATED ALWAYS AS (COALESCE(parent_snapshot_id, 0)) STORED",
            self.sql,
        )
        self.assertIn(
            "UNIQUE (package_snapshot_id, parent_scope_id, sequence_number)",
            self.sql,
        )
        self.assertIn(
            "FOREIGN KEY (parent_snapshot_id, package_snapshot_id)",
            self.sql,
        )
        self.assertRegex(
            self._constraint_definition(
                "fk_package_content_snapshot_parent"
            ),
            re.compile(
                r"\bON\s+UPDATE\s+RESTRICT\s+"
                r"ON\s+DELETE\s+RESTRICT\b",
                re.IGNORECASE,
            ),
        )
        self.assertIn(
            "CHECK (quantity > 0)",
            self.sql,
        )
        self.assertIn(
            "ordering_source = 'CAPTURE'",
            self.sql,
        )

    def test_financial_components_preserve_scope_and_calculation(self):
        expected_fragments = (
            "UNIQUE (id, purchase_id)",
            "UNIQUE (purchase_id, header_sequence_scope)",
            "UNIQUE (purchase_id, line_sequence_scope, component_sequence)",
            "FOREIGN KEY (purchase_item_id, purchase_id)",
            "CHECK (component_sequence > 0)",
            "CHECK (component_type IN ('DISCOUNT', 'CHARGE', 'TAX'))",
            "CHECK (calculation_method IN ('FIXED', 'PERCENTAGE'))",
            "CHECK (amount >= 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

        self.assertRegex(
            self._constraint_definition(
                "fk_purchase_financial_component_item"
            ),
            re.compile(
                r"\bON\s+UPDATE\s+RESTRICT\s+"
                r"ON\s+DELETE\s+RESTRICT\b",
                re.IGNORECASE,
            ),
        )

    def test_financial_allocations_preserve_purchase_ownership(self):
        expected_fragments = (
            "UNIQUE (financial_component_id, purchase_item_id)",
            "FOREIGN KEY (financial_component_id, purchase_id)",
            "REFERENCES purchase_financial_components(id, purchase_id)",
            "FOREIGN KEY (purchase_item_id, purchase_id)",
            "REFERENCES purchase_items(id, purchase_id)",
            "CHECK (allocated_amount >= 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

        self.assertRegex(
            self.sql,
            re.compile(
                r"CHECK\s*\(\s*"
                r"allocation_basis_amount\s+IS\s+NULL\s+OR\s+"
                r"allocation_basis_amount\s*>=\s*0\s*"
                r"\)",
                re.IGNORECASE,
            ),
        )

    def test_snapshot_foreign_keys_restrict_historical_deletion(self):
        self.assertEqual(
            self.sql.count("ON DELETE RESTRICT"),
            9,
        )

    def test_migration_does_not_reference_mutable_master_tables(self):
        forbidden_references = (
            "REFERENCES suppliers(",
            "REFERENCES supplier_offers(",
            "REFERENCES package_specifications(",
            "REFERENCES product_variants(",
            "REFERENCES products(",
        )

        for reference in forbidden_references:
            with self.subTest(reference=reference):
                self.assertNotIn(reference, self.sql)


if __name__ == "__main__":
    unittest.main()
