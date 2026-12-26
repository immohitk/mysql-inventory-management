"""Opt-in MySQL schema checks for supplier-offer review history."""

import os
import unittest

from tests.integration.test_database import connect_test_database


class TestSupplierOfferReviewSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("RUN_MYSQL_INTEGRATION_TESTS") != "1":
            raise unittest.SkipTest("MySQL integration tests are disabled.")
        cls.connection = connect_test_database()

    @classmethod
    def tearDownClass(cls):
        connection = getattr(cls, "connection", None)
        if connection is not None:
            connection.close()

    def test_legacy_review_table_remains_available_for_backfill_compatibility(self):
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                """SELECT COUNT(*) FROM information_schema.tables
                   WHERE table_schema = DATABASE()
                     AND table_name = 'supplier_offer_reviews'"""
            )
            self.assertEqual(cursor.fetchone()[0], 1)
        finally:
            cursor.close()

    def test_review_history_table_exists(self):
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                """SELECT COUNT(*) FROM information_schema.tables
                   WHERE table_schema = DATABASE()
                     AND table_name = 'supplier_offer_review_history'"""
            )
            self.assertEqual(cursor.fetchone()[0], 1)
        finally:
            cursor.close()

    def test_review_history_has_required_fields(self):
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                """SELECT COUNT(*) FROM information_schema.columns
                   WHERE table_schema = DATABASE()
                     AND table_name = 'supplier_offer_review_history'
                     AND column_name IN (
                         'supplier_offer_id', 'terms_version', 'package_evidence',
                         'price_evidence', 'moq_evidence', 'review_status',
                         'reviewer', 'reviewed_at', 'review_notes', 'created_at',
                         'updated_at'
                     )"""
            )
            self.assertEqual(cursor.fetchone()[0], 11)
        finally:
            cursor.close()

    def test_supplier_offers_has_terms_version(self):
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                """SELECT COUNT(*) FROM information_schema.columns
                   WHERE table_schema = DATABASE()
                     AND table_name = 'supplier_offers'
                     AND column_name = 'terms_version'
                     AND is_nullable = 'NO'"""
            )
            self.assertEqual(cursor.fetchone()[0], 1)
        finally:
            cursor.close()

    def test_history_immutability_and_terms_version_triggers_exist(self):
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                """SELECT COUNT(*) FROM information_schema.triggers
                   WHERE trigger_schema = DATABASE()
                     AND trigger_name IN (
                         'trg_supplier_offers_terms_version',
                         'trg_offer_review_history_no_update',
                         'trg_offer_review_history_no_delete'
                     )"""
            )
            self.assertEqual(cursor.fetchone()[0], 3)
        finally:
            cursor.close()


if __name__ == "__main__":
    unittest.main()
