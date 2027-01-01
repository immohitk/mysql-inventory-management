import tkinter as tk
from tkinter import ttk

from app.gui.categories import CategoryFrame
from app.gui.products import ProductFrame
from app.gui.units import UnitFrame
from app.gui.suppliers import SupplierFrame
from app.gui.purchases import PurchaseFrame
from app.gui.loose_receipts import LooseReceiptFrame


class MainWindow(tk.Tk):
    """Main application window."""

    def __init__(self):
        super().__init__()

        self.title("MySQL Inventory Management")
        self.geometry("1200x700")
        self.minsize(1000, 600)

        self._build_ui()

    def _build_ui(self):
        title = ttk.Label(
            self,
            text="Inventory Management System",
            font=("Segoe UI", 20, "bold"),
        )
        title.pack(anchor="w", padx=20, pady=(20, 10))

        notebook = ttk.Notebook(self)
        notebook.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=(0, 20),
        )

        self.products_tab = ProductFrame(notebook)
        categories_tab = CategoryFrame(
            notebook, on_master_data_changed=self.refresh_master_data
        )
        units_tab = UnitFrame(
            notebook, on_master_data_changed=self.refresh_master_data
        )
        suppliers_tab = SupplierFrame(
            notebook, on_master_data_changed=self.refresh_master_data
        )
        purchases_tab = PurchaseFrame(
            notebook,
            on_purchase_saved=self.refresh_products,
        )
        loose_receipts_tab = LooseReceiptFrame(
            notebook,
            on_receipt_saved=self.refresh_products,
        )

        notebook.add(
            categories_tab,
            text="Categories",
        )

        notebook.add(
            self.products_tab,
            text="Products",
        )

        notebook.add(
            units_tab,
            text="Units",
        )

        notebook.add(
            suppliers_tab,
            text="Suppliers",
        )

        notebook.add(
            purchases_tab,
            text="Purchases",
        )

        notebook.add(
            loose_receipts_tab,
            text="Loose Receipts",
        )

    def refresh_products(self):
        """Refresh the products table after a purchase is saved."""
        self.products_tab.refresh_products()

    def refresh_master_data(self, changed=None):
        """Propagate master-data changes to dependent product controls."""
        self.products_tab.refresh_master_data(changed)

def run_app():
    """Start the application."""
    app = MainWindow()
    app.mainloop()