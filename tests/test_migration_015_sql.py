from pathlib import Path
import re
import unittest


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "database"
    / "migrations"
    / "015_indian_gst_purchase_documents.sql"
)


class TestIndianGstPurchaseDocumentsMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION_PATH.read_text(encoding="utf-8")

    def test_models_one_business_wide_gst_registration(self):
        self.assertIn("CREATE TABLE business_gst_profile", self.sql)
        self.assertIn("PRIMARY KEY (id)", self.sql)
        self.assertIn("CHECK (id = 1)", self.sql)
        self.assertIn("UNIQUE (gstin)", self.sql)
        self.assertIn("state_code = LEFT(gstin, 2)", self.sql)

    def test_captures_supplier_and_recipient_document_identity(self):
        self.assertIn("CREATE TABLE purchase_tax_documents", self.sql)
        for field in (
            "document_number", "document_date", "supplier_gstin_snapshot",
            "supplier_legal_name_snapshot", "recipient_gstin_snapshot",
            "recipient_legal_name_snapshot", "recipient_state_code_snapshot",
            "place_of_supply_state_code", "reverse_charge_applicable", "rcm_supply_type",
            "e_invoice_status", "irn", "acknowledgement_number",
            "acknowledgement_date", "signed_qr_payload",
        ):
            self.assertIn(field, self.sql)

    def test_allows_only_one_primary_document_per_purchase(self):
        self.assertIn("primary_purchase_scope", self.sql)
        self.assertIn("UNIQUE (primary_purchase_scope)", self.sql)
        self.assertIn("'PRIMARY', 'SUPPORTING', 'ADJUSTMENT'", self.sql)

    def test_captures_invoice_hsn_uqc_and_taxable_value_per_line(self):
        self.assertIn("CREATE TABLE purchase_document_item_tax_details", self.sql)
        for field in (
            "hsn_sac_code", "invoice_description", "invoice_quantity",
            "invoice_uqc", "invoice_unit_price", "taxable_value",
        ):
            self.assertIn(field, self.sql)

    def test_uses_existing_purchase_ownership_foreign_keys(self):
        self.assertIn("REFERENCES purchases(id)", self.sql)
        self.assertIn("REFERENCES purchase_items(id, purchase_id)", self.sql)

    def test_validates_gstin_shape_and_reported_irn_evidence(self):
        self.assertGreaterEqual(
            len(re.findall(r"gstin.*REGEXP", self.sql, re.IGNORECASE)), 2
        )
        self.assertIn("e_invoice_status <> 'REPORTED'", self.sql)
        self.assertIn("RCMDOM", self.sql)
        self.assertIn("RCMIMP", self.sql)
        self.assertIn("irn REGEXP '^[A-Fa-f0-9]{64}$'", self.sql)

    def test_purchase_document_snapshots_are_append_only(self):
        triggers = re.findall(
            r"CREATE\s+TRIGGER\s+(\w+)\s+BEFORE\s+(UPDATE|DELETE)\s+ON\s+(\w+)",
            self.sql,
            flags=re.IGNORECASE,
        )
        self.assertEqual(
            {(event.upper(), table) for _, event, table in triggers},
            {
                ("UPDATE", "purchase_tax_documents"),
                ("DELETE", "purchase_tax_documents"),
                ("UPDATE", "purchase_document_item_tax_details"),
                ("DELETE", "purchase_document_item_tax_details"),
            },
        )
        self.assertEqual(
            len(re.findall(r"SIGNAL\s+SQLSTATE\s+'45000'", self.sql, re.IGNORECASE)),
            4,
        )
