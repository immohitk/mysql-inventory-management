-- Migration 014: protect inline purchase-time identity and financial snapshots.
-- The LEGACY -> PACKAGE_AWARE transition is the one-time initial capture.
-- The package snapshot version may be linked once after its immutable row graph
-- is inserted. All other captured inline facts are frozen after initial capture.
-- Operational fields (such as status and received state) remain mutable.

DELIMITER $$

CREATE TRIGGER trg_purchases_inline_snapshot_immutable
BEFORE UPDATE ON purchases
FOR EACH ROW
BEGIN
    IF OLD.purchase_workflow_type = 'PACKAGE_AWARE' AND (
        NOT (OLD.supplier_id <=> NEW.supplier_id)
        OR NOT (OLD.purchase_date <=> NEW.purchase_date)
        OR NOT (OLD.total_amount <=> NEW.total_amount)
        OR NOT (OLD.supplier_name_snapshot <=> NEW.supplier_name_snapshot)
        OR NOT (OLD.currency_code <=> NEW.currency_code)
        OR NOT (OLD.purchase_workflow_type <=> NEW.purchase_workflow_type)
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Purchase header historical identity is immutable';
    ELSEIF OLD.purchase_workflow_type = 'LEGACY'
       AND NEW.purchase_workflow_type = 'LEGACY'
       AND (
           NOT (OLD.supplier_name_snapshot <=> NEW.supplier_name_snapshot)
           OR NOT (OLD.currency_code <=> NEW.currency_code)
       ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Legacy purchase snapshot fields cannot be edited';
    END IF;
END$$

CREATE TRIGGER trg_purchase_items_inline_snapshot_immutable
BEFORE UPDATE ON purchase_items
FOR EACH ROW
BEGIN
    IF OLD.purchase_workflow_type = 'PACKAGE_AWARE' AND (
        NOT (OLD.purchase_id <=> NEW.purchase_id)
        OR NOT (OLD.product_id <=> NEW.product_id)
        OR NOT (OLD.quantity <=> NEW.quantity)
        OR NOT (OLD.unit_cost <=> NEW.unit_cost)
        OR NOT (OLD.subtotal <=> NEW.subtotal)
        OR NOT (OLD.supplier_offer_id <=> NEW.supplier_offer_id)
            OR NOT (OLD.package_specification_id <=> NEW.package_specification_id)
            OR NOT (OLD.ordered_package_count <=> NEW.ordered_package_count)
            OR NOT (OLD.invoice_line_amount <=> NEW.invoice_line_amount)
            OR NOT (OLD.price_basis <=> NEW.price_basis)
            OR NOT (OLD.product_sku_snapshot <=> NEW.product_sku_snapshot)
            OR NOT (OLD.product_name_snapshot <=> NEW.product_name_snapshot)
            OR NOT (OLD.variant_id <=> NEW.variant_id)
            OR NOT (OLD.variant_name_snapshot <=> NEW.variant_name_snapshot)
            OR NOT (OLD.variant_sku_snapshot <=> NEW.variant_sku_snapshot)
            OR NOT (OLD.variant_barcode_snapshot <=> NEW.variant_barcode_snapshot)
            OR NOT (OLD.variant_brand_id_snapshot <=> NEW.variant_brand_id_snapshot)
            OR NOT (OLD.variant_brand_name_snapshot <=> NEW.variant_brand_name_snapshot)
            OR NOT (OLD.variant_content_quantity_snapshot <=> NEW.variant_content_quantity_snapshot)
            OR NOT (OLD.variant_content_unit_id_snapshot <=> NEW.variant_content_unit_id_snapshot)
            OR NOT (OLD.variant_content_unit_name_snapshot <=> NEW.variant_content_unit_name_snapshot)
            OR NOT (OLD.variant_content_unit_code_snapshot <=> NEW.variant_content_unit_code_snapshot)
            OR NOT (OLD.variant_content_unit_type_snapshot <=> NEW.variant_content_unit_type_snapshot)
        OR NOT (OLD.purchase_workflow_type <=> NEW.purchase_workflow_type)
        OR (
            OLD.selected_package_snapshot_version IS NOT NULL
            AND NOT (OLD.selected_package_snapshot_version <=> NEW.selected_package_snapshot_version)
        )
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Purchase item historical identity is immutable';
    ELSEIF OLD.purchase_workflow_type = 'LEGACY'
       AND NEW.purchase_workflow_type = 'LEGACY'
       AND (
           NOT (OLD.supplier_offer_id <=> NEW.supplier_offer_id)
            OR NOT (OLD.package_specification_id <=> NEW.package_specification_id)
            OR NOT (OLD.ordered_package_count <=> NEW.ordered_package_count)
            OR NOT (OLD.invoice_line_amount <=> NEW.invoice_line_amount)
            OR NOT (OLD.price_basis <=> NEW.price_basis)
            OR NOT (OLD.product_sku_snapshot <=> NEW.product_sku_snapshot)
            OR NOT (OLD.product_name_snapshot <=> NEW.product_name_snapshot)
            OR NOT (OLD.variant_id <=> NEW.variant_id)
            OR NOT (OLD.variant_name_snapshot <=> NEW.variant_name_snapshot)
            OR NOT (OLD.variant_sku_snapshot <=> NEW.variant_sku_snapshot)
            OR NOT (OLD.variant_barcode_snapshot <=> NEW.variant_barcode_snapshot)
            OR NOT (OLD.variant_brand_id_snapshot <=> NEW.variant_brand_id_snapshot)
            OR NOT (OLD.variant_brand_name_snapshot <=> NEW.variant_brand_name_snapshot)
            OR NOT (OLD.variant_content_quantity_snapshot <=> NEW.variant_content_quantity_snapshot)
            OR NOT (OLD.variant_content_unit_id_snapshot <=> NEW.variant_content_unit_id_snapshot)
            OR NOT (OLD.variant_content_unit_name_snapshot <=> NEW.variant_content_unit_name_snapshot)
            OR NOT (OLD.variant_content_unit_code_snapshot <=> NEW.variant_content_unit_code_snapshot)
            OR NOT (OLD.variant_content_unit_type_snapshot <=> NEW.variant_content_unit_type_snapshot)
            OR NOT (OLD.selected_package_snapshot_version <=> NEW.selected_package_snapshot_version)
       ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Legacy purchase item snapshot fields cannot be edited';
    END IF;
END$$

CREATE TRIGGER trg_purchases_inline_snapshot_no_delete
BEFORE DELETE ON purchases
FOR EACH ROW
BEGIN
    IF OLD.purchase_workflow_type = 'PACKAGE_AWARE' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Purchase header with historical snapshots cannot be deleted';
    END IF;
END$$

CREATE TRIGGER trg_purchase_items_inline_snapshot_no_delete
BEFORE DELETE ON purchase_items
FOR EACH ROW
BEGIN
    IF OLD.purchase_workflow_type = 'PACKAGE_AWARE' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Purchase item with historical snapshots cannot be deleted';
    END IF;
END$$

CREATE TRIGGER trg_purchase_financial_allocations_header_only
BEFORE INSERT ON purchase_financial_component_allocations
FOR EACH ROW
BEGIN
    DECLARE parent_component_level VARCHAR(10);

    SELECT MAX(component_level)
      INTO parent_component_level
      FROM purchase_financial_components
     WHERE id = NEW.financial_component_id
       AND purchase_id = NEW.purchase_id;

    IF parent_component_level IS NULL OR parent_component_level <> 'HEADER' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Only header-level financial components may be allocated';
    END IF;
END$$

DELIMITER ;
