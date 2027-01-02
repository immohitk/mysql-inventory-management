import copy
import tkinter as tk
from datetime import date
from decimal import Decimal
from tkinter import messagebox, ttk

from app.db.connection import DatabaseConnection
from app.db.purchase_repository import PurchaseRepository
from app.services.purchase_service import PurchaseService

from app.gui.theme import add_page_header, polish_combobox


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
        self.editing_item_index = None
        self.invoice_financials = {}
        self.invoice_review = None
        self.on_purchase_saved = on_purchase_saved

        self._build_ui()
        self._load_suppliers()
        self._load_purchase_history()

    def _build_ui(self):
        """Build the purchase form and item list."""

        add_page_header(
            self,
            "Purchases",
            "Build a purchase from a supplier's currently approved offers, then review its invoice before saving.",
        )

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
        polish_combobox(self.supplier_combo)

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
        polish_combobox(self.product_combo)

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

        ttk.Label(
            form,
            text="Invoice Line Amount (before separate discounts/taxes)",
        ).grid(
            row=5,
            column=0,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.invoice_line_amount_var = tk.StringVar()
        ttk.Entry(
            form,
            textvariable=self.invoice_line_amount_var,
            width=20,
        ).grid(
            row=5,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        button_frame = ttk.Frame(form)
        button_frame.grid(
            row=6,
            column=0,
            columnspan=2,
            pady=5,
        )

        self.add_item_button = ttk.Button(
            button_frame,
            text="Add Item",
            command=self.add_item,
        )
        self.add_item_button.pack(side="left", padx=5)

        self.cancel_item_edit_button = ttk.Button(
            button_frame,
            text="Cancel Edit",
            command=self.cancel_item_edit,
            state="disabled",
        )
        self.cancel_item_edit_button.pack(side="left", padx=5)

        ttk.Button(
            button_frame,
            text="Edit Selected Item",
            command=self.edit_selected_item,
        ).pack(side="left", padx=5)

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
            text="Invoice Adjustments...",
            command=self.edit_invoice_adjustments,
        ).pack(side="left", padx=5)

        ttk.Button(
            button_frame,
            text="Reset Purchase",
            command=self.reset_purchase,
        ).pack(side="left", padx=5)

        columns = (
            "product_id",
            "product",
            "quantity",
            "unit_cost",
            "invoice_amount",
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
            text="Offer Price / Package",
            anchor="center",
        )
        self.items_tree.heading(
            "invoice_amount",
            text="Invoice Line Amount",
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
            "invoice_amount",
            width=150,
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
            font=("Segoe UI Semibold", 12),
        )
        self.total_label.pack(anchor="e", padx=10, pady=2)
        self.review_label = ttk.Label(
            self,
            text="Merchandise, discounts, taxes and charges will appear here.",
            justify="right",
        )
        self.review_label.pack(anchor="e", padx=10, pady=(0, 4))

        ttk.Button(
            self,
            text="Save Purchase",
            command=self.save_purchase,
            style="Primary.TButton",
        ).pack(pady=5)

        history_title = ttk.Label(
            self,
            text="Purchase History",
            font=("Segoe UI Semibold", 12),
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
            f"{supplier_id} — {name}"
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
        if hasattr(self, "invoice_line_amount_var"):
            self.invoice_line_amount_var.set("")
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
                f"Offer #{offer_id} · Product #{product_id} · "
                f"{product_name} [{sku}] · Package #{package_specification_id} "
                f"— {package_name} | ₹{Decimal(str(purchase_price)):.2f} / package "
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
            font=("Segoe UI Semibold", 14),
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
        initial_quantity=None,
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
            font=("Segoe UI Semibold", 12),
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
        quantity_var = tk.StringVar(
            value="" if initial_quantity is None else str(initial_quantity)
        )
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
            dialog_args = (
                offer[2],
                offer[3],
                offer[12],
                offer[4],
                Decimal(str(offer[5])),
            )
            editing_index = getattr(self, "editing_item_index", None)
            if editing_index is None:
                quantity = self._show_package_quantity_dialog(*dialog_args)
            else:
                quantity = self._show_package_quantity_dialog(
                    *dialog_args,
                    initial_quantity=self.items[editing_index]["quantity"],
                )
            if quantity is not None:
                self.quantity_var.set(str(quantity))
        except (ValueError, TypeError) as error:
            messagebox.showerror("Package Definition Error", str(error))
        except Exception as error:
            messagebox.showerror("Package Definition Error", str(error))

    def add_item(self):
        """Add a new purchase line or update the line currently being edited."""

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

            raw_invoice_amount = self.invoice_line_amount_var.get().strip()
            if not raw_invoice_amount:
                raise ValueError(
                    "Enter the invoice line amount exactly as recorded on the supplier invoice."
                )
            try:
                invoice_line_amount = Decimal(raw_invoice_amount)
            except Exception:
                raise ValueError(
                    "Invoice line amount must be a valid decimal amount."
                ) from None
            if not invoice_line_amount.is_finite() or invoice_line_amount < 0:
                raise ValueError(
                    "Invoice line amount must be finite and non-negative."
                )
            if invoice_line_amount.as_tuple().exponent < -2:
                raise ValueError(
                    "Invoice line amount supports at most two decimal places."
                )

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
                "invoice_line_amount": invoice_line_amount,
            }

            editing_index = getattr(self, "editing_item_index", None)
            row_ids = self.items_tree.get_children() if editing_index is not None else ()
            if editing_index is not None and editing_index >= len(row_ids):
                raise ValueError(
                    "The selected purchase row is no longer available."
                )

            candidate_items = list(self.items)
            candidate_financials = copy.deepcopy(self.invoice_financials)
            if editing_index is None:
                candidate_items.append(item)
                if "lines" in candidate_financials:
                    candidate_financials["lines"].append({})
            else:
                if not 0 <= editing_index < len(candidate_items):
                    raise ValueError(
                        "The purchase line being edited is no longer available."
                    )
                candidate_items[editing_index] = item

            candidate_financials.pop("supplied_invoice_total", None)
            prepared_review = self.service.prepare_invoice_review(
                candidate_items,
                invoice_financials=candidate_financials,
            )

            # Validate the candidate invoice before changing the unsaved draft.
            # A rejected edit therefore leaves both the line and its adjustments
            # exactly as they were before the user attempted the update.
            self.items = candidate_items
            self.invoice_financials = candidate_financials

            # A purchase belongs to one supplier.
            # Lock the supplier after the first item is added
            # so items cannot be saved under different suppliers
            # within the same purchase.
            self.supplier_combo.configure(
                state="disabled"
            )

            row_values = (
                product_id,
                f"{sku} - {name} ({package_name})",
                quantity,
                f"₹{unit_cost:.2f}",
                f"₹{invoice_line_amount:.2f}",
            )
            if editing_index is None:
                self.items_tree.insert("", "end", values=row_values)
            else:
                self.items_tree.item(row_ids[editing_index], values=row_values)

            self._refresh_invoice_review(prepared_review=prepared_review)
            self.cancel_item_edit()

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

    def edit_selected_item(self):
        """Load one unsaved purchase line into the editor."""
        selected_items = self.items_tree.selection()
        if not selected_items:
            messagebox.showwarning(
                "No Item Selected",
                "Please select an item to edit.",
            )
            return

        selected_item = selected_items[0]
        selected_index = self.items_tree.index(selected_item)
        if not 0 <= selected_index < len(self.items):
            messagebox.showerror(
                "Purchase Line Error",
                "The selected purchase line is no longer available.",
            )
            return

        item = self.items[selected_index]
        offer_index = next(
            (
                index
                for index, offer in enumerate(self.offers)
                if offer[0] == item["supplier_offer_id"]
            ),
            None,
        )
        if offer_index is None:
            messagebox.showerror(
                "Supplier Offer Unavailable",
                "The line's supplier offer is not in the currently loaded approved-offer list. "
                "The unsaved line has been preserved.",
            )
            return

        self.editing_item_index = selected_index
        self.product_combo.current(offer_index)
        self.unit_cost_var.set(f"{Decimal(str(item['unit_cost'])):.2f}")
        self.quantity_var.set(str(item["quantity"]))
        self.invoice_line_amount_var.set(
            f"{Decimal(str(item['invoice_line_amount'])):.2f}"
        )
        self.add_item_button.configure(text="Update Item")
        self.cancel_item_edit_button.configure(state="normal")

    def cancel_item_edit(self):
        """Leave edit mode without changing the saved-in-draft line."""
        self.editing_item_index = None
        if hasattr(self, "add_item_button"):
            self.add_item_button.configure(text="Add Item")
        if hasattr(self, "cancel_item_edit_button"):
            self.cancel_item_edit_button.configure(state="disabled")
        if hasattr(self, "product_combo"):
            self.product_combo.set("Select Offer")
        if hasattr(self, "quantity_var"):
            self.quantity_var.set("")
        if hasattr(self, "unit_cost_var"):
            self.unit_cost_var.set("")
        if hasattr(self, "invoice_line_amount_var"):
            self.invoice_line_amount_var.set("")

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

        editing_index = getattr(self, "editing_item_index", None)
        if editing_index == selected_index:
            self.cancel_item_edit()
        elif (
            editing_index is not None
            and editing_index > selected_index
        ):
            self.editing_item_index -= 1

        del self.items[selected_index]
        if "lines" in self.invoice_financials and selected_index < len(self.invoice_financials["lines"]):
            del self.invoice_financials["lines"][selected_index]
        self.invoice_financials.pop("supplied_invoice_total", None)
        self.items_tree.delete(selected_item)

        self._refresh_invoice_review()

        # If no items remain, allow a different supplier to be selected.
        if not self.items:
            self.supplier_combo.configure(
                state="readonly"
            )

    def _refresh_invoice_review(self, prepared_review=None):
        """Recalculate and display the current invoice breakdown."""
        if not self.items:
            self.invoice_review = None
            self.total_label.config(text="Total: ₹0.00")
            self.review_label.config(
                text="Merchandise, discounts, taxes and charges will appear here."
            )
            return None

        review = prepared_review or self.service.prepare_invoice_review(
            self.items, invoice_financials=self.invoice_financials
        )
        summary = review["summary"]
        self.invoice_review = review
        self.total_label.config(text=f"Invoice Total: ₹{summary['invoice_total']:.2f}")
        self.review_label.config(
            text=(
                f"Merchandise: ₹{summary['merchandise_subtotal']:.2f}  |  "
                f"Discounts: ₹{summary['total_discounts']:.2f}  |  "
                f"Taxes: ₹{summary['total_taxes']:.2f}  |  "
                f"Charges: ₹{summary['total_charges']:.2f}  |  "
                f"Net merchandise: ₹{summary['net_merchandise']:.2f}"
            )
        )
        return review

    def edit_invoice_adjustments(self):
        """Edit explicit header discounts, taxes and charges for this invoice."""
        if not self.items:
            messagebox.showwarning(
                "No Purchase Items",
                "Add at least one purchase item before entering invoice adjustments.",
            )
            return

        popup = tk.Toplevel(self)
        popup.title("Invoice Adjustments")
        popup.transient(self.winfo_toplevel())
        popup.grab_set()
        popup.geometry("760x520")

        working = copy.deepcopy({
            "lines": self.invoice_financials.get("lines", []),
            "header_discounts": self.invoice_financials.get("header_discounts", []),
            "header_taxes": self.invoice_financials.get("header_taxes", []),
            "header_charges": self.invoice_financials.get("header_charges", []),
        })
        while len(working["lines"]) < len(self.items):
            working["lines"].append({})
        if len(working["lines"]) > len(self.items):
            working["lines"] = working["lines"][:len(self.items)]
        form = ttk.LabelFrame(popup, text="Add header component")
        form.pack(fill="x", padx=12, pady=10)
        component_var = tk.StringVar(value="Discount")
        scope_var = tk.StringVar(value="Header")
        line_var = tk.StringVar()
        name_var = tk.StringVar()
        code_var = tk.StringVar()
        method_var = tk.StringVar(value="fixed")
        value_var = tk.StringVar()
        basis_var = tk.StringVar()
        charge_type_var = tk.StringVar(value="freight")

        line_labels = [
            f"Line {index + 1} — Product {item.get('product_id', '—')}"
            for index, item in enumerate(self.items)
        ]
        line_var.set(line_labels[0])
        fields = (
            ("Component", ttk.Combobox(form, textvariable=component_var,
                values=("Discount", "Tax", "Charge"), state="readonly", width=13)),
            ("Scope", ttk.Combobox(form, textvariable=scope_var,
                values=("Header", "Selected line"), state="readonly", width=13)),
            ("Purchase line", ttk.Combobox(form, textvariable=line_var,
                values=line_labels, state="readonly", width=22)),
            ("Name", ttk.Entry(form, textvariable=name_var, width=20)),
            ("Code", ttk.Entry(form, textvariable=code_var, width=14)),
            ("Method", ttk.Combobox(form, textvariable=method_var,
                values=("fixed", "percentage"), state="readonly", width=13)),
            ("Value / Amount", ttk.Entry(form, textvariable=value_var, width=14)),
            ("Taxable basis", ttk.Entry(form, textvariable=basis_var, width=14)),
            ("Charge category", ttk.Combobox(form, textvariable=charge_type_var,
                values=("freight", "handling", "other"), state="readonly", width=13)),
        )
        for index, (label_text, widget) in enumerate(fields):
            row, column = divmod(index, 4)
            ttk.Label(form, text=label_text).grid(row=row * 2, column=column, padx=5, pady=(5, 1), sticky="w")
            widget.grid(row=row * 2 + 1, column=column, padx=5, pady=(0, 5), sticky="ew")

        tree = ttk.Treeview(
            form, columns=("kind", "name", "method", "value", "basis"),
            show="headings", height=6,
        )
        for column, heading, width in (
            ("kind", "Type", 85), ("name", "Name", 170),
            ("method", "Method", 100), ("value", "Value", 100),
            ("basis", "Taxable basis / category", 180),
        ):
            tree.heading(column, text=heading)
            tree.column(column, width=width, anchor="w")
        tree.grid(row=7, column=0, columnspan=4, padx=5, pady=8, sticky="ew")
        refs = []

        def render():
            tree.delete(*tree.get_children())
            refs.clear()
            component_keys = (("discounts", "Discount"), ("taxes", "Tax"), ("charges", "Charge"))
            for line_index, line_details in enumerate(working["lines"]):
                for key, kind in component_keys:
                    for component in line_details.get(key, []):
                        refs.append((line_details.setdefault(key, []), component))
                        if key == "charges":
                            method, value, basis = "fixed", component["amount"], component["type"]
                        else:
                            method = component.get("type", component.get("tax_type", ""))
                            value, basis = component.get("value", ""), component.get("taxable_basis", "—")
                        tree.insert("", "end", values=(f"Line {line_index + 1} {kind}", component["name"], method, str(value), str(basis or "—")))
            for key, kind in (("header_discounts", "Header discount"), ("header_taxes", "Header tax"), ("header_charges", "Header charge")):
                for component in working[key]:
                    refs.append((working[key], component))
                    if key == "header_charges":
                        method, value, basis = "fixed", component["amount"], component["type"]
                    else:
                        method = component.get("type", component.get("tax_type", ""))
                        value, basis = component.get("value", ""), component.get("taxable_basis", "—")
                    tree.insert("", "end", values=(kind, component["name"], method, str(value), str(basis or "—")))

        def add_component():
            try:
                kind = component_var.get()
                name = name_var.get().strip()
                code = code_var.get().strip() or None
                raw_value = value_var.get().strip()
                if not name or not raw_value:
                    raise ValueError("Enter a component name and value.")
                value = Decimal(raw_value)
                if not value.is_finite() or value < 0:
                    raise ValueError("Component value must be finite and non-negative.")
                method = method_var.get()
                if kind == "Discount":
                    if method == "fixed" and value.as_tuple().exponent < -2:
                        raise ValueError("Fixed discount supports at most two decimal places.")
                    if method == "percentage" and value > 100:
                        raise ValueError("Discount rate cannot exceed 100 percent.")
                    component = {"name": name, "code": code, "type": method, "value": value}
                    target = (
                        working["lines"][line_labels.index(line_var.get())].setdefault("discounts", [])
                        if scope_var.get() == "Selected line" else working["header_discounts"]
                    )
                    target.append(component)
                elif kind == "Tax":
                    component = {"name": name, "code": code, "tax_type": method, "value": value}
                    if method == "fixed" and value.as_tuple().exponent < -2:
                        raise ValueError("Fixed tax supports at most two decimal places.")
                    if method == "percentage":
                        raw_basis = basis_var.get().strip()
                        if not raw_basis:
                            raise ValueError("Percentage tax requires an explicit taxable basis.")
                        basis = Decimal(raw_basis)
                        if not basis.is_finite() or basis < 0 or basis.as_tuple().exponent < -2:
                            raise ValueError("Taxable basis must be non-negative with at most two decimal places.")
                        component["taxable_basis"] = basis
                    target = (
                        working["lines"][line_labels.index(line_var.get())].setdefault("taxes", [])
                        if scope_var.get() == "Selected line" else working["header_taxes"]
                    )
                    target.append(component)
                else:
                    if value.as_tuple().exponent < -2:
                        raise ValueError("Charge amounts support at most two decimal places.")
                    if method != "fixed":
                        raise ValueError("Charges are fixed amounts; choose the fixed method.")
                    component = {"name": name, "code": code, "type": charge_type_var.get(), "amount": value}
                    target = (
                        working["lines"][line_labels.index(line_var.get())].setdefault("charges", [])
                        if scope_var.get() == "Selected line" else working["header_charges"]
                    )
                    target.append(component)
                render()
                name_var.set("")
                code_var.set("")
                value_var.set("")
                basis_var.set("")
            except (ValueError, ArithmeticError) as error:
                messagebox.showerror("Invalid Invoice Component", str(error), parent=popup)

        def remove_component():
            selected = tree.selection()
            if selected:
                target, component = refs[tree.index(selected[0])]
                target.remove(component)
                render()

        ttk.Button(form, text="Add Component", command=add_component).grid(row=6, column=0, padx=5, pady=5, sticky="w")
        ttk.Button(form, text="Remove Selected", command=remove_component).grid(row=6, column=1, padx=5, pady=5, sticky="w")
        form.columnconfigure(3, weight=1)
        render()

        total_frame = ttk.Frame(popup)
        total_frame.pack(fill="x", padx=12, pady=5)
        supplied_total_var = tk.StringVar(value=str(self.invoice_financials.get("supplied_invoice_total", "")))
        ttk.Label(total_frame, text="Supplier invoice total (optional reconciliation)").pack(side="left")
        ttk.Entry(total_frame, textvariable=supplied_total_var, width=18).pack(side="left", padx=8)

        def apply_adjustments():
            try:
                candidate = {key: list(value) for key, value in working.items()}
                raw_total = supplied_total_var.get().strip()
                if raw_total:
                    candidate["supplied_invoice_total"] = Decimal(raw_total)
                review = self.service.prepare_invoice_review(self.items, candidate)
                self.invoice_financials = candidate
                self.invoice_review = review
                self._refresh_invoice_review()
                popup.destroy()
            except (ValueError, TypeError, ArithmeticError) as error:
                messagebox.showerror("Invoice Review Error", str(error), parent=popup)

        actions = ttk.Frame(popup)
        actions.pack(fill="x", padx=12, pady=10)
        ttk.Button(actions, text="Cancel", command=popup.destroy).pack(side="right", padx=(5, 0))
        ttk.Button(actions, text="Apply and Review", command=apply_adjustments).pack(side="right")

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
            if getattr(self, "editing_item_index", None) is not None:
                raise ValueError(
                    "Finish updating or cancel the selected item before saving the purchase."
                )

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
                invoice_financials=(self.invoice_financials or None),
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

        if getattr(self, "editing_item_index", None) is not None:
            self.cancel_item_edit()
        self.items.clear()
        self.invoice_financials = {}
        self.invoice_review = None

        self.items_tree.delete(
            *self.items_tree.get_children()
        )

        self.total_label.config(text="Total: ₹0.00")
        if hasattr(self, "review_label"):
            self.review_label.config(
                text="Merchandise, discounts, taxes and charges will appear here."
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
