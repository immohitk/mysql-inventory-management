import tkinter as tk
from datetime import date
from decimal import Decimal
from tkinter import messagebox, ttk

from app.db.connection import DatabaseConnection
from app.db.purchase_repository import PurchaseRepository
from app.services.purchase_service import PurchaseService


class PurchaseFrame(ttk.Frame):
    """GUI for creating purchases and updating stock."""

    def __init__(self, parent, on_purchase_saved=None):
        super().__init__(parent)

        self.service = PurchaseService()
        self.lookup_db = DatabaseConnection()
        self.history_repository = PurchaseRepository(
            self.lookup_db
        )

        self.suppliers = []
        self.offers = []
        self.items = []
        self.on_purchase_saved = on_purchase_saved

        self._build_ui()
        self._load_suppliers()
        self._load_purchase_history()

    def _build_ui(self):
        """Build the purchase form and item list."""

        title = ttk.Label(
            self,
            text="Purchases",
            font=("Arial", 16, "bold"),
        )
        title.pack(pady=10)

        form = ttk.Frame(self)
        form.pack(
            fill="x",
            padx=10,
            pady=5,
        )

        ttk.Label(
            form,
            text="Supplier",
        ).grid(
            row=0,
            column=0,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.supplier_var = tk.StringVar(
            value="Select Supplier"
        )

        self.supplier_combo = ttk.Combobox(
            form,
            textvariable=self.supplier_var,
            state="readonly",
            width=40,
        )
        self.supplier_combo.grid(
            row=0,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.supplier_combo.bind(
            "<<ComboboxSelected>>",
            self._on_supplier_selected,
        )

        ttk.Label(
            form,
            text="Supplier Offer",
        ).grid(
            row=1,
            column=0,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.product_var = tk.StringVar(
            value="Select Offer"
        )

        self.product_combo = ttk.Combobox(
            form,
            textvariable=self.product_var,
            state="readonly",
            width=40,
        )
        self.product_combo.grid(
            row=1,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.product_combo.bind(
            "<<ComboboxSelected>>",
            self._on_product_selected,
        )

        self.offer_status_label = ttk.Label(
            form,
            text="Select a supplier to view eligible offers.",
        )
        self.offer_status_label.grid(
            row=2,
            column=0,
            columnspan=2,
            padx=5,
            pady=(0, 5),
            sticky="w",
        )

        ttk.Label(
            form,
            text="Package Quantity",
        ).grid(
            row=3,
            column=0,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.quantity_var = tk.StringVar()

        quantity_frame = ttk.Frame(form)
        quantity_frame.grid(
            row=3,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        ttk.Entry(
            quantity_frame,
            textvariable=self.quantity_var,
            width=12,
            state="readonly",
        ).pack(side="left", padx=(0, 6))

        ttk.Button(
            quantity_frame,
            text="Review Package...",
            command=self.review_package_quantity,
        ).pack(side="left")

        ttk.Label(
            form,
            text="Offer Price / Package",
        ).grid(
            row=4,
            column=0,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.unit_cost_var = tk.StringVar()

        ttk.Entry(
            form,
            textvariable=self.unit_cost_var,
            width=20,
            state="readonly",
        ).grid(
            row=4,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        button_frame = ttk.Frame(form)
        button_frame.grid(
            row=5,
            column=0,
            columnspan=2,
            pady=5,
        )

        ttk.Button(
            button_frame,
            text="Add Item",
            command=self.add_item,
        ).pack(
            side="left",
            padx=5,
        )

        ttk.Button(
            button_frame,
            text="Delete Selected Item",
            command=self.delete_selected_item,
        ).pack(
            side="left",
            padx=5,
        )

        ttk.Button(
            button_frame,
            text="Reset Purchase",
            command=self.reset_purchase,
        ).pack(
            side="left",
            padx=5,
        )

        columns = (
            "product_id",
            "product",
            "quantity",
            "unit_cost",
            "subtotal",
        )

        items_frame = ttk.Frame(self)
        items_frame.pack(
            fill="both",
            expand=False,
            padx=10,
            pady=5,
        )

        self.items_tree = ttk.Treeview(
            items_frame,
            columns=columns,
            show="headings",
            height=4,
        )

        items_scrollbar = ttk.Scrollbar(
            items_frame,
            orient="vertical",
            command=self.items_tree.yview,
        )

        self.items_tree.configure(
            yscrollcommand=items_scrollbar.set,
        )

        self.items_tree.heading(
            "product_id",
            text="Product ID",
            anchor="center",
        )
        self.items_tree.heading(
            "product",
            text="Product",
            anchor="center",
        )
        self.items_tree.heading(
            "quantity",
            text="Quantity",
            anchor="center",
        )
        self.items_tree.heading(
            "unit_cost",
            text="Unit Cost",
            anchor="center",
        )
        self.items_tree.heading(
            "subtotal",
            text="Subtotal",
            anchor="center",
        )

        self.items_tree.column(
            "product_id",
            width=90,
            anchor="center",
        )
        self.items_tree.column(
            "product",
            width=250,
            anchor="center",
        )
        self.items_tree.column(
            "quantity",
            width=100,
            anchor="center",
        )
        self.items_tree.column(
            "unit_cost",
            width=120,
            anchor="center",
        )
        self.items_tree.column(
            "subtotal",
            width=120,
            anchor="center",
        )

        self.items_tree.pack(
            side="left",
            fill="both",
            expand=True,
        )

        items_scrollbar.pack(
            side="right",
            fill="y",
        )

        self.total_label = ttk.Label(
            self,
            text="Total: ₹0.00",
            font=("Arial", 12, "bold"),
        )
        self.total_label.pack(
            anchor="e",
            padx=10,
            pady=2,
        )

        ttk.Button(
            self,
            text="Save Purchase",
            command=self.save_purchase,
        ).pack(pady=5)

        history_title = ttk.Label(
            self,
            text="Purchase History",
            font=("Arial", 12, "bold"),
        )
        history_title.pack(
            anchor="w",
            padx=10,
            pady=(5, 3),
        )

        history_columns = (
            "purchase_id",
            "purchase_date",
            "supplier",
            "total_amount",
            "status",
        )

        history_frame = ttk.Frame(self)
        history_frame.pack(
            fill="both",
            expand=False,
            padx=10,
            pady=(0, 5),
        )

        self.history_tree = ttk.Treeview(
            history_frame,
            columns=history_columns,
            show="headings",
            height=5,
        )

        history_scrollbar = ttk.Scrollbar(
            history_frame,
            orient="vertical",
            command=self.history_tree.yview,
        )

        self.history_tree.configure(
            yscrollcommand=history_scrollbar.set,
        )

        self.history_tree.heading(
            "purchase_id",
            text="ID",
            anchor="center",
        )
        self.history_tree.heading(
            "purchase_date",
            text="Date",
            anchor="center",
        )
        self.history_tree.heading(
            "supplier",
            text="Supplier",
            anchor="center",
        )
        self.history_tree.heading(
            "total_amount",
            text="Total Amount",
            anchor="center",
        )
        self.history_tree.heading(
            "status",
            text="Status",
            anchor="center",
        )

        self.history_tree.column(
            "purchase_id",
            width=70,
            anchor="center",
        )
        self.history_tree.column(
            "purchase_date",
            width=160,
            anchor="center",
        )
        self.history_tree.column(
            "supplier",
            width=220,
            anchor="center",
        )
        self.history_tree.column(
            "total_amount",
            width=140,
            anchor="center",
        )
        self.history_tree.column(
            "status",
            width=120,
            anchor="center",
        )

        self.history_tree.pack(
            side="left",
            fill="both",
            expand=True,
        )

        history_scrollbar.pack(
            side="right",
            fill="y",
        )

        self.history_tree.bind(
            "<Double-1>",
            self._on_purchase_selected,
        )

    def _load_suppliers(self):
        """Load suppliers into the supplier dropdown."""

        query = """
            SELECT
                id,
                name
            FROM suppliers
            ORDER BY id
        """

        cursor = self.lookup_db.execute(query)
        self.suppliers = cursor.fetchall()
        cursor.close()

        supplier_values = [
            f"{supplier_id} - {name}"
            for supplier_id, name in self.suppliers
        ]

        self.supplier_combo["values"] = supplier_values
        self.supplier_var.set("Select Supplier")

    def _on_supplier_selected(self, event=None):
        """Load only eligible offers for the selected supplier."""
        try:
            supplier_id = self._get_selected_supplier_id()
        except ValueError:
            self._clear_supplier_offers()
            return

        self._load_supplier_offers(supplier_id)

    def _clear_supplier_offers(self):
        """Clear offer choices when no supplier is selected."""
        self.offers = []
        self.product_combo["values"] = []
        self.product_combo.set("Select Offer")
        self.quantity_var.set("")
        self.unit_cost_var.set("")
        if hasattr(self, "offer_status_label"):
            self.offer_status_label.config(
                text="Select a supplier to view eligible offers."
            )

    def _load_supplier_offers(self, supplier_id):
        """Load active offers approved for their current terms."""
        try:
            self.offers = (
                self.service.supplier_offers
                .get_approved_active_offers_by_supplier(supplier_id)
            )
        except Exception as error:
            self._clear_supplier_offers()
            self.offer_status_label.config(
                text="Unable to load supplier offers."
            )
            messagebox.showerror(
                "Supplier Offers Error",
                str(error),
            )
            return

        offer_values = [
            (
                f"{product_name} [{sku}] — {package_name} | "
                f"₹{Decimal(str(purchase_price)):.2f} / package "
                f"| MOQ {minimum_order_quantity}"
            )
            for (
                offer_id,
                offer_supplier_id,
                product_id,
                package_specification_id,
                minimum_order_quantity,
                purchase_price,
                is_active,
                created_at,
                updated_at,
                terms_version,
                sku,
                product_name,
                package_name,
            ) in self.offers
        ]

        self.product_combo["values"] = offer_values
        self.product_combo.set("Select Offer")
        self.quantity_var.set("")
        self.unit_cost_var.set("")

        if self.offers:
            self.offer_status_label.config(
                text=(
                    f"{len(self.offers)} active offer(s) with current "
                    "approval. Price basis: package specification."
                )
            )
        else:
            self.offer_status_label.config(
                text="No active offers with a current approved review."
            )

    def _load_purchase_history(self):
        """Load purchase history into the history table."""

        for item in self.history_tree.get_children():
            self.history_tree.delete(item)

        # The history repository uses a persistent connection.
        # Roll back any previous read transaction so the next SELECT
        # sees purchases committed by the PurchaseService connection.
        self.history_repository.db.rollback()

        purchases = self.history_repository.get_purchase_history()

        for purchase in purchases:
            (
                purchase_id,
                purchase_date,
                supplier_id,
                supplier_name,
                total_amount,
                status,
            ) = purchase

            self.history_tree.insert(
                "",
                "end",
                values=(
                    purchase_id,
                    purchase_date,
                    supplier_name,
                    f"₹{Decimal(str(total_amount)):.2f}",
                    status,
                ),
            )

    def _on_purchase_selected(self, event=None):
        """Open purchase details for the selected purchase."""

        selected_items = self.history_tree.selection()

        if not selected_items:
            return

        selected_item = selected_items[0]

        values = self.history_tree.item(
            selected_item,
            "values",
        )

        purchase_id = int(values[0])

        self._show_purchase_details(purchase_id)

    def _show_purchase_details(self, purchase_id):
        """Show selected purchase details in a popup."""

        purchase_items = self.history_repository.get_purchase_items(
            purchase_id
        )

        popup = tk.Toplevel(self)
        popup.title(
            f"Purchase Details - #{purchase_id}"
        )
        popup.geometry("850x350")
        popup.transient(
            self.winfo_toplevel()
        )
        popup.grab_set()

        title = ttk.Label(
            popup,
            text=f"Purchase Details - #{purchase_id}",
            font=("Arial", 14, "bold"),
        )
        title.pack(pady=10)

        columns = (
            "product_id",
            "sku",
            "product",
            "quantity",
            "unit_cost",
            "subtotal",
        )

        details_tree = ttk.Treeview(
            popup,
            columns=columns,
            show="headings",
            height=8,
        )

        details_tree.heading(
            "product_id",
            text="Product ID",
            anchor="center",
        )
        details_tree.heading(
            "sku",
            text="SKU",
            anchor="center",
        )
        details_tree.heading(
            "product",
            text="Product",
            anchor="center",
        )
        details_tree.heading(
            "quantity",
            text="Quantity",
            anchor="center",
        )
        details_tree.heading(
            "unit_cost",
            text="Unit Cost",
            anchor="center",
        )
        details_tree.heading(
            "subtotal",
            text="Subtotal",
            anchor="center",
        )

        details_tree.column(
            "product_id",
            width=90,
            anchor="center",
        )
        details_tree.column(
            "sku",
            width=120,
            anchor="center",
        )
        details_tree.column(
            "product",
            width=220,
            anchor="center",
        )
        details_tree.column(
            "quantity",
            width=100,
            anchor="center",
        )
        details_tree.column(
            "unit_cost",
            width=120,
            anchor="center",
        )
        details_tree.column(
            "subtotal",
            width=120,
            anchor="center",
        )

        details_tree.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=10,
        )

        for item in purchase_items:
            (
                item_id,
                purchase_id,
                product_id,
                sku,
                name,
                quantity,
                unit_cost,
                subtotal,
            ) = item

            details_tree.insert(
                "",
                "end",
                values=(
                    product_id,
                    sku,
                    name,
                    quantity,
                    f"₹{Decimal(str(unit_cost)):.2f}",
                    f"₹{Decimal(str(subtotal)):.2f}",
                ),
            )

        ttk.Button(
            popup,
            text="Close",
            command=popup.destroy,
        ).pack(pady=10)

    def _on_product_selected(self, event=None):
        """Show the selected approved offer price."""
        selected_index = self.product_combo.current()

        if selected_index < 0:
            return

        offer = self.offers[selected_index]
        purchase_price = offer[5]
        self.quantity_var.set("")
        self.unit_cost_var.set(
            f"{Decimal(str(purchase_price)):.2f}"
        )

    def _get_selected_supplier_id(self):
        """Return the selected supplier ID."""

        selected_index = self.supplier_combo.current()

        if selected_index < 0:
            raise ValueError(
                "Please select a supplier."
            )

        supplier_id = self.suppliers[selected_index][0]

        return supplier_id

    def _get_selected_offer(self):
        """Return the selected product information."""

        selected_index = self.product_combo.current()

        if selected_index < 0:
            raise ValueError(
                "Please select a supplier offer."
            )

        return self.offers[selected_index]

    @staticmethod
    def _format_package_content_node(node):
        """Format one saved package-content node without deriving conversions."""
        quantity = Decimal(str(node["quantity"]))
        quantity_text = format(quantity.normalize(), "f")

        if node.get("nested_package_name"):
            description = node["nested_package_name"]
            return f"{quantity_text} × {description}"

        if node.get("package_form_name"):
            description = node["package_form_name"]
            return f"{quantity_text} × {description}"

        unit_name = node.get("unit_name")
        if unit_name:
            return f"{quantity_text} {unit_name}"

        return f"{quantity_text} (unit/package form unspecified)"

    def _show_package_quantity_dialog(
        self,
        product_id,
        package_specification_id,
        package_name,
        minimum_order_quantity,
        unit_cost,
    ):
        """Review the saved package definition and confirm ordered packages."""
        snapshot = self.service.package_contents.get_package_snapshot_data(
            package_specification_id
        )
        if not isinstance(snapshot, dict):
            raise ValueError("The saved package definition is unavailable.")

        nodes = snapshot.get("content_nodes")
        if not isinstance(nodes, list):
            raise ValueError("The saved package definition is invalid.")

        prepared_nodes = []
        node_depths = {}
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                raise ValueError("The saved package definition contains an invalid node.")
            parent_index = node.get("parent_index")
            if parent_index is not None and (
                not isinstance(parent_index, int)
                or isinstance(parent_index, bool)
                or parent_index not in node_depths
            ):
                raise ValueError("The saved package definition has an invalid hierarchy.")
            depth = 0 if parent_index is None else node_depths[parent_index] + 1
            node_depths[index] = depth
            prepared_nodes.append(
                (parent_index, depth, self._format_package_content_node(node), node)
            )

        popup = tk.Toplevel(self)
        popup.title(f"Package Quantity - {package_name}")
        popup.geometry("620x560")
        popup.transient(self.winfo_toplevel())
        popup.grab_set()
        popup.resizable(True, True)

        ttk.Label(
            popup,
            text=(
                f"Package: {snapshot.get('package_name') or package_name}"
                + (
                    f" ({snapshot['package_form_name']})"
                    if snapshot.get("package_form_name") else ""
                )
            ),
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", padx=12, pady=(12, 4))
        ttk.Label(
            popup,
            text=(
                "Review the saved contents below. The quantity is the number "
                "of complete packages ordered; contents are not edited here."
            ),
            wraplength=580,
        ).pack(anchor="w", padx=12, pady=(0, 8))

        contents_frame = ttk.Frame(popup)
        contents_frame.pack(fill="both", expand=True, padx=12, pady=5)
        contents_tree = ttk.Treeview(
            contents_frame,
            columns=("content",),
            show="tree headings",
            height=12,
        )
        contents_tree.heading("#0", text="Package Structure")
        contents_tree.heading("content", text="Contents")
        contents_tree.column("#0", width=170, stretch=False)
        contents_tree.column("content", width=390, stretch=True)
        scrollbar = ttk.Scrollbar(
            contents_frame,
            orient="vertical",
            command=contents_tree.yview,
        )
        contents_tree.configure(yscrollcommand=scrollbar.set)
        contents_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        node_items = {}
        for index, (parent_index, depth, description, node) in enumerate(
            prepared_nodes
        ):
            parent_item = node_items.get(parent_index, "")
            sequence_number = node.get("sequence_number", index + 1)
            item_id = contents_tree.insert(
                parent_item,
                "end",
                text=f"Item {sequence_number}",
                values=(description,),
                open=True,
            )
            node_items[index] = item_id

        if not nodes:
            contents_tree.insert(
                "", "end", text="Package", values=("No contents defined",)
            )

        minimum_text = format(Decimal(str(minimum_order_quantity)).normalize(), "f")
        quantity_var = tk.StringVar()
        quantity_frame = ttk.Frame(popup)
        quantity_frame.pack(fill="x", padx=12, pady=(8, 4))
        ttk.Label(
            quantity_frame,
            text=f"Packages to order (minimum {minimum_text}):",
        ).pack(side="left")
        quantity_entry = ttk.Entry(
            quantity_frame, textvariable=quantity_var, width=12
        )
        quantity_entry.pack(side="left", padx=8)
        quantity_entry.focus_set()

        preview_frame = ttk.LabelFrame(popup, text="Calculated Preview")
        preview_frame.pack(fill="x", padx=12, pady=(4, 8))
        base_quantity_label = ttk.Label(
            preview_frame,
            text="Nominal base quantity (catalogue; unverified): enter package count",
            wraplength=570,
        )
        base_quantity_label.pack(anchor="w", padx=8, pady=(5, 2))
        price_basis_label = ttk.Label(
            preview_frame,
            text="Price basis: one complete package specification",
        )
        price_basis_label.pack(anchor="w", padx=8, pady=2)
        subtotal_label = ttk.Label(preview_frame, text="Offer subtotal: —")
        subtotal_label.pack(anchor="w", padx=8, pady=2)
        conversion_status_label = ttk.Label(
            preview_frame, text="Conversion: waiting for package count", wraplength=570
        )
        conversion_status_label.pack(anchor="w", padx=8, pady=(2, 5))

        def update_preview(*_args):
            raw_quantity = quantity_var.get().strip()
            if not raw_quantity:
                base_quantity_label.config(
                    text=(
                        "Nominal base quantity (catalogue; unverified): "
                        "enter package count"
                    )
                )
                subtotal_label.config(text="Offer subtotal: —")
                conversion_status_label.config(
                    text="Conversion: waiting for package count"
                )
                return

            try:
                package_count = int(raw_quantity)
            except (TypeError, ValueError):
                base_quantity_label.config(
                    text="Nominal base quantity (catalogue; unverified): unresolved"
                )
                subtotal_label.config(text="Offer subtotal: —")
                conversion_status_label.config(
                    text="Conversion: enter a positive whole package count"
                )
                return

            if package_count <= 0:
                base_quantity_label.config(
                    text="Nominal base quantity (catalogue; unverified): unresolved"
                )
                subtotal_label.config(text="Offer subtotal: —")
                conversion_status_label.config(
                    text="Conversion: package count must be greater than zero"
                )
                return

            try:
                preview = self.service.calculate_package_quantity_preview(
                    product_id=product_id,
                    package_specification_id=package_specification_id,
                    package_count=package_count,
                    unit_cost=unit_cost,
                    package_snapshot_data=snapshot,
                )
            except Exception as error:
                subtotal = self.service.calculate_item_subtotal(
                    package_count, unit_cost
                )
                base_quantity_label.config(
                    text="Nominal base quantity (catalogue; unverified): unresolved"
                )
                subtotal_label.config(text=f"Offer subtotal: ₹{subtotal:.2f}")
                conversion_status_label.config(
                    text=f"Conversion: preview unavailable — {error}"
                )
                return

            base_quantity = preview.get("base_quantity")
            if preview.get("conversion_status") == "RESOLVED":
                unit_label = preview.get("base_unit_code") or preview.get(
                    "base_unit_name"
                ) or "inventory units"
                base_quantity_label.config(
                    text=(
                        "Nominal base quantity (catalogue; unverified): "
                        f"{base_quantity} {unit_label}"
                    )
                )
                conversion_status_label.config(
                    text=(
                        "Conversion: resolved. Catalogue contents are not "
                        "verified for the actual delivery."
                    )
                )
            else:
                base_quantity_label.config(
                    text="Nominal base quantity (catalogue; unverified): unresolved"
                )
                conversion_status_label.config(
                    text=(
                        "Conversion: unresolved — "
                        + str(preview.get("unresolved_reason") or "verification required")
                    )
                )

            subtotal_label.config(
                text=f"Offer subtotal: ₹{preview['subtotal']:.2f}"
            )

        quantity_var.trace_add("write", update_preview)
        update_preview()

        result = {"quantity": None}

        def confirm_quantity():
            raw_quantity = quantity_var.get().strip()
            try:
                quantity = int(raw_quantity)
            except (TypeError, ValueError):
                messagebox.showerror(
                    "Invalid Package Quantity",
                    "Enter a positive whole number of packages.",
                    parent=popup,
                )
                return

            if quantity <= 0:
                messagebox.showerror(
                    "Invalid Package Quantity",
                    "Package quantity must be greater than zero.",
                    parent=popup,
                )
                return

            if Decimal(quantity) < Decimal(str(minimum_order_quantity)):
                messagebox.showerror(
                    "Below Minimum Order Quantity",
                    f"The supplier requires at least {minimum_text} packages.",
                    parent=popup,
                )
                return

            result["quantity"] = quantity
            popup.destroy()

        actions = ttk.Frame(popup)
        actions.pack(fill="x", padx=12, pady=12)
        ttk.Button(
            actions, text="Cancel", command=popup.destroy
        ).pack(side="right", padx=(6, 0))
        ttk.Button(
            actions, text="Confirm Quantity", command=confirm_quantity
        ).pack(side="right")
        popup.bind("<Return>", lambda _event: confirm_quantity())
        popup.wait_window()
        return result["quantity"]

    def review_package_quantity(self):
        """Open the package review dialog for the selected supplier offer."""
        try:
            offer = self._get_selected_offer()
            quantity = self._show_package_quantity_dialog(
                offer[2],
                offer[3],
                offer[12],
                offer[4],
                Decimal(str(offer[5])),
            )
            if quantity is not None:
                self.quantity_var.set(str(quantity))
        except (ValueError, TypeError) as error:
            messagebox.showerror("Package Definition Error", str(error))
        except Exception as error:
            messagebox.showerror("Package Definition Error", str(error))

    def add_item(self):
        """Add the selected product to the current purchase."""

        try:
            # A purchase must have a supplier before any item can be added.
            self._get_selected_supplier_id()

            (
                supplier_offer_id,
                offer_supplier_id,
                product_id,
                package_specification_id,
                minimum_order_quantity,
                purchase_price,
                is_active,
                created_at,
                updated_at,
                terms_version,
                sku,
                name,
                package_name,
            ) = self._get_selected_offer()

            raw_quantity = self.quantity_var.get().strip()
            if raw_quantity:
                try:
                    quantity = int(raw_quantity)
                except (TypeError, ValueError):
                    raise ValueError(
                        "Package quantity must be a positive whole number."
                    ) from None
            else:
                quantity = self._show_package_quantity_dialog(
                    product_id,
                    package_specification_id,
                    package_name,
                    minimum_order_quantity,
                    Decimal(str(purchase_price)),
                )
            if quantity is None:
                return
            if Decimal(quantity) < Decimal(str(minimum_order_quantity)):
                raise ValueError(
                    "Purchase quantity is below the supplier offer minimum order quantity."
                )
            self.quantity_var.set(str(quantity))
            unit_cost = Decimal(str(purchase_price))

            subtotal = self.service.calculate_item_subtotal(
                quantity,
                unit_cost,
            )

            item = {
                "product_id": product_id,
                "supplier_offer_id": supplier_offer_id,
                "package_specification_id": package_specification_id,
                "quantity": quantity,
                "unit_cost": unit_cost,
                "subtotal": subtotal,
            }

            self.items.append(item)

            # A purchase belongs to one supplier.
            # Lock the supplier after the first item is added
            # so items cannot be saved under different suppliers
            # within the same purchase.
            self.supplier_combo.configure(
                state="disabled"
            )

            self.items_tree.insert(
                "",
                "end",
                values=(
                    product_id,
                    f"{sku} - {name} ({package_name})",
                    quantity,
                    f"₹{unit_cost:.2f}",
                    f"₹{subtotal:.2f}",
                ),
            )

            total = self.service.calculate_total(
                self.items
            )

            self.total_label.config(
                text=f"Total: ₹{total:.2f}"
            )

            self.product_combo.set(
                "Select Product"
            )
            self.quantity_var.set("")
            self.unit_cost_var.set("")

        except (ValueError, TypeError) as error:
            messagebox.showerror(
                "Invalid Item",
                str(error),
            )
        except Exception as error:
            messagebox.showerror(
                "Package Definition Error",
                str(error),
            )

    def delete_selected_item(self):
        """Remove the selected item from the current purchase."""

        selected_items = self.items_tree.selection()

        if not selected_items:
            messagebox.showwarning(
                "No Item Selected",
                "Please select an item to delete.",
            )
            return

        selected_item = selected_items[0]
        selected_index = self.items_tree.index(
            selected_item
        )

        del self.items[selected_index]
        self.items_tree.delete(selected_item)

        if self.items:
            total = self.service.calculate_total(
                self.items
            )
        else:
            total = Decimal("0.00")

        self.total_label.config(
            text=f"Total: ₹{total:.2f}"
        )

        # If no items remain, allow a different supplier to be selected.
        if not self.items:
            self.supplier_combo.configure(
                state="readonly"
            )

    def reset_purchase(self):
        """Clear the entire current purchase form."""

        if self.items:
            confirm = messagebox.askyesno(
                "Reset Purchase",
                "Remove all items from the current purchase?",
            )

            if not confirm:
                return

        self._reset_form()

    def save_purchase(self):
        """Save the current purchase."""

        try:
            supplier_id = (
                self._get_selected_supplier_id()
            )

            if not self.items:
                raise ValueError(
                    "Purchase must contain at least one item."
                )

            purchase_id = self.service.save_purchase(
                supplier_id=supplier_id,
                purchase_date=date.today(),
                items=self.items,
            )

            messagebox.showinfo(
                "Purchase Saved",
                f"Purchase #{purchase_id} saved successfully.",
            )

            self._reset_form()
            self._load_purchase_history()

            if self.on_purchase_saved:
                self.on_purchase_saved()

        except (ValueError, TypeError) as error:
            messagebox.showerror(
                "Purchase Error",
                str(error),
            )

        except Exception as error:
            messagebox.showerror(
                "Database Error",
                str(error),
            )

    def _reset_form(self):
        """Reset the purchase form after a successful save."""

        self.items.clear()

        self.items_tree.delete(
            *self.items_tree.get_children()
        )

        self.total_label.config(
            text="Total: ₹0.00"
        )

        self.supplier_combo.configure(
            state="readonly"
        )
        self.supplier_combo.set(
            "Select Supplier"
        )
        self._clear_supplier_offers()

    def destroy(self):
        """Close database connections before destroying the frame."""

        self.service.close()
        self.lookup_db.close()

        super().destroy()
