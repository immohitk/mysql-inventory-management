from decimal import Decimal
from unittest.mock import MagicMock, patch

from app.gui.purchases import PurchaseFrame


def sample_offer():
    return (
        91,                    # supplier_offer_id
        7,                     # supplier_id
        11,                    # product_id
        31,                    # package_specification_id
        Decimal("2.0000"),     # MOQ
        Decimal("24.50"),      # purchase price per package specification
        True,                  # active
        None,                  # created_at
        None,                  # updated_at
        3,                     # terms version
        "SKU-11",
        "Product A",
        "Carton of 6",
    )


def make_frame():
    """Build a PurchaseFrame instance without creating a Tk window."""
    frame = PurchaseFrame.__new__(PurchaseFrame)
    frame.items = []
    frame.editing_item_index = None
    frame.suppliers = [(7, "Supplier A"), (8, "Supplier B")]
    frame.offers = [sample_offer()]
    frame.service = MagicMock()
    frame._show_package_quantity_dialog = MagicMock(return_value=3)
    frame.service.calculate_item_subtotal.return_value = Decimal("73.50")
    frame.service.calculate_total.return_value = Decimal("75.00")
    frame.service.prepare_invoice_review.return_value = {
        "summary": {
            "merchandise_subtotal": Decimal("75.00"),
            "total_discounts": Decimal("0.00"),
            "total_taxes": Decimal("0.00"),
            "total_charges": Decimal("0.00"),
            "net_merchandise": Decimal("75.00"),
            "invoice_total": Decimal("75.00"),
        },
        "lines": [],
        "components": [],
    }
    frame.invoice_financials = {}
    frame.invoice_review = None
    frame.service.supplier_offers.get_approved_active_offers_by_supplier.return_value = [
        sample_offer()
    ]
    frame.supplier_combo = MagicMock()
    frame.product_combo = MagicMock()
    frame.product_combo.current.return_value = 0
    frame.supplier_combo.current.return_value = 0
    frame.quantity_var = MagicMock()
    frame.quantity_var.get.return_value = ""
    frame.unit_cost_var = MagicMock()
    frame.invoice_line_amount_var = MagicMock()
    frame.invoice_line_amount_var.get.return_value = "75.00"
    frame.items_tree = MagicMock()
    frame.total_label = MagicMock()
    frame.review_label = MagicMock()
    frame.offer_status_label = MagicMock()
    return frame


def test_supplier_selection_loads_only_approved_active_offers_for_supplier():
    frame = make_frame()

    frame._on_supplier_selected()

    frame.service.supplier_offers.get_approved_active_offers_by_supplier.assert_called_once_with(
        7
    )
    assert frame.offers == [sample_offer()]
    assert "Product A [SKU-11]" in frame.product_combo.__setitem__.call_args.args[1][0]
    assert "Carton of 6" in frame.product_combo.__setitem__.call_args.args[1][0]
    assert "₹24.50 / package" in frame.product_combo.__setitem__.call_args.args[1][0]
    assert "MOQ 2.0000" in frame.product_combo.__setitem__.call_args.args[1][0]
    frame.offer_status_label.config.assert_called_once()


def test_supplier_without_eligible_offers_shows_empty_state():
    frame = make_frame()
    frame.service.supplier_offers.get_approved_active_offers_by_supplier.return_value = []

    frame._on_supplier_selected()

    assert frame.offers == []
    assert frame.product_combo.__setitem__.call_args.args == ("values", [])
    frame.product_combo.set.assert_called_once_with("Select Offer")
    frame.offer_status_label.config.assert_called_once_with(
        text="No active offers with a current approved review."
    )


def test_supplier_offer_lookup_error_clears_choices_and_shows_feedback():
    frame = make_frame()
    frame.service.supplier_offers.get_approved_active_offers_by_supplier.side_effect = (
        RuntimeError("database unavailable")
    )

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame._on_supplier_selected()

    assert frame.offers == []
    frame.product_combo.set.assert_called_once_with("Select Offer")
    frame.offer_status_label.config.assert_called_with(
        text="Unable to load supplier offers."
    )
    showerror.assert_called_once_with(
        "Supplier Offers Error",
        "database unavailable",
    )


def test_product_selection_displays_supplier_offer_price():
    frame = make_frame()

    frame._on_product_selected()

    frame.unit_cost_var.set.assert_called_once_with("24.50")


def test_add_item_carries_supplier_offer_and_package_identity_and_locks_supplier():
    frame = make_frame()

    frame.add_item()

    assert len(frame.items) == 1
    assert frame.items[0]["product_id"] == 11
    assert frame.items[0]["supplier_offer_id"] == 91
    assert frame.items[0]["package_specification_id"] == 31
    assert frame.items[0]["unit_cost"] == Decimal("24.50")
    assert frame.items[0]["invoice_line_amount"] == Decimal("75.00")
    frame._show_package_quantity_dialog.assert_called_once_with(
        11, 31, "Carton of 6", Decimal("2.0000"), Decimal("24.50")
    )
    assert frame.quantity_var.set.call_args_list == [
        (("3",),),
        (("",),),
    ]
    frame.invoice_line_amount_var.set.assert_called_once_with("")
    frame.supplier_combo.configure.assert_called_once_with(state="disabled")
    frame.items_tree.insert.assert_called_once()
    assert frame.items_tree.insert.call_args.kwargs["values"][-1] == "₹75.00"
    frame.total_label.config.assert_called_once_with(text="Invoice Total: ₹75.00")
    frame.service.prepare_invoice_review.assert_called_once_with(
        frame.items, invoice_financials={}
    )


def test_add_item_rejects_missing_supplier_invoice_line_amount():
    frame = make_frame()
    frame.invoice_line_amount_var.get.return_value = ""

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.add_item()

    assert frame.items == []
    frame.supplier_combo.configure.assert_not_called()
    showerror.assert_called_once_with(
        "Invalid Item",
        "Enter the invoice line amount exactly as recorded on the supplier invoice.",
    )


def test_add_item_rejects_invoice_line_amount_with_more_than_two_decimals():
    frame = make_frame()
    frame.invoice_line_amount_var.get.return_value = "75.005"

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.add_item()

    assert frame.items == []
    showerror.assert_called_once_with(
        "Invalid Item",
        "Invoice line amount supports at most two decimal places.",
    )

def test_add_item_reuses_confirmed_quantity_without_reopening_dialog():
    frame = make_frame()
    frame.quantity_var.get.return_value = "5"

    frame.add_item()

    assert frame.items[0]["quantity"] == 5
    frame._show_package_quantity_dialog.assert_not_called()


def test_product_selection_clears_quantity_confirmed_for_previous_offer():
    frame = make_frame()
    frame.quantity_var.get.return_value = "4"

    frame._on_product_selected()

    frame.quantity_var.set.assert_called_once_with("")

def test_add_item_cancelled_package_dialog_does_not_add_or_lock_supplier():
    frame = make_frame()
    frame._show_package_quantity_dialog.return_value = None

    frame.add_item()

    assert frame.items == []
    frame.supplier_combo.configure.assert_not_called()
    frame.items_tree.insert.assert_not_called()
    frame.service.calculate_item_subtotal.assert_not_called()


def test_add_item_rejects_quantity_below_supplier_minimum():
    frame = make_frame()
    frame._show_package_quantity_dialog.return_value = 1

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.add_item()

    assert frame.items == []
    frame.supplier_combo.configure.assert_not_called()
    showerror.assert_called_once_with(
        "Invalid Item",
        "Purchase quantity is below the supplier offer minimum order quantity.",
    )


def test_package_content_node_formatter_preserves_saved_unit_or_package_label():
    assert PurchaseFrame._format_package_content_node(
        {"quantity": Decimal("6.0000"), "unit_name": "Pieces"}
    ) == "6 Pieces"
    assert PurchaseFrame._format_package_content_node(
        {"quantity": Decimal("2.0000"), "nested_package_name": "Inner Box"}
    ) == "2 × Inner Box"
    assert PurchaseFrame._format_package_content_node(
        {"quantity": Decimal("1.0000"), "package_form_name": "Carton"}
    ) == "1 × Carton"


def test_review_package_quantity_uses_selected_offer_package_specification():
    frame = make_frame()
    frame._show_package_quantity_dialog.return_value = 4

    frame.review_package_quantity()

    frame._show_package_quantity_dialog.assert_called_once_with(
        11, 31, "Carton of 6", Decimal("2.0000"), Decimal("24.50")
    )
    frame.quantity_var.set.assert_called_once_with("4")


def test_review_package_quantity_prefills_existing_quantity_while_editing():
    frame = make_frame()
    frame.items = [{"quantity": 5}]
    frame.editing_item_index = 0
    frame._show_package_quantity_dialog.return_value = 6

    frame.review_package_quantity()

    frame._show_package_quantity_dialog.assert_called_once_with(
        11,
        31,
        "Carton of 6",
        Decimal("2.0000"),
        Decimal("24.50"),
        initial_quantity=5,
    )
    frame.quantity_var.set.assert_called_once_with("6")


def test_edit_selected_item_loads_the_unsaved_line_into_the_editor():
    frame = make_frame()
    frame.items = [{
        "product_id": 11,
        "supplier_offer_id": 91,
        "package_specification_id": 31,
        "quantity": 3,
        "unit_cost": Decimal("24.50"),
        "subtotal": Decimal("73.50"),
        "invoice_line_amount": Decimal("75.00"),
    }]
    frame.items_tree.selection.return_value = ("line-1",)
    frame.items_tree.index.return_value = 0
    frame.add_item_button = MagicMock()
    frame.cancel_item_edit_button = MagicMock()

    frame.edit_selected_item()

    assert frame.editing_item_index == 0
    frame.product_combo.current.assert_called_once_with(0)
    frame.unit_cost_var.set.assert_called_once_with("24.50")
    frame.quantity_var.set.assert_called_once_with("3")
    frame.invoice_line_amount_var.set.assert_called_once_with("75.00")
    frame.add_item_button.configure.assert_called_once_with(text="Update Item")
    frame.cancel_item_edit_button.configure.assert_called_once_with(state="normal")


def test_edit_selected_item_requires_a_selected_line():
    frame = make_frame()
    frame.items_tree.selection.return_value = ()

    with patch("app.gui.purchases.messagebox.showwarning") as showwarning:
        frame.edit_selected_item()

    showwarning.assert_called_once_with(
        "No Item Selected",
        "Please select an item to edit.",
    )


def test_edit_selected_item_preserves_line_when_offer_is_no_longer_eligible():
    frame = make_frame()
    existing_line = {
        "product_id": 11,
        "supplier_offer_id": 999,
        "quantity": 3,
        "unit_cost": Decimal("24.50"),
        "invoice_line_amount": Decimal("75.00"),
    }
    frame.items = [existing_line]
    frame.items_tree.selection.return_value = ("line-1",)
    frame.items_tree.index.return_value = 0

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.edit_selected_item()

    assert frame.items == [existing_line]
    assert frame.editing_item_index is None
    showerror.assert_called_once_with(
        "Supplier Offer Unavailable",
        "The line's supplier offer is not in the currently loaded approved-offer list. "
        "The unsaved line has been preserved.",
    )


def test_update_item_replaces_existing_line_without_adding_a_duplicate():
    frame = make_frame()
    original_line = {
        "product_id": 11,
        "supplier_offer_id": 91,
        "package_specification_id": 31,
        "quantity": 2,
        "unit_cost": Decimal("24.50"),
        "subtotal": Decimal("49.00"),
        "invoice_line_amount": Decimal("50.00"),
    }
    frame.items = [original_line]
    frame.editing_item_index = 0
    frame.items_tree.get_children.return_value = ("line-1",)
    frame.invoice_financials = {
        "lines": [{"taxes": []}],
        "supplied_invoice_total": Decimal("50.00"),
    }
    frame.quantity_var.get.return_value = "3"
    frame.invoice_line_amount_var.get.return_value = "75.00"
    frame.add_item_button = MagicMock()
    frame.cancel_item_edit_button = MagicMock()

    frame.add_item()

    assert len(frame.items) == 1
    assert frame.items[0]["quantity"] == 3
    assert frame.items[0]["invoice_line_amount"] == Decimal("75.00")
    assert frame.items[0] is not original_line
    frame.items_tree.item.assert_called_once_with(
        "line-1",
        values=(11, "SKU-11 - Product A (Carton of 6)", 3, "₹24.50", "₹75.00"),
    )
    frame.items_tree.insert.assert_not_called()
    assert frame.invoice_financials["lines"] == [{"taxes": []}]
    assert "supplied_invoice_total" not in frame.invoice_financials
    assert frame.editing_item_index is None
    frame.add_item_button.configure.assert_called_once_with(text="Add Item")


def test_rejected_line_edit_preserves_original_line_and_invoice_adjustments():
    frame = make_frame()
    original_line = {
        "product_id": 11,
        "supplier_offer_id": 91,
        "package_specification_id": 31,
        "quantity": 2,
        "unit_cost": Decimal("24.50"),
        "subtotal": Decimal("49.00"),
        "invoice_line_amount": Decimal("50.00"),
    }
    original_financials = {
        "lines": [{"taxes": [{"name": "GST", "amount": Decimal("10.00")}]}],
        "supplied_invoice_total": Decimal("60.00"),
    }
    frame.items = [original_line]
    frame.editing_item_index = 0
    frame.items_tree.get_children.return_value = ("line-1",)
    frame.invoice_financials = original_financials
    frame.quantity_var.get.return_value = "3"
    frame.invoice_line_amount_var.get.return_value = "5.00"
    frame.service.prepare_invoice_review.side_effect = ValueError(
        "Invoice adjustments exceed the updated line amount."
    )

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.add_item()

    assert frame.items == [original_line]
    assert frame.items[0] is original_line
    assert frame.invoice_financials is original_financials
    frame.items_tree.item.assert_not_called()
    frame.items_tree.insert.assert_not_called()
    assert frame.editing_item_index == 0
    showerror.assert_called_once_with(
        "Invalid Item",
        "Invoice adjustments exceed the updated line amount.",
    )


def test_cancel_item_edit_leaves_original_purchase_line_unchanged():
    frame = make_frame()
    original_line = {"product_id": 11, "quantity": 3}
    frame.items = [original_line]
    frame.editing_item_index = 0
    frame.add_item_button = MagicMock()
    frame.cancel_item_edit_button = MagicMock()

    frame.cancel_item_edit()

    assert frame.items == [original_line]
    assert frame.editing_item_index is None
    frame.add_item_button.configure.assert_called_once_with(text="Add Item")
    frame.cancel_item_edit_button.configure.assert_called_once_with(state="disabled")
    frame.product_combo.set.assert_called_once_with("Select Offer")
    frame.quantity_var.set.assert_called_once_with("")
    frame.unit_cost_var.set.assert_called_once_with("")
    frame.invoice_line_amount_var.set.assert_called_once_with("")

def test_add_item_without_supplier_does_not_add_line_or_lock_supplier():
    frame = make_frame()
    frame._get_selected_supplier_id = MagicMock(
        side_effect=ValueError("Please select a supplier.")
    )

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.add_item()

    assert frame.items == []
    frame.supplier_combo.configure.assert_not_called()
    showerror.assert_called_once_with(
        "Invalid Item",
        "Please select a supplier.",
    )


def test_deleting_last_line_unlocks_supplier():
    frame = make_frame()
    frame.items = [
        {
            "product_id": 11,
            "supplier_offer_id": 91,
            "package_specification_id": 31,
            "quantity": 3,
            "unit_cost": Decimal("24.50"),
            "subtotal": Decimal("73.50"),
        }
    ]
    frame.items_tree.selection.return_value = ("line-1",)
    frame.items_tree.index.return_value = 0

    frame.delete_selected_item()

    assert frame.items == []
    frame.items_tree.delete.assert_called_once_with("line-1")
    frame.supplier_combo.configure.assert_called_once_with(state="readonly")
    frame.total_label.config.assert_called_once_with(text="Total: ₹0.00")


def test_reset_purchase_clears_only_unsaved_form_state():
    frame = make_frame()
    frame.items = [{"product_id": 11}]
    frame.items_tree.get_children.return_value = ("line-1",)

    with patch("app.gui.purchases.messagebox.askyesno", return_value=True):
        frame.reset_purchase()

    assert frame.items == []
    frame.items_tree.delete.assert_called_once_with("line-1")
    frame.supplier_combo.configure.assert_called_once_with(state="readonly")
    frame.supplier_combo.set.assert_called_once_with("Select Supplier")
    frame.product_combo.set.assert_called_once_with("Select Offer")
    frame.quantity_var.set.assert_called_once_with("")
    frame.unit_cost_var.set.assert_called_once_with("")
    frame.invoice_line_amount_var.set.assert_called_once_with("")
    frame.service.save_purchase.assert_not_called()


def test_reset_purchase_cancel_preserves_current_lines():
    frame = make_frame()
    existing_line = {"product_id": 11}
    frame.items = [existing_line]

    with patch("app.gui.purchases.messagebox.askyesno", return_value=False):
        frame.reset_purchase()

    assert frame.items == [existing_line]
    frame.items_tree.delete.assert_not_called()
    frame.supplier_combo.configure.assert_not_called()


def test_refresh_invoice_review_displays_separate_financial_totals():
    frame = make_frame()
    frame.items = [{"invoice_line_amount": Decimal("100.00")}]
    frame.invoice_financials = {
        "header_discounts": [{"name": "Trade discount", "type": "fixed", "value": Decimal("10.00")}],
    }
    frame.service.prepare_invoice_review.return_value["summary"].update({
        "merchandise_subtotal": Decimal("100.00"),
        "total_discounts": Decimal("10.00"),
        "total_taxes": Decimal("16.20"),
        "total_charges": Decimal("50.00"),
        "net_merchandise": Decimal("90.00"),
        "invoice_total": Decimal("156.20"),
    })

    review = frame._refresh_invoice_review()

    assert review is frame.invoice_review
    frame.service.prepare_invoice_review.assert_called_once_with(
        frame.items, invoice_financials=frame.invoice_financials
    )
    frame.total_label.config.assert_called_once_with(
        text="Invoice Total: ₹156.20"
    )
    assert "Discounts: ₹10.00" in frame.review_label.config.call_args.kwargs["text"]
    assert "Taxes: ₹16.20" in frame.review_label.config.call_args.kwargs["text"]
    assert "Charges: ₹50.00" in frame.review_label.config.call_args.kwargs["text"]


def test_save_purchase_passes_invoice_financials_to_service():
    frame = make_frame()
    frame._get_selected_supplier_id = MagicMock(return_value=7)
    frame.items = [{"product_id": 11, "invoice_line_amount": Decimal("75.00")}]
    frame.invoice_financials = {
        "header_charges": [{"name": "Freight", "type": "freight", "amount": Decimal("5.00")}],
    }
    frame.service.save_purchase.return_value = 123
    frame.on_purchase_saved = None
    frame._reset_form = MagicMock()
    frame._load_purchase_history = MagicMock()

    with patch("app.gui.purchases.messagebox.showinfo"):
        frame.save_purchase()

    frame.service.save_purchase.assert_called_once_with(
        supplier_id=7,
        purchase_date=frame.service.save_purchase.call_args.kwargs["purchase_date"],
        items=frame.items,
        invoice_financials=frame.invoice_financials,
    )
    frame._reset_form.assert_called_once()
    frame._load_purchase_history.assert_called_once()


def test_save_purchase_is_blocked_until_line_edit_is_finished():
    frame = make_frame()
    frame.items = [{"product_id": 11}]
    frame.editing_item_index = 0
    frame._get_selected_supplier_id = MagicMock(return_value=7)

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.save_purchase()

    frame.service.save_purchase.assert_not_called()
    showerror.assert_called_once_with(
        "Purchase Error",
        "Finish updating or cancel the selected item before saving the purchase.",
    )


def test_save_purchase_failure_preserves_unsaved_lines_and_invoice_financials():
    frame = make_frame()
    existing_line = {"product_id": 11, "invoice_line_amount": Decimal("75.00")}
    existing_financials = {
        "header_charges": [{"name": "Freight", "type": "freight", "amount": Decimal("5.00")}]
    }
    frame.items = [existing_line]
    frame.invoice_financials = existing_financials
    frame._get_selected_supplier_id = MagicMock(return_value=7)
    frame.service.save_purchase.side_effect = RuntimeError("database unavailable")
    frame._reset_form = MagicMock()
    frame._load_purchase_history = MagicMock()

    with patch("app.gui.purchases.messagebox.showerror") as showerror:
        frame.save_purchase()

    assert frame.items == [existing_line]
    assert frame.invoice_financials is existing_financials
    frame._reset_form.assert_not_called()
    frame._load_purchase_history.assert_not_called()
    showerror.assert_called_once_with("Database Error", "database unavailable")
