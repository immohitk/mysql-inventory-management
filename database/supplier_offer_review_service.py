"""Persist supplier-offer reviews in isolated migration test databases."""

import re

from database.migrate import run_mysql
from database.supplier_offer_approval import (
    SupplierOfferReview,
    validate_review,
)


def _validate_database(database: str) -> str:
    if not isinstance(database, str):
        raise ValueError(
            "Use an isolated inventory_migration_<test_name> database."
        )
    database = database.strip()
    if not re.fullmatch(r"inventory_migration_[A-Za-z0-9_]+", database):
        raise ValueError(
            "Use an isolated inventory_migration_<test_name> database."
        )
    return database


def _sql_value(value: str | None) -> str:
    """Escape a value for the deliberately narrow MySQL CLI test helper."""
    if value is None:
        return "NULL"
    escaped = value.replace("\\", "\\\\").replace("'", "''")
    return f"'{escaped}'"


def save_review(database: str, offer_id: int, review: SupplierOfferReview) -> None:
    """Append a validated review against the offer's current terms version."""
    database = _validate_database(database)

    if isinstance(offer_id, bool) or not isinstance(offer_id, int) or offer_id <= 0:
        raise ValueError("offer_id must be a positive integer.")

    errors = validate_review(review)
    if errors:
        raise ValueError("Review validation failed: " + ", ".join(errors))

    evidence = review.evidence

    sql = f"""
        START TRANSACTION;

        SELECT id
        FROM supplier_offers
        WHERE id = {offer_id}
        FOR UPDATE;

        INSERT INTO supplier_offer_review_history (
            supplier_offer_id,
            terms_version,
            package_evidence,
            price_evidence,
            moq_evidence,
            review_status,
            reviewer,
            reviewed_at,
            review_notes
        )
        SELECT
            o.id,
            o.terms_version,
            {_sql_value(evidence.package_evidence)},
            {_sql_value(evidence.price_evidence)},
            {_sql_value(evidence.moq_evidence)},
            {_sql_value(review.decision)},
            {_sql_value(review.reviewer)},
            CURRENT_TIMESTAMP,
            {_sql_value(review.review_notes)}
        FROM supplier_offers AS o
        WHERE o.id = {offer_id};

        SELECT ROW_COUNT();

        COMMIT;
    """

    result = run_mysql(database, sql)

    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())

    rows = [
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip()
    ]

    if not rows or not rows[-1].isdecimal():
        raise RuntimeError(
            "Could not verify the persisted supplier offer review."
        )

    inserted_count = int(rows[-1])

    if inserted_count == 0:
        raise ValueError(
            f"Supplier offer {offer_id} does not exist "
            "or its review was not persisted."
        )

    if inserted_count != 1:
        raise RuntimeError(
            f"Expected to append one review for supplier offer {offer_id}; "
            f"inserted {inserted_count}."
        )


def get_effective_review(database: str, offer_id: int) -> str | None:
    """Return the latest decision for the offer's current terms version.

    A missing offer or a current terms version with no review returns None.
    Review history is append-only; the greatest review ID is authoritative.
    """
    database = _validate_database(database)
    if isinstance(offer_id, bool) or not isinstance(offer_id, int) or offer_id <= 0:
        raise ValueError("offer_id must be a positive integer.")

    sql = f"""
        SELECT h.review_status
        FROM supplier_offer_review_history AS h
        JOIN supplier_offers AS o
          ON o.id = h.supplier_offer_id
         AND o.terms_version = h.terms_version
        WHERE o.id = {offer_id}
        ORDER BY h.id DESC
        LIMIT 1
    """
    result = run_mysql(database, sql)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())

    status = result.stdout.strip()
    if not status:
        return None
    if status not in {"PENDING", "APPROVED", "REJECTED"}:
        raise RuntimeError("Database returned an invalid supplier offer review status.")
    return status
