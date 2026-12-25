
CREATE TABLE purchase_item_receipt_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_item_id INT UNSIGNED NOT NULL,

    receipt_sequence INT UNSIGNED NOT NULL,
    revision_number INT UNSIGNED NOT NULL,
    corrects_receipt_snapshot_id INT UNSIGNED NULL,

    received_package_count DECIMAL(14,4) NOT NULL,
    verification_status VARCHAR(20) NOT NULL,

    received_at DATETIME NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes TEXT NULL,

    CONSTRAINT uq_purchase_receipt_revision
        UNIQUE (
            purchase_item_id,
            receipt_sequence,
            revision_number
        ),

    CONSTRAINT uq_purchase_receipt_owner
        UNIQUE (id, purchase_item_id),

    CONSTRAINT uq_purchase_receipt_sequence_owner
        UNIQUE (id, purchase_item_id, receipt_sequence),

    CONSTRAINT uq_purchase_receipt_successor
        UNIQUE (corrects_receipt_snapshot_id),

    CONSTRAINT fk_purchase_receipt_item
        FOREIGN KEY (purchase_item_id)
        REFERENCES purchase_items(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_receipt_correction
        FOREIGN KEY (
            corrects_receipt_snapshot_id,
            purchase_item_id,
            receipt_sequence
        )
        REFERENCES purchase_item_receipt_snapshots (
            id,
            purchase_item_id,
            receipt_sequence
        )
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_receipt_sequence
        CHECK (receipt_sequence > 0),

    CONSTRAINT chk_purchase_receipt_revision
        CHECK (revision_number > 0),

    CONSTRAINT chk_purchase_receipt_quantity
        CHECK (received_package_count > 0)
);


CREATE TABLE purchase_item_delivery_discrepancy_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    purchase_item_id INT UNSIGNED NOT NULL,
    receipt_snapshot_id INT UNSIGNED NULL,

    discrepancy_scope_id INT UNSIGNED
        GENERATED ALWAYS AS (
            COALESCE(receipt_snapshot_id, 0)
        ) STORED NOT NULL,

    discrepancy_sequence INT UNSIGNED NOT NULL,
    revision_number INT UNSIGNED NOT NULL,
    corrects_discrepancy_snapshot_id INT UNSIGNED NULL,

    discrepancy_type VARCHAR(40) NOT NULL,

    expected_package_count DECIMAL(14,4) NULL,
    received_package_count DECIMAL(14,4) NULL,
    discrepancy_package_count DECIMAL(14,4) NULL,

    verification_status VARCHAR(20) NOT NULL,
    resolution_status VARCHAR(20) NOT NULL,

    notes TEXT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_discrepancy_revision
        UNIQUE (
            purchase_item_id,
            discrepancy_scope_id,
            discrepancy_sequence,
            revision_number
        ),

    CONSTRAINT uq_purchase_discrepancy_owner
        UNIQUE (
            id,
            purchase_item_id,
            discrepancy_scope_id,
            discrepancy_sequence
        ),

    CONSTRAINT uq_purchase_discrepancy_successor
        UNIQUE (corrects_discrepancy_snapshot_id),

    CONSTRAINT fk_purchase_discrepancy_item
        FOREIGN KEY (purchase_item_id)
        REFERENCES purchase_items(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_discrepancy_receipt
        FOREIGN KEY (receipt_snapshot_id, purchase_item_id)
        REFERENCES purchase_item_receipt_snapshots
            (id, purchase_item_id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_discrepancy_correction
        FOREIGN KEY (
            corrects_discrepancy_snapshot_id,
            purchase_item_id,
            discrepancy_scope_id,
            discrepancy_sequence
        )
        REFERENCES purchase_item_delivery_discrepancy_snapshots (
            id,
            purchase_item_id,
            discrepancy_scope_id,
            discrepancy_sequence
        )
        ON UPDATE RESTRICT ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_discrepancy_sequence
        CHECK (discrepancy_sequence > 0),

    CONSTRAINT chk_purchase_discrepancy_revision
        CHECK (revision_number > 0),

    CONSTRAINT chk_purchase_discrepancy_expected
        CHECK (
            expected_package_count IS NULL
            OR expected_package_count >= 0
        ),

    CONSTRAINT chk_purchase_discrepancy_received
        CHECK (
            received_package_count IS NULL
            OR received_package_count >= 0
        ),

    CONSTRAINT chk_purchase_discrepancy_quantity
        CHECK (
            discrepancy_package_count IS NULL
            OR discrepancy_package_count >= 0
        )
);


CREATE TABLE purchase_item_condition_classification_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    receipt_snapshot_id INT UNSIGNED NOT NULL,

    revision_number INT UNSIGNED NOT NULL,
    supersedes_classification_id INT UNSIGNED NULL,

    classification_status VARCHAR(20) NOT NULL,

    notes TEXT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_condition_classification_revision
        UNIQUE (receipt_snapshot_id, revision_number),

    CONSTRAINT uq_purchase_condition_classification_owner
        UNIQUE (id, receipt_snapshot_id),

    CONSTRAINT uq_purchase_condition_classification_successor
        UNIQUE (supersedes_classification_id),

    CONSTRAINT fk_purchase_condition_classification_receipt
        FOREIGN KEY (receipt_snapshot_id)
        REFERENCES purchase_item_receipt_snapshots(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_condition_classification_supersession
        FOREIGN KEY (
            supersedes_classification_id,
            receipt_snapshot_id
        )
        REFERENCES purchase_item_condition_classification_snapshots (
            id,
            receipt_snapshot_id
        )
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_condition_classification_revision
        CHECK (revision_number > 0)
);


CREATE TABLE purchase_item_condition_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    classification_snapshot_id INT UNSIGNED NOT NULL,
    receipt_snapshot_id INT UNSIGNED NOT NULL,

    condition_code VARCHAR(30) NOT NULL,
    package_count DECIMAL(14,4) NOT NULL,

    notes TEXT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_condition_snapshot_code
        UNIQUE (classification_snapshot_id, condition_code),

    CONSTRAINT uq_purchase_condition_snapshot_owner
        UNIQUE (id, receipt_snapshot_id),

    CONSTRAINT fk_purchase_condition_snapshot_classification
        FOREIGN KEY (
            classification_snapshot_id,
            receipt_snapshot_id
        )
        REFERENCES purchase_item_condition_classification_snapshots (
            id,
            receipt_snapshot_id
        )
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_condition_snapshot_quantity
        CHECK (package_count > 0)
);


CREATE TABLE purchase_item_content_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,

    purchase_item_id INT UNSIGNED NOT NULL,
    receipt_snapshot_id INT UNSIGNED NOT NULL,

    condition_snapshot_id INT UNSIGNED NULL,

    package_snapshot_id INT UNSIGNED NULL,
    source_package_content_snapshot_id INT UNSIGNED NULL,

    content_identity_sequence INT UNSIGNED NOT NULL,
    revision_number INT UNSIGNED NOT NULL,
    corrects_content_snapshot_id INT UNSIGNED NULL,

    content_name_snapshot VARCHAR(150) NOT NULL,
    content_quantity DECIMAL(14,4) NULL,

    content_unit_id_snapshot INT UNSIGNED NULL,
    content_unit_name_snapshot VARCHAR(100) NULL,
    content_unit_code_snapshot VARCHAR(30) NULL,
    content_unit_type_snapshot VARCHAR(30) NULL,

    notes TEXT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_content_revision
        UNIQUE (
            receipt_snapshot_id,
            content_identity_sequence,
            revision_number
        ),

    CONSTRAINT uq_purchase_content_owner
        UNIQUE (
            id,
            receipt_snapshot_id,
            content_identity_sequence
        ),

    CONSTRAINT uq_purchase_content_successor
        UNIQUE (corrects_content_snapshot_id),

    CONSTRAINT fk_purchase_content_item
        FOREIGN KEY (purchase_item_id)
        REFERENCES purchase_items(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_content_receipt
        FOREIGN KEY (receipt_snapshot_id, purchase_item_id)
        REFERENCES purchase_item_receipt_snapshots
            (id, purchase_item_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_content_condition
        FOREIGN KEY (condition_snapshot_id, receipt_snapshot_id)
        REFERENCES purchase_item_condition_snapshots
            (id, receipt_snapshot_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_content_package
        FOREIGN KEY (package_snapshot_id, purchase_item_id)
        REFERENCES purchase_item_package_snapshots
            (id, purchase_item_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_content_source_node
        FOREIGN KEY (
            source_package_content_snapshot_id,
            package_snapshot_id
        )
        REFERENCES purchase_item_package_content_snapshots
            (id, package_snapshot_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_content_correction
        FOREIGN KEY (
            corrects_content_snapshot_id,
            receipt_snapshot_id,
            content_identity_sequence
        )
        REFERENCES purchase_item_content_snapshots (
            id,
            receipt_snapshot_id,
            content_identity_sequence
        )
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_content_identity_sequence
        CHECK (content_identity_sequence > 0),

    CONSTRAINT chk_purchase_content_revision
        CHECK (revision_number > 0),

    CONSTRAINT chk_purchase_content_quantity
        CHECK (
            content_quantity IS NULL
            OR content_quantity >= 0
        ),

    CONSTRAINT chk_purchase_content_unit_identity
        CHECK (
            (
                content_unit_name_snapshot IS NULL
                AND content_unit_code_snapshot IS NULL
                AND content_unit_type_snapshot IS NULL
            )
            OR
            (
                content_unit_name_snapshot IS NOT NULL
                AND content_unit_code_snapshot IS NOT NULL
                AND content_unit_type_snapshot IS NOT NULL
            )
        ),

    CONSTRAINT chk_purchase_content_source_package
        CHECK (
            source_package_content_snapshot_id IS NULL
            OR package_snapshot_id IS NOT NULL
        )
);


CREATE TABLE purchase_item_conversion_chains (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,

    purchase_item_id INT UNSIGNED NOT NULL,
    receipt_snapshot_id INT UNSIGNED NOT NULL,

    conversion_chain_sequence INT UNSIGNED NOT NULL,
    revision_number INT UNSIGNED NOT NULL,
    supersedes_conversion_chain_id INT UNSIGNED NULL,

    conversion_status VARCHAR(20) NOT NULL,

    source_quantity_numerator VARCHAR(255) NOT NULL,
    source_quantity_denominator VARCHAR(255) NOT NULL,

    target_quantity_numerator VARCHAR(255) NOT NULL,
    target_quantity_denominator VARCHAR(255) NOT NULL,

    source_unit_id_snapshot INT UNSIGNED NULL,
    source_unit_name_snapshot VARCHAR(100) NOT NULL,
    source_unit_code_snapshot VARCHAR(30) NOT NULL,
    source_unit_type_snapshot VARCHAR(30) NOT NULL,

    target_unit_id_snapshot INT UNSIGNED NULL,
    target_unit_name_snapshot VARCHAR(100) NOT NULL,
    target_unit_code_snapshot VARCHAR(30) NOT NULL,
    target_unit_type_snapshot VARCHAR(30) NOT NULL,

    total_factor_numerator VARCHAR(255) NOT NULL,
    total_factor_denominator VARCHAR(255) NOT NULL,

    notes TEXT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_conversion_chain_revision
        UNIQUE (
            purchase_item_id,
            receipt_snapshot_id,
            conversion_chain_sequence,
            revision_number
        ),

    CONSTRAINT uq_purchase_conversion_chain_owner
        UNIQUE (id, purchase_item_id),

    CONSTRAINT uq_purchase_conversion_chain_sequence_owner
    UNIQUE (
        id,
        purchase_item_id,
        receipt_snapshot_id,
        conversion_chain_sequence
    ),

    CONSTRAINT uq_purchase_conversion_chain_successor
        UNIQUE (supersedes_conversion_chain_id),

    CONSTRAINT fk_purchase_conversion_chain_item
        FOREIGN KEY (purchase_item_id)
        REFERENCES purchase_items(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_conversion_chain_receipt
        FOREIGN KEY (receipt_snapshot_id, purchase_item_id)
        REFERENCES purchase_item_receipt_snapshots
            (id, purchase_item_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT fk_purchase_conversion_chain_supersession
        FOREIGN KEY (
            supersedes_conversion_chain_id,
            purchase_item_id,
            receipt_snapshot_id,
            conversion_chain_sequence
        )
        REFERENCES purchase_item_conversion_chains (
            id,
            purchase_item_id,
            receipt_snapshot_id,
            conversion_chain_sequence
        )
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_conversion_chain_sequence
        CHECK (conversion_chain_sequence > 0),

    CONSTRAINT chk_purchase_conversion_chain_revision
        CHECK (revision_number > 0)
);


CREATE TABLE purchase_item_conversion_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,

    conversion_chain_id INT UNSIGNED NOT NULL,
    purchase_item_id INT UNSIGNED NOT NULL,

    step_sequence INT UNSIGNED NOT NULL,

    source_unit_id_snapshot INT UNSIGNED NULL,
    source_unit_name_snapshot VARCHAR(100) NOT NULL,
    source_unit_code_snapshot VARCHAR(30) NOT NULL,
    source_unit_type_snapshot VARCHAR(30) NOT NULL,

    target_unit_id_snapshot INT UNSIGNED NULL,
    target_unit_name_snapshot VARCHAR(100) NOT NULL,
    target_unit_code_snapshot VARCHAR(30) NOT NULL,
    target_unit_type_snapshot VARCHAR(30) NOT NULL,

    conversion_factor DECIMAL(18,8) NOT NULL,
    conversion_direction VARCHAR(20) NOT NULL,

    source_conversion_id_snapshot INT UNSIGNED NULL,

    applied_factor_numerator VARCHAR(255) NOT NULL,
    applied_factor_denominator VARCHAR(255) NOT NULL,

    notes TEXT NULL,
    captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_purchase_conversion_step
        UNIQUE (conversion_chain_id, step_sequence),

    CONSTRAINT uq_purchase_conversion_step_owner
        UNIQUE (id, conversion_chain_id),

    CONSTRAINT fk_purchase_conversion_step_chain
        FOREIGN KEY (conversion_chain_id, purchase_item_id)
        REFERENCES purchase_item_conversion_chains
            (id, purchase_item_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,

    CONSTRAINT chk_purchase_conversion_step_sequence
        CHECK (step_sequence > 0),

    CONSTRAINT chk_purchase_conversion_step_factor
        CHECK (conversion_factor > 0)
);
