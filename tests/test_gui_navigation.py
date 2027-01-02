"""Tests for the desktop application's navigation information architecture."""

from app.gui.main_window import NAVIGATION_GROUPS


def test_navigation_contains_only_existing_screens_in_workflow_order():
    grouped_pages = {
        group: [(page_id, label) for page_id, label, _description in entries]
        for group, entries in NAVIGATION_GROUPS
    }

    assert list(grouped_pages) == ["MASTER DATA", "OPERATIONS"]
    assert grouped_pages["MASTER DATA"] == [
        ("units", "Units"),
        ("categories", "Categories"),
        ("suppliers", "Suppliers"),
        ("supplier_offers", "Supplier Offers"),
        ("products", "Products"),
    ]
    assert grouped_pages["OPERATIONS"] == [
        ("purchases", "Purchases"),
        ("loose_receipts", "Loose Receipts"),
    ]


def test_every_navigation_entry_has_a_useful_description():
    entries = [entry for _group, pages in NAVIGATION_GROUPS for entry in pages]
    assert len(entries) == 7
    assert all(page_id and label and len(description) >= 20 for page_id, label, description in entries)
    assert len({page_id for page_id, _label, _description in entries}) == len(entries)
