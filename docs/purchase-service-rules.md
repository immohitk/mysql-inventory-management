# Purchase Service Rules

**Version:** 0.4.5.3
**Status:** Proposed service specification
**Roadmap:** v0.4.5 — Purchase Domain and Persistence Refactor
**Previous milestone:** v0.4.5.2 — Package-Aware Purchase Domain Contract

**Related documents**

- `docs/purchase-domain-contract.md`
- `docs/purchase-repository-compatibility-audit.md`
- `docs/procurement-schema-design.md`
- `docs/package-conversion-workflow.md`
- `docs/product-inventory-units.md`

---

## 1. Purpose

This document defines the business rules, validation responsibilities, calculation boundaries and transaction requirements for the package-aware purchase service.

The objective is to evolve the existing legacy purchase workflow into a purchase workflow that correctly handles:

- Supplier offers and package specifications.
- Product and optional variant identity.
- Ordered and received package quantities.
- Verified package contents.
- Inventory-unit conversion.
- Invoice amounts and financial calculations.
- Historical purchase facts.
- Atomic purchase persistence and inventory updates.

This document defines expected service behaviour. It does not authorize implementation or database changes.

## 2. Service Responsibilities

The purchase service is responsible for coordinating the complete purchase operation.

Its responsibilities include:

1. Validating purchase-level information.
2. Validating supplier-offer and product identity.
3. Validating package and optional variant relationships.
4. Validating ordered and received quantities.
5. Coordinating package-content verification and inventory quantity calculation.
6. Validating financial inputs and calculation bases.
7. Preparing purchase data for persistence.
8. Coordinating purchase header, purchase lines and inventory updates.
9. Ensuring failures do not leave partial purchase or stock updates.
10. Preserving the transaction facts and calculation inputs required for historical records.

The service must not delegate essential business validation exclusively to the GUI.

## 3. Purchase-Level Validation

### 3.1 Supplier

- Every purchase must reference exactly one valid supplier.
- A purchase cannot contain supplier offers belonging to different suppliers.
- The supplier must exist when the purchase is validated.
- Supplier identity must remain consistent across all purchase lines.

### 3.2 Purchase Date

- Purchase date must be validated before persistence.
- The service must reject invalid date values.
- The selected date must be preserved as part of the purchase record.

### 3.3 Purchase Items

- A purchase must contain at least one valid purchase line.
- Every line must have a valid product and supplier-offer relationship.
- Invalid or incomplete lines must prevent purchase creation.
- Empty, malformed or incomplete item data must produce clear validation errors.

Numeric identifiers and quantity inputs must reject boolean values, even where the programming language treats booleans as integer-compatible values. Identifiers must satisfy their positive-integer requirements, while quantities must follow their respective package and receipt precision rules.

## 4. Supplier Offer and Product Validation

Each purchase line must identify the supplier offer used to purchase the product.

The service must verify:

1. The supplier offer exists.
2. The offer belongs to the purchase supplier.
3. The offer belongs to the selected product.
4. The offer references the selected package specification.
5. The offer satisfies the applicable active and approval lifecycle rules.
6. The package specification exists and is valid for the intended operation.

The service must not silently substitute another offer or package specification.

### 4.1 Offer Approval Consistency

An existing approval or review record must not automatically be treated as valid when the underlying offer terms have changed.

The service rules must account for changes to:

- Package specification.
- Purchase price.
- Minimum order quantity.
- Other terms that form part of the approval evidence.

The applicable offer lifecycle must establish whether the offer remains eligible for purchase.

The service must not invent an approval status or treat the presence of review evidence as proof that current offer terms were approved.

The exact evidence invalidation and re-review mechanism must be defined alongside the supplier-offer lifecycle implementation.

### 4.2 Minimum Order Quantity

- Minimum order quantity must be evaluated using the supplier offer's package-based quantity basis.
- The ordered package count must be compared with the offer's minimum order quantity.
- The service must not compare MOQ against resulting base inventory quantity.
- Fractional MOQ handling must follow the offer's defined numeric precision and package rules.

## 5. Product Variant Validation

A purchase line may optionally identify a product variant.

When a variant is supplied:

- The variant must exist.
- The variant must belong to the selected product.
- The variant must satisfy the applicable active-state rules.
- Its content metadata must be treated as usable only when sufficiently verified.
- Variant metadata must not automatically be interpreted as package conversion evidence.

The service must not assume that a package specification belongs exclusively to one variant unless the data model explicitly establishes that relationship.

A variant selection must not silently change the selected supplier offer or package specification.

### 5.1 Duplicate Purchase-Line Validation

Before persisting purchase lines, the service must check for duplicate purchase-line identities.

Two lines are duplicates when all of the following match:

- Supplier-offer identity.
- Package-specification identity.
- Product variant identity.

Two absent variant identities are considered matching.

The service must:

- Reject duplicate purchase lines with a clear validation error.
- Preserve the original line without modifying its package count.
- Never silently merge duplicate lines.
- Allow different variants as separate lines when other validation requirements are satisfied.

## 6. Quantity and Package Rules

### 6.1 Ordered Package Count

- Represents the physical package quantity ordered.
- Must be positive.
- Must respect the package type's fractional-count rules.
- Fractional ordered package counts must follow explicitly defined
  package-ordering rules and must not be inferred from receipt rules.
- Must be evaluated against MOQ using the same package basis.

### 6.2 Received Package Count

- Represents the physical package quantity actually received.
- Must be recorded independently of ordered quantity.
- Must not be inferred from resulting inventory quantity.
- Must preserve discrepancies between ordered and received quantities.

### 6.2.1 Zero and Partial Receipt

- A received package count of zero must not be interpreted as a completed physical receipt.
- The service rules must distinguish an order awaiting delivery from a receipt with zero received packages.
- Partial receipts must preserve the original ordered quantity and the actual quantity received.
- The rules must not assume that every purchase is received in a single delivery.
- Whether multiple receipts against one purchase are supported must be explicitly established by the applicable receipt workflow and persistence design.
- A zero-received purchase must not generate inventory credit.

### 6.3 Actual Received Contents

The service must distinguish:

- Physical packages received.
- Catalogue package contents.
- Verified received contents.
- Actual measured contents.
- Resulting inventory quantity.

Catalogue definitions must not automatically be treated as proof of actual delivery.

Where actual contents are incomplete, damaged, partially filled or unverified, the service must not automatically credit the nominal full package quantity.

### 6.4 Fractional Package Counts

Fractional physical package quantities are permitted only where the package type and receipt rules explicitly support them.

A damaged or partially filled physical package does not automatically become a fractional package count.

Its physical count and actual usable contents must remain separate.

## 7. Package Content and Inventory Calculation Rules

### 7.1 Package Content Verification

Before calculating resulting inventory quantity, the service must establish whether the package contents are sufficiently verified for the receipt.

Verification must account for:

- Selected package specification.
- Package content relationships.
- Nested package hierarchy.
- Component quantities.
- Relevant units.
- Actual received contents.
- Applicable receipt discrepancies.

Existing package-content catalogue records alone are not sufficient proof of actual received contents.

### 7.2 Nested Package Interpretation

The service must interpret nested package contents consistently.

It must:

- Apply the correct parent-child quantity relationships.
- Avoid counting the same contents more than once.
- Reject unresolved or inconsistent package structures.
- Avoid assuming that a package label establishes its actual contents.

### 7.3 Unit Conversion

Inventory quantity may be calculated only when the required unit conversions are available and valid.

The service must verify:

- Source and destination units exist.
- Units belong to compatible dimensions or unit types.
- A valid conversion path exists.
- Conversion factors are positive and finite.
- Conflicting conversion paths are not silently accepted.
- Required precision and rounding rules are respected.

A package form name or descriptive label must never be treated as a conversion factor.

### 7.4 Resulting Inventory Quantity

The resulting inventory quantity must be derived from verified received contents and valid conversions.

The service must not derive it solely from:

- Ordered package count.
- Nominal package labels.
- Unverified catalogue contents.
- Supplier MOQ.
- Variant metadata without sufficient verification.

If the resulting inventory quantity cannot be established reliably, the service must reject the inventory-credit operation rather than guess.

### 7.5 Unresolved Inventory Quantity and Purchase Recording

An unresolved inventory quantity and an invalid purchase are not automatically the same condition.

The service design must explicitly establish whether an otherwise valid purchase or receipt can be recorded while inventory credit remains pending.

The applicable workflow must distinguish:

- Invalid purchase data that prevents purchase creation.
- Valid purchase data with an incomplete or pending receipt.
- Received contents that cannot yet establish a reliable inventory quantity.
- Verified receipt contents that permit inventory credit.

No unresolved quantity may be converted into guessed inventory stock.

The persistence and receipt-state implications must be resolved before implementation. This rule does not authorize partial transaction commits or independent stock updates.

A purchase or receipt that is valid for recording but not yet eligible for inventory credit may be persisted without applying a stock update, provided the applicable workflow explicitly supports that state. Any purchase and receipt data that are persisted must remain within the defined transaction boundary. This does not permit a failed stock update to be silently ignored when inventory credit is required.

## 8. Financial Validation and Calculation Rules

### 8.1 Financial Values

The service must distinguish:

1. Supplier-offer purchase price.
2. Price basis.
3. Invoice line amount.
4. Discounts.
5. Applicable taxes and additional charges.
6. Resulting inventory quantity.
7. Derived inventory unit cost.

These values must not be treated as interchangeable.

### 8.1.1 Financial Input Validation

All monetary and numeric financial inputs must:

- Reject boolean values.
- Reject non-numeric and malformed values.
- Reject non-finite Decimal values, including NaN and positive or negative infinity.
- Respect the precision and scale supported by the selected financial model and database representation.
- Avoid implicit rounding or truncation before the applicable calculation policy is established.

The detailed precision, scale, allocation and rounding rules belong to v0.4.5.4 — Money and Invoice Totals.

### 8.2 Supplier Offer Price

- The selected supplier offer price must be preserved as a purchase-time value.
- The price must retain its package-price basis.
- The current offer price must not be used to reconstruct an earlier purchase.
- Offer price must not automatically be interpreted as the inventory base-unit cost.

### 8.3 Invoice Line Amount

The actual invoice line amount must be preserved explicitly.

The service must not assume that invoice line amount is always equal to:

`ordered package count × current supplier offer price`

Differences arising from negotiated pricing, discounts, received quantities or invoice adjustments must not be silently discarded.

### 8.4 Discounts, Taxes and Charges

The financial model must explicitly define:

- Discount representation.
- Tax representation.
- Additional charge representation.
- Allocation across purchase lines.
- Applicable calculation order.
- Decimal precision.
- Rounding policy.

The service must not silently ignore financial components that are applicable under the selected financial model.

Detailed allocation and rounding behaviour belongs to v0.4.5.4 — Money and Invoice Totals.

### 8.5 Derived Inventory Unit Cost

A derived inventory unit cost may be calculated only when:

- The financial amount is established.
- The corresponding inventory quantity is established.
- Both values use compatible and documented calculation bases.
- Applicable financial adjustments are handled according to the defined model.

If the required financial or inventory quantity basis is unresolved, the service must not invent a unit cost.

The derived cost must retain its calculation basis and must not replace the original invoice values.

### 8.5.1 Financial Cost Basis

The financial calculation model is defined in:

`docs/purchase-money-and-invoice-totals.md`

The service must preserve the distinction between:

- Net merchandise purchase amount.
- Landed amount.
- Tax amounts.
- Ordered package and base-unit costs.
- Received package and base-unit costs.

Landed amount is net merchandise purchase amount plus applicable allocated
additional charges. Taxes are excluded.

When ordered and received quantities differ, both calculation bases must be
preserved independently.

A derived cost must use its corresponding verified quantity basis. Missing or
unverified quantities must not produce guessed costs.

The financial model must not automatically update product master cost prices
or change inventory valuation.

## 9. Historical Data Requirements

The purchase service must prepare sufficient information for historical transaction snapshots.

The purchase-time facts must remain independent of later changes to:

- Supplier master data.
- Product master data.
- Product variants.
- Supplier offers.
- Package specifications.
- Package contents.
- Unit conversions.
- Current product cost information.

The service must preserve or provide the values required to snapshot:

- Supplier identity.
- Product and optional variant identity.
- Supplier-offer identity.
- Package-specification identity.
- Purchase-time offer price and price basis.
- Ordered and received package quantities.
- Actual received contents and verification basis.
- Receipt condition and discrepancies.
- Unit conversion basis.
- Invoice amount.
- Discounts, taxes and applicable charges.
- Resulting inventory quantity.
- Derived unit cost and calculation basis.

The detailed persistence design belongs to v0.4.5.5 — Historical Snapshots.

## 10. Validation Order and Failure Behaviour

The service must follow a deterministic validation sequence.

Recommended logical sequence:

1. Validate purchase-level inputs.
2. Validate supplier identity.
3. Validate that purchase lines exist.
4. Validate product and offer identity.
5. Validate package specification identity.
6. Validate optional variant relationships.
7. Reject duplicate purchase-line identities.
8. Validate offer eligibility and MOQ.
9. Validate ordered and received quantities.
10. Validate receipt condition and discrepancies.
11. Validate package contents and receipt verification.
12. Validate nested package calculations.
13. Validate unit conversions.
14. Establish resulting inventory quantities.
15. Validate invoice amounts and price bases.
16. Establish financial calculations where possible.
17. Prepare historical transaction data.
18. Persist the purchase and apply inventory updates.

The exact internal method structure may differ, but the service must preserve these validation dependencies.

### 10.1 Invalid or Unresolved Data

The service must reject:

- Invalid supplier or product identities.
- Mismatched supplier offers.
- Invalid package specifications.
- Invalid variant relationships.
- Ineligible offers.
- Invalid quantities.
- Unsupported fractional package counts.
- Unverified or inconsistent package calculations.
- Missing or incompatible unit conversions.
- Invalid financial values.
- Unresolved calculation bases that are required to validate the purchase or its mandatory financial values.

An unresolved inventory quantity must not automatically make an otherwise valid purchase invalid. Where the applicable workflow supports pending inventory credit, the purchase or receipt may be recorded without a stock update. The service must distinguish unresolved inventory calculations from unresolved values that prevent purchase validation or required financial calculations.

The service must not silently substitute values, assume missing data or generate guessed inventory quantities or costs.

## 11. Transaction Coordination

Purchase persistence and inventory updates must be coordinated through a single transaction boundary.

The intended operation is:

1. Validate and prepare the purchase.
2. Insert the purchase header.
3. Insert all purchase lines and applicable transaction data.
4. Apply inventory updates only for receipt quantities that are verified and eligible for inventory credit.
5. Commit only after every required operation succeeds.

When inventory credit is pending, the purchase and applicable receipt data may be persisted without a stock update, provided the workflow explicitly supports that state. This does not permit an independently committed purchase, a partial transaction, or silently ignored inventory-update failures when inventory credit is required.

If any required persistence or inventory operation fails:

- Roll back the transaction.
- Do not leave a partially persisted purchase.
- Do not leave partially applied stock updates.
- Propagate a meaningful failure to the caller.

### 11.1 Connection Ownership

The purchase service should own the top-level transaction connection.

Repositories and supporting services participating in the purchase operation must use the supplied shared connection and must not independently commit or roll back the purchase transaction.

The purchase workflow must use supplier-offer and other supporting domain information without invoking independent mutations that commit outside the purchase transaction.

Supporting services used during purchase processing must respect the transaction ownership boundary. Any operation that independently commits must remain outside the purchase transaction unless explicitly redesigned to participate in the shared transaction.

### 11.2 Runtime Transaction Verification

The current source implementation supports shared connection coordination, but full runtime atomicity has not yet been established.

Before implementation is considered complete, verify:

- The actual storage engines of all participating tables.
- Transaction support for the relevant operations.
- That no participating service commits independently.
- That failures at different points correctly roll back all changes.

No assumption about the storage engine should be made solely because an `ENGINE` clause is absent from the schema source.

### 11.3 Concurrent Inventory Updates

The purchase workflow must account for concurrent inventory changes.

A stock balance calculated from an earlier read must not automatically be treated as the authoritative resulting balance after an update.

The implementation must use a concurrency-safe approach to enforce inventory limits and establish any resulting stock balance required by the purchase workflow.

The selected locking, update and resulting-balance strategy belongs to the atomic transaction implementation stage.

## 12. Service Design Boundaries

The purchase service should coordinate domain operations without duplicating the responsibilities of existing specialized services.

Expected responsibilities:

| Component                         | Responsibility                                         |
| --------------------------------- | ------------------------------------------------------ |
| PurchaseService                   | Purchase validation and orchestration                  |
| PurchaseRepository                | Purchase persistence and retrieval                     |
| SupplierOfferService / Repository | Supplier offer information and lifecycle               |
| PackageContentService             | Package content relationships and verification support |
| UnitConversionService             | Unit conversion resolution                             |
| InventoryService                  | Inventory quantity validation and stock updates        |
| Historical snapshot persistence   | Purchase-time transaction facts                        |

Supporting services may require extensions, but purchase-specific business rules must remain coordinated by the purchase workflow.

## 13. Acceptance Criteria

The service-rules milestone is acceptable when the design establishes all of the following:

- [ ] One supplier per purchase.
- [ ] Supplier-offer identity is validated.
- [ ] Offer supplier and product must match the purchase line.
- [ ] Package specification must match the selected offer.
- [ ] Optional variant must belong to the selected product.
- [ ] Duplicate purchase-line identities are rejected.
- [ ] Matching absent variant identities are treated as duplicates.
- [ ] Duplicate lines are never automatically merged.
- [ ] Offer eligibility accounts for approval evidence and changed terms.
- [ ] MOQ uses the correct package quantity basis.
- [ ] Ordered and received package counts remain separate.
- [ ] Actual received contents remain distinct from package counts.
- [ ] Fractional package counts follow explicit package rules.
- [ ] Receipt condition and discrepancies are represented independently.
- [ ] Catalogue contents are not treated automatically as verified receipt contents.
- [ ] Nested package calculations avoid double counting.
- [ ] Unit conversions are explicitly validated.
- [ ] Resulting inventory quantity uses verified contents and valid conversions.
- [ ] Unresolved inventory quantities do not produce guessed stock updates.
- [ ] Supplier-offer price, invoice amount and derived unit cost remain distinct.
- [ ] Financial adjustments follow an explicit calculation model.
- [ ] Historical purchase facts are independent of mutable master data.
- [ ] Transaction ownership and rollback requirements are defined.
- [ ] Runtime storage-engine verification is included.
- [ ] Failure behaviour is deterministic and documented.
- [ ] Implementation and test responsibilities are assigned to their correct roadmap stages.
- [ ] Zero-received and partially received purchases are distinguished from complete receipts.
- [ ] Zero-received purchases do not generate inventory credit.
- [ ] Pending inventory credit is distinguished from invalid purchase data.
- [ ] Boolean values are rejected for numeric identifiers and quantity inputs.
- [ ] Concurrent inventory updates cannot rely on stale calculated balances.

## 14. Roadmap Boundaries

This document belongs exclusively to v0.4.5.3.

| Roadmap stage | Responsibility                          |
| ------------- | --------------------------------------- |
| v0.4.5.1      | Purchase repository compatibility audit |
| v0.4.5.2      | Package-aware purchase domain contract  |
| v0.4.5.3      | Purchase service rules                  |
| v0.4.5.4      | Money and invoice totals                |
| v0.4.5.5      | Historical snapshots                    |
| v0.4.5.6      | Atomic purchase transaction             |
| v0.4.5.7      | Service and integration tests           |

This milestone does not authorize:

- Database migrations.
- Schema modifications.
- Purchase-service implementation.
- Repository implementation changes.
- GUI modifications.
- Inventory movement history implementation.
- Database connections or writes.
- Protected database operations.
- Test execution.

Those activities must follow their respective roadmap stages and explicit authorization.

## 15. Completion Definition

v0.4.5.3 is complete when the purchase service's responsibilities, business rules, validation dependencies, calculation boundaries, failure behaviour and transaction requirements are documented and reviewed against the approved v0.4.5.2 domain contract.

Implementation must not begin merely because this document is complete. The subsequent roadmap stages define the detailed financial, historical snapshot, atomic transaction and testing work.

**End of Purchase Service Rules — v0.4.5.3**
