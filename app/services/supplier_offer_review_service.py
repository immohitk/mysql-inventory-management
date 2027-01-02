"""Application persistence for append-only supplier-offer reviews."""


from app.db.connection import DatabaseConnection
from database.supplier_offer_approval import SupplierOfferReview, validate_review


class SupplierOfferReviewService:
    """Append review decisions against the locked, current offer terms."""

    def __init__(self, db=None):
        self.db = db or DatabaseConnection()

    @staticmethod
    def _validate_id(offer_id):
        if isinstance(offer_id, bool) or not isinstance(offer_id, int) or offer_id <= 0:
            raise ValueError("Offer ID must be a positive integer.")
        return offer_id

    def save_review(self, offer_id, review):
        offer_id = self._validate_id(offer_id)
        errors = validate_review(review)
        if errors:
            raise ValueError("Review validation failed: " + ", ".join(errors))

        cursor = None
        transaction_started = False
        try:
            self.db.start_transaction()
            transaction_started = True
            cursor = self.db.execute(
                "SELECT id, terms_version FROM supplier_offers WHERE id = %s FOR UPDATE",
                (offer_id,),
            )
            offer = cursor.fetchone()
            cursor.close()
            cursor = None
            if offer is None:
                raise ValueError(f"Supplier offer {offer_id} does not exist.")

            evidence = review.evidence
            cursor = self.db.execute(
                """INSERT INTO supplier_offer_review_history (
                       supplier_offer_id, terms_version, package_evidence,
                       price_evidence, moq_evidence, review_status, reviewer,
                       reviewed_at, review_notes
                   ) VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)""",
                (offer_id, offer[1], evidence.package_evidence,
                 evidence.price_evidence, evidence.moq_evidence,
                 review.decision, review.reviewer, review.review_notes),
            )
            review_id = cursor.lastrowid
            cursor.close()
            cursor = None
            self.db.commit()
            transaction_started = False
            return review_id
        except Exception:
            if cursor is not None:
                cursor.close()
            if transaction_started:
                self.db.rollback()
            raise

    def get_review_history(self, offer_id):
        offer_id = self._validate_id(offer_id)
        cursor = self.db.execute(
            """SELECT id, terms_version, package_evidence, price_evidence,
                      moq_evidence, review_status, reviewer, reviewed_at,
                      review_notes
               FROM supplier_offer_review_history
               WHERE supplier_offer_id = %s ORDER BY id DESC""",
            (offer_id,),
        )
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_effective_review_status(self, offer_id):
        offer_id = self._validate_id(offer_id)
        cursor = self.db.execute(
            """SELECT h.review_status
               FROM supplier_offers o
               JOIN supplier_offer_review_history h
                 ON h.supplier_offer_id = o.id
                AND h.terms_version = o.terms_version
               WHERE o.id = %s ORDER BY h.id DESC LIMIT 1""",
            (offer_id,),
        )
        try:
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()
