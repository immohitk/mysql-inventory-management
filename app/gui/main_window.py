import tkinter as tk
from tkinter import ttk

from app.gui.categories import CategoryFrame
from app.gui.loose_receipts import LooseReceiptFrame
from app.gui.products import ProductFrame
from app.gui.purchases import PurchaseFrame
from app.gui.suppliers import SupplierFrame
from app.gui.supplier_offers import SupplierOfferFrame
from app.gui.theme import COLORS, apply_theme
from app.gui.units import UnitFrame


# Keep this registry as the single source of truth for navigation labels,
# grouping and page descriptions.  The six existing workflows are preserved.
NAVIGATION_GROUPS = (
    (
        "MASTER DATA",
        (
            ("units", "Units", "Define count, mass and volume measurement units."),
            ("categories", "Categories", "Organise products into useful business groups."),
            ("suppliers", "Suppliers", "Maintain supplier contact and address details."),
            ("supplier_offers", "Supplier Offers", "Maintain supplier package prices and evidence-backed approval reviews."),
            ("products", "Products", "Maintain the product catalogue and inventory units."),
        ),
    ),
    (
        "OPERATIONS",
        (
            ("purchases", "Purchases", "Create purchases using eligible, approved supplier offers."),
            ("loose_receipts", "Loose Receipts", "Receive measured quantities without a package specification."),
        ),
    ),
)


class MainWindow(tk.Tk):
    """Main application window with grouped navigation and a shared theme."""

    def __init__(self):
        super().__init__()
        apply_theme(self)
        self.title("Inventory Management | Business Workspace")
        self.geometry("1360x820")
        self.minsize(1080, 680)
        self.pages = {}
        self.nav_buttons = {}
        self.current_page = None
        self._build_ui()
        # Start maximized on Windows so the workspace uses the full desktop.
        # Keep a safe fallback for platforms whose window manager does not
        # support the Tk "zoomed" state.
        self.after_idle(self._maximize_window)

    def _maximize_window(self):
        try:
            self.state("zoomed")
        except tk.TclError:
            try:
                width = self.winfo_screenwidth()
                height = self.winfo_screenheight()
                self.geometry(f"{width}x{height}+0+0")
            except tk.TclError:
                pass

    def _build_ui(self):
        shell = ttk.Frame(self)
        shell.pack(fill="both", expand=True)

        self.sidebar = ttk.Frame(shell, style="Sidebar.TFrame", width=226)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = ttk.Frame(self.sidebar, style="Sidebar.TFrame")
        brand.pack(fill="x", padx=20, pady=(24, 25))
        ttk.Label(brand, text="INVENTORY", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(brand, text="MANAGEMENT WORKSPACE", style="BrandSub.TLabel").pack(anchor="w", pady=(3, 0))

        ttk.Separator(self.sidebar).pack(fill="x", padx=16, pady=(0, 18))

        nav_area = ttk.Frame(self.sidebar, style="Sidebar.TFrame")
        nav_area.pack(fill="both", expand=True, padx=10)

        for group_name, entries in NAVIGATION_GROUPS:
            ttk.Label(
                nav_area,
                text=group_name,
                style="Section.TLabel",
            ).pack(anchor="w", padx=10, pady=(8, 7))
            for page_id, label, _description in entries:
                button = ttk.Button(
                    nav_area,
                    text=f"   {label}",
                    style="Nav.TButton",
                    command=lambda key=page_id: self.show_page(key),
                )
                button.pack(fill="x", pady=1)
                self.nav_buttons[page_id] = button
            ttk.Frame(nav_area, style="Sidebar.TFrame", height=12).pack(fill="x")

        sidebar_footer = ttk.Frame(self.sidebar, style="Sidebar.TFrame")
        sidebar_footer.pack(side="bottom", fill="x", padx=20, pady=18)
        ttk.Label(
            sidebar_footer,
            text="LOCAL BUSINESS SYSTEM",
            style="BrandSub.TLabel",
        ).pack(anchor="w")

        workspace = ttk.Frame(shell)
        workspace.pack(side="left", fill="both", expand=True)

        topbar = ttk.Frame(workspace, style="Surface.TFrame", padding=(26, 13))
        topbar.pack(fill="x")
        topbar.columnconfigure(0, weight=1)
        ttk.Label(
            topbar,
            text="Business operations",
            background=COLORS["surface"],
            foreground=COLORS["text_muted"],
            font=("Segoe UI", 9),
        ).grid(row=0, column=0, sticky="w")
        self.page_context = ttk.Label(
            topbar,
            text="Master Data  /  Units",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI Semibold", 9),
        )
        self.page_context.grid(row=0, column=1, sticky="e")
        ttk.Separator(workspace).pack(fill="x")

        self.page_host = ttk.Frame(workspace, padding=(26, 22, 26, 18))
        self.page_host.pack(fill="both", expand=True)
        self.page_host.rowconfigure(0, weight=1)
        self.page_host.columnconfigure(0, weight=1)

        self.products_tab = ProductFrame(self.page_host)
        self.categories_tab = CategoryFrame(
            self.page_host,
            on_master_data_changed=self.refresh_master_data,
        )
        self.units_tab = UnitFrame(
            self.page_host,
            on_master_data_changed=self.refresh_master_data,
        )
        self.suppliers_tab = SupplierFrame(
            self.page_host,
            on_master_data_changed=self.refresh_master_data,
        )
        self.supplier_offers_tab = SupplierOfferFrame(
            self.page_host,
            on_offers_changed=self.refresh_purchase_offers,
        )
        self.purchases_tab = PurchaseFrame(
            self.page_host,
            on_purchase_saved=self.refresh_products,
        )
        self.loose_receipts_tab = LooseReceiptFrame(
            self.page_host,
            on_receipt_saved=self.refresh_products,
        )

        self.pages = {
            "units": self.units_tab,
            "categories": self.categories_tab,
            "suppliers": self.suppliers_tab,
            "supplier_offers": self.supplier_offers_tab,
            "products": self.products_tab,
            "purchases": self.purchases_tab,
            "loose_receipts": self.loose_receipts_tab,
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

        statusbar = ttk.Frame(workspace, style="Surface.TFrame", padding=(18, 7))
        statusbar.pack(fill="x", side="bottom")
        ttk.Separator(statusbar).pack(fill="x", pady=(0, 7))
        ttk.Label(
            statusbar,
            text="Ready",
            background=COLORS["surface"],
            foreground=COLORS["text_muted"],
            font=("Segoe UI", 8),
        ).pack(side="left")
        ttk.Label(
            statusbar,
            text="Inventory Management",
            background=COLORS["surface"],
            foreground=COLORS["text_muted"],
            font=("Segoe UI", 8),
        ).pack(side="right")

        self.show_page("units")

    def show_page(self, page_id):
        """Raise the selected screen and update the active navigation state."""
        page = self.pages.get(page_id)
        if page is None:
            return
        page.tkraise()
        self.current_page = page_id

        for key, button in self.nav_buttons.items():
            button.configure(style="NavActive.TButton" if key == page_id else "Nav.TButton")

        for group_name, entries in NAVIGATION_GROUPS:
            for key, label, _description in entries:
                if key == page_id:
                    self.page_context.configure(text=f"{group_name.title()}  /  {label}")
                    return

    def refresh_products(self):
        """Refresh the products table after a purchase or receipt is saved."""
        self.products_tab.refresh_products()

    def refresh_purchase_offers(self):
        """Refresh the selected supplier's eligible offers after review changes."""
        try:
            supplier_id = self.purchases_tab._get_selected_supplier_id()
        except (ValueError, AttributeError):
            return
        self.purchases_tab._load_supplier_offers(supplier_id)

    def refresh_master_data(self, changed=None):
        """Propagate master-data changes to dependent product controls."""
        self.products_tab.refresh_master_data(changed)


def run_app():
    """Start the application."""
    app = MainWindow()
    app.mainloop()
