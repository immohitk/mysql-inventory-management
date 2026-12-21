# Purchase Domain Contract

**Version:** 0.4.5.2  
**Status:** Proposed domain contract  
**Related design:** `docs/procurement-schema-design.md`  
**Related workflow:** `docs/package-conversion-workflow.md`

## 1. Purpose and Scope

This document defines the domain contract for package-aware purchase transactions.

It establishes the information a purchase must represent and the business rules that later purchase-service and persistence work must enforce.

The contract builds on the procurement schema design, supplier-offer lifecycle, package specifications, package contents, product variants and inventory-unit model.

This document defines expected domain behaviour. It is not an executable schema, migration, service implementation or GUI specification.

## 2. Purchase Header

A purchase represents one transaction with one supplier.

The purchase header must identify:

- The supplier.
- The purchase date.
- The transaction status.
- The purchase's financial total, according to the applicable invoice and charge rules.

### 2.1 Single-supplier rule

One purchase belongs to exactly one supplier unless the domain model is explicitly revised.

Every supplier offer referenced by a purchase line must belong to the same supplier as the purchase header.

A purchase must not combine offers from different suppliers under one header.

## 3. Purchase-Line Identity

Each purchase line represents a product purchased through a particular supplier offer and package specification.

The domain contract must support:

- Product identity.
- Optional sellable variant identity, where applicable.
- Supplier-offer identity.
- Package-specification identity.
- Ordered package count.
- Received physical package count.
- Actual received contents where separately measurable.
- Receipt packaging information.
- Package condition and discrepancy information.
- Verified package-content information.
- Invoice line amount.
- Explicit price basis.
- Resulting inventory quantity when it can be established safely.

### 3.1 Identity consistency

The selected supplier offer must belong to the purchase supplier.

The offer's product and package specification must match the purchase line.

Where a variant is selected, it must belong to the selected product.

The system must verify that the selected variant, package contents and product inventory unit are compatible before deriving inventory quantities.

A package specification must not be assumed to belong exclusively to one variant unless that relationship is explicitly established by the data model.

The system must not silently substitute another offer, package specification, product or variant.

### 3.2 Duplicate Purchase-Line Identity

A purchase must not contain two purchase lines with the same combination of:

- Supplier-offer identity.
- Package-specification identity.
- Product variant identity, where applicable.

Two lines with the same supplier offer and package specification, and with no variant selected on either line, are also duplicates.

A duplicate purchase line must be rejected with a clear validation error.

The service must not automatically merge duplicate lines or combine their ordered package counts.

Different product variants may be represented as separate purchase lines when all other identity and validation requirements are satisfied.

## 4. Ordered and Received Package Quantities

Ordered and received quantities are separate domain values.

- `ordered_package_count` represents the number of physical packages ordered.
- `received_package_count` represents the number of physical packages physically received.

These values must not be treated as interchangeable.

The received physical package count records delivery quantity. It does not, by itself, establish the actual usable contents or resulting inventory quantity.

Where package contents differ from their nominal specification, the actual received contents must be recorded separately when they can be measured or otherwise verified.

A partially filled package remains one physical package. Its reduced contents must not automatically be represented as a fractional physical package count.

The system must use verified receipt contents and applicable package rules when determining the quantity eligible for inventory.

### 4.1 Delivery discrepancies

The domain must represent:

- Complete delivery.
- Short delivery.
- Over-delivery.
- Partial delivery.
- A delivery with a quantity discrepancy.

A difference between ordered and received quantities does not automatically invalidate the purchase line.

The discrepancy must remain visible for later reconciliation.

The system must preserve the ordered quantity and actual received quantity independently. It must not silently replace the ordered quantity with the received quantity.

### 4.2 Fractional received quantities

Fractional received package counts are permitted only when the package type and receipt rules explicitly support fractional package units.

Whole-package-only formats must reject fractional received counts.

A partially filled or damaged physical package must not be treated as a fractional package count solely to represent reduced contents. Where actual contents can be measured, record those contents separately.

### 4.3 Inventory quantity boundary

`received_package_count` must not be used directly as the resulting base inventory quantity unless the package definition and receipt rules establish that the two quantities are equivalent.

The system must not derive inventory quantity from ordered package count.

Inventory quantity must be derived from verified received contents and valid unit conversions, subject to the package-condition and receipt-verification rules in Section 5 and Section 6.

## 5. Package Condition and Receipt Discrepancies

Package condition is distinct from package quantity and actual measured contents.

The domain must be able to distinguish:

- Intact packages.
- Damaged packages.
- Partially filled packages.
- Packages whose condition has not been verified.

A damaged or partially filled package must not automatically be treated as a complete, usable package.

### 5.1 Mixed package conditions

Packages within the same purchase line may have different conditions.

The domain must support recording condition information at an appropriate level:

- Individual-package level, where packages need to be distinguished separately.
- Receipt-group level, where a group of packages shares the same condition.

The chosen representation must preserve the total physical package count and must not imply that every package has the same condition when that is not true.

### 5.2 Condition and inventory treatment

Condition information and discrepancy records must remain distinct from the recorded physical package count.

A damaged, partially filled or unverified package must not automatically contribute its nominal full package contents to usable inventory.

Where actual contents can be measured or verified, those contents must be recorded separately and assessed under Section 6.

Condition and discrepancy information must not silently alter inventory quantity or financial values.

### 5.3 Implementation boundary

Detailed inspection, acceptance, rejection, damage assessment and discrepancy-resolution workflows are deferred to later implementation stages.

The purchase domain contract must nevertheless preserve enough information to support those workflows without losing the original delivery quantities or receipt-condition distinctions.

## 6. Package Contents and Inventory Quantity

Package specifications describe purchasable package configurations. Package contents define the quantities and relationships of their components.

The package-content catalogue represents the configured structure of a package. It must not, by itself, be treated as proof of the actual contents delivered in a purchase.

The system must distinguish:

- Catalogue-defined package contents.
- Package contents verified for the received delivery.
- Actual measured contents, where they differ from the nominal specification.
- The resulting quantity eligible for inventory.

Verified receipt information and explicitly supported unit conversions must be used to determine the resulting quantity in the product's inventory unit.

### 6.1 Inventory quantity rules

- Received physical package quantity is the starting point for receipt calculations, not ordered package quantity.
- Ordered quantity must never be used as a substitute for received quantity.
- Catalogue-defined package contents must be verified as applicable to the received package before they are used for inventory calculation.
- Existing package-content records must not automatically be interpreted as receipt verification.
- Required unit conversions must be explicitly available and dimensionally compatible.
- Undefined, incompatible or inconsistent conversions must not produce guessed quantities.
- A package form label alone must never imply a conversion factor.
- A package with unresolved or unverified contents must not silently generate a base inventory quantity.
- Nested package contents must be interpreted according to their recorded hierarchy and package specifications. The system must not assume that a package hierarchy alone proves the actual delivered quantities.
- Quantities must not be counted twice when expanding nested package contents or aggregating inventory quantities.

The resulting inventory quantity must have one authoritative calculation basis. The system must not maintain competing manually entered quantities for the same receipt.

### 6.2 Partial and damaged packages

A partially filled package may contribute inventory only when its actual received contents can be established through an explicitly supported measurement or receipt rule.

A damaged package must not automatically contribute its nominal full package contents.

Where actual contents differ from the catalogue specification, the receipt information must preserve the verified actual quantity rather than silently replacing it with the nominal quantity.

Where actual contents cannot be established reliably, the system must not guess the resulting inventory quantity.

The detailed calculation, acceptance and rejection rules belong to the purchase-service and stock-in stages.

### 6.3 Calculation and verification boundary

Package-content definitions, receipt verification and unit conversion serve different purposes:

- Package-content definitions describe the expected package structure.
- Receipt verification establishes which contents and quantities were actually received.
- Unit conversion establishes how verified quantities can be expressed in the product's inventory unit.

Only when the required package information, receipt verification and conversion basis are available may the system derive a resulting inventory quantity.

The calculation must account for applicable nested package quantities and conversions without inventing missing values or assuming that nominal contents were fully received.

The purchase domain must preserve enough information to explain the calculation basis and distinguish configured package contents from actual received contents.

Permanent stock movement and receipt history remain outside this stage, as defined by the roadmap.

## 7. Invoice Amount and Price Basis

Purchase price, invoice amount and inventory unit cost are distinct concepts.

The supplier offer's `purchase_price` represents the price for one complete package specification, as defined in the procurement schema design.

The supplier offer's minimum order quantity is expressed in packages.

### 7.1 Required financial information

The purchase domain must preserve:

- The selected supplier offer and its package-price basis.
- The supplier offer price applicable to the purchase.
- The price quantity basis, such as price per complete package.
- The invoice line amount as recorded or established from the supplier invoice.
- Discounts applicable to the purchase line.
- Applicable taxes and additional charges when represented by the financial model.
- The resulting unit-cost basis when it can be calculated safely.

The financial model must distinguish quoted offer prices from actual invoiced amounts.

### 7.2 Cost derivation

The system must not assume:

- One package equals one inventory unit.
- Supplier offer price is automatically a base-unit price.
- Invoice line amount is always package count multiplied by the current offer price.
- Product master `cost_price` is a substitute for the selected supplier offer price.
- Ordered quantity represents received quantity.
- Discounts, taxes or additional charges can be ignored when determining the applicable cost basis.

The invoice line amount must remain independently identifiable from the supplier offer price.

Where the invoice provides an explicit line amount, that amount must be preserved rather than silently reconstructed from current offer data.

### 7.3 Inventory unit cost

Inventory unit cost may be derived only when the financial amount and corresponding inventory quantity are both established using compatible and documented bases.

The calculation must account for the applicable discounts, taxes and charges according to the financial model.

If the actual received inventory quantity cannot be established, the system must not invent a resulting inventory unit cost.

A derived unit cost must retain its calculation basis and must not replace the original invoice values.

### 7.4 Historical price basis

The purchase must preserve the supplier offer price and price basis applicable when the purchase was made.

Later changes to supplier offers, package specifications, product master costs or other catalogue information must not silently change historical purchase amounts or derived costs.

## 8. Historical Transaction Data

A completed purchase must preserve the transaction facts that applied when it was recorded.

Historical purchase information must not change when master data, supplier offers, package specifications, package contents, unit conversions or product variants are edited later.

The eventual purchase persistence model must preserve the applicable transaction-time information, including:

- Supplier identity.
- Product and applicable variant identity.
- Supplier-offer and package-specification identity.
- Supplier offer price and its price basis at the time of purchase.
- Ordered and received physical package quantities.
- Actual received contents where measured or verified.
- Receipt packaging and relevant condition or discrepancy information.
- The package-content configuration and verification basis used for inventory calculation.
- The unit conversions and conversion basis used for inventory calculation.
- Invoice line amount and its price basis.
- Applicable discounts, taxes and additional charges.
- Derived inventory quantities and unit costs where established.
- The calculation basis and source values needed to explain derived quantities and costs.

Historical purchase values must not be recalculated from current supplier offers, current package contents, current unit conversions, current product cost prices or current variant metadata.

Where a value was not established at the time of purchase, the system must preserve that it was unavailable or unresolved rather than inventing a historical value later.

The detailed snapshot structure belongs to the historical snapshot stage.

## 9. Validation and Failure Boundaries

The domain contract requires validation of:

- Single-supplier consistency.
- Supplier-offer, product and package-specification identity.
- Supplier-offer eligibility under the applicable supplier-offer lifecycle rules.
- Variant-to-product consistency where a variant is used.
- Ordered and received physical package quantity validity.
- Eligibility for fractional received package quantities.
- Consistency between physical package counts and receipt-condition records.
- Package condition and delivery discrepancies.
- Package-content verification for the received delivery.
- Nested package-content interpretation and quantity aggregation.
- Unit compatibility and conversion availability.
- Conversion consistency and calculation prerequisites.
- Explicit supplier price and invoice quantity basis.
- Financial values and derivation prerequisites.
- Historical snapshot completeness for values established by the transaction.

An offer's approval or review information must not automatically be treated as valid evidence for its current package, price or minimum-order terms if those terms have subsequently changed. Eligibility must be evaluated according to the applicable supplier-offer lifecycle rules.

Invalid, inconsistent or unresolved information must not silently produce inventory quantities or derived costs.

The system must not silently substitute missing package contents, conversions, offer terms, invoice values or receipt measurements with guessed or unrelated values.

Validation must occur in the appropriate service and persistence boundaries. GUI validation alone is not sufficient to enforce domain rules.

Failures during purchase processing must not leave a partially persisted purchase or partially applied inventory update. Transaction coordination and rollback behaviour are defined in the atomic purchase transaction stage.

## 10. Implementation Boundaries

This document defines the domain contract only.

The following implementation responsibilities remain separate:

- **0.4.5.3 — Purchase service rules:** domain validation, package and offer consistency, receipt quantity rules and safe derivation prerequisites.
- **0.4.5.4 — Money and invoice totals:** financial precision, invoice line amounts, discounts, charges, taxes, totals and rounding.
- **0.4.5.5 — Historical snapshots:** persistence of transaction-time supplier, offer, package, quantity, price and applicable financial facts.
- **0.4.5.6 — Atomic purchase transaction:** coordinated persistence and transaction boundaries.
- **0.4.5.7 — Service and integration tests:** focused behavioural and isolated integration coverage.

This stage does not authorize schema migrations, database writes, purchase GUI changes, stock movement history or changes to the protected `inventory_db`.

## 11. Acceptance Criteria

The domain contract is complete when:

- One purchase is defined as belonging to one supplier.
- Purchase-line identity includes the required product, supplier-offer and package-specification relationships.
- Variant identity is supported without assuming an unestablished package-to-variant relationship.
- Ordered and received physical package quantities are distinct.
- Actual measured contents can be represented separately from physical package counts.
- Short delivery, over-delivery and partial delivery are representable.
- Fractional received package counts are conditional on package and receipt rules.
- Mixed package conditions can be represented without misrepresenting total received quantity.
- Package condition is distinct from physical quantity and actual measured contents.
- Catalogue-defined package contents are distinct from verified receipt contents.
- Nested package contents and unit conversions are interpreted without guessed quantities or double-counting.
- Inventory quantity is based on verified received contents and explicit, compatible conversions.
- Damaged, partially filled or unverified packages do not automatically contribute nominal full package contents.
- Supplier offer price, invoice line amount and derived inventory unit cost are distinct.
- Discounts, taxes and additional charges are handled according to the explicitly defined financial model.
- Unresolved quantity or price bases do not produce guessed results.
- Historical transaction facts and calculation bases are protected from later master-data changes.
- Invalid purchase processing cannot leave partial purchase or inventory updates.
- Implementation responsibilities remain aligned with the v0.4.5 roadmap.
- This stage remains a domain-contract exercise and does not authorize implementation or database changes.

## 12. Related Documentation

- `docs/procurement-schema-design.md`
- `docs/package-conversion-workflow.md`
- `docs/product-inventory-units.md`
- `docs/supplier-offer-service.md`
- `docs/purchase-repository-compatibility-audit.md`
