"""Unit tests for append-only supplier-offer review persistence."""

import unittest
from unittest.mock import patch

from database.supplier_offer_approval import (
    SupplierOfferEvidence,
    SupplierOfferReview,
)
from database.supplier_offer_review_service import (
    get_effective_review,
    save_review,
)


class TestSupplierOfferReviewService(unittest.TestCase):
    DATABASE = "inventory_migration_snapshot_v043"

    def make_review(self, decision="APPROVED", reviewer="Reviewer 1", **overrides):
        values = {
            "evidence": SupplierOfferEvidence(
                "Packaging specification", "Supplier quotation", "MOQ confirmation"
            ),
            "decision": decision,
            "reviewer": reviewer,
            "review_notes": "Test review",
        }
        values.update(overrides)
        return SupplierOfferReview(**values)

    @staticmethod
    def result(returncode=0, stdout="", stderr=""):
        return type(
            "Result",
            (),
            {"returncode": returncode, "stdout": stdout, "stderr": stderr},
        )()

    # Input validation -------------------------------------------------

    def test_save_rejects_non_test_database(self):
        for database in ("inventory_db", "", None, 123, "inventory_migration_bad-name"):
            with self.subTest(database=database):
                with self.assertRaises(ValueError):
                    save_review(database, 1, self.make_review())

    def test_effective_review_rejects_non_test_database(self):
        with self.assertRaises(ValueError):
            get_effective_review("inventory_db", 1)

    def test_save_rejects_invalid_offer_ids(self):
        for offer_id in (0, -1, True, "1", None):
            with self.subTest(offer_id=offer_id):
                with self.assertRaises(ValueError):
                    save_review(self.DATABASE, offer_id, self.make_review())

    def test_effective_review_rejects_invalid_offer_ids(self):
        for offer_id in (0, -1, True, "1", None):
            with self.subTest(offer_id=offer_id):
                with self.assertRaises(ValueError):
                    get_effective_review(self.DATABASE, offer_id)

    def test_rejects_approval_without_reviewer(self):
        with self.assertRaisesRegex(ValueError, "reviewer"):
            save_review(self.DATABASE, 1, self.make_review(reviewer=" "))

    def test_rejects_approval_without_all_evidence(self):
        evidence = SupplierOfferEvidence("Package", " ", "MOQ")
        review = self.make_review(evidence=evidence)
        with self.assertRaisesRegex(ValueError, "price_evidence"):
            save_review(self.DATABASE, 1, review)

    def test_rejects_rejection_without_notes(self):
        review = self.make_review("REJECTED", review_notes=" ")
        with self.assertRaisesRegex(ValueError, "review_notes"):
            save_review(self.DATABASE, 1, review)

    def test_rejects_invalid_decision(self):
        with self.assertRaisesRegex(ValueError, "invalid_decision"):
            save_review(self.DATABASE, 1, self.make_review("UNKNOWN"))

    # Append-only persistence ----------------------------------------

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_appends_review_against_current_terms_version(self, run_mysql):
        run_mysql.return_value = self.result(stdout="1\n")
        save_review(self.DATABASE, 7, self.make_review())

        run_mysql.assert_called_once()
        database, sql = run_mysql.call_args.args
        self.assertEqual(database, self.DATABASE)
        self.assertIn("INSERT INTO supplier_offer_review_history", sql)
        normalized_sql = " ".join(sql.split())
        self.assertIn("o.id, o.terms_version", normalized_sql)
        self.assertIn("WHERE o.id = 7", sql)
        self.assertIn("SELECT ROW_COUNT()", sql)
        self.assertNotIn("supplier_offer_reviews", sql)

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_allows_multiple_reviews_for_same_offer(self, run_mysql):
        run_mysql.side_effect = [self.result(stdout="1\n"), self.result(stdout="1\n")]
        save_review(self.DATABASE, 7, self.make_review("REJECTED"))
        save_review(self.DATABASE, 7, self.make_review("APPROVED"))
        self.assertEqual(run_mysql.call_count, 2)

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_escapes_review_text_before_passing_sql_to_mysql(self, run_mysql):
        run_mysql.return_value = self.result(stdout="1\n")
        evidence = SupplierOfferEvidence("Box's spec", "Quote", "MOQ")
        review = self.make_review(evidence=evidence, review_notes="Supplier's note")
        save_review(self.DATABASE, 7, review)
        sql = run_mysql.call_args.args[1]
        self.assertIn("Box''s spec", sql)
        self.assertIn("Supplier''s note", sql)

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_reports_insert_database_error(self, run_mysql):
        run_mysql.return_value = self.result(1, stderr="simulated SQL failure")
        with self.assertRaisesRegex(RuntimeError, "simulated SQL failure"):
            save_review(self.DATABASE, 1, self.make_review())
        run_mysql.assert_called_once()

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_rejects_missing_offer_when_insert_count_is_zero(self, run_mysql):
        run_mysql.return_value = self.result(stdout="0\n")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            save_review(self.DATABASE, 999999, self.make_review())

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_rejects_malformed_insert_count(self, run_mysql):
        run_mysql.return_value = self.result(stdout="unknown\n")
        with self.assertRaisesRegex(RuntimeError, "Could not verify"):
            save_review(self.DATABASE, 1, self.make_review())

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_rejects_missing_insert_count(self, run_mysql):
        run_mysql.return_value = self.result(stdout="")
        with self.assertRaisesRegex(RuntimeError, "Could not verify"):
            save_review(self.DATABASE, 1, self.make_review())

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_rejects_unexpected_insert_count(self, run_mysql):
        run_mysql.return_value = self.result(stdout="2\n")
        with self.assertRaisesRegex(RuntimeError, "inserted 2"):
            save_review(self.DATABASE, 1, self.make_review())

    # Effective current-version decision ------------------------------

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_queries_latest_review_for_current_terms_version(self, run_mysql):
        run_mysql.return_value = self.result(stdout="APPROVED\n")
        self.assertEqual(get_effective_review(self.DATABASE, 7), "APPROVED")

        database, sql = run_mysql.call_args.args
        self.assertEqual(database, self.DATABASE)
        self.assertIn("o.terms_version = h.terms_version", sql)
        self.assertIn("WHERE o.id = 7", sql)
        self.assertIn("ORDER BY h.id DESC", sql)
        self.assertIn("LIMIT 1", sql)

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_returns_each_valid_latest_decision(self, run_mysql):
        for decision in ("PENDING", "APPROVED", "REJECTED"):
            with self.subTest(decision=decision):
                run_mysql.return_value = self.result(stdout=f"{decision}\n")
                self.assertEqual(
                    get_effective_review(self.DATABASE, 7), decision
                )

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_no_review_for_current_terms_version_returns_none(self, run_mysql):
        run_mysql.return_value = self.result(stdout="")
        self.assertIsNone(get_effective_review(self.DATABASE, 7))

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_reports_effective_review_query_error(self, run_mysql):
        run_mysql.return_value = self.result(1, stderr="query failed")
        with self.assertRaisesRegex(RuntimeError, "query failed"):
            get_effective_review(self.DATABASE, 7)

    @patch("database.supplier_offer_review_service.run_mysql")
    def test_rejects_invalid_status_returned_by_database(self, run_mysql):
        run_mysql.return_value = self.result(stdout="INVALID\n")

        with self.assertRaisesRegex(
            RuntimeError, "invalid supplier offer review status"
        ):
            get_effective_review(self.DATABASE, 7)


if __name__ == "__main__":
    unittest.main()
