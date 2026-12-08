-- Migration v0.4.4.1: Product inventory base-unit association.
-- Apply only to an explicitly verified isolated migration test database.
-- Legacy products remain unassigned until their stock-counting unit is verified.
-- Existing integer quantity values are preserved exactly by the decimal type change.

ALTER TABLE products
    ADD COLUMN inventory_unit_id INT UNSIGNED NULL AFTER supplier_id,
    MODIFY COLUMN quantity DECIMAL(14, 4) UNSIGNED NOT NULL DEFAULT 0.0000,
    MODIFY COLUMN reorder_level DECIMAL(14, 4) UNSIGNED NOT NULL DEFAULT 0.0000;

CREATE INDEX idx_products_inventory_unit_id
    ON products(inventory_unit_id);

ALTER TABLE products
    ADD CONSTRAINT fk_products_inventory_unit
        FOREIGN KEY (inventory_unit_id)
        REFERENCES units(id)
        ON UPDATE CASCADE ON DELETE RESTRICT;
