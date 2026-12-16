# Purchase Atomic Transaction Design

## 1. Purpose and Scope

This document defines the transaction boundary and persistence coordination requirements for the purchase workflow.

The objective is to ensure that a purchase is persisted as one atomic operation.

A successful purchase must persist all required purchase records, historical snapshots, and corresponding inventory updates together.

If any required operation fails before the transaction commits, the complete purchase operation must be rolled back.

This document defines the transaction design and implementation requirements. It does not authorize database migrations, schema changes, or changes to the live database.

## 2. Transaction Ownership

`PurchaseService` is the transaction owner for the purchase workflow.

It is responsible for:

- Establishing the purchase transaction boundary.
- Coordinating purchase header persistence.
- Coordinating purchase line persistence.
- Coordinating historical snapshot persistence.
- Coordinating inventory updates.
- Committing the complete operation.
- Rolling back the operation when a required step fails.

Repositories and supporting services must not independently commit or roll back work belonging to the purchase transaction.

The transaction owner must retain control until the operation either commits successfully or fails and is rolled back.

## 3. Shared Connection Contract

The purchase workflow must use one shared database connection.

The current source establishes the following dependency structure:

```text
PurchaseService
    |
    +-- DatabaseConnection
    |
    +-- PurchaseRepository
    |       |
    |       +-- Shared DatabaseConnection
    |
    +-- InventoryService
            |
            +-- Shared DatabaseConnection
```

The existing constructor follows this pattern:

```python
self.db = DatabaseConnection()
self.repository = PurchaseRepository(self.db)
self.inventory = InventoryService(self.db)
```

This shared-connection arrangement must be preserved.

### 3.1 Repository requirements

`PurchaseRepository` must:

- Use the connection supplied by `PurchaseService`.
- Execute purchase persistence statements through that connection.
- Avoid committing independently.
- Avoid rolling back independently.
- Avoid closing a connection it does not own.

### 3.2 Inventory service requirements

When used by the purchase workflow, `InventoryService` must:

- Use the connection supplied by `PurchaseService`.
- Perform inventory updates within the active purchase transaction.
- Avoid independently committing or rolling back.
- Avoid closing the shared connection.

### 3.3 Future snapshot persistence

Any future purchase snapshot repository must receive the same shared connection.

It must not create an independent connection for snapshot persistence.

Snapshot writes must participate in the same transaction as the purchase header, purchase lines, and inventory updates.

## 4. Transaction Lifecycle

The purchase transaction must follow an explicit lifecycle.

```text
Receive purchase request
        |
        v
Validate request structure
        |
        v
Prepare purchase calculations
        |
        v
Begin transaction
        |
        v
Validate transaction-dependent records
        |
        v
Insert purchase header
        |
        v
Insert purchase lines
        |
        v
Persist historical snapshots
        |
        v
Update inventory
        |
        v
Commit transaction
        |
        v
Return successful result
```

Any failure after the transaction begins must prevent a successful purchase result.

The failure path is:

```text
Operation fails
        |
        v
Attempt rollback
        |
        v
Propagate failure
```

### 4.1 Work before transaction start

Operations that do not require transaction-dependent database consistency may be performed before the transaction begins.

Examples include:

- Basic request-shape validation.
- Decimal and financial input validation.
- Calculation of deterministic financial values.
- Validation of explicitly supplied values.
- Preparation of snapshot data from already retrieved information.

However, values that may change concurrently must not be treated as authoritative merely because they were read before the transaction.

Supplier offers, package definitions, product records, and other database-dependent facts must be revalidated or read under an appropriate transaction consistency strategy.

### 4.2 Explicit transaction start

The transaction boundary must be explicit in the implementation.

The current `DatabaseConnection` abstraction exposes `execute()`, `commit()`, `rollback()`, and `close()`, but the audited source does not establish an explicit transaction-start API.

The implementation must verify the underlying MySQL connection's autocommit configuration and transaction-start behaviour.

It must not assume that transaction semantics are correct without verifying the connection configuration and database storage-engine behaviour.

All database tables participating in the purchase transaction must use a transactional storage engine. The implementation must verify the storage engine of every affected table before claiming atomicity. Non-transactional tables must not participate in the workflow unless their persistence behaviour is separately addressed.

DatabaseConnection must expose an explicit transaction-start operation or a clearly documented equivalent. The purchase workflow must not rely on implicit transaction behaviour without verification. The transaction owner must also ensure that no unrelated active transaction is unintentionally reused.

## 5. Purchase Persistence Order

The purchase workflow must preserve a consistent persistence order.

### 5.1 Purchase header

Insert the purchase header first.

The generated purchase identifier becomes the parent identifier for purchase lines and related snapshot records.

### 5.2 Purchase lines

Insert all purchase lines using the generated purchase identifier.

Every line must retain its relationship to the purchase header.

A failure inserting any line must prevent the entire purchase from being committed.

### 5.3 Historical snapshots

Persist the required historical snapshot records associated with the purchase and its lines.

Snapshot persistence must preserve the transaction-time facts defined by the purchase historical snapshot design.

This includes applicable:

- Supplier identity and descriptive snapshots.
- Supplier offer and price snapshots.
- Package specification snapshots.
- Package-content snapshots.
- Ordered and received quantity facts.
- Financial calculation facts.
- Applied discount and additional-charge facts.
- Tax facts where applicable.
- Conversion and derived-cost facts.
- Delivery discrepancy observations where captured.

Snapshot persistence must not silently substitute current master or offer values for historical values.

### 5.4 Inventory updates

Apply the inventory updates required by the purchase workflow.

Only verified and eligible inventory quantities may be used.

Ordered package counts, received physical package counts, actual measured contents, and inventory quantities must remain distinct.

Unavailable or unresolved conversion results must not be converted into guessed inventory quantities.

### 5.5 Commit

Commit only after all required purchase records, snapshot records, and inventory updates have completed successfully.

A successful return from the purchase workflow must represent a successfully committed transaction.

## 6. Historical Snapshot Persistence

Historical snapshots are part of the purchase transaction, not a separate post-processing operation.

The following requirements apply:

1. Snapshot records must reference their owning purchase or purchase line.
2. Snapshot writes must use the purchase transaction's shared connection.
3. Snapshot writes must not commit independently.
4. A snapshot persistence failure must cause the purchase transaction to fail.
5. A failed purchase must not leave partially persisted snapshot records.
6. Historical facts must remain independent of later changes to supplier, offer, package, or product master records.
7. Snapshot data must preserve unresolved or unavailable values rather than inventing replacements.

The detailed snapshot entities, relationships, nullability rules, and historical data requirements are defined in `docs/purchase-historical-snapshots.md`.

This transaction document defines how those records participate in persistence; it does not replace the historical snapshot data model.

## 7. Inventory Update Coordination

Inventory updates must participate in the same transaction as purchase persistence.

The current `InventoryService.stock_in()` implementation:

- Validates the product and quantity.
- Reads the current stock.
- Calculates a resulting stock value in Python.
- Executes a guarded SQL increment with an upper-stock limit.
- Does not independently commit or roll back.

The guarded update is an important foundation, but the transaction design must address concurrency explicitly.

### 7.1 Atomic stock update

The inventory update must prevent lost updates and enforce the configured maximum-stock constraint.

The SQL update must remain guarded by the relevant stock condition.

A failed or rejected stock update must cause the purchase operation to fail rather than allowing a partially completed purchase.

### 7.2 Authoritative resulting quantity

The current implementation calculates `resulting_stock` from a value read before the update.

That calculated value may become stale when another transaction updates the same product concurrently.

The implementation must define how the authoritative post-update quantity is obtained.

Possible approaches include:

- Locking the product row before reading and updating it.
- Performing a suitable follow-up read within the same transaction.
- Using another MySQL-supported approach that provides a reliable result.

The selected approach must be compatible with the project's supported MySQL version.

A previously calculated Python value must not be presented as the authoritative resulting stock when concurrent updates could have changed it.

### 7.3 Product and stock validation

The implementation must distinguish, where possible:

- Product not found.
- Stock update rejected because the maximum would be exceeded.
- Invalid or unavailable inventory quantity.
- Other database execution failures.

A failed update must never be treated as a successful inventory operation.

## 8. Concurrency and Stock Consistency

Purchase transactions may overlap with other purchase or inventory operations.

The implementation must account for concurrent changes to shared records.

### 8.1 Product stock

Stock changes must be protected against lost updates.

The stock constraint must be enforced by the database update rather than relying exclusively on an earlier Python-side calculation.

### 8.2 Supplier offers and package information

Supplier offers and package definitions may change while a purchase is being prepared.

The purchase must preserve the facts actually applied to that purchase.

The implementation must define a consistent read strategy for transaction-dependent supplier, offer, package, and conversion data.

It must not assume that a previously loaded mutable master record remains unchanged.

### 8.3 Locking strategy

Any row locking must be deliberate and consistently ordered.

The implementation must consider:

- Lock duration.
- Deadlock possibility.
- Multiple purchase lines referencing the same product.
- Multiple concurrent purchases involving the same product.
- Consistent lock ordering when more than one product is updated.

Deadlocks and lock failures must be treated as failed purchase operations unless an explicitly designed retry policy is introduced.

Automatic retries must not be introduced without a defined idempotency and transaction-retry strategy.

### 8.4 Isolation level

The transaction isolation level must be verified against the actual MySQL configuration and project requirements.

This document does not prescribe a new isolation level without evidence that the current configuration is insufficient.

## 9. Failure and Rollback Behaviour

Every required operation inside the transaction must be all-or-nothing.

The following failures must prevent the purchase from committing:

- Purchase header insertion failure.
- Purchase line insertion failure.
- Historical snapshot insertion failure.
- Financial persistence validation failure.
- Package or conversion snapshot validation failure.
- Inventory update failure.
- Stock constraint violation.
- Transaction-dependent validation failure.
- Commit failure.

### 9.1 Rollback

When a required operation fails after transaction start:

1. Attempt rollback using the transaction owner's shared connection.
2. Do not return a successful purchase result.
3. Propagate the original failure.
4. Preserve enough error context for diagnosis.

The rollback operation must not silently replace the original exception.

If rollback itself fails, the implementation must retain and report the original operation failure together with the rollback failure through an appropriate error-handling mechanism.

### 9.2 Commit failure

A commit failure must be treated as an unsuccessful purchase operation.

The implementation must attempt rollback when the underlying connection remains usable and the transaction may still be active.

It must not report success simply because all individual SQL statements executed successfully.

The implementation must also avoid claiming that rollback definitively undid a transaction when the connection outcome is uncertain after a commit failure.

### 9.3 No partial success

The system must never intentionally leave a state where:

- A purchase header exists without its required lines.
- Purchase lines exist without their required snapshots.
- Snapshots exist without their owning purchase.
- Inventory is updated while the purchase is rolled back.
- The purchase is committed while its required inventory update failed.

## 10. Connection Lifecycle

`PurchaseService` owns the shared connection created for its purchase workflow.

The existing ownership model in `PurchaseRepository` and `InventoryService` must be preserved.

When these components receive an injected connection:

- They must not close it.
- They must not take ownership of its lifecycle.
- They must not commit or roll back the purchase transaction independently.

The purchase service is responsible for closing its owned connection through its lifecycle method.

Connection closure must not be confused with transaction success.

A connection must not be closed before the transaction has completed its commit or rollback handling.

## 11. Repository and Service Responsibilities

### 11.1 PurchaseService

Responsible for:

- Purchase workflow orchestration.
- Transaction ownership.
- Shared connection coordination.
- Persistence ordering.
- Snapshot coordination.
- Inventory coordination.
- Commit and rollback handling.

### 11.2 PurchaseRepository

Responsible for:

- Purchase header persistence.
- Purchase line persistence.
- Purchase retrieval operations.
- Executing SQL using its supplied connection.

It must not own the transaction when operating with an injected connection.

### 11.3 InventoryService

Responsible for:

- Inventory quantity validation.
- Stock update execution.
- Stock constraints.
- Inventory-related errors.

It must not own the transaction when operating with an injected connection.

### 11.4 Snapshot repositories

Responsible for:

- Persisting historical snapshot records.
- Maintaining snapshot ownership relationships.
- Executing snapshot SQL using the supplied connection.

They must not independently commit or roll back purchase operations.

### 11.5 DatabaseConnection

Responsible for:

- Managing the underlying MySQL connection.
- Executing SQL.
- Exposing transaction operations.
- Closing the underlying connection.

The transaction owner must coordinate its transaction methods.

Any required transaction-start functionality must be explicitly implemented and tested rather than assumed.

## 12. Legacy Compatibility

The atomic purchase workflow must not silently break the existing purchase workflow or reinterpret historical records.

The implementation must preserve:

- Existing purchase identifiers.
- Existing purchase history.
- Existing purchase retrieval behaviour where compatibility is required.
- Existing inventory constraints.
- Existing connection ownership rules.
- Existing error-handling expectations where they remain valid.

The current repository implementation is a basic persistence foundation. It does not yet provide the complete package-aware historical snapshot model.

The new transaction workflow must be introduced without assuming that the existing purchase tables already contain the future snapshot structure.

Actual deployed schema compatibility must be established before any migration or database integration work.

No live database schema changes are authorized by this design document.

## 13. Deferred Functionality

The following areas are outside this transaction design unless separately approved and specified:

- Supplier-offer lifecycle redesign.
- Package-content lifecycle redesign.
- Full receipt and discrepancy resolution workflow.
- Inventory valuation redesign.
- Automatic product master cost-price updates.
- New tax configuration and GST calculation workflows.
- Purchase return and supplier credit-note workflows.
- Automatic transaction retry and idempotency infrastructure.
- Database migrations and live schema changes.

Existing services that independently commit or roll back must not be invoked as transaction participants until their transaction ownership behaviour has been explicitly addressed.

## 14. Acceptance Criteria

The atomic purchase transaction design is complete when all the following requirements are satisfied.

### Transaction ownership

- [ ] `PurchaseService` is the single transaction owner.
- [ ] All participating repositories and services receive the same connection.
- [ ] Injected repositories and services do not close the shared connection.
- [ ] Injected repositories and services do not independently commit or roll back.

### Transaction lifecycle

- [ ] Transaction start behaviour is explicit and verified.
- [ ] The connection's autocommit configuration is verified.
- [ ] Purchase header insertion occurs inside the transaction.
- [ ] Purchase line insertion occurs inside the transaction.
- [ ] Historical snapshot persistence occurs inside the transaction.
- [ ] Inventory updates occur inside the transaction.
- [ ] Commit occurs only after every required operation succeeds.
- [ ] An explicit transaction-start operation is available and verified.
- [ ] The purchase workflow does not unintentionally reuse an unrelated active transaction.

### Failure handling

- [ ] Header insertion failure prevents a committed purchase.
- [ ] Line insertion failure rolls back the complete operation.
- [ ] Snapshot persistence failure rolls back the complete operation.
- [ ] Inventory update failure rolls back the complete operation.
- [ ] Stock constraint violations prevent purchase success.
- [ ] Commit failures are handled as unsuccessful operations.
- [ ] Rollback failures do not silently conceal the original exception.
- [ ] No partial purchase persistence is accepted.

### Inventory consistency

- [ ] Stock increments are protected against lost updates.
- [ ] Maximum-stock constraints are enforced by the database update.
- [ ] The authoritative post-update stock quantity is defined.
- [ ] Product-not-found and stock-constraint failures are distinguishable where possible.
- [ ] Concurrent purchase updates are handled consistently.

### Historical data

- [ ] All required historical snapshots use the shared transaction connection.
- [ ] Snapshot records retain their purchase and line ownership.
- [ ] Snapshot persistence failures roll back the purchase.
- [ ] Later master-data changes cannot rewrite historical purchase facts.

### Compatibility and verification

- [ ] Existing purchase behaviour is reviewed for compatibility.
- [ ] Actual deployed schema compatibility is not assumed from source definitions.
- [ ] Transaction behaviour is tested using an explicitly authorized isolated test database.
- [ ] No test writes are performed against the protected `inventory_db`.
- [ ] No migration or live database modification is performed as part of this design stage.
- [ ] All affected tables use a verified transactional storage engine.

## 15. Completion Definition

The transaction design is ready for implementation when:

1. The shared-connection contract is preserved.
2. Transaction ownership and lifecycle are explicit.
3. Purchase, line, snapshot, and inventory persistence participate in one transaction.
4. Failure handling guarantees all-or-nothing behaviour.
5. Inventory concurrency and authoritative stock results have a defined implementation strategy.
6. Connection and autocommit behaviour are verified.
7. The acceptance criteria are sufficiently precise to guide implementation and testing.

This document defines the required transaction contract. It does not claim that the implementation or live MySQL transaction behaviour has already been verified.
