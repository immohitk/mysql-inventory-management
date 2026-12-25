
from pathlib import Path
import re
import unittest


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "database"
    / "migrations"
    / "010_purchase_receipt_and_conversion_snapshots.sql"
)


class TestPurchaseReceiptSnapshotMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION_PATH.read_text(encoding="utf-8")

    def test_creates_all_seven_snapshot_tables(self):
        expected_tables = {
            "purchase_item_receipt_snapshots",
            "purchase_item_delivery_discrepancy_snapshots",
            "purchase_item_condition_classification_snapshots",
            "purchase_item_condition_snapshots",
            "purchase_item_content_snapshots",
            "purchase_item_conversion_chains",
            "purchase_item_conversion_snapshots",
        }

        created_tables = set(
            re.findall(
                r"CREATE\s+TABLE\s+([a-zA-Z0-9_]+)",
                self.sql,
                flags=re.IGNORECASE,
            )
        )

        self.assertEqual(created_tables, expected_tables)


    def test_receipt_snapshots_preserve_revision_and_ownership(self):
        normalized_sql = re.sub(r"\s+", " ", self.sql)

        expected_fragments = (
            "UNIQUE ( purchase_item_id, receipt_sequence, revision_number )",
            "UNIQUE (id, purchase_item_id)",
            "UNIQUE (id, purchase_item_id, receipt_sequence)",
            "UNIQUE (corrects_receipt_snapshot_id)",
            "FOREIGN KEY (purchase_item_id)",
            "REFERENCES purchase_items(id)",
            "CHECK (receipt_sequence > 0)",
            "CHECK (revision_number > 0)",
            "CHECK (received_package_count > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, normalized_sql)


    def test_receipt_correction_preserves_item_and_sequence_scope(self):
        self.assertIn(
            "FOREIGN KEY (\n"
            "            corrects_receipt_snapshot_id,\n"
            "            purchase_item_id,\n"
            "            receipt_sequence\n"
            "        )",
            self.sql,
        )

        self.assertIn(
            "REFERENCES purchase_item_receipt_snapshots (\n"
            "            id,\n"
            "            purchase_item_id,\n"
            "            receipt_sequence\n"
            "        )",
            self.sql,
        )

    def test_discrepancy_snapshots_preserve_receipt_scoped_identity(self):
        expected_fragments = (
            "GENERATED ALWAYS AS (\n"
            "            COALESCE(receipt_snapshot_id, 0)\n"
            "        ) STORED NOT NULL",
            "UNIQUE (\n"
            "            purchase_item_id,\n"
            "            discrepancy_scope_id,\n"
            "            discrepancy_sequence,\n"
            "            revision_number\n"
            "        )",
            "UNIQUE (\n"
            "            id,\n"
            "            purchase_item_id,\n"
            "            discrepancy_scope_id,\n"
            "            discrepancy_sequence\n"
            "        )",
            "UNIQUE (corrects_discrepancy_snapshot_id)",
            "CHECK (discrepancy_sequence > 0)",
            "CHECK (revision_number > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

    def test_discrepancy_receipt_and_correction_ownership(self):
        self.assertIn(
            "FOREIGN KEY (receipt_snapshot_id, purchase_item_id)",
            self.sql,
        )
        self.assertIn(
            "REFERENCES purchase_item_receipt_snapshots\n"
            "            (id, purchase_item_id)",
            self.sql,
        )
        self.assertIn(
            "FOREIGN KEY (\n"
            "            corrects_discrepancy_snapshot_id,\n"
            "            purchase_item_id,\n"
            "            discrepancy_scope_id,\n"
            "            discrepancy_sequence\n"
            "        )",
            self.sql,
        )

    def test_condition_classification_preserves_receipt_scope(self):
        expected_fragments = (
            "UNIQUE (receipt_snapshot_id, revision_number)",
            "UNIQUE (id, receipt_snapshot_id)",
            "UNIQUE (supersedes_classification_id)",
            "FOREIGN KEY (receipt_snapshot_id)",
            "REFERENCES purchase_item_receipt_snapshots(id)",
            "CHECK (revision_number > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

        self.assertIn(
            "FOREIGN KEY (\n"
            "            supersedes_classification_id,\n"
            "            receipt_snapshot_id\n"
            "        )",
            self.sql,
        )

    def test_condition_snapshots_preserve_classification_ownership(self):
        expected_fragments = (
            "UNIQUE (classification_snapshot_id, condition_code)",
            "UNIQUE (id, receipt_snapshot_id)",
            "FOREIGN KEY (\n"
            "            classification_snapshot_id,\n"
            "            receipt_snapshot_id\n"
            "        )",
            "CHECK (package_count > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

    def test_content_snapshots_preserve_revision_and_identity(self):
        expected_fragments = (
            "UNIQUE (\n"
            "            receipt_snapshot_id,\n"
            "            content_identity_sequence,\n"
            "            revision_number\n"
            "        )",
            "UNIQUE (\n"
            "            id,\n"
            "            receipt_snapshot_id,\n"
            "            content_identity_sequence\n"
            "        )",
            "UNIQUE (corrects_content_snapshot_id)",
            "CHECK (content_identity_sequence > 0)",
            "CHECK (revision_number > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

    def test_content_snapshots_preserve_source_relationships(self):
        expected_fragments = (
            "FOREIGN KEY (receipt_snapshot_id, purchase_item_id)",
            "FOREIGN KEY (condition_snapshot_id, receipt_snapshot_id)",
            "FOREIGN KEY (package_snapshot_id, purchase_item_id)",
            "REFERENCES purchase_item_package_snapshots (id, purchase_item_id)",
            "FOREIGN KEY (\n"
            "            source_package_content_snapshot_id,\n"
            "            package_snapshot_id\n"
            "        )",
            "REFERENCES purchase_item_package_content_snapshots\n"
            "            (id, package_snapshot_id)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

    def test_content_corrections_preserve_receipt_and_identity_scope(self):
        self.assertIn(
            "FOREIGN KEY (\n"
            "            corrects_content_snapshot_id,\n"
            "            receipt_snapshot_id,\n"
            "            content_identity_sequence\n"
            "        )",
            self.sql,
        )
        self.assertIn(
            "REFERENCES purchase_item_content_snapshots (\n"
            "            id,\n"
            "            receipt_snapshot_id,\n"
            "            content_identity_sequence\n"
            "        )",
            self.sql,
        )

    def test_content_unit_snapshot_fields_are_consistent(self):
        self.assertIn(
            "content_unit_name_snapshot IS NULL\n"
            "                AND content_unit_code_snapshot IS NULL\n"
            "                AND content_unit_type_snapshot IS NULL",
            self.sql,
        )
        self.assertIn(
            "content_unit_name_snapshot IS NOT NULL\n"
            "                AND content_unit_code_snapshot IS NOT NULL\n"
            "                AND content_unit_type_snapshot IS NOT NULL",
            self.sql,
        )

    def test_conversion_chain_revision_is_receipt_scoped(self):
        expected_fragments = (
            "UNIQUE (\n"
            "            purchase_item_id,\n"
            "            receipt_snapshot_id,\n"
            "            conversion_chain_sequence,\n"
            "            revision_number\n"
            "        )",
            "UNIQUE (id, purchase_item_id)",
            "UNIQUE (supersedes_conversion_chain_id)",
            "CHECK (conversion_chain_sequence > 0)",
            "CHECK (revision_number > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)

    def test_conversion_chain_sequence_owner_is_composite(self):
        self.assertIn(
            "UNIQUE (\n"
            "        id,\n"
            "        purchase_item_id,\n"
            "        receipt_snapshot_id,\n"
            "        conversion_chain_sequence\n"
            "    )",
            self.sql,
        )

    def test_conversion_chain_supersession_preserves_full_scope(self):
        self.assertIn(
            "FOREIGN KEY (\n"
            "            supersedes_conversion_chain_id,\n"
            "            purchase_item_id,\n"
            "            receipt_snapshot_id,\n"
            "            conversion_chain_sequence\n"
            "        )",
            self.sql,
        )
        self.assertIn(
            "REFERENCES purchase_item_conversion_chains (\n"
            "            id,\n"
            "            purchase_item_id,\n"
            "            receipt_snapshot_id,\n"
            "            conversion_chain_sequence\n"
            "        )",
            self.sql,
        )

    def test_conversion_snapshots_preserve_chain_ownership(self):
        expected_fragments = (
            "UNIQUE (conversion_chain_id, step_sequence)",
            "UNIQUE (id, conversion_chain_id)",
            "FOREIGN KEY (conversion_chain_id, purchase_item_id)",
            "REFERENCES purchase_item_conversion_chains\n"
            "            (id, purchase_item_id)",
            "CHECK (step_sequence > 0)",
            "CHECK (conversion_factor > 0)",
        )

        for fragment in expected_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.sql)


    def test_corrected_foreign_keys_restrict_updates_and_deletes(self):
        corrected_constraints = (
            "fk_purchase_receipt_correction",
            "fk_purchase_content_package",
            "fk_purchase_content_source_node",
            "fk_purchase_content_correction",
            "fk_purchase_conversion_chain_supersession",
        )

        for constraint in corrected_constraints:
            with self.subTest(constraint=constraint):
                constraint_pattern = re.compile(
                    rf"CONSTRAINT\s+{re.escape(constraint)}\b"
                    rf"(?P<definition>.*?)"
                    rf"(?=,\s*CONSTRAINT\b|\n\s*\);)",
                    re.DOTALL | re.IGNORECASE,
                )

                match = constraint_pattern.search(self.sql)

                self.assertIsNotNone(
                    match,
                    f"Constraint definition not found: {constraint}",
                )

                if match is None:
                    continue

                definition = match.group("definition")

                self.assertRegex(
                    definition,
                    re.compile(
                        r"\bON\s+UPDATE\s+RESTRICT\s+"
                        r"ON\s+DELETE\s+RESTRICT\b",
                        re.IGNORECASE,
                    ),
                )


    def test_historical_snapshots_do_not_reference_mutable_master_tables(self):
        forbidden_references = (
            "REFERENCES suppliers(",
            "REFERENCES supplier_offers(",
            "REFERENCES package_specifications(",
            "REFERENCES product_variants(",
            "REFERENCES products(",
            "REFERENCES units(",
            "REFERENCES unit_conversions(",
        )

        for reference in forbidden_references:
            with self.subTest(reference=reference):
                self.assertNotIn(reference, self.sql)


if __name__ == "__main__":
    unittest.main()
