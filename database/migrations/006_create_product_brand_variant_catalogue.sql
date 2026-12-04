-- Migration v0.4.4.2: Create brand, product association and variant catalogue.
-- Apply only through the guarded migration runner.
-- Do not run against inventory_db.

-- Reusable brand catalogue.
-- IF NOT EXISTS supports the inspected recovery state where this table
-- was already created by an earlier partial migration attempt.
CREATE TABLE IF NOT EXISTS brands (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    CONSTRAINT uq_brands_name UNIQUE (name)
);

-- A product variety may be associated with multiple brands.
-- A brand may be associated with multiple product varieties.
-- IF NOT EXISTS supports the inspected recovery state where this table
-- was already created by an earlier partial migration attempt.
CREATE TABLE IF NOT EXISTS product_brands (
    product_id INT UNSIGNED NOT NULL,
    brand_id INT UNSIGNED NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (product_id, brand_id),

    CONSTRAINT fk_product_brands_product
        FOREIGN KEY (product_id)
        REFERENCES products(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    CONSTRAINT fk_product_brands_brand
        FOREIGN KEY (brand_id)
        REFERENCES brands(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    INDEX idx_product_brands_brand (brand_id)
);

-- A variant represents a reusable sellable presentation.
-- Content quantity/unit are optional and must be verified.
-- This metadata does not create an inventory conversion.
CREATE TABLE product_variants (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    product_id INT UNSIGNED NOT NULL,
    brand_id INT UNSIGNED NOT NULL,
    name VARCHAR(150) NOT NULL,
    sku VARCHAR(50) NOT NULL,
    barcode VARCHAR(100) NULL,
    content_quantity DECIMAL(14, 4) NULL,
    content_unit_id INT UNSIGNED NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    CONSTRAINT uq_product_variants_sku UNIQUE (sku),
    CONSTRAINT uq_product_variants_barcode UNIQUE (barcode),

    -- Keep the CHECK independent of the FK column. MySQL rejects CHECK
    -- references to columns used by foreign keys with referential actions.
    -- The service enforces that quantity and unit are supplied together.
    CONSTRAINT chk_product_variants_content
        CHECK (
            content_quantity IS NULL
            OR content_quantity > 0
        ),

    CONSTRAINT fk_product_variants_product_brand
        FOREIGN KEY (product_id, brand_id)
        REFERENCES product_brands(product_id, brand_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    CONSTRAINT fk_product_variants_content_unit
        FOREIGN KEY (content_unit_id)
        REFERENCES units(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    INDEX idx_product_variants_product (product_id),
    INDEX idx_product_variants_brand (brand_id),
    INDEX idx_product_variants_content_unit (content_unit_id)
);
