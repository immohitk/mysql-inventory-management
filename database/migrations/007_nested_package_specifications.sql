-- Migration v0.4.4.3: Nested package specifications
-- Apply only to an isolated migration test database.
-- Do not run against inventory_db.

ALTER TABLE package_contents
    ADD COLUMN nested_package_specification_id INT UNSIGNED NULL
        AFTER package_form_id,
    ADD CONSTRAINT fk_package_contents_nested_specification
        FOREIGN KEY (nested_package_specification_id)
        REFERENCES package_specifications(id)
        ON UPDATE CASCADE ON DELETE RESTRICT;

CREATE INDEX idx_package_contents_nested_specification
    ON package_contents(nested_package_specification_id);
