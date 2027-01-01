-- Migration 015: single-registration Indian GST purchase-document snapshots.
-- The business has one recipient GST registration in this initial model.
-- Purchase document identity and line tax particulars are append-only evidence.
-- Apply only through the verified migration workflow on an authorized test database.

CREATE TABLE business_gst_profile (
    id TINYINT UNSIGNED NOT NULL,
    gstin CHAR(15) NOT NULL,
    legal_name VARCHAR(200) NOT NULL,
    trade_name VARCHAR(200) NULL,
    address_line_1 VARCHAR(200) NOT NULL,
    address_line_2 VARCHAR(200) NULL,
    city VARCHAR(100) NOT NULL,
    district VARCHAR(100) NULL,
    state_code CHAR(2) NOT NULL,
    pincode CHAR(6) NOT NULL,
    email VARCHAR(254) NULL,
    phone VARCHAR(30) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),
    CONSTRAINT uq_business_gst_profile_gstin UNIQUE (gstin),
    CONSTRAINT chk_business_gst_profile_singleton CHECK (id = 1),
    CONSTRAINT chk_business_gst_profile_gstin_format CHECK (
        gstin REGEXP '^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$'
    ),
    CONSTRAINT chk_business_gst_profile_state_matches_gstin CHECK (
        state_code = LEFT(gstin, 2)
    ),
    CONSTRAINT chk_business_gst_profile_pincode CHECK (
        pincode REGEXP '^[0-9]{6}$'
    )
);

CREATE TABLE purchase_tax_documents (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_id INT UNSIGNED NOT NULL,
    document_role VARCHAR(20) NOT NULL,
    document_type VARCHAR(30) NOT NULL,
    issuer_role VARCHAR(20) NOT NULL,
    document_number VARCHAR(50) NOT NULL,
    document_date DATE NOT NULL,

    supplier_gstin_snapshot CHAR(15) NULL,
    supplier_legal_name_snapshot VARCHAR(200) NOT NULL,
    supplier_trade_name_snapshot VARCHAR(200) NULL,
    supplier_address_snapshot VARCHAR(500) NOT NULL,
    supplier_state_code_snapshot CHAR(2) NULL,

    recipient_gstin_snapshot CHAR(15) NOT NULL,
    recipient_legal_name_snapshot VARCHAR(200) NOT NULL,
    recipient_trade_name_snapshot VARCHAR(200) NULL,
    recipient_address_snapshot VARCHAR(500) NOT NULL,
    recipient_state_code_snapshot CHAR(2) NOT NULL,
    place_of_supply_state_code CHAR(2) NOT NULL,

    reverse_charge_applicable BOOLEAN NOT NULL DEFAULT FALSE,
    rcm_supply_type VARCHAR(10) NULL,
    e_invoice_status VARCHAR(20) NOT NULL DEFAULT 'NOT_APPLICABLE',
    irn CHAR(64) NULL,
    acknowledgement_number VARCHAR(30) NULL,
    acknowledgement_date DATETIME NULL,
    signed_qr_payload LONGTEXT NULL,

    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    primary_purchase_scope INT UNSIGNED
        GENERATED ALWAYS AS (
            CASE WHEN document_role = 'PRIMARY' THEN purchase_id ELSE NULL END
        ) VIRTUAL,

    CONSTRAINT uq_purchase_tax_document_primary
        UNIQUE (primary_purchase_scope),
    CONSTRAINT uq_purchase_tax_document_owner
        UNIQUE (id, purchase_id),
    CONSTRAINT uq_purchase_tax_document_identity
        UNIQUE (purchase_id, document_type, document_number, document_date),

    CONSTRAINT fk_purchase_tax_document_purchase
        FOREIGN KEY (purchase_id)
        REFERENCES purchases(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_tax_document_role
        CHECK (document_role IN ('PRIMARY', 'SUPPORTING', 'ADJUSTMENT')),
    CONSTRAINT chk_purchase_tax_document_type
        CHECK (document_type IN (
            'TAX_INVOICE', 'BILL_OF_SUPPLY', 'CREDIT_NOTE',
            'DEBIT_NOTE', 'SELF_INVOICE'
        )),
    CONSTRAINT chk_purchase_tax_document_issuer
        CHECK (issuer_role IN ('SUPPLIER', 'RECIPIENT')),
    CONSTRAINT chk_purchase_tax_document_self_invoice_issuer
        CHECK (document_type <> 'SELF_INVOICE' OR issuer_role = 'RECIPIENT'),
    CONSTRAINT chk_purchase_tax_document_supplier_invoice_issuer
        CHECK (
            document_type NOT IN ('TAX_INVOICE', 'BILL_OF_SUPPLY')
            OR issuer_role = 'SUPPLIER'
        ),
    CONSTRAINT chk_purchase_tax_document_supplier_gstin
        CHECK (
            supplier_gstin_snapshot IS NULL
            OR supplier_gstin_snapshot REGEXP
                '^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$'
        ),
    CONSTRAINT chk_purchase_tax_document_supplier_state
        CHECK (
            supplier_state_code_snapshot IS NULL
            OR supplier_state_code_snapshot REGEXP '^[0-9]{2}$'
        ),
    CONSTRAINT chk_purchase_tax_document_recipient_gstin
        CHECK (
            recipient_gstin_snapshot REGEXP
                '^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$'
        ),
    CONSTRAINT chk_purchase_tax_document_recipient_state
        CHECK (
            recipient_state_code_snapshot REGEXP '^[0-9]{2}$'
            AND place_of_supply_state_code REGEXP '^[0-9]{2}$'
            AND recipient_state_code_snapshot = LEFT(recipient_gstin_snapshot, 2)
        ),
    CONSTRAINT chk_purchase_tax_document_rcm_supply_type
        CHECK (
            rcm_supply_type IS NULL
            OR rcm_supply_type IN ('RCMDOM', 'RCMIMP')
        ),
    CONSTRAINT chk_purchase_tax_document_self_invoice_rcm
        CHECK (
            document_type <> 'SELF_INVOICE'
            OR (reverse_charge_applicable = TRUE AND rcm_supply_type IS NOT NULL)
        ),
    CONSTRAINT chk_purchase_tax_document_e_invoice_status
        CHECK (e_invoice_status IN (
            'NOT_APPLICABLE', 'PENDING', 'REPORTED', 'CANCELLED'
        )),
    CONSTRAINT chk_purchase_tax_document_reported_irn
        CHECK (
            e_invoice_status <> 'REPORTED'
            OR (
                irn IS NOT NULL
                AND irn REGEXP '^[A-Fa-f0-9]{64}$'
                AND acknowledgement_number IS NOT NULL
                AND acknowledgement_date IS NOT NULL
            )
        )
);

CREATE INDEX idx_purchase_tax_documents_supplier_gstin
    ON purchase_tax_documents (supplier_gstin_snapshot);
CREATE INDEX idx_purchase_tax_documents_document_date
    ON purchase_tax_documents (document_date);

CREATE TABLE purchase_document_item_tax_details (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_tax_document_id INT UNSIGNED NOT NULL,
    purchase_item_id INT UNSIGNED NULL,
    purchase_id INT UNSIGNED NOT NULL,
    line_sequence INT UNSIGNED NOT NULL,
    hsn_sac_code VARCHAR(8) NOT NULL,
    invoice_description VARCHAR(255) NOT NULL,
    invoice_quantity DECIMAL(18,4) NOT NULL,
    invoice_uqc VARCHAR(10) NOT NULL,
    invoice_unit_price DECIMAL(18,8) NULL,
    taxable_value DECIMAL(12,2) NOT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_document_tax_line
        UNIQUE (purchase_tax_document_id, line_sequence),
    CONSTRAINT fk_purchase_document_tax_line_document
        FOREIGN KEY (purchase_tax_document_id, purchase_id)
        REFERENCES purchase_tax_documents(id, purchase_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_purchase_document_tax_line_item
        FOREIGN KEY (purchase_item_id, purchase_id)
        REFERENCES purchase_items(id, purchase_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_purchase_document_tax_line_sequence
        CHECK (line_sequence > 0),
    CONSTRAINT chk_purchase_document_tax_line_quantity
        CHECK (invoice_quantity > 0),
    CONSTRAINT chk_purchase_document_tax_line_unit_price
        CHECK (invoice_unit_price IS NULL OR invoice_unit_price >= 0),
    CONSTRAINT chk_purchase_document_tax_line_taxable_value
        CHECK (taxable_value >= 0)
);

DELIMITER $$

CREATE TRIGGER trg_purchase_tax_documents_no_update
BEFORE UPDATE ON purchase_tax_documents
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase tax document snapshots are immutable';
END$$

CREATE TRIGGER trg_purchase_tax_documents_no_delete
BEFORE DELETE ON purchase_tax_documents
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase tax document snapshots are immutable';
END$$

CREATE TRIGGER trg_purchase_document_item_tax_details_no_update
BEFORE UPDATE ON purchase_document_item_tax_details
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase item tax snapshots are immutable';
END$$

CREATE TRIGGER trg_purchase_document_item_tax_details_no_delete
BEFORE DELETE ON purchase_document_item_tax_details
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Purchase item tax snapshots are immutable';
END$$

DELIMITER ;
