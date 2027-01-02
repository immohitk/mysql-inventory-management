"""Validate evidence and explicit decisions for supplier offers."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SupplierOfferEvidence:
    package_evidence: str | None
    price_evidence: str | None
    moq_evidence: str | None


@dataclass(frozen=True)
class SupplierOfferReview:
    evidence: SupplierOfferEvidence
    decision: str
    reviewer: str | None
    review_notes: str | None = None


def _text_error(value: object, maximum: int) -> bool:
    return not isinstance(value, str) or not value.strip() or len(value) > maximum


def missing_evidence(evidence: SupplierOfferEvidence) -> list[str]:
    """Return evidence fields that are missing, invalid, or too long."""
    if not isinstance(evidence, SupplierOfferEvidence):
        return ["evidence"]

    limits = {
        "package_evidence": (evidence.package_evidence, 500),
        "price_evidence": (evidence.price_evidence, 500),
        "moq_evidence": (evidence.moq_evidence, 500),
    }
    return [
        name for name, (value, maximum) in limits.items()
        if _text_error(value, maximum)
    ]


def approval_status(evidence: SupplierOfferEvidence) -> str:
    """Evidence completion allows review, not automatic approval."""
    return (
        "READY_FOR_REVIEW"
        if not missing_evidence(evidence)
        else "PENDING"
    )


def validate_review(review: SupplierOfferReview) -> list[str]:
    """Return review errors without changing database records."""
    if not isinstance(review, SupplierOfferReview):
        return ["invalid_review"]

    if not isinstance(review.decision, str) or review.decision not in {
        "APPROVED", "REJECTED", "PENDING"
    }:
        return ["invalid_decision"]

    errors = []
    if review.decision in {"APPROVED", "REJECTED"}:
        if _text_error(review.reviewer, 100):
            errors.append("reviewer")

    if review.decision == "APPROVED":
        errors.extend(missing_evidence(review.evidence))

    if review.decision == "REJECTED":
        if _text_error(review.review_notes, 1000):
            errors.append("review_notes")

    if review.review_notes is not None and (
        not isinstance(review.review_notes, str)
        or len(review.review_notes) > 1000
    ):
        if "review_notes" not in errors:
            errors.append("review_notes")

    return errors
