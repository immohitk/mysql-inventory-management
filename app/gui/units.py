import tkinter as tk
from tkinter import ttk, messagebox

from app.services.unit_service import UnitService

from app.gui.theme import add_page_header


class UnitFrame(ttk.Frame):
    """Manage explicit count, mass, and volume units."""

    def __init__(self, parent, on_master_data_changed=None):
        super().__init__(parent, padding=15)
        self.on_master_data_changed = on_master_data_changed
        self.service = UnitService()
        self._build_ui()

    def _build_ui(self):
        add_page_header(
            self,
            "Measurement Units",
            "Define the count, mass and volume units used by products, packages and receipts.",
        )

        form = ttk.LabelFrame(self, text="Add Unit", padding=10)
        form.pack(fill="x", pady=(0, 15))

        ttk.Label(form, text="Name:").grid(row=0, column=0, padx=(0, 8), pady=5)
        self.name_entry = ttk.Entry(form, width=24)
        self.name_entry.grid(row=0, column=1, padx=(0, 15), pady=5, sticky="ew")

        ttk.Label(form, text="Code:").grid(row=0, column=2, padx=(0, 8), pady=5)
        self.code_entry = ttk.Entry(form, width=16)
        self.code_entry.grid(row=0, column=3, padx=(0, 15), pady=5, sticky="ew")

        ttk.Label(form, text="Measurement Type:").grid(row=0, column=4, padx=(0, 8), pady=5)
        self.type_combo = ttk.Combobox(
            form,
            state="readonly",
            values=("COUNT", "MASS", "VOLUME"),
            width=12,
        )
        self.type_combo.grid(row=0, column=5, padx=(0, 15), pady=5)
        self.type_combo.set("COUNT")

        ttk.Button(form, text="Add Unit", command=self.add_unit, style="Primary.TButton").grid(
            row=0, column=6, padx=5, pady=5
        )
        ttk.Button(form, text="Refresh", command=self.refresh_units).grid(
            row=0, column=7, padx=5, pady=5
        )

        for column in (1, 3):
            form.columnconfigure(column, weight=1)

        table = ttk.LabelFrame(self, text="Unit Catalogue", padding=10)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            table,
            columns=("id", "name", "code", "unit_type"),
            show="headings",
            height=10,
        )
        for column, heading, width in (
            ("id", "ID", 70),
            ("name", "Name", 220),
            ("code", "Code", 140),
            ("unit_type", "Measurement Type", 140),
        ):
            self.tree.heading(column, text=heading)
            self.tree.column(column, width=width, anchor="center")
        vertical_scrollbar = ttk.Scrollbar(
            table,
            orient="vertical",
            command=self.tree.yview,
        )
        horizontal_scrollbar = ttk.Scrollbar(
            table,
            orient="horizontal",
            command=self.tree.xview,
        )
        self.tree.configure(
            yscrollcommand=vertical_scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set,
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical_scrollbar.grid(row=0, column=1, sticky="ns")
        horizontal_scrollbar.grid(row=1, column=0, sticky="ew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.refresh_units()

    def add_unit(self):
        try:
            self.service.create_unit(
                self.name_entry.get(),
                self.code_entry.get(),
                self.type_combo.get(),
            )
            self.name_entry.delete(0, tk.END)
            self.code_entry.delete(0, tk.END)
            self.refresh_units()
            if self.on_master_data_changed:
                self.on_master_data_changed("units")
            messagebox.showinfo("Success", "Inventory unit added successfully.")
        except Exception as error:
            messagebox.showerror("Unit Could Not Be Added", str(error))

    def refresh_units(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for unit in self.service.list_units():
            self.tree.insert("", "end", values=unit)
