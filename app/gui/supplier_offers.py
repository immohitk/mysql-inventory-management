"""Supplier offer maintenance and approval workflow screen."""

import tkinter as tk
from tkinter import messagebox, ttk

from app.db.connection import DatabaseConnection
from app.gui.theme import add_page_header
from app.services.product_service import ProductService
from app.services.supplier_offer_service import SupplierOfferService
from app.services.supplier_offer_review_service import SupplierOfferReviewService
from app.services.package_specification_service import PackageSpecificationService
from app.services.package_content_service import PackageContentService
from app.services.supplier_service import SupplierService
from database.supplier_offer_approval import SupplierOfferEvidence, SupplierOfferReview


class SupplierOfferFrame(ttk.Frame):
    """Create and maintain supplier offers and append review decisions."""

    def __init__(self, parent, on_offers_changed=None):
        super().__init__(parent, padding=15)
        self.on_offers_changed = on_offers_changed
        self.db = DatabaseConnection()
        self.offer_service = SupplierOfferService(self.db)
        self.review_service = SupplierOfferReviewService(self.db)
        self.supplier_service = SupplierService(self.db)
        self.product_service = ProductService(self.db)
        self.package_service = PackageSpecificationService(self.db)
        self.package_content_service = PackageContentService(self.db)
        self.supplier_rows = []
        self.product_rows = []
        self.package_rows = []
        self._build_ui()
        self.refresh_lookups()
        self.refresh_offers()

    def _build_ui(self):
        add_page_header(
            self, "Supplier Offers",
            "Maintain supplier-specific package prices and record evidence-backed approval decisions.",
        )
        form = ttk.LabelFrame(self, text="Offer terms", padding=10)
        form.pack(fill="x", pady=(0, 10))
        self.supplier_var = tk.StringVar()
        self.product_var = tk.StringVar()
        self.package_var = tk.StringVar()
        self.moq_var = tk.StringVar(value="1")
        self.price_var = tk.StringVar()
        self.active_var = tk.BooleanVar(value=True)
        fields = [
            ("Supplier", self.supplier_var, 0),
            ("Product", self.product_var, 1),
            ("Package specification", self.package_var, 2),
        ]
        for label, variable, col in fields:
            ttk.Label(form, text=label).grid(row=0, column=col * 2, padx=(4, 6), pady=4, sticky="w")
            combo = ttk.Combobox(form, textvariable=variable, state="readonly", width=27)
            combo.grid(row=0, column=col * 2 + 1, padx=(0, 10), pady=4, sticky="ew")
            setattr(self, ("supplier_combo", "product_combo", "package_combo")[col], combo)
        ttk.Label(form, text="Minimum order quantity").grid(row=1, column=0, padx=4, pady=4, sticky="w")
        ttk.Entry(form, textvariable=self.moq_var, width=16).grid(row=1, column=1, padx=(0, 10), sticky="w")
        ttk.Label(form, text="Purchase price (₹ / package)").grid(row=1, column=2, padx=4, pady=4, sticky="w")
        ttk.Entry(form, textvariable=self.price_var, width=16).grid(row=1, column=3, padx=(0, 10), sticky="w")
        ttk.Checkbutton(form, text="Active", variable=self.active_var).grid(row=1, column=4, sticky="w")
        actions = ttk.Frame(form)
        actions.grid(row=2, column=0, columnspan=6, sticky="w", pady=(8, 0))
        ttk.Button(actions, text="New package specification", command=self.create_package_specification).pack(side="left", padx=(0, 5))
        ttk.Button(actions, text="Add package content", command=self.add_package_content).pack(side="left", padx=5)
        ttk.Button(actions, text="Create offer", style="Primary.TButton", command=self.create_offer).pack(side="left", padx=5)
        ttk.Button(actions, text="Update selected", command=self.update_offer).pack(side="left", padx=5)
        ttk.Button(actions, text="Deactivate", command=self.deactivate_offer).pack(side="left", padx=5)
        ttk.Button(actions, text="Refresh", command=self.refresh_all).pack(side="left", padx=5)
        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        table = ttk.LabelFrame(self, text="Supplier offers", padding=8)
        table.pack(fill="both", expand=True, pady=(0, 10))
        columns = ("id", "supplier", "product", "package", "moq", "price", "active", "review")
        self.tree = ttk.Treeview(table, columns=columns, show="headings", height=7)
        headings = ("ID", "Supplier", "Product", "Package", "MOQ", "Price ₹", "Active", "Current review")
        widths = (55, 150, 180, 150, 85, 95, 65, 125)
        for col, heading, width in zip(columns, headings, widths):
            self.tree.heading(col, text=heading)
            self.tree.column(col, width=width, stretch=col in {"supplier", "product", "package"})
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_offer_selected)

        review = ttk.LabelFrame(self, text="Review evidence and decision", padding=10)
        review.pack(fill="x")
        self.package_evidence_var = tk.StringVar()
        self.price_evidence_var = tk.StringVar()
        self.moq_evidence_var = tk.StringVar()
        self.reviewer_var = tk.StringVar()
        self.notes_var = tk.StringVar()
        review_fields = [
            ("Package evidence", self.package_evidence_var),
            ("Price evidence", self.price_evidence_var),
            ("MOQ evidence", self.moq_evidence_var),
            ("Reviewer", self.reviewer_var),
            ("Notes / rejection reason", self.notes_var),
        ]
        for i, (label, variable) in enumerate(review_fields):
            col = i % 3
            row = i // 3
            ttk.Label(review, text=label).grid(row=row * 2, column=col * 2, padx=4, pady=(3, 1), sticky="w")
            ttk.Entry(review, textvariable=variable, width=34).grid(row=row * 2 + 1, column=col * 2, columnspan=2, padx=4, pady=(0, 4), sticky="ew")
        buttons = ttk.Frame(review)
        buttons.grid(row=4, column=0, columnspan=6, sticky="w", pady=(5, 0))
        ttk.Button(buttons, text="Approve", style="Primary.TButton", command=self.approve_offer).pack(side="left", padx=(0, 5))
        ttk.Button(buttons, text="Reject", style="Danger.TButton", command=self.reject_offer).pack(side="left", padx=5)
        ttk.Button(buttons, text="View review history", command=self.show_history).pack(side="left", padx=5)
        for col in (0, 2, 4):
            review.columnconfigure(col, weight=1)

    def refresh_lookups(self):
        self.supplier_rows = self.supplier_service.get_all_suppliers()
        self.product_rows = self.product_service.get_all_products()
        self.package_rows = self.package_service.get_all()
        self.supplier_combo["values"] = [f"{row[0]} — {row[1]}" for row in self.supplier_rows]
        self.product_combo["values"] = [f"{row[0]} — {row[3]} · {row[4]}" for row in self.product_rows]
        self.package_combo["values"] = [f"{row[0]} — {row[1]} ({row[3]})" for row in self.package_rows]

    @staticmethod
    def _selected_id(variable):
        value = variable.get().split(" — ", 1)[0].strip()
        if not value.isdecimal():
            raise ValueError("Select a supplier, product and package specification.")
        return int(value)

    def _form_values(self):
        return (
            self._selected_id(self.supplier_var),
            self._selected_id(self.product_var),
            self._selected_id(self.package_var),
            self.moq_var.get().strip(),
            self.price_var.get().strip(),
            bool(self.active_var.get()),
        )

    def create_package_specification(self):
        """Create a package form/specification and its first measured content."""
        window = tk.Toplevel(self)
        window.title("Create package specification")
        window.transient(self.winfo_toplevel())
        window.grab_set()
        window.resizable(False, False)
        form_name = tk.StringVar()
        spec_name = tk.StringVar()
        quantity = tk.StringVar(value="1")
        unit_rows = self.package_service.get_all_units()
        unit_var = tk.StringVar()
        ttk.Label(window, text="Package form (e.g. Bottle, Carton)").grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")
        ttk.Entry(window, textvariable=form_name, width=42).grid(row=1, column=0, padx=12, sticky="ew")
        ttk.Label(window, text="Specification name (e.g. 500 ml bottle)").grid(row=2, column=0, padx=12, pady=(8, 4), sticky="w")
        ttk.Entry(window, textvariable=spec_name, width=42).grid(row=3, column=0, padx=12, sticky="ew")
        ttk.Label(window, text="Content quantity").grid(row=4, column=0, padx=12, pady=(8, 4), sticky="w")
        ttk.Entry(window, textvariable=quantity, width=18).grid(row=5, column=0, padx=12, sticky="w")
        ttk.Label(window, text="Content unit").grid(row=6, column=0, padx=12, pady=(8, 4), sticky="w")
        unit_combo = ttk.Combobox(window, textvariable=unit_var, state="readonly", width=38)
        unit_combo["values"] = [f"{row[0]} — {row[1]} ({row[2]})" for row in unit_rows]
        unit_combo.grid(row=7, column=0, padx=12, sticky="ew")
        ttk.Label(window, text="This records the measured contents of one package; it does not infer conversions from the package label.", wraplength=360).grid(row=8, column=0, padx=12, pady=8, sticky="w")

        def save():
            try:
                unit_text = unit_var.get().split(" — ", 1)[0]
                if not unit_text.isdecimal():
                    raise ValueError("Select a content unit.")
                spec_id = self.package_service.create(form_name.get(), spec_name.get())
                try:
                    self.package_content_service.add_content(spec_id, quantity.get(), int(unit_text))
                except Exception:
                    self.package_service.delete_empty_specification(spec_id)
                    raise
                self.refresh_lookups()
                self.package_var.set(self._lookup_label(self.package_rows, spec_id, lambda row: f"{row[1]} ({row[3]})"))
                window.destroy()
                messagebox.showinfo("Package specification", "Package specification and measured contents created.", parent=self)
            except Exception as error:
                messagebox.showerror("Unable to create package specification", str(error), parent=window)

        ttk.Button(window, text="Create package", style="Primary.TButton", command=save).grid(row=9, column=0, padx=12, pady=(4, 12), sticky="e")

    def add_package_content(self):
        """Append another measured content component to an existing package."""
        window = tk.Toplevel(self)
        window.title("Add package content")
        window.transient(self.winfo_toplevel())
        window.grab_set()
        specification_var = tk.StringVar(value=self.package_var.get())
        quantity_var = tk.StringVar(value="1")
        unit_var = tk.StringVar()
        unit_rows = self.package_service.get_all_units()
        ttk.Label(window, text="Package specification").grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")
        specification_combo = ttk.Combobox(window, textvariable=specification_var, state="readonly", width=42)
        specification_combo["values"] = [f"{row[0]} — {row[1]} ({row[3]})" for row in self.package_rows]
        specification_combo.grid(row=1, column=0, padx=12, sticky="ew")
        ttk.Label(window, text="Content quantity").grid(row=2, column=0, padx=12, pady=(8, 4), sticky="w")
        ttk.Entry(window, textvariable=quantity_var, width=18).grid(row=3, column=0, padx=12, sticky="w")
        ttk.Label(window, text="Content unit").grid(row=4, column=0, padx=12, pady=(8, 4), sticky="w")
        unit_combo = ttk.Combobox(window, textvariable=unit_var, state="readonly", width=38)
        unit_combo["values"] = [f"{row[0]} — {row[1]} ({row[2]})" for row in unit_rows]
        unit_combo.grid(row=5, column=0, padx=12, sticky="ew")

        def save():
            try:
                spec_text = specification_var.get().split(" — ", 1)[0]
                unit_text = unit_var.get().split(" — ", 1)[0]
                if not spec_text.isdecimal() or not unit_text.isdecimal():
                    raise ValueError("Select a package specification and content unit.")
                self.package_content_service.add_content(int(spec_text), quantity_var.get(), int(unit_text))
                window.destroy()
                messagebox.showinfo("Package contents", "Measured package content added.", parent=self)
            except Exception as error:
                messagebox.showerror("Unable to add package content", str(error), parent=window)

        ttk.Button(window, text="Add content", style="Primary.TButton", command=save).grid(row=6, column=0, padx=12, pady=12, sticky="e")

    def create_offer(self):
        try:
            supplier_id, product_id, package_id, moq, price, active = self._form_values()
            offer_id = self.offer_service.create_offer(supplier_id, product_id, package_id, moq, price, active)
            self.refresh_all()
            messagebox.showinfo("Supplier offer", f"Offer #{offer_id} created. It must be reviewed before it can be used in a purchase.", parent=self)
        except Exception as error:
            messagebox.showerror("Unable to create offer", str(error), parent=self)

    def _selected_offer_id(self):
        selected = self.tree.selection()
        if not selected:
            raise ValueError("Select a supplier offer first.")
        return int(self.tree.item(selected[0], "values")[0])

    def update_offer(self):
        try:
            offer_id = self._selected_offer_id()
            supplier_id, product_id, package_id, moq, price, active = self._form_values()
            self.offer_service.update_offer(offer_id, supplier_id, product_id, package_id, moq, price, active)
            self.refresh_all()
            messagebox.showinfo("Supplier offer", "Offer updated. Any material terms change requires a new approval.", parent=self)
        except Exception as error:
            messagebox.showerror("Unable to update offer", str(error), parent=self)

    def deactivate_offer(self):
        try:
            self.offer_service.deactivate_offer(self._selected_offer_id())
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Unable to deactivate offer", str(error), parent=self)

    def on_offer_selected(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        offer_id = int(self.tree.item(selected[0], "values")[0])
        offer = self.offer_service.get_offer(offer_id)
        if offer is None:
            return
        self.supplier_var.set(self._lookup_label(self.supplier_rows, offer[1], lambda r: r[1]))
        self.product_var.set(self._lookup_label(self.product_rows, offer[2], lambda r: f"{r[3]} · {r[4]}"))
        self.package_var.set(self._lookup_label(self.package_rows, offer[3], lambda r: f"{r[1]} ({r[3]})"))
        self.moq_var.set(str(offer[4]))
        self.price_var.set(str(offer[5]))
        self.active_var.set(bool(offer[6]))
        self._refresh_history_preview(offer_id)

    @staticmethod
    def _lookup_label(rows, item_id, label):
        for row in rows:
            if row[0] == item_id:
                return f"{row[0]} — {label(row)}"
        return ""

    def _refresh_history_preview(self, offer_id):
        history = self.review_service.get_review_history(offer_id)
        if history:
            row = history[0]
            self.package_evidence_var.set(row[2] or "")
            self.price_evidence_var.set(row[3] or "")
            self.moq_evidence_var.set(row[4] or "")
            self.reviewer_var.set(row[6] or "")
            self.notes_var.set(row[8] or "")
        else:
            for variable in (self.package_evidence_var, self.price_evidence_var, self.moq_evidence_var, self.reviewer_var, self.notes_var):
                variable.set("")

    def _save_decision(self, decision):
        try:
            offer_id = self._selected_offer_id()
            review = SupplierOfferReview(
                evidence=SupplierOfferEvidence(
                    self.package_evidence_var.get().strip() or None,
                    self.price_evidence_var.get().strip() or None,
                    self.moq_evidence_var.get().strip() or None,
                ),
                decision=decision,
                reviewer=self.reviewer_var.get().strip() or None,
                review_notes=self.notes_var.get().strip() or None,
            )
            self.review_service.save_review(offer_id, review)
            self.refresh_offers()
            self._refresh_history_preview(offer_id)
            messagebox.showinfo("Supplier offer review", f"Offer #{offer_id} marked {decision.lower()}.", parent=self)
            if self.on_offers_changed:
                self.on_offers_changed()
        except Exception as error:
            messagebox.showerror("Unable to save review", str(error), parent=self)

    def approve_offer(self):
        self._save_decision("APPROVED")

    def reject_offer(self):
        self._save_decision("REJECTED")

    def show_history(self):
        try:
            offer_id = self._selected_offer_id()
            history = self.review_service.get_review_history(offer_id)
            window = tk.Toplevel(self)
            window.title(f"Offer #{offer_id} — Review history")
            window.geometry("980x360")
            columns = ("id", "version", "decision", "reviewer", "reviewed", "package", "price", "moq", "notes")
            tree = ttk.Treeview(window, columns=columns, show="headings")
            for col, title, width in zip(columns, ("Review #", "Terms version", "Decision", "Reviewer", "Reviewed at", "Package evidence", "Price evidence", "MOQ evidence", "Notes"), (65, 85, 90, 110, 145, 140, 140, 140, 180)):
                tree.heading(col, text=title)
                tree.column(col, width=width)
            for row in history:
                tree.insert("", "end", values=row)
            tree.pack(fill="both", expand=True, padx=8, pady=8)
        except Exception as error:
            messagebox.showerror("Unable to load review history", str(error), parent=self)

    def refresh_offers(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for row in self.offer_service.repository.list_for_management():
            offer_id, _sid, supplier, _pid, sku, product, _pkgid, package, moq, price, active, version, status = row
            self.tree.insert("", "end", values=(offer_id, supplier, f"{product} [{sku}]", package, moq, f"{price:.2f}", "Yes" if active else "No", status or "PENDING REVIEW"))

    def refresh_all(self):
        self.refresh_lookups()
        self.refresh_offers()
        if self.on_offers_changed:
            self.on_offers_changed()

    def destroy(self):
        self.db.close()
        super().destroy()
