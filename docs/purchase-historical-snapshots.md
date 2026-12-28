# Purchase Historical Snapshots

**Version:** 0.4.5.5
**Status:** Implemented in source; pending isolated MySQL migration verification
**Related documents:**

- `docs/purchase-domain-contract.md`
- `docs/purchase-service-rules.md`
- `docs/purchase-money-and-invoice-totals.md`
- `docs/procurement-schema-design.md`
- `docs/package-conversion-workflow.md`

---

## 1. Purpose and Scope

This document defines the historical persistence model required for package-aware purchase transactions.

Its purpose is to ensure that a purchase remains historically understandable even when supplier, offer, product, variant, package, unit, conversion or financial master data changes later.

The specification defines:

- Purchase header and line snapshot fields.
- Supplier-offer snapshots.
- Package-definition and package-content snapshots.
- Receipt, condition and actual-content snapshots.
- Conversion snapshots.
- Financial components and allocation records.
- Relationships, integrity requirements and immutability rules.
- Backward compatibility with existing purchase records.

This is a logical persistence specification. It does not define executable migrations, repository implementations, transaction orchestration or a permanent goods-receipt subsystem.

## 2. Historical Snapshot Principles

The following principles are mandatory:

1. Historical records must not depend on mutable master data for interpretation.
2. Original master IDs may be retained for traceability but must not be required to reconstruct historical values.
3. Snapshot records must be immutable after successful creation.
4. Missing or unverified information must remain explicitly unavailable.
5. Existing purchase records must remain readable without fabricated snapshots.
6. Historical values must never be reconstructed using current supplier offers, package specifications, conversion rules or product master values.
7. Ordered, received, measured and inventory quantities must remain distinct.
8. Historical financial amounts must retain their original calculation basis.
9. Snapshot creation and purchase persistence must eventually be coordinated atomically under v0.4.5.6.

## 3. Purchase Header Additions

Proposed nullable additions to `purchases`:

| Column                   | Proposed type  | Purpose                               |
| ------------------------ | -------------- | ------------------------------------- |
| `supplier_name_snapshot` | `VARCHAR(150)` | Supplier name at transaction time     |
| `currency_code`          | `CHAR(3)`      | Transaction currency, where supported |

The current financial model supports one explicitly identified ISO 4217 currency per purchase and uses two-decimal monetary quantization with `Decimal("0.01")`. Multi-currency accounting, automatic currency conversion and variable currency minor-unit precision are outside the current model. Monetary persistence precision must remain consistent with the financial specification and must be verified against the existing schema before DDL.

The existing supplier reference, purchase date, status and total amount remain unchanged.

## 4. Purchase Line Additions

Existing columns must remain unchanged:

- `quantity`
- `unit_cost`
- `subtotal`

Proposed nullable additions to `purchase_items`:

| Column                              | Proposed type               | Purpose                                                  |
| ----------------------------------- | --------------------------- | -------------------------------------------------------- |
| `variant_id`                        | Pending schema verification | Original variant reference                               |
| `supplier_offer_id`                 | Pending schema verification | Selected supplier offer reference                        |
| `package_specification_id`          | Pending schema verification | Selected package reference                               |
| `ordered_package_count`             | `DECIMAL(14,4)`             | Ordered physical package count                           |
| `invoice_line_amount`               | `DECIMAL(12,2)`             | Invoice line amount                                      |
| `price_basis`                       | `VARCHAR(40)`               | Explicit quoted price basis                              |
| `product_sku_snapshot`              | `VARCHAR(100)`              | Historical product SKU                                   |
| `product_name_snapshot`             | `VARCHAR(150)`              | Historical product name                                  |
| `selected_package_snapshot_version` | `INT UNSIGNED NULL`         | Exact package snapshot version selected for the purchase |

All additions must remain nullable for legacy compatibility.

New package-aware purchases must enforce their required values through the purchase service.

Original ID types and foreign-key decisions must be verified against supported schema definitions before DDL.

Fractional ordered package counts are permitted only when the package type and purchase rules explicitly allow fractional physical packages.

### Variant Identity Snapshots

When a variant is selected for a purchase line, preserve its transaction-time descriptive identity independently of the mutable variant catalogue.

Proposed additional columns:

| Column                               | Proposed type        | Purpose                                      |
| ------------------------------------ | -------------------- | -------------------------------------------- |
| `variant_name_snapshot`              | `VARCHAR(150)`       | Historical variant name                      |
| `variant_sku_snapshot`               | `VARCHAR(50)`        | Historical variant SKU                       |
| `variant_barcode_snapshot`           | `VARCHAR(100) NULL`  | Historical barcode, when available           |
| `variant_brand_id_snapshot`          | `INT UNSIGNED NULL`  | Original brand ID, informational             |
| `variant_brand_name_snapshot`        | `VARCHAR(150)`       | Historical brand name                        |
| `variant_content_quantity_snapshot`  | `DECIMAL(14,4) NULL` | Historical declared variant content quantity |
| `variant_content_unit_id_snapshot`   | `INT UNSIGNED NULL`  | Original content unit ID, informational      |
| `variant_content_unit_name_snapshot` | `VARCHAR(100) NULL`  | Historical content unit name                 |
| `variant_content_unit_code_snapshot` | `VARCHAR(30) NULL`   | Historical content unit code                 |
| `variant_content_unit_type_snapshot` | `VARCHAR(30) NULL`   | Historical content unit type                 |

Rules:

- When no variant is selected, all variant snapshot fields remain NULL.
- Optional barcode, content quantity and content-unit values remain NULL when unavailable.
- A missing content quantity or unit must not be interpreted as zero or reconstructed from current master data.
- Variant-to-product consistency must be validated before snapshot persistence.
- Variant content metadata describes the selected sellable presentation; it does not independently establish an inventory conversion.
- Original IDs are retained for traceability only. Historical interpretation must use captured descriptive values.
- These fields preserve the variant information available at purchase time; they do not imply that package specifications belong exclusively to a variant.
- When variant content metadata is supplied, `variant_content_quantity_snapshot` and the complete corresponding content-unit identity must be captured together.
- When variant content metadata is unavailable, `variant_content_quantity_snapshot`, `variant_content_unit_id_snapshot`, `variant_content_unit_name_snapshot`, `variant_content_unit_code_snapshot` and `variant_content_unit_type_snapshot` must all remain NULL.
- A supplied `variant_content_quantity_snapshot` must be greater than zero, consistent with the source variant constraint.
- The purchase service must validate the quantity-and-unit pairing before snapshot persistence; database snapshot values must not silently fill missing metadata.
- The historical brand ID and brand name must be captured from the selected variant's associated brand, not independently selected or inferred from the product's available brands.

## 5. Supplier Offer Snapshots

### 5.1 `purchase_item_offer_snapshots`

One immutable offer snapshot belongs to one purchase line.

Proposed columns:

| Column                       | Proposed type   | Purpose                          |
| ---------------------------- | --------------- | -------------------------------- |
| `id`                         | `INT UNSIGNED`  | Primary key                      |
| `purchase_item_id`           | `INT UNSIGNED`  | Owning purchase line             |
| `source_supplier_offer_id`   | `INT UNSIGNED`  | Original offer ID, informational |
| `offer_price_snapshot`       | `DECIMAL(12,2)` | Selected offer price             |
| `offer_moq_snapshot`         | `DECIMAL(12,4)` | Minimum order quantity           |
| `offer_price_basis_snapshot` | `VARCHAR(40)`   | Original price basis             |
| `captured_at`                | `DATETIME`      | Snapshot capture time            |

Required relationship:

- Foreign key to the owning purchase line.
- Unique `purchase_item_id`, reflecting the current domain contract's one-selected-offer-per-line rule.

The snapshot must preserve the offer terms actually used for the purchase. It must not read current offer values when displaying historical purchases.

Supplier identity is captured at purchase-header level.

The purchase service must validate that:

- The selected offer belongs to the purchase supplier.
- The offer's product matches the purchase line product.
- The offer's package specification matches the selected package.
- A selected variant belongs to the selected product.

These checks must be performed against the selected transaction inputs before snapshot persistence. The service must not silently substitute another offer, product, package or variant.

Original offer IDs are retained for traceability only. Historical interpretation must use captured offer values.

The current procurement model defines `purchase_price` as the price for one complete package specification. This is the applicable supplier-offer price basis; it is not stored as a separate configurable field in the current `supplier_offers` schema.

The historical offer snapshot must preserve this explicit package-price basis independently of the invoice line amount. It must not imply that the supplier offer price is a per-unit, per-item or inventory-base-unit price.

## 6. Package Definition Snapshots

### 6.1 `purchase_item_package_snapshots`

One package snapshot represents the package definition selected for a purchase line.

Proposed columns:

| Column                            | Proposed type  | Purpose                           |
| --------------------------------- | -------------- | --------------------------------- |
| `id`                              | `INT UNSIGNED` | Primary key                       |
| `purchase_item_id`                | `INT UNSIGNED` | Owning purchase line              |
| `snapshot_version`                | `INT UNSIGNED` | Snapshot version                  |
| `source_package_specification_id` | `INT UNSIGNED` | Original master ID, informational |
| `package_name_snapshot`           | `VARCHAR(150)` | Historical package name           |
| `package_form_id_snapshot`        | `INT UNSIGNED` | Original form ID, informational   |
| `package_form_name_snapshot`      | `VARCHAR(100)` | Historical form name              |
| `captured_at`                     | `DATETIME`     | Capture time                      |

Required constraints:

- Foreign key to `purchase_items`.
- Unique `(purchase_item_id, snapshot_version)`.

Snapshot versions are immutable. A corrected or newly captured definition must create a new version rather than silently overwrite an existing snapshot.

The purchase workflow must identify the exact snapshot version used for its transaction.

The purchase line must identify the exact package snapshot version used for the transaction through `selected_package_snapshot_version`.

The selected version must belong to that purchase line. The relationship must be enforced through an appropriate composite foreign key or equivalent service validation.

A package snapshot version must never be inferred by selecting the latest available version during historical reads.

Where composite foreign keys are used, the referenced package snapshot must expose a corresponding unique ownership key, such as `(purchase_item_id, snapshot_version)`.

The selected version must be checked against the owning purchase line.

## 7. Nested Package Content Snapshots

### 7.1 `purchase_item_package_content_snapshots`

This table preserves the complete package-content hierarchy.

Proposed columns:

| Column                                     | Proposed type       | Purpose                                                              |
| ------------------------------------------ | ------------------- | -------------------------------------------------------------------- |
| `id`                                       | `INT UNSIGNED`      | Primary key                                                          |
| `package_snapshot_id`                      | `INT UNSIGNED`      | Owning package snapshot                                              |
| `parent_snapshot_id`                       | `INT UNSIGNED NULL` | Parent node within the same snapshot                                 |
| `source_package_content_id`                | `INT UNSIGNED`      | Original content ID, informational                                   |
| `sequence_number`                          | `INT UNSIGNED NULL` | Captured sibling ordering, when determinable                         |
| `quantity`                                 | `DECIMAL(14,4)`     | Quantity per parent component                                        |
| `unit_id_snapshot`                         | `INT UNSIGNED`      | Original unit ID                                                     |
| `unit_name_snapshot`                       | `VARCHAR(100)`      | Historical unit name                                                 |
| `unit_code_snapshot`                       | `VARCHAR(30)`       | Historical unit code                                                 |
| `unit_type_snapshot`                       | `VARCHAR(30)`       | Historical unit type                                                 |
| `package_form_id_snapshot`                 | `INT UNSIGNED NULL` | Original form ID                                                     |
| `package_form_name_snapshot`               | `VARCHAR(100) NULL` | Historical form name                                                 |
| `nested_package_specification_id_snapshot` | `INT UNSIGNED NULL` | Original nested package ID                                           |
| `nested_package_name_snapshot`             | `VARCHAR(150) NULL` | Historical nested package name                                       |
| `ordering_source`                          | `VARCHAR(20) NULL`  | Distinguishes source-defined ordering from capture-assigned ordering |

### 7.2 Hierarchy requirements

The snapshot must preserve:

- Every captured node.
- Parent-child relationships.
- Root nodes.
- Quantities and their units.
- Nested package identities.
- Captured ordering, where supported by the source model.

A child quantity represents the quantity required per one unit of its parent component.

The snapshot must not flatten the hierarchy in a way that loses the original relationships.

Multiple root nodes must be supported unless source-schema verification establishes a stricter rule.

Ordering rules:

- The current source schema does not define package-content ordering. Therefore, `SOURCE` ordering is unavailable unless a future or separately verified source explicitly provides it.
- Ordering assigned during snapshot capture must use `CAPTURE` and must not be represented as original source-defined ordering.
- Unknown ordering must preserve both `sequence_number` and `ordering_source` as `NULL`.
- A non-NULL `sequence_number` must have an `ordering_source` of `CAPTURE` under the current source schema.
- `SOURCE` may be used only if a separately verified source later provides an explicit ordering field.
- Sibling sequence numbers must be unique within the same parent and package snapshot when ordering is available.
- Root-node sequence numbers must be unique within the owning package snapshot when ordering is available.
- Root nodes share one ordering scope within their package snapshot.
- NULL sequence numbers do not participate in ordering uniqueness.
- Capture-assigned ordering must never be represented as original source-defined ordering.
- Historical ordering must not be reconstructed from current master data.
- Every captured content quantity must be non-NULL and greater than zero, matching the source package-content constraint.
- Snapshot creation must reject zero or negative content quantities; it must not silently normalize them.

### 7.3 Self-referencing integrity

The proposed content table requires:

- A composite unique key `(id, package_snapshot_id)`.
- A composite self-referencing foreign key `(parent_snapshot_id, package_snapshot_id)` referencing `(id, package_snapshot_id)`.

This prevents a node from referencing a parent in another package snapshot.

The database constraint does not prevent cycles. The snapshot creation service must validate acyclicity and reject invalid parent chains.

No historical read may depend on current `package_contents`, package forms, units or nested package master records.

## 8. Receipt Snapshots

### 8.1 `purchase_item_receipt_snapshots`

One record represents one delivery group against a purchase line.

Proposed columns:

| Column                       | Proposed type       | Purpose                    |
| ---------------------------- | ------------------- | -------------------------- |
| `id`                         | `INT UNSIGNED`      | Primary key                |
| `purchase_item_id`           | `INT UNSIGNED`      | Owning purchase line       |
| `receipt_reference_snapshot` | `VARCHAR(100) NULL` | Delivery reference         |
| `received_at`                | `DATETIME NULL`     | Receipt time               |
| `received_package_count`     | `DECIMAL(14,4)`     | Physical package count     |
| `verification_status`        | `VARCHAR(30)`       | Receipt verification state |
| `notes_snapshot`             | `TEXT NULL`         | Historical receipt notes   |
| `captured_at`                | `DATETIME`          | Capture time               |

A purchase line may have multiple receipt groups.

The total received physical package count is derived from its receipt groups. Do not store another independently editable received total.

- `received_package_count` must be greater than zero for a recorded receipt group.
- Fractional physical package counts are permitted only when the package type and receipt rules explicitly support fractional package units.
- Whole-package-only formats must reject fractional received counts.
- A partially filled or damaged physical package remains one physical package. Reduced or damaged contents must be represented through actual-content and condition snapshots, not by reducing the physical package count.
- The sum of receipt-group physical package counts represents the purchase line's received physical package count. It must not be independently editable as a competing value.

Derived receipt classification status values:

- `NOT_STARTED`: No package-condition classification has been recorded.
- `INCOMPLETE`: Some, but not all, received physical packages have been classified.
- `COMPLETE`: All received physical packages have been classified.

The status describes classification completeness only. It does not indicate package acceptance, rejection or inventory eligibility.

Condition classification status is derived from the effective classification revision. When no classification revision exists, the receipt's classification status is `NOT_STARTED`.

### 8.2 `purchase_item_delivery_discrepancy_snapshots`

The discrepancy model uses a separate snapshot table.

Proposed columns:

| Column                      | Proposed type        | Purpose                                           |
| --------------------------- | -------------------- | ------------------------------------------------- |
| `id`                        | `INT UNSIGNED`       | Primary key                                       |
| `purchase_item_id`          | `INT UNSIGNED`       | Owning purchase line                              |
| `receipt_snapshot_id`       | `INT UNSIGNED NULL`  | Related receipt, when receipt-specific            |
| `discrepancy_scope`         | `VARCHAR(20)`        | LINE or RECEIPT                                   |
| `discrepancy_type`          | `VARCHAR(30)`        | Discrepancy category                              |
| `expected_package_count`    | `DECIMAL(14,4) NULL` | Historical expected quantity                      |
| `received_package_count`    | `DECIMAL(14,4) NULL` | Historical received quantity                      |
| `discrepancy_package_count` | `DECIMAL(14,4) NULL` | Historical discrepancy quantity                   |
| `verification_status`       | `VARCHAR(30)`        | Whether the discrepancy has been verified         |
| `resolution_status`         | `VARCHAR(30)`        | Whether and how the discrepancy has been resolved |
| `notes_snapshot`            | `TEXT NULL`          | Historical explanation                            |
| `captured_at`               | `DATETIME`           | Capture time                                      |

The discrepancy model must represent at least:

- `SHORT`: Received quantity is below the explicitly captured expected quantity.
- `OVER`: Received quantity exceeds the explicitly captured expected quantity.
- `QUANTITY_MISMATCH`: A quantitative difference exists but its direction or classification is not yet established.
- `QUANTITY_MISMATCH` is a provisional classification used only while the direction or classification of a quantitative difference remains unresolved. Once established, it should be classified as `SHORT` or `OVER`.
- `NON_QUANTITATIVE`: A discrepancy exists without a valid package-count comparison.

Complete delivery with no discrepancy does not require a discrepancy record.

Discrepancy classification must not automatically reject or invalidate the purchase line.

A LINE-level discrepancy represents the cumulative comparison for the purchase line at capture time. Its expected and received quantities must be explicitly captured.

A RECEIPT-level discrepancy must use an explicitly assigned expected quantity for that receipt. It must not infer the expected quantity by dividing or otherwise deriving the purchase-line order quantity.

The receipt, when present, must belong to the same purchase line.

Multiple discrepancy records may exist to preserve separate observations or corrections. Historical records must not be silently overwritten.

The discrepancy type and scope must be validated consistently by the service and persistence model.

### Discrepancy integrity requirements

- A LINE-level discrepancy must have `receipt_snapshot_id` set to NULL.
- A RECEIPT-level discrepancy must reference an existing receipt snapshot.
- A referenced receipt must belong to the same `purchase_item_id` as the discrepancy.
- Quantitative discrepancy comparisons must use explicitly captured expected and received quantities expressed on the same package-count basis.
- When both comparison quantities are available, the discrepancy magnitude must agree with their absolute difference.
- When either comparison quantity is unavailable, `discrepancy_package_count` must remain NULL unless an independently verified discrepancy magnitude is explicitly available.
- A discrepancy magnitude must never be inferred from incomplete or incompatible quantity information.
- When both comparison quantities are available and equal, a quantitative discrepancy record must not claim a non-zero discrepancy magnitude.
- SHORT and OVER discrepancy types must identify the direction of the difference. The stored discrepancy quantity represents its magnitude, not a signed quantity.
- Non-quantitative discrepancies must not be assigned fabricated quantities.
- Multiple discrepancy observations and corrections must remain historically preserved. Existing records must not be silently overwritten.
- Verification and resolution states must remain distinguishable; recording a discrepancy does not automatically mean it has been resolved.

### Verification and resolution status

The following status values are proposed for the initial snapshot model.

`verification_status`:

- `UNVERIFIED`: The recorded discrepancy has not yet been checked.
- `VERIFIED`: The recorded discrepancy details have been checked and confirmed.

`resolution_status`:

- `OPEN`: No resolution has been recorded.
- `RESOLVED`: A resolution has been recorded.

Status rules:

- A discrepancy may be `VERIFIED` while remaining `OPEN`.
- Recording a discrepancy does not automatically verify or resolve it.
- `RESOLVED` does not imply supplier payment, replacement, credit issuance or any other specific commercial outcome.
- Status changes must preserve the historical discrepancy observations.
- Detailed resolution actions, approval workflows and supplier settlement remain outside this milestone.

## 9. Package Condition Snapshots

### 9.1 `purchase_item_condition_classification_snapshots`

This table represents one immutable condition-classification revision for one receipt group.

Each revision contains the complete recorded condition breakdown applicable at the time it was captured. It includes every package assigned a condition category in that revision. Any unclassified remainder is derived from the receipt's physical package count and the aggregate classified package count; it is not represented by a condition record.

A correction creates a new revision rather than modifying an existing revision.

Proposed logical fields:

- `id`: Classification revision identifier.
- `receipt_snapshot_id`: Owning receipt group.
- `revision_number`: Sequential revision number within the receipt.
- `supersedes_classification_snapshot_id`: Optional reference to the preceding revision.
- `classification_status`: `INCOMPLETE` or `COMPLETE`. `NOT_STARTED` is represented by the absence of a classification revision.
- `captured_at`: Revision capture time.

The first revision has no preceding revision.

Every subsequent revision must preserve the complete condition breakdown, not merely the changed condition counts.

Only the latest recorded revision in the valid sequential revision chain is effective for current condition-count reconciliation, regardless of whether its `classification_status` is `INCOMPLETE` or `COMPLETE`. Earlier revisions remain immutable historical observations and must not contribute to current condition-count reconciliation.

Revision numbers must be unique within a receipt and must increase sequentially.

Revision integrity requirements:

- The first classification revision for a receipt must have `revision_number = 1` and a NULL `supersedes_classification_snapshot_id`.
- Every subsequent revision must have a revision number exactly one greater than the preceding revision.
- Each subsequent revision must directly reference the immediately preceding revision through `supersedes_classification_snapshot_id`.
- The referenced preceding revision must belong to the same receipt.
- A classification revision must not supersede itself or create a circular reference.
- A revision must not have multiple successor revisions.

### 9.2 `purchase_item_condition_snapshots`

This table records condition breakdowns within a specific classification revision.

Proposed columns:

| Column                       | Proposed type   | Purpose                             |
| ---------------------------- | --------------- | ----------------------------------- |
| `id`                         | `INT UNSIGNED`  | Primary key                         |
| `classification_snapshot_id` | `INT UNSIGNED`  | Owning classification revision      |
| `condition_code`             | `VARCHAR(30)`   | Condition category                  |
| `package_count`              | `DECIMAL(14,4)` | Physical packages in this condition |
| `notes_snapshot`             | `TEXT NULL`     | Historical notes                    |

Proposed condition codes:

- `INTACT`
- `DAMAGED`
- `PARTIALLY_FILLED`
- `UNVERIFIED`

`UNVERIFIED` represents a physical package that has been included in the condition breakdown but whose condition has not yet been verified. It counts toward the classified package total.

An unclassified remainder represents physical packages that have not yet been assigned any condition category. It must not be represented by an `UNVERIFIED` condition record.

These two states must remain distinct when calculating classification completeness.

The exact accepted values must be enforced consistently by the service and persistence model.

Classification and reconciliation requirements:

- Every condition record must reference an existing classification revision.
- The referenced classification revision must belong to the same receipt whose physical package count is used for reconciliation.
- Every recorded classification revision must contain at least one condition record. A receipt without a classification revision is `NOT_STARTED`.
- Every condition record must have a `package_count` greater than zero.
- Multiple records with the same condition code may be permitted to preserve separate observations or notes. Their counts must be aggregated within the owning classification revision.
- Condition categories must represent mutually exclusive physical package counts. A physical package must be counted in exactly one condition category within a revision.
- The aggregate classified package count is the sum of all condition-record package counts belonging to that revision. Records belonging to superseded revisions must never contribute to the current aggregate.
- Classification completeness is represented exclusively by the `classification_status` of the owning classification revision.
- `COMPLETE` requires the aggregate classified package count to equal the receipt's physical package count.
- `INCOMPLETE` requires the aggregate classified package count to be greater than zero and strictly less than the receipt's physical package count.
- The aggregate classified package count must never exceed the receipt's physical package count.
- The unclassified remainder is the difference between the receipt's physical package count and the aggregate classified package count. It must remain identifiable as unclassified and must not be silently assigned to another condition category.
- `UNVERIFIED` represents packages assigned a condition category whose condition has not yet been verified. These packages count toward the aggregate classified package count.
- An unclassified remainder must not be represented by an `UNVERIFIED` condition record.
- Fractional condition package counts are permitted only when the corresponding receipt and package rules support fractional physical package counts.
- Condition classification must not imply acceptance, rejection, inventory posting or financial adjustment.
- Condition information must not silently alter financial amounts or inventory quantities.

Detailed inspection, acceptance, rejection and discrepancy-resolution workflows remain deferred.

## 10. Actual Received Content Snapshots

### 10.1 `purchase_item_content_snapshots`

This table stores actual measured or verified contents of a receipt.

Proposed columns:

| Column                               | Proposed type        | Purpose                                                      |
| ------------------------------------ | -------------------- | ------------------------------------------------------------ |
| `id`                                 | `INT UNSIGNED`       | Primary key                                                  |
| `receipt_snapshot_id`                | `INT UNSIGNED`       | Owning receipt                                               |
| `condition_snapshot_id`              | `INT UNSIGNED NULL`  | Associated condition record within a classification revision |
| `source_package_content_snapshot_id` | `INT UNSIGNED NULL`  | Corresponding package snapshot node                          |
| `content_name_snapshot`              | `VARCHAR(150)`       | Historical content identity                                  |
| `quantity`                           | `DECIMAL(14,4) NULL` | Actual measured quantity                                     |
| `unit_id_snapshot`                   | `INT UNSIGNED NULL`  | Original unit ID                                             |
| `unit_name_snapshot`                 | `VARCHAR(100) NULL`  | Historical unit name                                         |
| `unit_code_snapshot`                 | `VARCHAR(30) NULL`   | Historical unit code                                         |
| `unit_type_snapshot`                 | `VARCHAR(30) NULL`   | Historical unit type                                         |
| `verification_status`                | `VARCHAR(30)`        | Measurement verification state                               |
| `captured_at`                        | `DATETIME`           | Capture time                                                 |
| `purchase_item_id`                   | `INT UNSIGNED`       | Owning purchase line                                         |
| `package_snapshot_id`                | `INT UNSIGNED NULL`  | Package snapshot containing the referenced source node       |

Requirements and relationship integrity:

- Actual content must remain distinct from nominal package contents.
- A catalogue or package-specification quantity must never be represented as a verified actual receipt measurement.
- An unavailable measurement must remain unavailable.
- A condition association must reference a condition record belonging to a classification revision associated with the same receipt snapshot.
- The condition association identifies the exact historical condition record associated with the actual-content record. It must not be automatically redirected when a later classification revision supersedes that revision.
- A source package-content association must reference a node belonging to the identified package snapshot.
- The package snapshot, receipt snapshot and actual-content record must belong to the same purchase line.
- The `purchase_item_id` must match the purchase item owning the referenced receipt snapshot.
- When `source_package_content_snapshot_id` is present, `package_snapshot_id` must also be present.
- When `source_package_content_snapshot_id` is NULL, `package_snapshot_id` must remain NULL unless a separately documented relationship requires it.
- Actual content may be recorded independently of a source package-content association. The absence of that association must not prevent preservation of an independently measured quantity.
- Missing optional associations must remain NULL. They must not be guessed or reconstructed from mutable master data.
- Composite foreign keys should enforce ownership relationships wherever practical. Where the database cannot enforce the complete ownership chain, the purchase service must validate it before persistence.

### 10.2 Measurement Integrity

- A NULL quantity represents a measurement that is unavailable or has not been verified. It must never be interpreted as zero.
- A NULL quantity must not carry a `VERIFIED` status or imply that a measurement was completed.
- A non-NULL quantity must be non-negative and must have an explicit verification status.
- A zero quantity, when permitted by the measurement domain, must be represented explicitly as zero and must not be used to represent an unavailable measurement.
- A non-NULL quantity must have a complete historical unit identity, including the captured unit name, unit code and unit type.
- The original unit ID must be retained when available and supported by the verified source schema.
- When quantity is NULL, any available unit identity may be preserved. Unavailable unit identity fields must remain NULL and must not be inferred from current master data.
- Verification status must distinguish an unverified measurement from a verified measurement. Exact accepted status values remain subject to domain review.
- A non-NULL quantity may be marked `VERIFIED` only when the measurement was actually performed and verified.
- A measurement must not be marked verified solely because a quantity was copied from a package specification, catalogue or other nominal source.
- The purchase service must reject inconsistent measurement and ownership references before persistence.

## 11. Conversion Snapshots

### 11.1 `purchase_item_conversion_chains`

This table identifies one ordered conversion sequence applied to an actual-content record or another explicitly identified quantity basis.

Proposed columns:

| Column                      | Proposed type         | Purpose                                                       |
| --------------------------- | --------------------- | ------------------------------------------------------------- |
| `id`                        | `INT UNSIGNED`        | Primary key                                                   |
| `purchase_item_id`          | `INT UNSIGNED`        | Owning purchase line                                          |
| `content_snapshot_id`       | `INT UNSIGNED NULL`   | Related actual-content snapshot, where applicable             |
| `chain_sequence`            | `INT UNSIGNED NULL`   | Ordering of independent conversion chains, where determinable |
| `conversion_purpose`        | `VARCHAR(40)`         | Purpose of the conversion                                     |
| `source_quantity`           | `DECIMAL(28,12)`      | Initial quantity before conversion                            |
| `source_unit_id_snapshot`   | `INT UNSIGNED`        | Original source unit ID                                       |
| `source_unit_name_snapshot` | `VARCHAR(100)`        | Historical source unit name                                   |
| `source_unit_code_snapshot` | `VARCHAR(30)`         | Historical source unit code                                   |
| `source_unit_type_snapshot` | `VARCHAR(30)`         | Historical source unit type                                   |
| `target_quantity`           | `DECIMAL(28,12) NULL` | Final converted quantity, when resolved                       |
| `target_unit_id_snapshot`   | `INT UNSIGNED NULL`   | Original target unit ID, when resolved                        |
| `target_unit_name_snapshot` | `VARCHAR(100) NULL`   | Historical target unit name, when resolved                    |
| `target_unit_code_snapshot` | `VARCHAR(30) NULL`    | Historical target unit code, when resolved                    |
| `target_unit_type_snapshot` | `VARCHAR(30) NULL`    | Historical target unit type, when resolved                    |
| `chain_status`              | `VARCHAR(20)`         | `COMPLETE` or `UNRESOLVED`                                    |
| `captured_at`               | `DATETIME`            | Capture time                                                  |

Required constraints and relationships:

- Foreign key to the owning purchase line.
- Optional relationship to the actual-content snapshot.
- The actual-content snapshot, when present, must belong to the same purchase line.
- A conversion chain must have a unique identity.
- Where `chain_sequence` is available, its uniqueness scope must be the owning purchase line.
- Unknown chain ordering must remain `NULL`; it must not be invented.
- The chain's initial quantity and unit must be preserved independently of current unit master data.
- The final quantity and unit must be present for a `COMPLETE` chain.
- An `UNRESOLVED` chain must retain its known source information while leaving unavailable final quantity or target-unit information `NULL`.

The conversion purpose must identify the intended result, such as inventory quantity derivation. It must not imply that a conversion was successful when the chain remains unresolved.

### 11.2 `purchase_item_conversion_snapshots`

This table preserves the individual conversion steps actually applied within a conversion chain.

Proposed columns:

| Column                      | Proposed type    | Purpose                              |
| --------------------------- | ---------------- | ------------------------------------ |
| `id`                        | `INT UNSIGNED`   | Primary key                          |
| `conversion_chain_id`       | `INT UNSIGNED`   | Owning conversion chain              |
| `step_number`               | `INT UNSIGNED`   | Position within the conversion chain |
| `source_quantity`           | `DECIMAL(28,12)` | Input quantity                       |
| `source_unit_id_snapshot`   | `INT UNSIGNED`   | Original source unit ID              |
| `source_unit_name_snapshot` | `VARCHAR(100)`   | Historical source unit name          |
| `source_unit_code_snapshot` | `VARCHAR(30)`    | Historical source unit code          |
| `source_unit_type_snapshot` | `VARCHAR(30)`    | Historical source unit type          |
| `target_quantity`           | `DECIMAL(28,12)` | Output quantity                      |
| `target_unit_id_snapshot`   | `INT UNSIGNED`   | Original target unit ID              |
| `target_unit_name_snapshot` | `VARCHAR(100)`   | Historical target unit name          |
| `target_unit_code_snapshot` | `VARCHAR(30)`    | Historical target unit code          |
| `target_unit_type_snapshot` | `VARCHAR(30)`    | Historical target unit type          |
| `conversion_factor`         | `DECIMAL(28,12)` | Applied conversion factor            |
| `conversion_source`         | `VARCHAR(40)`    | Source or rule used                  |
| `captured_at`               | `DATETIME`       | Capture time                         |

Required constraints:

- Foreign key to `purchase_item_conversion_chains`.
- Unique `(conversion_chain_id, step_number)`.
- Step numbering begins at one and is sequential within each chain.
- Every step belongs to exactly one conversion chain.
- The chain owns the actual-content association; individual steps must not duplicate that association.
- Step input and output units must be preserved independently of current unit master records.

### 11.3 Conversion Chain Requirements

The design must preserve:

1. Every applied conversion step.
2. Each step's input quantity, factor and output quantity.
3. Source and target unit identities independently of current unit master records.
4. Conversion order within each chain.
5. The initial source quantity and unit.
6. The final target quantity and unit when conversion is complete.
7. The purpose and resolution status of each chain.
8. The relationship between a conversion chain and its actual-content record, where applicable.

Multiple independent conversion chains must be distinguishable.

Step numbering must be scoped to its conversion chain, not globally to the purchase line.

The final target quantity and unit must be preserved as historical results. They must not be reconstructed from current conversion rules.

Incompatible, ambiguous or unavailable conversions must remain unresolved. An unresolved chain must not be represented as a completed conversion with a guessed result.

Do not infer mass-to-volume or other incompatible conversions.

`DECIMAL(28,12)` is a provisional persistence candidate, not a finalized precision decision.

Final precision must be verified against:

- The conversion service's supported numeric range.
- Fraction and Decimal conversion behaviour.
- Maximum supported input quantities and conversion factors.
- Intermediate calculation precision.
- Required persistence and reconstruction accuracy.

Any precision reduction must be explicitly documented and tested.

### 11.4 Conversion Integrity and Reconciliation

- Every COMPLETE conversion chain must contain at least one conversion step.
- Step numbering must begin at 1 and remain sequential without gaps within a chain.
- The first step's source quantity and unit must match the chain's initial source quantity and unit.
- Each subsequent step's source quantity and unit must match the immediately preceding step's target quantity and unit.
- The final step's target quantity and unit must match the chain's stored final target quantity and unit.
- The conversion factor must be explicitly defined as the multiplier applied to the source quantity to produce the target quantity.
- Conversion factors must be positive and non-zero.
- Each step's stored output must be consistent with its stored input and conversion factor, subject to the explicitly documented calculation and rounding rules.
- A COMPLETE chain must have a fully reconciled sequence and final result.
- An UNRESOLVED chain may preserve known conversion steps and source information, but must not claim a verified final result.
- Conversion chains and their steps must preserve the exact applied historical values. They must not be recalculated using subsequently modified conversion rules.
- The service must reject inconsistent step sequences, incompatible units and invalid chain ownership before persistence.
- The final precision and rounding strategy remain subject to the verification requirements in section 11.3.

## 12. Financial Component Snapshots

### 12.1 `purchase_financial_components`

This table records applied discounts, additional charges and taxes.

Proposed columns:

| Column                      | Proposed type        | Purpose                                        |
| --------------------------- | -------------------- | ---------------------------------------------- |
| `id`                        | `INT UNSIGNED`       | Primary key                                    |
| `purchase_id`               | `INT UNSIGNED`       | Owning purchase                                |
| `purchase_item_id`          | `INT UNSIGNED NULL`  | Owning line for line-level components          |
| `component_level`           | `VARCHAR(20)`        | `HEADER` or `LINE`                             |
| `component_type`            | `VARCHAR(30)`        | Discount, charge or tax                        |
| `component_code_snapshot`   | `VARCHAR(40) NULL`   | Historical component code                      |
| `component_name_snapshot`   | `VARCHAR(100)`       | Historical component name                      |
| `calculation_method`        | `VARCHAR(20)`        | Fixed or percentage                            |
| `rate_snapshot`             | `DECIMAL(9,6) NULL`  | Applied percentage rate                        |
| `tax_code_snapshot`         | `VARCHAR(30) NULL`   | Historical tax code                            |
| `tax_name_snapshot`         | `VARCHAR(100) NULL`  | Historical tax name                            |
| `taxable_basis`             | `DECIMAL(18,8) NULL` | Explicit taxable basis                         |
| `amount`                    | `DECIMAL(12,2)`      | Applied monetary amount                        |
| `captured_at`               | `DATETIME`           | Capture time                                   |
| `component_sequence`        | `INT UNSIGNED`       | Order in which the component was applied       |
| `allocation_basis_snapshot` | `DECIMAL(18,8) NULL` | Historical calculation basis, where applicable |

### 12.2 Component Ownership and Ordering

Ownership rules:

- Header-level components belong to a purchase.
- Line-level components belong to a purchase item.
- A line-level component's purchase item must belong to the same purchase identified by `purchase_id`.
- `component_level` must agree with whether `purchase_item_id` is present.

The proposed model uses a non-null `purchase_id` and a nullable `purchase_item_id`.

The persistence design should support composite ownership relationships:

- `purchase_items`: unique `(id, purchase_id)`.
- `purchase_financial_components`: unique `(id, purchase_id)`.
- A line-level component references `(purchase_item_id, purchase_id)` against the corresponding purchase-item ownership key.

A database CHECK constraint should enforce the relationship between `component_level` and `purchase_item_id` where supported. Equivalent service validation is required regardless.

`component_sequence` preserves the order of applied components. Historical financial reconstruction must not depend on the current ordering of configuration records.

`component_sequence` must uniquely identify the application order of components within the same calculation scope. Header-level components use the purchase as their ordering scope; line-level components use the owning purchase item. Independent purchase lines may reuse sequence values. The sequence must preserve the actual historical application order and must not imply an order between independent calculations.

`allocation_basis_snapshot` preserves the relevant historical basis when required by the calculation method. It must not be populated with an invented or inferred value.

### 12.3 Financial Interpretation

The model must preserve the distinction between:

- Original merchandise amount.
- Line and header discounts.
- Net merchandise purchase amount.
- Additional allocated charges.
- Taxable basis and tax amounts.
- Final invoice total.

Landed amount is net merchandise purchase amount plus applicable allocated additional charges.

Taxes are excluded from landed amount.

The model must preserve the financial calculation rules defined in `docs/purchase-money-and-invoice-totals.md`.

Taxability must never be reconstructed from current tax configuration.

`rate_snapshot` is the single field representing the applied rate for any percentage-based component, including percentage-based tax components.

For tax components, `tax_code_snapshot` and `tax_name_snapshot` preserve tax identity, while `rate_snapshot` preserves the applied percentage rate.

A fixed-value component must have `rate_snapshot` set to `NULL`.

The same applied percentage rate must not be duplicated in a separate tax-rate field.

## 13. Financial Component Allocations

### 13.1 `purchase_financial_component_allocations`

This table records how header-level financial components were allocated to purchase lines.

Proposed columns:

| Column                    | Proposed type        | Purpose                                                                  |
| ------------------------- | -------------------- | ------------------------------------------------------------------------ |
| `id`                      | `INT UNSIGNED`       | Primary key                                                              |
| `financial_component_id`  | `INT UNSIGNED`       | Financial component                                                      |
| `purchase_item_id`        | `INT UNSIGNED`       | Receiving purchase line                                                  |
| `allocation_basis`        | `VARCHAR(40)`        | Allocation method                                                        |
| `allocated_amount`        | `DECIMAL(12,2)`      | Allocated monetary amount                                                |
| `captured_at`             | `DATETIME`           | Capture time                                                             |
| `purchase_id`             | `INT UNSIGNED`       | Owning purchase                                                          |
| `allocation_basis_amount` | `DECIMAL(18,8) NULL` | Historical per-line amount used as the allocation basis, when applicable |

Required constraints:

- Foreign key to the financial component.
- Foreign key to the purchase item.
- Unique `(financial_component_id, purchase_item_id)`.
- Allocation ownership must remain within the same purchase.

The allocation basis method and the historical basis amount are distinct values. The method identifies how allocation was performed; the amount records the actual per-line basis used.

Where an allocation method does not use a per-line monetary or numeric basis, `allocation_basis_amount` must remain `NULL`.

Historical allocation reconstruction must not depend on current purchase line amounts or mutable financial configuration.

The preferred ownership design uses:

- A unique `(id, purchase_id)` key on financial components.
- A unique `(id, purchase_id)` key on purchase items.
- Composite allocation foreign keys:
  `(financial_component_id, purchase_id)` and
  `(purchase_item_id, purchase_id)`.

This ensures the allocated component and receiving purchase item belong to the same purchase.

Allocation amounts must reconcile to the original component amount according to the applicable allocation rules.

The allocation basis and source amounts must be retained or reconstructible from historical purchase data. Where the allocation method uses a per-line basis, the historical basis amount must be preserved.

Allocation reconciliation belongs to service validation, not an assumption that a foreign key can enforce arithmetic.

Header-level financial components may be allocated to purchase lines only when their component type and allocation rules permit line allocation.

Line-level financial components must not be allocated again as header-level components.

### 13.2 Historical Allocation Reconciliation

- Header-level discounts, fixed header-level taxes and header-level additional charges that are allocated to purchase lines must preserve the original component amount independently from individual allocated amounts.
- For these allocated components, the sum of line allocations must reconcile exactly to the original header-level component amount using the applicable deterministic allocation and rounding rules.
- The allocation method must preserve the actual method applied at purchase time.
- Where proportional allocation is used, preserve the historical eligible allocation basis for each participating purchase line.
- Only eligible positive-net-value purchase lines may participate in proportional allocation.
- Zero-value and fully discounted lines must not receive arbitrary allocations.
- Preserve the deterministic monetary rounding and remainder-reconciliation results defined in `docs/purchase-money-and-invoice-totals.md`.
- Where stable purchase-line ordering is used to resolve allocation ties, the historical ordering basis must remain reproducible.
- Allocated amounts must remain distributions of their original financial component. They must not be counted again as independent financial components.
- Historical allocation reconstruction must not depend on current purchase-line amounts, mutable financial configuration or current allocation rules.
- Allocation reconciliation and arithmetic consistency must be validated by the purchase service before persistence.

## 14. Relationship Summary

| Parent                             | Child                                     | Relationship                        |
| ---------------------------------- | ----------------------------------------- | ----------------------------------- |
| `purchases`                        | `purchase_items`                          | One-to-many                         |
| `purchase_items`                   | `purchase_item_offer_snapshots`           | One-to-one                          |
| `purchase_items`                   | `purchase_item_package_snapshots`         | One-to-many by snapshot version     |
| `purchase_item_package_snapshots`  | `purchase_item_package_content_snapshots` | One-to-many                         |
| Package content snapshot           | Package content snapshot                  | Self-reference within same snapshot |
| `purchase_items`                   | `purchase_item_receipt_snapshots`         | One-to-many                         |
| Receipt snapshots                  | Condition classification snapshots        | One-to-many                         |
| Condition classification snapshots | Condition snapshots                       | One-to-many                         |
| Receipt snapshots                  | Actual content snapshots                  | One-to-many                         |
| Condition snapshots                | Actual content snapshots                  | Optional association                |
| `purchase_items`                   | Delivery discrepancy snapshots            | One-to-many                         |
| Receipt snapshots                  | Delivery discrepancy snapshots            | Optional association                |
| `purchase_items`                   | Conversion chains                         | One-to-many                         |
| Conversion chains                  | Conversion snapshots                      | One-to-many, ordered by step number |
| `purchases`                        | Financial components                      | One-to-many                         |
| `purchase_items`                   | Financial components                      | Optional line ownership             |
| Financial components               | Financial allocations                     | One-to-many                         |
| `purchase_items`                   | Financial allocations                     | One-to-many                         |

### 14.1 Delivery Discrepancy Snapshot Relationship

The authoritative proposed columns, data types, discrepancy categories, scope rules, verification status, resolution status and reconciliation requirements for `purchase_item_delivery_discrepancy_snapshots` are defined in Section 8.2.

This subsection defines only the relationship requirements and must not introduce a separate or conflicting schema definition.

Required relationships and rules:

- Every discrepancy record belongs to exactly one purchase line.
- An optional receipt association must belong to the same purchase line.
- `LINE` scope requires a NULL `receipt_snapshot_id`.
- `RECEIPT` scope requires a non-NULL receipt reference belonging to the same purchase line.
- Receipt-level expected quantities must be explicitly assigned for comparison. They must not be inferred by dividing the ordered quantity across receipts.
- Line-level cumulative values must represent the comparison basis as captured at that time.
- Unknown comparison values must remain NULL.
- Multiple discrepancy records must be allowed so later observations or corrections do not overwrite earlier historical assessments.
- Discrepancy records must remain independent of package-condition classifications. A condition classification must not automatically create or resolve a delivery discrepancy.

All relationships must preserve historical interpretation without requiring current mutable master data.

### 14.2 Cross-Relationship Ownership Constraints

The relationship summary must preserve the following ownership and association rules:

- Every receipt, package, offer, condition-classification, condition, actual-content, discrepancy and conversion snapshot must belong to its intended purchase line.
- Every condition classification revision must belong to a receipt snapshot associated with the intended purchase line.
- A condition snapshot must reference a classification revision belonging to a receipt on the same purchase line.
- An actual-content snapshot's optional condition association must belong to the same receipt as the actual-content snapshot.
- An actual-content snapshot's optional source package-content association must belong to its specified package snapshot.
- The referenced package snapshot and receipt must belong to the same purchase line as the actual-content snapshot.
- A conversion chain's optional actual-content association must reference content belonging to the same purchase line.
- A delivery discrepancy's optional receipt association must belong to the same purchase line. `LINE` scope requires a NULL receipt reference; `RECEIPT` scope requires an existing receipt reference.
- A financial component and its allocated purchase line must belong to the same purchase.
- Financial allocations must reference allocatable header-level components. Line-level financial components must not be allocated again as header-level components.
- Composite foreign keys should enforce same-owner relationships wherever practical. Remaining cross-record and arithmetic consistency rules must be validated by the purchase service before persistence.

These relationships must remain valid independently of current mutable master data.

## 15. Immutability and Historical Read Rules

After a purchase and its snapshots are successfully persisted:

- Snapshot values must not be silently overwritten.
- Corrective information must be represented through an explicitly designed correction or new snapshot mechanism.
- Historical reads must use snapshot fields rather than current master names, prices or package definitions.
- A missing snapshot must not trigger automatic reconstruction from current data.
- Snapshot deletion must follow the purchase retention and deletion policy.
- Repository methods must make the distinction between historical snapshot reads and current master-data reads explicit.

The service layer must validate snapshot ownership and consistency before persistence.

## 16. Legacy Purchase Compatibility

Existing purchase records predate the package-aware snapshot model.

Therefore:

1. New columns must remain nullable where necessary.
2. Existing `quantity`, `unit_cost` and `subtotal` semantics must remain unchanged.
3. Historical purchases must remain readable without snapshot rows.
4. Existing purchase values must not be reconstructed from current offers or package definitions.
5. Existing IDs and purchase history must be preserved.
6. New package-aware purchase workflows must enforce their own required snapshot fields.
7. Legacy and package-aware records must be distinguishable without guessing based on missing values alone.

Any migration must be additive and preserve existing purchase data.

## 17. Decimal Precision and Financial Consistency

All persisted decimal types must be verified against the financial and conversion services before DDL.

The proposed types in this document are design candidates, not permission to reduce calculation precision.

Important requirements:

- Monetary amounts follow the financial service's rounding rules.
- Taxable bases must retain sufficient precision for the supported financial calculation model.
- Conversion inputs, factors and outputs must retain sufficient precision to reconstruct applied steps.
- Physical package counts and actual content measurements must preserve their distinct meanings.
- Persistence rounding must not silently change historical financial calculations.
- Allocation amounts must reconcile to their parent component.
- Nullable financial and conversion values must remain unavailable where their calculation basis or result is unknown.
- A `NULL` quantity or allocation basis must not be interpreted as zero.

The final DDL must explicitly document any precision reduction between calculation and persistence boundaries.

## 18. Deferred Functionality

The following are outside this milestone:

- Atomic purchase transaction orchestration.
- Full purchase service integration.
- Permanent goods-receipt subsystem.
- Stock movement and inventory valuation workflows.
- Detailed inspection, acceptance and rejection workflows.
- Discrepancy resolution and supplier returns.
- Configurable tax master and advanced GST workflows.
- Automatic product master cost-price updates.
- Retrospective reconstruction of legacy snapshots.

These must not be pulled into this milestone without an explicit roadmap revision.

## 19. Pre-DDL Verification Checklist

Before creating migration SQL, verify:

- [ ] Product variant primary-key type and relationship.
- [ ] Unit primary-key type and available name, code and unit-type fields.
- [ ] Package form primary-key type and available name field.
- [ ] Package-content primary-key type and actual supported columns.
- [ ] Whether package contents have a persisted sibling-order field.
- [ ] Whether nested package specification references exist in all supported schema versions.
- [ ] Supplier-offer primary-key type and actual price/MOQ definitions.
- [ ] Purchase and purchase-item primary-key types across supported schema versions.
- [ ] Financial component ownership and composite relationship feasibility.
- [ ] Actual-content-to-condition relationship enforcement.
- [ ] Actual-content-to-package-snapshot relationship enforcement.
- [ ] Delivery discrepancy snapshot ownership and optional receipt relationship.
- [ ] Delivery discrepancy scope and comparison-basis rules.
- [ ] Conversion-chain ownership and optional actual-content relationship.
- [ ] Conversion-chain sequence and step-number uniqueness.
- [ ] Conversion-chain final-result consistency with its ordered steps.
- [ ] Nullable target quantity and target-unit handling for unresolved conversions.
- [ ] Package-content root ordering and sibling-order uniqueness scope.
- [ ] Unknown package-content ordering remains nullable.
- [ ] Financial percentage rate is represented only once by `rate_snapshot`.
- [ ] Fixed financial components retain a NULL rate.
- [ ] Financial taxable-basis precision compatibility.
- [ ] Historical allocation-basis amount remains nullable when not applicable.
- [ ] Allocation ownership and same-purchase relationship enforcement.
- [ ] Conversion decimal range compatibility.
- [ ] Legacy schema compatibility and additive migration requirements.
- [ ] Index and foreign-key naming consistency.
- [ ] Snapshot immutability and ownership validation strategy.
- [ ] Financial component sequence uniqueness is scoped separately to the purchase for header-level components and the purchase item for line-level components.
- [ ] Financial allocations are restricted to eligible header-level components; line-level components cannot be allocated again.
- [ ] `LINE` discrepancies require a NULL receipt reference, while `RECEIPT` discrepancies require a receipt belonging to the same purchase line.

No live database inspection, migration execution or schema modification is authorized by this specification.

## 20. Acceptance Criteria

The historical snapshot milestone is complete only when:

- [ ] Supplier identity is preserved at transaction time.
- [ ] Selected offer terms are preserved.
- [ ] Product and optional variant identity are preserved.
- [ ] Package identity and form are preserved.
- [ ] Nested package hierarchy can be reconstructed without current package master data.
- [ ] Multiple receipt groups are representable.
- [ ] Physical package counts remain distinct from actual contents.
- [ ] Condition classifications and discrepancies remain historically available.
- [ ] Actual measured contents are distinguishable from nominal catalogue contents.
- [ ] Applied conversions can be reconstructed step by step.
- [ ] Discounts, charges and taxes retain their applied values and bases.
- [ ] Financial allocations reconcile with their parent components.
- [ ] Historical reads do not depend on current mutable master data.
- [ ] Snapshot relationships and ownership constraints are documented.
- [ ] Legacy purchases remain compatible.
- [ ] No existing purchase history is rewritten or fabricated.
- [ ] Unavailable actual measurements remain NULL and are not interpreted as zero.
- [ ] Delivery discrepancies remain distinguishable from package conditions.
- [ ] Independent conversion chains and their ordered steps can be reconstructed.
- [ ] Historical per-line financial allocation basis amounts are preserved where applicable.
- [ ] Source-defined, capture-assigned and unknown package ordering remain distinguishable.
- [ ] Supplier, offer, product, package and variant identity consistency is validated.

## 21. Completion Definition

This document defines the proposed historical snapshot persistence model for v0.4.5.5.

It is not considered implementation-complete merely because the document exists.

Completion requires:

1. Source-schema verification.
2. Final approval of column types and relationships.
3. Migration design and compatibility review.
4. Snapshot persistence implementation.
5. Focused tests for historical independence and integrity.
6. Verification against the v0.4.5.5 roadmap acceptance criteria.

Atomic purchase transaction coordination and broader service integration remain assigned to v0.4.5.6 and v0.4.5.7 respectively.

## 22. Implemented Persistence and Immutability Notes

The current implementation stores purchase-time supplier identity and currency on
`purchases`, and stores selected offer/package identity, product/variant identity,
ordered package count, invoice line amount and price basis on `purchase_items`.
Dedicated snapshot tables preserve selected offer terms, package-definition
versions and nested content, financial components and allocations, receipt and
discrepancy revisions, condition classifications, actual measured contents, and
conversion chains with ordered steps.

`PurchaseRepository.get_purchase_historical_snapshot()` reads these persisted
facts grouped by snapshot role. It intentionally avoids joins to mutable product,
supplier, supplier-offer, package-specification, unit and variant master tables.
The repository currently returns grouped raw database rows; callers are
responsible for interpreting the documented column order.

Migration 013 makes the twelve dedicated snapshot tables append-only by
rejecting `UPDATE` and `DELETE`. Migration 014 protects inline purchase header
and line snapshot fields after their initial `LEGACY` to `PACKAGE_AWARE`
capture, prevents deletion of package-aware purchase headers and lines, and
rejects insertion of allocations against line-level financial components. The selected package snapshot version may be linked once after the
package snapshot graph has been inserted. Operational purchase fields such as
status and total amount remain updateable. Migration 014 also rejects financial
allocation rows whose parent component is not header-level.

The service writes all inline purchase-item identity fields in one initial
update. It then inserts the package snapshot graph and links its version; it does
not issue a second update to the captured product/variant identity fields.
Financial snapshot persistence validates precision and allocation reconciliation
before issuing writes and leaves transaction commit/rollback to its caller.

Verification to date includes automated unit, repository, SQL-structure and
migration-runner tests. The local environment used for this implementation does
not provide a running MySQL server/client, so the trigger DDL and full migration
chain have not been executed against MySQL in this session. The isolated MySQL
integration tests remain skipped unless the project's explicitly configured
test database is available. Do not treat mocked or SQL-structure tests as live
MySQL integration evidence.
