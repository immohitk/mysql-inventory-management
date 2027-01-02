import tkinter as tk
from tkinter import ttk, messagebox

from app.services.product_service import ProductService
from app.services.unit_service import UnitService
from app.services.category_service import CategoryService
from app.services.supplier_service import SupplierService

from app.gui.theme import add_page_header, polish_combobox


class ProductFrame(ttk.Frame):
    """Display the product management screen."""

    def __init__(self, parent):
        super().__init__(parent, padding=15)

        self.service = ProductService()
        self.unit_service = UnitService(self.service.db)
        self.category_service = CategoryService(self.service.db)
        self.supplier_service = SupplierService(self.service.db)
        self.unit_options = {}
        self.category_options = {}
        self.supplier_options = {}
        self.unit_labels_by_id = {}
        self._load_master_data()

        self._build_ui()

    def _load_master_data(self):
        """Reload category, supplier and inventory-unit dropdown choices.

        End any previous read transaction before querying.  With MySQL's
        REPEATABLE READ isolation, otherwise this connection can keep seeing
        the snapshot from before another master-data screen committed a change.
        """
        self.service.db.rollback()
        units = self.unit_service.list_units()
        self.unit_options = {
            f"{name} ({code}) [{unit_type}] · ID {unit_id}": unit_id
            for unit_id, name, code, unit_type in units
        }
        self.unit_labels_by_id = {
            unit_id: f"{name} ({code}) [{unit_type}] · ID {unit_id}"
            for unit_id, name, code, unit_type in units
        }

        categories = self.category_service.get_all_categories()
        self.category_options = {f"{name} · ID {category_id}": category_id for category_id, name, *_ in categories}
        self.category_labels_by_id = {category_id: f"{name} · ID {category_id}" for category_id, name, *_ in categories}

        suppliers = self.supplier_service.get_all_suppliers()
        self.supplier_options = {f"{name} · ID {supplier_id}": supplier_id for supplier_id, name, *_ in suppliers}
        self.supplier_labels_by_id = {supplier_id: f"{name} · ID {supplier_id}" for supplier_id, name, *_ in suppliers}

        for widget, options in (
            (getattr(self, "inventory_unit_combo", None), self.unit_options),
            (getattr(self, "category_combo", None), self.category_options),
            (getattr(self, "supplier_combo", None), self.supplier_options),
        ):
            if widget is not None:
                current = widget.get()
                widget.configure(values=tuple(options))
                if current not in options:
                    widget.set("")

    def refresh_master_data(self, changed=None):
        """Refresh dropdowns immediately after master-data changes."""
        self._load_master_data()
        if hasattr(self, "tree"):
            self.refresh_products()

    def _selected_inventory_unit_id(self):
        """Return the selected unit ID, or None for an unassigned legacy row."""
        return self.unit_options.get(self.inventory_unit_combo.get().strip())

    def _build_ui(self):
        add_page_header(
            self,
            "Products",
            "Maintain product identity, classification, pricing and the unit used to track inventory.",
        )

        form_frame = ttk.LabelFrame(
            self,
            text="Product Details",
            padding=(8, 6),
        )
        form_frame.pack(fill="x", pady=(0, 8))

        # Compact two-column form: five rows instead of a separate full-width
        # description row. This leaves enough vertical space for the catalogue.
        fields = (
            ("SKU:", "sku_entry", 0, 0, 1),
            ("Name:", "name_entry", 0, 2, 3),
            ("Category:", "category_combo", 1, 0, 1),
            ("Supplier:", "supplier_combo", 1, 2, 3),
            ("Cost Price:", "cost_price_entry", 2, 0, 1),
            ("Selling Price:", "selling_price_entry", 2, 2, 3),
            ("Quantity:", "quantity_entry", 3, 0, 1),
            ("Reorder Level:", "reorder_level_entry", 3, 2, 3),
            ("Inventory Unit:", "inventory_unit_combo", 4, 0, 1),
            ("Description:", "description_entry", 4, 2, 3),
        )

        for label_text, attr_name, row, label_col, widget_col in fields:
            ttk.Label(form_frame, text=label_text).grid(
                row=row, column=label_col, padx=(0, 7), pady=3, sticky="w"
            )
            if attr_name == "category_combo":
                widget = ttk.Combobox(
                    form_frame, width=24, state="readonly",
                    values=tuple(self.category_options),
                )
                polish_combobox(widget)
            elif attr_name == "supplier_combo":
                widget = ttk.Combobox(
                    form_frame, width=24, state="readonly",
                    values=tuple(self.supplier_options),
                )
                polish_combobox(widget)
            elif attr_name == "inventory_unit_combo":
                widget = ttk.Combobox(
                    form_frame, width=24, state="readonly",
                    values=tuple(self.unit_options),
                )
                widget.set("")
                polish_combobox(widget)
            else:
                widget = ttk.Entry(form_frame, width=24)

            setattr(self, attr_name, widget)
            widget.grid(
                row=row, column=widget_col, padx=(0, 12 if widget_col == 1 else 4),
                pady=3, sticky="ew",
            )

        button_frame = ttk.Frame(form_frame)
        button_frame.grid(
            row=5, column=0, columnspan=4, pady=(5, 0), sticky="w"
        )

        ttk.Button(
            button_frame, text="Add Product", command=self.add_product,
            style="Primary.TButton",
        ).pack(side="left", padx=(0, 5))
        ttk.Button(
            button_frame, text="Edit", command=self.edit_product,
        ).pack(side="left", padx=5)
        ttk.Button(
            button_frame, text="Delete", command=self.delete_product,
        ).pack(side="left", padx=5)
        ttk.Button(
            button_frame, text="Refresh", command=self.refresh_products,
        ).pack(side="left", padx=5)

        form_frame.columnconfigure(1, weight=1, uniform="product_fields")
        form_frame.columnconfigure(3, weight=1, uniform="product_fields")

        table_frame = ttk.LabelFrame(
            self,
            text="Products",
            padding=(7, 6),
        )
        table_frame.pack(fill="both", expand=True)

        columns = (
            "id", "sku", "name", "category", "supplier",
            "cost_price", "selling_price", "quantity",
            "reorder_level", "inventory_unit",
        )
        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            height=10,
        )
        self.tree.bind("<<TreeviewSelect>>", self.on_product_select)

        headings = {
            "id": "ID",
            "sku": "SKU",
            "name": "Product",
            "category": "Category",
            "supplier": "Supplier",
            "cost_price": "Cost Price",
            "selling_price": "Selling Price",
            "quantity": "Quantity",
            "reorder_level": "Reorder Level",
            "inventory_unit": "Inventory Unit",
        }
        for column, heading in headings.items():
            self.tree.heading(column, text=heading, anchor="center")

        # Column widths are recalculated from the actual table viewport so
        # every field remains visible without horizontal scrolling.
        self._product_column_weights = {
            "id": 5, "sku": 8, "name": 14, "category": 14,
            "supplier": 20, "cost_price": 7, "selling_price": 8,
            "quantity": 6, "reorder_level": 7, "inventory_unit": 11,
        }
        self._product_column_minwidths = {
            "id": 42, "sku": 68, "name": 110, "category": 125,
            "supplier": 175, "cost_price": 72, "selling_price": 78,
            "quantity": 65, "reorder_level": 75, "inventory_unit": 125,
        }
        for column in columns:
            self.tree.column(
                column,
                width=self._product_column_minwidths[column],
                minwidth=self._product_column_minwidths[column],
                anchor="center",
                stretch=True,
            )

        vertical_scrollbar = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=vertical_scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical_scrollbar.grid(row=0, column=1, sticky="ns")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.tree.bind("<Configure>", self._resize_product_columns, add="+")
        self.after_idle(self._resize_product_columns)

        self.refresh_products()

    def _resize_product_columns(self, event=None):
        """Fit all catalogue columns into the current table viewport."""
        if not hasattr(self, "tree"):
            return
        available = self.tree.winfo_width() - 18
        if available <= 2:
            return
        weights = self._product_column_weights
        minimums = self._product_column_minwidths
        min_total = sum(minimums.values())
        if available >= min_total:
            widths = {
                key: max(minimums[key], int(available * weight / sum(weights.values())))
                for key, weight in weights.items()
            }
            overflow = sum(widths.values()) - available
            if overflow > 0:
                for key in ("name", "category", "supplier", "inventory_unit"):
                    room = widths[key] - minimums[key]
                    take = min(room, overflow)
                    widths[key] -= take
                    overflow -= take
                    if overflow <= 0:
                        break
            else:
                widths["name"] += (available - sum(widths.values())) // 2
                widths["supplier"] += available - sum(widths.values())
        else:
            scale = available / max(min_total, 1)
            widths = {
                key: max(36, int(minimums[key] * scale))
                for key in weights
            }
        for key, width in widths.items():
            self.tree.column(key, width=width, minwidth=36, anchor="center", stretch=False)

    def add_product(self):
        """Add a new product."""
        try:
            sku = self.sku_entry.get().strip()
            name = self.name_entry.get().strip()
            category_id = self.category_options.get(self.category_combo.get().strip())
            supplier_id = self.supplier_options.get(self.supplier_combo.get().strip())
            if category_id is None:
                raise ValueError("Please select a category.")
            if supplier_id is None:
                raise ValueError("Please select a supplier.")
            cost_price = float(self.cost_price_entry.get().strip())
            selling_price = float(self.selling_price_entry.get().strip())
            quantity = self.quantity_entry.get().strip()
            reorder_level = self.reorder_level_entry.get().strip()
            inventory_unit_id = self._selected_inventory_unit_id()
            description = self.description_entry.get().strip()

            self.service.create_product(
                category_id=category_id,
                supplier_id=supplier_id,
                sku=sku,
                name=name,
                description=description,
                cost_price=cost_price,
                selling_price=selling_price,
                quantity=quantity,
                reorder_level=reorder_level,
                inventory_unit_id=inventory_unit_id,
            )

            self.refresh_products()
            self.clear_form()

            messagebox.showinfo(
                "Success",
                "Product added successfully.",
            )

        except ValueError as error:
            messagebox.showerror(
                "Invalid Input",
                str(error),
            )

    def refresh_products(self):
        """Reload products and the available inventory-unit catalogue."""
        self._load_master_data()
        for item in self.tree.get_children():
            self.tree.delete(item)

        products = self.service.get_all_products()

        for product in products:
            self.tree.insert(
                "",
                "end",
                values=(
                    product[0],
                    product[3],
                    product[4],
                    self.category_labels_by_id.get(product[1], "Unknown category").split(" · ID ", 1)[0].split(" — ", 1)[-1],
                    self.supplier_labels_by_id.get(product[2], "Unknown supplier").split(" · ID ", 1)[0].split(" — ", 1)[-1],
                    product[6],
                    product[7],
                    product[8],
                    product[9],
                    (
                        self.unit_labels_by_id.get(product[10], "Unassigned").split(" · ID ", 1)[0].split(" [", 1)[0]
                        if product[10] is not None else "Unassigned"
                    ),
                ),
            )

        self.tree.selection_remove(self.tree.selection())
        self.clear_form()

    def on_product_select(self, event):
        """Load the selected product into the form."""
        selected = self.tree.selection()

        if not selected:
            return

        values = self.tree.item(selected[0], "values")
        product_id = int(values[0])

        product = self.service.get_product(product_id)

        if product is None:
            return

        self.sku_entry.delete(0, tk.END)
        self.sku_entry.insert(0, product[3])

        self.name_entry.delete(0, tk.END)
        self.name_entry.insert(0, product[4])

        self.category_combo.set(self.category_labels_by_id.get(product[1], ""))
        self.supplier_combo.set(self.supplier_labels_by_id.get(product[2], ""))

        self.cost_price_entry.delete(0, tk.END)
        self.cost_price_entry.insert(0, product[6])

        self.selling_price_entry.delete(0, tk.END)
        self.selling_price_entry.insert(0, product[7])

        self.quantity_entry.delete(0, tk.END)
        self.quantity_entry.insert(0, product[8])

        self.reorder_level_entry.delete(0, tk.END)
        self.reorder_level_entry.insert(0, product[9])

        self.inventory_unit_combo.set(
            next(
                (
                    label for label, unit_id in self.unit_options.items()
                    if unit_id == product[10]
                ),
                "",
            )
        )

        self.description_entry.delete(0, tk.END)
        self.description_entry.insert(0, product[5])

    def edit_product(self):
        """Update the selected product."""
        selected = self.tree.selection()

        if not selected:
            messagebox.showwarning(
                "No Selection",
                "Please select a product to edit.",
            )
            return

        values = self.tree.item(selected[0], "values")
        product_id = int(values[0])

        try:
            sku = self.sku_entry.get().strip()
            name = self.name_entry.get().strip()
            category_id = self.category_options.get(self.category_combo.get().strip())
            supplier_id = self.supplier_options.get(self.supplier_combo.get().strip())
            if category_id is None:
                raise ValueError("Please select a category.")
            if supplier_id is None:
                raise ValueError("Please select a supplier.")
            cost_price = float(self.cost_price_entry.get().strip())
            selling_price = float(self.selling_price_entry.get().strip())
            quantity = self.quantity_entry.get().strip()
            reorder_level = self.reorder_level_entry.get().strip()
            inventory_unit_id = self._selected_inventory_unit_id()
            description = self.description_entry.get().strip()

            self.service.update_product(
                product_id=product_id,
                category_id=category_id,
                supplier_id=supplier_id,
                sku=sku,
                name=name,
                description=description,
                cost_price=cost_price,
                selling_price=selling_price,
                quantity=quantity,
                reorder_level=reorder_level,
                inventory_unit_id=inventory_unit_id,
            )

            self.refresh_products()
            self.clear_form()

            messagebox.showinfo(
                "Success",
                "Product updated successfully.",
            )

        except ValueError as error:
            messagebox.showerror(
                "Invalid Input",
                str(error),
            )

    def delete_product(self):
        """Delete the selected product."""
        selected = self.tree.selection()

        if not selected:
            messagebox.showwarning(
                "No Selection",
                "Please select a product to delete.",
            )
            return

        values = self.tree.item(selected[0], "values")
        product_id = int(values[0])
        product_name = values[2]

        confirm = messagebox.askyesno(
            "Delete Product",
            f"Are you sure you want to delete '{product_name}'?",
        )

        if not confirm:
            return

        try:
            self.service.delete_product(product_id)

            self.refresh_products()
            self.clear_form()

            messagebox.showinfo(
                "Success",
                "Product deleted successfully.",
            )

        except ValueError as error:
            messagebox.showerror(
                "Delete Failed",
                str(error),
            )

    def clear_form(self):
        """Clear all product form fields."""
        self.sku_entry.delete(0, tk.END)
        self.name_entry.delete(0, tk.END)
        self.category_combo.set("")
        self.supplier_combo.set("")
        self.cost_price_entry.delete(0, tk.END)
        self.selling_price_entry.delete(0, tk.END)
        self.quantity_entry.delete(0, tk.END)
        self.reorder_level_entry.delete(0, tk.END)
        self.inventory_unit_combo.set("")
        self.description_entry.delete(0, tk.END)
