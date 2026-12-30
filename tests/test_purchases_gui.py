from decimal import Decimal
from unittest.mock import MagicMock, patch

from app.gui.purchases import PurchaseFrame


def make_frame():
    """Build a PurchaseFrame instance without creating a Tk window."""
    frame = PurchaseFrame.__new__(PurchaseFrame)
    frame.items = []
    frame.suppliers = [(7, "Supplier A")]
    frame.products = [(11, "SKU-11", "Product A", Decimal("4.00"))]
    frame.service = MagicMock()
    frame.service.calculate_item_subtotal.return_value = Decimal("12.00")
    frame.service.calculate_total.return_value = Decimal("12.00")
    frame.supplier_combo = MagicMock()
    frame.product_combo = MagicMock()
    frame.product_combo.current.return_value = 0
    frame.product_combo.set = MagicMock()
    frame.supplier_combo.current.return_value = 0
    frame.quantity_var = MagicMock()
    frame.quantity_var.get.return_value = "3"
    frame.unit_cost_var = MagicMock()
    frame.unit_cost_var.get.return_value = "4.00"
    frame.items_tree = MagicMock()
    frame.total_label = MagicMock()
    return frame


def test_add_item_locks_supplier_after_first_line():
    frame = make_frame()

    frame.add_item()

    assert len(frame.items) == 1
    assert frame.items[0]["product_id"] == 11
    frame.supplier_combo.configure.assert_called_once_with(state="disabled")
    frame.items_tree.insert.assert_called_once()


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
            "quantity": 3,
            "unit_cost": Decimal("4.00"),
            "subtotal": Decimal("12.00"),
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
    frame.product_combo.set.assert_called_once_with("Select Product")
    frame.quantity_var.set.assert_called_once_with("")
    frame.unit_cost_var.set.assert_called_once_with("")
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
