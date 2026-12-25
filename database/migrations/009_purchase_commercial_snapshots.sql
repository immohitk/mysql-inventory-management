-- Migration v0.4.5.5: Purchase commercial historical snapshots.
-- Additive only. Preserve existing purchase and purchase-item values.
-- Apply only to an explicitly verified isolated migration test database.
-- Never apply to inventory_db.

ALTER TABLE purchases
    ADD COLUMN supplier_name_snapshot VARCHAR(150) NULL,
    ADD COLUMN currency_code CHAR(3) NULL,
    ADD COLUMN purchase_workflow_type VARCHAR(20)
        NOT NULL DEFAULT 'LEGACY';

ALTER TABLE purchase_items
    ADD COLUMN purchase_workflow_type VARCHAR(20)
        NOT NULL DEFAULT 'LEGACY',
    ADD COLUMN variant_id INT UNSIGNED NULL,
    ADD COLUMN supplier_offer_id INT UNSIGNED NULL,
    ADD COLUMN package_specification_id INT UNSIGNED NULL,
    ADD COLUMN ordered_package_count DECIMAL(14,4) NULL,
    ADD COLUMN invoice_line_amount DECIMAL(12,2) NULL,
    ADD COLUMN price_basis VARCHAR(40) NULL,
    ADD COLUMN product_sku_snapshot VARCHAR(100) NULL,
    ADD COLUMN product_name_snapshot VARCHAR(150) NULL,
    ADD COLUMN selected_package_snapshot_version INT UNSIGNED NULL,
    ADD COLUMN variant_name_snapshot VARCHAR(150) NULL,
    ADD COLUMN variant_sku_snapshot VARCHAR(50) NULL,
    ADD COLUMN variant_barcode_snapshot VARCHAR(100) NULL,
    ADD COLUMN variant_brand_id_snapshot INT UNSIGNED NULL,
    ADD COLUMN variant_brand_name_snapshot VARCHAR(150) NULL,
    ADD COLUMN variant_content_quantity_snapshot DECIMAL(14,4) NULL,
    ADD COLUMN variant_content_unit_id_snapshot INT UNSIGNED NULL,
    ADD COLUMN variant_content_unit_name_snapshot VARCHAR(100) NULL,
    ADD COLUMN variant_content_unit_code_snapshot VARCHAR(30) NULL,
    ADD COLUMN variant_content_unit_type_snapshot VARCHAR(30) NULL;

ALTER TABLE purchases
    ADD CONSTRAINT chk_purchases_workflow_type
        CHECK (purchase_workflow_type IN ('LEGACY', 'PACKAGE_AWARE'));

ALTER TABLE purchase_items
    ADD CONSTRAINT chk_purchase_items_workflow_type
        CHECK (purchase_workflow_type IN ('LEGACY', 'PACKAGE_AWARE'));

CREATE TABLE purchase_item_offer_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_item_id INT UNSIGNED NOT NULL,
    source_supplier_offer_id INT UNSIGNED NULL,
    offer_price_snapshot DECIMAL(12,2) NOT NULL,
    offer_moq_snapshot DECIMAL(12,4) NOT NULL,
    offer_price_basis_snapshot VARCHAR(40) NOT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_offer_snapshot_item
        UNIQUE (purchase_item_id),

    CONSTRAINT fk_purchase_offer_snapshot_item
        FOREIGN KEY (purchase_item_id)
        REFERENCES purchase_items(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_offer_snapshot_price
        CHECK (offer_price_snapshot >= 0),

    CONSTRAINT chk_purchase_offer_snapshot_moq
        CHECK (offer_moq_snapshot > 0)
);

CREATE TABLE purchase_item_package_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_item_id INT UNSIGNED NOT NULL,
    snapshot_version INT UNSIGNED NOT NULL,
    source_package_specification_id INT UNSIGNED NULL,
    package_name_snapshot VARCHAR(150) NOT NULL,
    package_form_id_snapshot INT UNSIGNED NULL,
    package_form_name_snapshot VARCHAR(100) NOT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_package_snapshot_version
        UNIQUE (purchase_item_id, snapshot_version),

    CONSTRAINT uq_purchase_package_snapshot_owner
        UNIQUE (id, purchase_item_id),

    CONSTRAINT fk_purchase_package_snapshot_item
        FOREIGN KEY (purchase_item_id)
        REFERENCES purchase_items(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_package_snapshot_version
        CHECK (snapshot_version > 0)
);

CREATE TABLE purchase_item_package_content_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    package_snapshot_id INT UNSIGNED NOT NULL,
    parent_snapshot_id INT UNSIGNED NULL,
    parent_scope_id INT UNSIGNED
        GENERATED ALWAYS AS (COALESCE(parent_snapshot_id, 0)) STORED,
    source_package_content_id INT UNSIGNED NULL,
    sequence_number INT UNSIGNED NULL,
    quantity DECIMAL(14,4) NOT NULL,
    unit_id_snapshot INT UNSIGNED NULL,
    unit_name_snapshot VARCHAR(100) NOT NULL,
    unit_code_snapshot VARCHAR(30) NOT NULL,
    unit_type_snapshot VARCHAR(30) NOT NULL,
    package_form_id_snapshot INT UNSIGNED NULL,
    package_form_name_snapshot VARCHAR(100) NULL,
    nested_package_specification_id_snapshot INT UNSIGNED NULL,
    nested_package_name_snapshot VARCHAR(150) NULL,
    ordering_source VARCHAR(20) NULL,

    CONSTRAINT uq_package_content_snapshot_owner
        UNIQUE (id, package_snapshot_id),

    CONSTRAINT uq_package_content_snapshot_sequence
        UNIQUE (package_snapshot_id, parent_scope_id, sequence_number),

    CONSTRAINT fk_package_content_snapshot_package
        FOREIGN KEY (package_snapshot_id)
        REFERENCES purchase_item_package_snapshots(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_package_content_snapshot_parent
        FOREIGN KEY (parent_snapshot_id, package_snapshot_id)
        REFERENCES purchase_item_package_content_snapshots(id, package_snapshot_id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,

    CONSTRAINT chk_package_content_snapshot_quantity
        CHECK (quantity > 0),

    CONSTRAINT chk_package_content_snapshot_ordering
        CHECK (
            (sequence_number IS NULL AND ordering_source IS NULL)
            OR
            (sequence_number IS NOT NULL AND ordering_source = 'CAPTURE')
        )
);

ALTER TABLE purchase_items
    ADD CONSTRAINT fk_purchase_item_selected_package_snapshot
        FOREIGN KEY (id, selected_package_snapshot_version)
        REFERENCES purchase_item_package_snapshots
            (purchase_item_id, snapshot_version)
        ON UPDATE CASCADE ON DELETE RESTRICT;

-- Required before the financial component composite ownership foreign key.
ALTER TABLE purchase_items
    ADD CONSTRAINT uq_purchase_items_id_purchase
        UNIQUE (id, purchase_id);

CREATE TABLE purchase_financial_components (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_id INT UNSIGNED NOT NULL,
    purchase_item_id INT UNSIGNED NULL,
    component_level VARCHAR(10) NOT NULL,
    component_type VARCHAR(10) NOT NULL,
    component_code_snapshot VARCHAR(40) NULL,
    component_name_snapshot VARCHAR(100) NOT NULL,
    calculation_method VARCHAR(20) NOT NULL,
    rate_snapshot DECIMAL(9,6) NULL,
    tax_code_snapshot VARCHAR(30) NULL,
    tax_name_snapshot VARCHAR(100) NULL,
    taxable_basis DECIMAL(18,8) NULL,
    amount DECIMAL(12,2) NOT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    component_sequence INT UNSIGNED NOT NULL,
    allocation_basis_snapshot DECIMAL(18,8) NULL,

    header_sequence_scope INT UNSIGNED
        GENERATED ALWAYS AS (
            CASE
                WHEN purchase_item_id IS NULL THEN component_sequence
                ELSE NULL
            END
        ) STORED,
    line_sequence_scope INT UNSIGNED
        GENERATED ALWAYS AS (
            CASE
                WHEN purchase_item_id IS NOT NULL THEN purchase_item_id
                ELSE NULL
            END
        ) STORED,

    CONSTRAINT uq_purchase_financial_component_owner
        UNIQUE (id, purchase_id),

    CONSTRAINT uq_purchase_financial_header_sequence
        UNIQUE (purchase_id, header_sequence_scope),

    CONSTRAINT uq_purchase_financial_line_sequence
        UNIQUE (purchase_id, line_sequence_scope, component_sequence),

    CONSTRAINT fk_purchase_financial_component_purchase
        FOREIGN KEY (purchase_id)
        REFERENCES purchases(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_financial_component_item
        FOREIGN KEY (purchase_item_id, purchase_id)
        REFERENCES purchase_items(id, purchase_id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_financial_component_level
        CHECK (
            (component_level = 'HEADER' AND purchase_item_id IS NULL)
            OR
            (component_level = 'LINE' AND purchase_item_id IS NOT NULL)
        ),

    CONSTRAINT chk_purchase_financial_component_sequence
        CHECK (component_sequence > 0),

    CONSTRAINT chk_purchase_financial_component_type
        CHECK (component_type IN ('DISCOUNT', 'CHARGE', 'TAX')),

    CONSTRAINT chk_purchase_financial_component_method
        CHECK (calculation_method IN ('FIXED', 'PERCENTAGE')),

    CONSTRAINT chk_purchase_financial_component_rate
        CHECK (
            (calculation_method = 'FIXED' AND rate_snapshot IS NULL)
            OR
            (calculation_method = 'PERCENTAGE' AND rate_snapshot IS NOT NULL)
        ),

    CONSTRAINT chk_purchase_financial_component_amount
        CHECK (amount >= 0),

    CONSTRAINT chk_purchase_financial_component_taxable_basis
        CHECK (taxable_basis IS NULL OR taxable_basis >= 0)
);

CREATE TABLE purchase_financial_component_allocations (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    financial_component_id INT UNSIGNED NOT NULL,
    purchase_item_id INT UNSIGNED NOT NULL,
    purchase_id INT UNSIGNED NOT NULL,
    allocation_basis VARCHAR(40) NOT NULL,
    allocation_basis_amount DECIMAL(18,8) NULL,
    allocated_amount DECIMAL(12,2) NOT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_component_allocation_line
        UNIQUE (financial_component_id, purchase_item_id),

    CONSTRAINT fk_purchase_allocation_component
        FOREIGN KEY (financial_component_id, purchase_id)
        REFERENCES purchase_financial_components(id, purchase_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_allocation_item
        FOREIGN KEY (purchase_item_id, purchase_id)
        REFERENCES purchase_items(id, purchase_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_allocation_amount
        CHECK (allocated_amount >= 0),

    CONSTRAINT chk_purchase_allocation_basis_amount
        CHECK (
            allocation_basis_amount IS NULL
            OR allocation_basis_amount >= 0
        )
);
