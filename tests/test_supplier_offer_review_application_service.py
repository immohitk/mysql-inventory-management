"""Tests for application-level, transactional supplier-offer reviews."""

from unittest.mock import Mock

import pytest

from app.services.supplier_offer_review_service import SupplierOfferReviewService
from database.supplier_offer_approval import SupplierOfferEvidence, SupplierOfferReview


class Cursor:
    def __init__(self, row=None, lastrowid=42, rows=None):
        self.row = row
        self.lastrowid = lastrowid
        self.rows = rows or []
        self.closed = False

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class FakeDB:
    def __init__(self, offer=(9, 3)):
        self.offer = offer
        self.calls = []
        self.commits = 0
        self.rollbacks = 0
        self.started = 0

    def start_transaction(self):
        self.started += 1

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "SELECT id, terms_version" in sql:
            return Cursor(row=self.offer)
        return Cursor(lastrowid=42)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def approved_review():
    return SupplierOfferReview(
        evidence=SupplierOfferEvidence("Pack spec", "Supplier quote", "MOQ email"),
        decision="APPROVED",
        reviewer="Reviewer",
        review_notes="Verified",
    )


def test_save_review_appends_against_locked_current_terms_version():
    db = FakeDB(offer=(7, 12))
    review_id = SupplierOfferReviewService(db).save_review(7, approved_review())
    assert review_id == 42
    assert db.started == 1
    assert db.commits == 1
    assert db.rollbacks == 0
    assert "FOR UPDATE" in db.calls[0][0]
    assert "INSERT INTO supplier_offer_review_history" in db.calls[1][0]
    assert db.calls[1][1][0:2] == (7, 12)


def test_save_review_rejects_missing_offer_and_rolls_back():
    db = FakeDB(offer=None)
    with pytest.raises(ValueError, match="does not exist"):
        SupplierOfferReviewService(db).save_review(7, approved_review())
    assert db.rollbacks == 1
    assert db.commits == 0


def test_save_review_validates_before_starting_transaction():
    db = FakeDB()
    invalid = SupplierOfferReview(
        evidence=SupplierOfferEvidence(None, "quote", "moq"),
        decision="APPROVED", reviewer="Reviewer",
    )
    with pytest.raises(ValueError, match="package_evidence"):
        SupplierOfferReviewService(db).save_review(7, invalid)
    assert db.started == 0
    assert db.rollbacks == 0


def test_save_review_rejects_invalid_offer_id():
    with pytest.raises(ValueError):
        SupplierOfferReviewService(FakeDB()).save_review(True, approved_review())


def test_history_query_is_append_only_read_ordered_newest_first():
    db = FakeDB()
    db.execute = Mock(return_value=Cursor(rows=[(3, 2, None, None, None, "REJECTED", "A", None, "reason")]))
    result = SupplierOfferReviewService(db).get_review_history(4)
    assert result[0][0] == 3
    assert "ORDER BY id DESC" in db.execute.call_args.args[0]
