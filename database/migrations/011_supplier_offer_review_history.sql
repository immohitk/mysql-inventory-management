
-- Migration v0.4.5: Supplier offer review history and terms versioning.
-- Only for explicitly authorized isolated inventory_migration_* databases.
-- Never execute against inventory_db.

-- Add a version to every supplier offer.
-- Existing offers begin at version 1.
ALTER TABLE supplier_offers
    ADD COLUMN terms_version INT UNSIGNED NOT NULL DEFAULT 1,
    ADD CONSTRAINT chk_supplier_offers_terms_version
        CHECK (terms_version > 0);

-- Append-only review history.
CREATE TABLE supplier_offer_review_history (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    supplier_offer_id INT UNSIGNED NOT NULL,
    terms_version INT UNSIGNED NOT NULL,

    package_evidence VARCHAR(500) NULL,
    price_evidence VARCHAR(500) NULL,
    moq_evidence VARCHAR(500) NULL,

    review_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    reviewer VARCHAR(100) NULL,
    reviewed_at TIMESTAMP NULL,
    review_notes VARCHAR(1000) NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (id),

    INDEX idx_offer_review_history_current (
        supplier_offer_id,
        terms_version,
        id
    ),

    CONSTRAINT fk_offer_review_history_offer
        FOREIGN KEY (supplier_offer_id)
        REFERENCES supplier_offers(id)
        ON UPDATE RESTRICT
        ON DELETE RESTRICT,

    CONSTRAINT chk_offer_review_history_terms_version
        CHECK (terms_version > 0),

    CONSTRAINT chk_offer_review_history_status
        CHECK (
            review_status IN ('PENDING', 'APPROVED', 'REJECTED')
        )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Preserve existing reviews and both original timestamps.
INSERT INTO supplier_offer_review_history (
    supplier_offer_id,
    terms_version,
    package_evidence,
    price_evidence,
    moq_evidence,
    review_status,
    reviewer,
    reviewed_at,
    review_notes,
    created_at,
    updated_at
)
SELECT
    supplier_offer_id,
    1,
    package_evidence,
    price_evidence,
    moq_evidence,
    review_status,
    reviewer,
    reviewed_at,
    review_notes,
    created_at,
    updated_at
FROM supplier_offer_reviews;

-- Automatically advance terms version when material offer terms change.
DELIMITER //

CREATE TRIGGER trg_supplier_offers_terms_version
BEFORE UPDATE ON supplier_offers
FOR EACH ROW
BEGIN
    IF NOT (NEW.supplier_id <=> OLD.supplier_id)
       OR NOT (NEW.product_id <=> OLD.product_id)
       OR NOT (
           NEW.package_specification_id
           <=> OLD.package_specification_id
       )
       OR NOT (
           NEW.minimum_order_quantity
           <=> OLD.minimum_order_quantity
       )
       OR NOT (NEW.purchase_price <=> OLD.purchase_price)
    THEN
        IF OLD.terms_version = 4294967295 THEN
            SIGNAL SQLSTATE '45000'
                SET MESSAGE_TEXT =
                    'Supplier offer terms version limit reached';
        END IF;

        SET NEW.terms_version = OLD.terms_version + 1;
    ELSE
        SET NEW.terms_version = OLD.terms_version;
    END IF;
END//

CREATE TRIGGER trg_offer_review_history_no_update
BEFORE UPDATE ON supplier_offer_review_history
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Supplier offer review history is immutable';
END//

CREATE TRIGGER trg_offer_review_history_no_delete
BEFORE DELETE ON supplier_offer_review_history
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Supplier offer review history is immutable';
END//

DELIMITER ;
