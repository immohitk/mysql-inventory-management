# Purchase Repository Compatibility Audit

**Roadmap:** v0.4.5.1 — Purchase Repository Compatibility Audit
**Project version:** v0.4.5.1
**Status:** Audit findings documented; implementation not started
**Scope:** Existing purchase repository, purchase service, purchase schema, supplier-offer integration, and compatibility requirements.

## 1. Purpose

This document records the compatibility audit of the existing purchase repository and persistence model before the v0.4.5 purchase-domain refactor.

The objectives are to:

- Identify the existing purchase header and line-item fields.
- Record differences between legacy and fresh-install purchase schemas.
- Identify current application assumptions and limitations.
- Establish the compatibility requirements for the future purchase-domain model.
- Define a non-destructive, additive migration strategy.
- Preserve existing purchase history and transaction behavior.

This document is an audit record and migration-planning reference. It is not an executable migration or authorization to modify the database.

## 2. Existing Purchase Data Model

### 2.1 Purchase header

The existing `purchases` table contains:

- `id`
- `supplier_id`
- `purchase_date`
- `total_amount`
- `status`

The header represents one supplier purchase transaction.

The existing repository creates and reads purchase headers using these fields.

### 2.2 Purchase line items

The existing `purchase_items` table contains:

- `id`
- `purchase_id`
- `product_id`
- `quantity`
- `unit_cost`
- `subtotal`

Each line belongs to one purchase and references one product.

The existing repository retrieves product details through a join with `products`.

### 2.3 Existing historical values

The following fields contain transaction-level historical information:

- `purchase_items.quantity`
- `purchase_items.unit_cost`
- `purchase_items.subtotal`
- `purchases.total_amount`

These values must not be silently recalculated from current product or supplier-offer data.

Existing purchase records must remain readable and retain their original commercial values after the refactor.

## 3. Schema Compatibility Findings

The inspected schema definitions do not use identical purchase-line quantity and unit-cost precision.

| Field                      | Legacy `schema.sql` / `schema_base.sql` | Fresh-install `schema_fresh.sql` |
| -------------------------- | --------------------------------------- | -------------------------------- |
| `purchase_items.quantity`  | `INT UNSIGNED`                          | `DECIMAL(14,4)`                  |
| `purchase_items.unit_cost` | `DECIMAL(10,2)`                         | `DECIMAL(12,2)`                  |
| `purchase_items.subtotal`  | `DECIMAL(12,2)`                         | `DECIMAL(12,2)`                  |
| `purchases.total_amount`   | `DECIMAL(12,2)`                         | `DECIMAL(12,2)`                  |

The purchase header fields are otherwise structurally consistent in the inspected definitions.

The repository uses the same insert and select operations regardless of which schema definition is present. It does not itself resolve the precision difference.

### Compatibility consequence

The application must not assume that every existing installation has the fresh-install purchase schema.

The actual deployed schema must be identified and reconciled before any migration is designed or executed.

The existing `schema.sql` must not be treated as a safe upgrade script for an existing database.

### Purchase migration coverage

Inspection of migration files `001` through `008` found no direct `CREATE TABLE` or `ALTER TABLE` statements for the existing `purchases` or `purchase_items` tables.

Consequently, the inspected migration set does not itself reconcile the purchase-schema precision differences recorded above.

This is a source-level finding limited to the inspected migration files. The supported database states and any additional schema-management mechanisms must still be verified before designing or executing a purchase migration.

## 4. Existing Application Behavior

### 4.1 PurchaseRepository

The repository currently supports:

- Creating purchase headers.
- Creating purchase line items.
- Retrieving a purchase header.
- Retrieving purchase line items.
- Retrieving purchase history.
- A product-by-purchase retrieval method exists, but its current implementation is defective: it executes the query without fetching the results and returns an undefined `products` variable.

The repository accepts an optional shared database connection and closes it only when it owns that connection.

The `get_products_by_purchase()` method currently does not fetch query results or close its cursor before returning. Its return statement references an undefined `products` variable, so the method raises `NameError` when executed. This is an existing repository defect that must be addressed before the method can be relied upon by the purchase workflow.

The repository currently persists the legacy purchase fields. It does not persist supplier-offer identity, package snapshots, package-content snapshots, or historical conversion details.

### 4.2 PurchaseService

The current service validates purchase quantities as positive integers.

It calculates line subtotals using quantity multiplied by unit cost and calculates the purchase total from the line subtotals.

The current stock-posting workflow passes the purchased product quantity to inventory stock-in.

The service uses a shared transaction for purchase header creation, line creation, and stock updates. It commits after successful completion and rolls back and re-raises an exception when the operation fails.

### 4.3 GUI assumptions

The existing purchase GUI parses quantity input as an integer.

It obtains the default unit cost from the product's legacy cost-price field.

These are legacy workflow assumptions and must not dictate the design of the future package-aware domain contract.

The future domain model must remain independent of GUI input and presentation logic.

## 5. Supplier Offer and Package Integration Findings

The existing supplier-offer model connects:

- Supplier.
- Product.
- Package specification.
- Minimum order quantity.
- Purchase price.
- Active status.

The supplier-offer service treats purchase price as the price of one complete package specification and minimum order quantity as the minimum count of those packages.

However, the existing purchase repository and purchase workflow do not persist a reference to the selected supplier offer or package specification.

The current purchase line therefore cannot reliably reconstruct the actual package configuration used at purchase time.

### 5.1 Review evidence limitation

Supplier-offer review persistence stores textual evidence for:

- Package evidence.
- Price evidence.
- Minimum-order-quantity evidence.

It also stores review status, reviewer information, notes, and a review timestamp.

The review record is separate from the supplier-offer record.

Updating an offer preserves its existing review record. The current implementation does not automatically invalidate or revise that review when offer details change.

Consequently, an existing approval record must not be interpreted as proof that the current offer values are identical to the values originally reviewed.

This lifecycle limitation must be addressed in the appropriate future supplier-offer or purchase-domain work.

### 5.2 No purchase-time package snapshot

The existing purchase workflow does not preserve a structured snapshot of:

- The selected supplier offer.
- The package specification.
- The package hierarchy and contents.
- The verified package-to-inventory conversion basis.
- The commercial values and price basis used for the transaction.

Historical purchase reconstruction must not depend on current supplier-offer or package-master values.

## 6. Compatibility Gaps

The audit identifies these gaps between the existing purchase workflow and the v0.4.5 target model:

1. Purchase quantities are currently restricted to positive integers by the service and GUI.
2. Legacy and fresh-install schemas differ in purchase quantity and unit-cost precision.
3. Purchase lines do not preserve supplier-offer identity.
4. Purchase lines do not preserve package-specification identity.
5. Purchase lines do not preserve verified package-content snapshots.
6. The existing workflow does not explicitly distinguish ordered package count from resulting base inventory quantity.
7. The existing workflow does not preserve a historical price-basis description.
8. The existing workflow does not distinguish invoice line amount from derived per-package or base-unit cost.
9. The current supplier-offer review record can remain unchanged after its associated offer is edited.
10. The purchase workflow does not yet provide the historical commercial snapshots required by the v0.4.5 target.

These are compatibility and domain-model gaps. They are not evidence that existing purchase records are corrupt.

## 7. Required Additive Migration Strategy

The future purchase persistence refactor must use a non-destructive, additive migration strategy.

### 7.1 Preserve existing tables and fields

The migration must:

- Preserve existing `purchases` records.
- Preserve existing `purchase_items` records.
- Preserve existing primary keys and foreign-key relationships.
- Preserve historical quantity, unit cost, subtotal, and purchase totals.
- Avoid dropping or replacing existing purchase tables.
- Avoid destructive replacement of existing purchase columns.
- Avoid requiring historical purchase records to be reconstructed from current product or offer data.

### 7.2 Add new purchase information separately

The future design may introduce additional purchase-line fields or related snapshot tables to preserve:

- Supplier-offer identity.
- Package-specification identity.
- Ordered package count.
- Resulting base quantity.
- Outer receipt packaging note.
- Variant information.
- Verified package-content details.
- Historical price basis.
- Invoice line amount.
- Applicable discounts and modeled tax or charge information.

The exact table and column design belongs to the subsequent v0.4.5 domain and persistence work. This audit does not prescribe an unverified final schema.

### 7.3 Historical backfill rules

Existing purchase records must not receive fabricated package or offer information.

Backfill is permitted only where the source data provides an unambiguous and verifiable value.

Where the historical package, supplier offer, conversion basis, or price basis cannot be established, the value must remain unknown or explicitly unresolved.

Do not infer package contents from current supplier offers or product metadata.

### 7.4 Schema-version compatibility

Before implementing a migration:

1. Identify the supported existing database schema states.
2. Identify the fresh-install schema state.
3. Reconcile the quantity and unit-cost precision differences.
4. Define the additive migration behavior for each supported state.
5. Verify that existing purchase rows remain unchanged.
6. Verify that the new purchase workflow can read both legacy and newly created purchase records.

No migration should be executed against the protected `inventory_db` during this audit.

## 8. Transaction Compatibility Requirements

The existing purchase transaction boundary is an important behavior to preserve.

The future purchase workflow must ensure that purchase header creation, purchase-line persistence, historical snapshot persistence, and the required stock-posting operation behave atomically.

A failure during any required operation must roll back the transaction without leaving a partial purchase or partially posted stock state.

The current shared-connection behavior must be preserved or deliberately redesigned and tested.

## 9. Scope Boundaries

This audit does not implement:

- Package-aware purchase domain objects.
- New purchase repository methods.
- New purchase database columns or tables.
- Supplier-offer enforcement in the purchase service.
- MOQ validation in the purchase workflow.
- Purchase invoice calculations.
- Historical snapshot persistence.
- Purchase transaction redesign.
- Permanent stock receipt or movement history.

Permanent stock receipt and movement history remain outside this milestone and belong to the later stock-in roadmap work.

## 10. v0.4.5.1 Findings and Exit Criteria

The source inspection establishes the following:

- Existing purchase header and line-item fields have been identified.
- Legacy and fresh-install schema differences have been identified.
- Current repository and service assumptions have been identified.
- Supplier-offer and package-snapshot integration gaps have been identified.
- The existing purchase transaction boundary has been inspected.
- A non-destructive additive migration strategy has been defined at the planning level.

The v0.4.5.1 audit is ready for documentation review and acceptance once the findings are reconciled with the repository documentation and the Git diff is reviewed.

No database migration, application implementation, or purchase-domain refactor is included in this milestone's audit record.

## 11. Related Documentation

- [Procurement Schema Design](procurement-schema-design.md)
- [Supplier Offer Service Contract](supplier-offer-service.md)
- [Package Conversion Workflow](package-conversion-workflow.md)
- [Database Architecture](database-architecture.md)
- [Data Migration Plan](data-migration-plan.md)

## 12. Next Roadmap Step

The next planned topic is **v0.4.5.2 — Package-Aware Purchase Domain Contract**.

It must define the purchase-domain contract independently of the GUI, including one supplier per purchase, offer and package identity, ordered package count, base quantity, outer receipt packaging note, variant, verified content size, invoice line amount, and explicit historical price basis.

Base quantity and unit cost must only be calculated when the required quantity and price basis are known.
