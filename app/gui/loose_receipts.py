
import tkinter as tk
from tkinter import ttk, messagebox

from app.db.connection import DatabaseConnection
from app.services.loose_unit_receipt_service import LooseUnitReceiptService
from app.services.product_service import ProductService
from app.services.unit_service import UnitService


class LooseReceiptFrame(ttk.Frame):
    """Receive explicit loose quantities directly into inventory."""

    def __init__(self, parent, on_receipt_saved=None):
        super().__init__(parent, padding=15)

        self.db = DatabaseConnection()
        self.product_service = ProductService(self.db)
        self.unit_service = UnitService(self.db)
        self.receipt_service = LooseUnitReceiptService(self.db)

        self.on_receipt_saved = on_receipt_saved
        self.product_options = {}
        self.unit_options = {}

        self._build_ui()
        self.refresh_options()
        self.bind("<Destroy>", self._on_destroy)

    def _build_ui(self):
        ttk.Label(
            self,
            text="Loose-Unit Receipts",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        ttk.Label(
            self,
            text=(
                "Receive an explicitly measured quantity directly into "
                "a product's inventory unit. No package specification "
                "is required."
            ),
            wraplength=850,
        ).pack(anchor="w", pady=(0, 15))

        form = ttk.LabelFrame(self, text="Record Loose Receipt", padding=15)
        form.pack(fill="x", pady=(0, 15))

        ttk.Label(form, text="Product:").grid(
            row=0, column=0, sticky="w", padx=5, pady=7
        )

        self.product_combo = ttk.Combobox(
            form,
            state="readonly",
            width=55,
        )
        self.product_combo.grid(
            row=0, column=1, sticky="ew", padx=5, pady=7
        )
        self.product_combo.bind(
            "<<ComboboxSelected>>",
            self._on_product_selected,
        )

        ttk.Label(form, text="Quantity:").grid(
            row=1, column=0, sticky="w", padx=5, pady=7
        )

        self.quantity_entry = ttk.Entry(form, width=25)
        self.quantity_entry.grid(
            row=1, column=1, sticky="w", padx=5, pady=7
        )

        ttk.Label(form, text="Supplied Unit:").grid(
            row=2, column=0, sticky="w", padx=5, pady=7
        )

        self.unit_combo = ttk.Combobox(
            form,
            state="readonly",
            width=55,
        )
        self.unit_combo.grid(
            row=2, column=1, sticky="ew", padx=5, pady=7
        )

        self.inventory_unit_label = ttk.Label(
            form,
            text="Product inventory unit: Not selected",
        )
        self.inventory_unit_label.grid(
            row=3,
            column=1,
            sticky="w",
            padx=5,
            pady=7,
        )

        buttons = ttk.Frame(form)
        buttons.grid(
            row=4,
            column=1,
            sticky="w",
            padx=5,
            pady=(12, 5),
        )

        ttk.Button(
            buttons,
            text="Receive Stock",
            command=self.receive_stock,
        ).pack(side="left", padx=(0, 8))

        ttk.Button(
            buttons,
            text="Refresh Options",
            command=self.refresh_options,
        ).pack(side="left", padx=8)

        ttk.Button(
            buttons,
            text="Clear",
            command=self.clear_form,
        ).pack(side="left", padx=8)

        form.columnconfigure(1, weight=1)

        self.status_label = ttk.Label(
            self,
            text="Select a product and enter its supplied quantity.",
            wraplength=850,
        )
        self.status_label.pack(anchor="w", pady=8)

    def refresh_options(self):
        """Reload product and unit choices."""
        try:
            self.db.rollback()

            products = self.product_service.get_all_products()
            units = self.unit_service.list_units()

            self.product_options = {}
            product_labels = []

            for product in products:
                product_id = product[0]
                product_name = product[4]
                inventory_unit_id = product[10]

                if inventory_unit_id is None:
                    continue

                label = f"{product_id} - {product_name}"
                self.product_options[label] = {
                    "id": product_id,
                    "inventory_unit_id": inventory_unit_id,
                }
                product_labels.append(label)

            self.unit_options = {
                f"{unit_id} - {name} ({code}) [{unit_type}]": unit_id
                for unit_id, name, code, unit_type in units
            }

            self.product_combo.configure(values=product_labels)
            self.unit_combo.configure(values=tuple(self.unit_options))

            if self.product_combo.get() not in self.product_options:
                self.product_combo.set("")

            if self.unit_combo.get() not in self.unit_options:
                self.unit_combo.set("")

            self._on_product_selected()

        except Exception as error:
            messagebox.showerror(
                "Could Not Load Receipt Options",
                str(error),
            )

    def _selected_product(self):
        return self.product_options.get(self.product_combo.get().strip())

    def _on_product_selected(self, event=None):
        product = self._selected_product()

        if product is None:
            self.inventory_unit_label.configure(
                text="Product inventory unit: Not selected"
            )
            return

        inventory_unit_id = product["inventory_unit_id"]

        unit_label = next(
            (
                label
                for label, unit_id in self.unit_options.items()
                if unit_id == inventory_unit_id
            ),
            None,
        )

        if unit_label is None:
            self.inventory_unit_label.configure(
                text="Product inventory unit: Unavailable"
            )
            return

        self.inventory_unit_label.configure(
            text=f"Product inventory unit: {unit_label}"
        )

    def receive_stock(self):
        product = self._selected_product()

        if product is None:
            messagebox.showerror(
                "Invalid Selection",
                "Select a product with an assigned inventory unit.",
            )
            return

        quantity = self.quantity_entry.get().strip()
        supplied_unit_id = self.unit_options.get(
            self.unit_combo.get().strip()
        )

        if supplied_unit_id is None:
            messagebox.showerror(
                "Invalid Selection",
                "Select the supplied unit.",
            )
            return

        try:
            converted_quantity = self.receipt_service.receive(
                product["id"],
                quantity,
                supplied_unit_id,
            )

            self.status_label.configure(
                text=(
                    f"Receipt successful. Added {converted_quantity} "
                    "in the product's inventory unit."
                )
            )

            self.quantity_entry.delete(0, tk.END)

            if self.on_receipt_saved is not None:
                try:
                    self.on_receipt_saved()
                except Exception as refresh_error:
                    messagebox.showwarning(
                        "Receipt Saved",
                        (
                            f"Stock was received successfully "
                            f"({converted_quantity}), but the Products "
                            f"table could not be refreshed: {refresh_error}"
                        ),
                    )

            messagebox.showinfo(
                "Receipt Successful",
                f"Added {converted_quantity} to inventory.",
            )

        except (ValueError, RuntimeError) as error:
            messagebox.showerror("Receipt Failed", str(error))

        except Exception as error:
            messagebox.showerror(
                "Receipt Failed",
                f"Unexpected error: {error}",
            )

    def clear_form(self):
        self.product_combo.set("")
        self.quantity_entry.delete(0, tk.END)
        self.unit_combo.set("")
        self._on_product_selected()
        self.status_label.configure(text="Receipt form cleared.")

    def _on_destroy(self, event):
        """Close the database connection owned by this frame."""
        if event.widget is self:
            self.db.close()
