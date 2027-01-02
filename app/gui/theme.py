"""Shared visual system for the desktop inventory application.

The theme intentionally uses native ttk widgets and no third-party UI
framework.  It provides a restrained, high-contrast business interface that
works consistently on Windows and other Tk-supported desktop platforms.
"""

from tkinter import ttk


COLORS = {
    "app_bg": "#F3F6FA",
    "surface": "#FFFFFF",
    "surface_muted": "#F7F9FC",
    "sidebar": "#172B43",
    "sidebar_hover": "#243D59",
    "sidebar_active": "#2E5277",
    "sidebar_text": "#E7EEF6",
    "sidebar_muted": "#AAB9C9",
    "text": "#1D2A38",
    "text_muted": "#657487",
    "border": "#DCE3EB",
    "accent": "#28618E",
    "accent_hover": "#204F75",
    "accent_soft": "#E8F0F7",
    "success": "#247A55",
    "danger": "#A94442",
    "row_alt": "#F7F9FC",
}


def apply_theme(root):
    """Apply the application-wide ttk theme and reusable widget styles."""
    style = ttk.Style(root)
    available = style.theme_names()
    if "clam" in available:
        style.theme_use("clam")

    root.configure(background=COLORS["app_bg"])
    style.configure("TFrame", background=COLORS["app_bg"])
    style.configure("Surface.TFrame", background=COLORS["surface"])
    style.configure("Sidebar.TFrame", background=COLORS["sidebar"])
    style.configure(
        "TLabel",
        background=COLORS["app_bg"],
        foreground=COLORS["text"],
        font=("Segoe UI", 9),
    )
    style.configure(
        "PageTitle.TLabel",
        background=COLORS["app_bg"],
        foreground=COLORS["text"],
        font=("Segoe UI Semibold", 19),
    )
    style.configure(
        "PageSubtitle.TLabel",
        background=COLORS["app_bg"],
        foreground=COLORS["text_muted"],
        font=("Segoe UI", 9),
    )
    style.configure(
        "Section.TLabel",
        background=COLORS["sidebar"],
        foreground=COLORS["sidebar_muted"],
        font=("Segoe UI Semibold", 8),
    )
    style.configure(
        "Brand.TLabel",
        background=COLORS["sidebar"],
        foreground="#FFFFFF",
        font=("Segoe UI Semibold", 15),
    )
    style.configure(
        "BrandSub.TLabel",
        background=COLORS["sidebar"],
        foreground=COLORS["sidebar_muted"],
        font=("Segoe UI", 8),
    )
    style.configure(
        "TButton",
        font=("Segoe UI Semibold", 9),
        padding=(12, 7),
        background=COLORS["surface"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
    )
    style.map(
        "TButton",
        background=[("active", COLORS["accent_soft"]), ("disabled", COLORS["surface_muted"])],
        foreground=[("disabled", "#9AA6B2")],
    )
    style.configure(
        "Primary.TButton",
        background=COLORS["accent"],
        foreground="#FFFFFF",
        bordercolor=COLORS["accent"],
        padding=(14, 8),
    )
    style.map(
        "Primary.TButton",
        background=[("active", COLORS["accent_hover"]), ("disabled", "#A8BACB")],
        foreground=[("disabled", "#F4F7FA")],
    )
    style.configure(
        "Danger.TButton",
        foreground=COLORS["danger"],
        padding=(11, 7),
    )
    style.configure(
        "Nav.TButton",
        background=COLORS["sidebar"],
        foreground=COLORS["sidebar_text"],
        borderwidth=0,
        anchor="w",
        padding=(15, 10),
        font=("Segoe UI", 9),
    )
    style.map(
        "Nav.TButton",
        background=[("active", COLORS["sidebar_hover"])],
        foreground=[("active", "#FFFFFF")],
    )
    style.configure(
        "NavActive.TButton",
        background=COLORS["sidebar_active"],
        foreground="#FFFFFF",
        borderwidth=0,
        anchor="w",
        padding=(15, 10),
        font=("Segoe UI Semibold", 9),
    )
    style.map("NavActive.TButton", background=[("active", COLORS["sidebar_active"])])

    style.configure(
        "TLabelframe",
        background=COLORS["app_bg"],
        bordercolor=COLORS["border"],
        relief="solid",
        borderwidth=1,
    )
    style.configure(
        "TLabelframe.Label",
        background=COLORS["app_bg"],
        foreground=COLORS["text"],
        font=("Segoe UI Semibold", 9),
    )
    style.configure(
        "TEntry",
        padding=(8, 7),
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        insertcolor=COLORS["text"],
    )
    style.configure(
        "TCombobox",
        padding=(10, 8),
        fieldbackground=COLORS["surface"],
        background="#EAF0F6",
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        arrowsize=14,
        arrowcolor="#40566D",
        font=("Segoe UI", 9),
        relief="flat",
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["surface"]), ("disabled", COLORS["surface_muted"])],
        foreground=[("readonly", COLORS["text"]), ("disabled", COLORS["text_muted"])],
        background=[("active", "#DCE6F0"), ("readonly", "#EAF0F6")],
        # Keep focus understated.  The native Windows combobox otherwise
        # draws a strong blue ring and highlights the selected text, which
        # makes a chosen value look like an active text-edit selection.
        bordercolor=[("focus", COLORS["border"]), ("!focus", COLORS["border"])],
        lightcolor=[("focus", COLORS["border"])],
        darkcolor=[("focus", COLORS["border"])],
        selectbackground=[("readonly", COLORS["surface"])],
        selectforeground=[("readonly", COLORS["text"])],
    )
    # The popup list is a Tk Listbox rather than a ttk widget.  Style it
    # explicitly so its rows match the rest of the application.
    root.option_add("*TCombobox*Listbox.background", COLORS["surface"])
    root.option_add("*TCombobox*Listbox.foreground", COLORS["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent_soft"])
    root.option_add("*TCombobox*Listbox.selectForeground", COLORS["text"])
    root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))
    root.option_add("*TCombobox*Listbox.borderWidth", 1)
    root.option_add("*TCombobox*Listbox.relief", "solid")
    style.configure(
        "Treeview",
        background=COLORS["surface"],
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        rowheight=29,
        bordercolor=COLORS["border"],
        font=("Segoe UI", 9),
    )
    style.configure(
        "Treeview.Heading",
        background="#EAF0F6",
        foreground="#33485E",
        font=("Segoe UI Semibold", 9),
        padding=(8, 8),
        relief="flat",
    )
    style.map(
        "Treeview",
        background=[("selected", "#DCEAF6")],
        foreground=[("selected", COLORS["text"])],
    )
    style.configure("TScrollbar", background="#E4EAF0", troughcolor=COLORS["app_bg"], arrowsize=10)
    style.configure("TSeparator", background=COLORS["border"])
    return style


def add_page_header(parent, title, subtitle):
    """Add a consistent title and explanatory line to a content page."""
    header = ttk.Frame(parent)
    header.pack(fill="x", anchor="w", pady=(0, 16))
    ttk.Label(header, text=title, style="PageTitle.TLabel").pack(anchor="w")
    ttk.Label(
        header,
        text=subtitle,
        style="PageSubtitle.TLabel",
        wraplength=1100,
    ).pack(anchor="w", pady=(3, 0))
    return header


def polish_combobox(combo):
    """Keep readonly combobox selections visually calm after a choice.

    Windows can leave the displayed value text-selected after the popup
    closes. Clear that selection on idle without changing the chosen value
    or stealing keyboard focus from the control.
    """
    def _clear_display_selection(_event=None):
        def clear():
            try:
                combo.selection_clear()
                combo.icursor("end")
            except Exception:
                # Some Tk themes/platforms do not expose Entry selection
                # commands for readonly Combobox widgets. The style map above
                # still keeps their focused appearance subdued.
                pass

        try:
            combo.after_idle(clear)
        except Exception:
            pass

    combo.bind("<<ComboboxSelected>>", _clear_display_selection, add="+")
    return combo
