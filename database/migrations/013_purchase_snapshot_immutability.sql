-- Migration 013: make persisted purchase snapshot rows append-only.
-- Corrections and revisions are represented by new rows, never in-place edits.
-- Apply only through the isolated migration runner; do not apply to inventory_db.

DELIMITER $$

CREATE TRIGGER trg_pi_offer_snapshots_no_update
BEFORE UPDATE ON purchase_item_offer_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_offer_snapshots_no_delete
BEFORE DELETE ON purchase_item_offer_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_package_snapshots_no_update
BEFORE UPDATE ON purchase_item_package_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_package_snapshots_no_delete
BEFORE DELETE ON purchase_item_package_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_package_content_snapshots_no_update
BEFORE UPDATE ON purchase_item_package_content_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_package_content_snapshots_no_delete
BEFORE DELETE ON purchase_item_package_content_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pf_components_no_update
BEFORE UPDATE ON purchase_financial_components
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pf_components_no_delete
BEFORE DELETE ON purchase_financial_components
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pf_component_allocations_no_update
BEFORE UPDATE ON purchase_financial_component_allocations
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pf_component_allocations_no_delete
BEFORE DELETE ON purchase_financial_component_allocations
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_receipt_snapshots_no_update
BEFORE UPDATE ON purchase_item_receipt_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_receipt_snapshots_no_delete
BEFORE DELETE ON purchase_item_receipt_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_delivery_discrepancy_snapshots_no_update
BEFORE UPDATE ON purchase_item_delivery_discrepancy_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_delivery_discrepancy_snapshots_no_delete
BEFORE DELETE ON purchase_item_delivery_discrepancy_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_condition_classification_snapshots_no_update
BEFORE UPDATE ON purchase_item_condition_classification_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_condition_classification_snapshots_no_delete
BEFORE DELETE ON purchase_item_condition_classification_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_condition_snapshots_no_update
BEFORE UPDATE ON purchase_item_condition_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_condition_snapshots_no_delete
BEFORE DELETE ON purchase_item_condition_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_content_snapshots_no_update
BEFORE UPDATE ON purchase_item_content_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_content_snapshots_no_delete
BEFORE DELETE ON purchase_item_content_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_conversion_chains_no_update
BEFORE UPDATE ON purchase_item_conversion_chains
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_conversion_chains_no_delete
BEFORE DELETE ON purchase_item_conversion_chains
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_conversion_snapshots_no_update
BEFORE UPDATE ON purchase_item_conversion_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

CREATE TRIGGER trg_pi_conversion_snapshots_no_delete
BEFORE DELETE ON purchase_item_conversion_snapshots
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase historical snapshots are immutable';
END$$

DELIMITER ;
