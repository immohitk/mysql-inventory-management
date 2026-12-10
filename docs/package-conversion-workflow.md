# Package and Unit Conversion Workflow

**Roadmap:** v0.4.4.7 — Workflow Documentation
**Scope:** Product inventory units, package specifications, package contents, unit conversions, and loose-unit receipts.

## 1. Purpose and Scope

This document explains how the implemented product-unit, package-content, and unit-conversion workflows fit together.

These are related but distinct concepts:

- A product inventory unit defines the unit in which the product's stock quantity is maintained.
- A package specification describes a package configuration.
- Package contents describe the quantities and units contained within a package, including nested package specifications.
- Unit conversions define explicit conversion relationships between compatible units.
- Loose-unit receipts convert a supplied quantity into the product's inventory unit before posting stock.

Package contents do not automatically create unit conversions. Package hierarchy must not be treated as proof of a conversion factor.

## 2. Product Inventory Units

Products can have an associated `inventory_unit_id`.

The product inventory unit establishes the base unit used for stock quantities and reorder levels.

The product quantity and reorder-level columns use `DECIMAL(14, 4) UNSIGNED`.

The inventory-unit association is nullable to accommodate legacy products whose original stock-counting units have not been verified.

A product with no assigned inventory unit is not eligible for the unit-based loose receipt workflow.

### Legacy product safety

Do not infer a product's inventory unit from its name, description, category, supplier, or physical characteristics.

For example, a product description mentioning a 1.5-litre kettle capacity does not establish that its inventory stock is measured in litres.

The legacy mapping register records provisional decisions and unresolved evidence. Its proposed units must not be treated as verified.

See [Legacy Inventory Unit Mapping](legacy-inventory-unit-mapping.md) and [Product Inventory Units](product-inventory-units.md).

## 3. Package Specifications and Contents

A package specification belongs to a package form and has a name.

Package contents belong to a package specification. Each content row records:

- The quantity.
- The unit.
- An optional parent content row.
- An optional package form.
- An optional nested package specification.

The `parent_content_id` relationship represents hierarchy within the same package specification. A nested package specification represents another package configuration referenced by a content row.

### Example: carton containing bottles

Consider this illustrative configuration:

**Carton specification**

- 20 bottles, counted using the COUNT unit.
- The bottle content references a bottle package specification.

**Bottle specification**

- 1 litre of liquid, measured using the litre unit.

Conceptually:

```text
Carton
└── 20 bottles
    └── Bottle specification
        └── 1 litre of liquid
```

The quantity recorded on a content row describes the quantity at that level of the package hierarchy. A nested package specification describes the referenced package's own contents.

This hierarchy provides package-description data. It does not, by itself, establish that a supplier's real-world package has been physically verified.

### Package-content validation

The package-content service validates identifiers, quantities, package references, parent relationships, and nested specification relationships.

Relevant safeguards include:

- Positive finite quantities with at most four decimal places.
- Rejection of invalid or conflicting package references.
- COUNT-unit requirement for nested package contents.
- Detection of direct and indirect cycles in parent-content and nested-specification graphs.
- Serialized package-graph mutations using a database advisory lock.
- Transaction commit on success and rollback on failure.

The service also supports listing contents for an individual package specification.

## 4. Unit Conversion

Unit conversions are stored explicitly in the unit-conversion data model.

Conversion relationships are dimension-aware. A conversion must connect compatible unit dimensions.

The conversion service supports:

- Direct conversion.
- Reverse conversion.
- Multi-step conversion through a valid path.
- Consistent alternative paths.

The service rejects invalid identifiers, incompatible dimensions, missing conversion paths, and ambiguous or inconsistent conversion paths.

It does not invent conversion factors from product descriptions or package names.

### Conversion example

If a configured conversion establishes:

```text
1 kilogram = 1000 grams
```

then a quantity of 2 kilograms can be converted to 2000 grams.

This example is illustrative; the actual conversion depends on the unit records and conversion factors configured in the database.

### Unresolved conversion behavior

If a compatible conversion path cannot be established, the operation is rejected.

If multiple paths produce inconsistent results, the operation is rejected rather than selecting an arbitrary path.

A missing conversion must be resolved through verified unit-conversion data. It must not be bypassed by guessing a factor.

The conversion service is read-only and does not independently post stock.

## 5. Loose-Unit Receipt Workflow

The loose-unit receipt service connects unit conversion to inventory stock posting.

The workflow is:

1. Validate the product ID, supplied unit ID, and supplied quantity.
2. Retrieve the product's inventory unit.
3. Reject the operation if the product does not exist or has no inventory unit.
4. Convert the supplied quantity into the product's inventory unit.
5. Validate the converted quantity and its supported precision.
6. Post the converted quantity through the inventory service.
7. Commit the transaction on success.
8. Roll back on failure.

### Example

Assume a product's inventory unit is grams and the supplied unit is kilograms.

If the configured conversion is:

```text
1 kilogram = 1000 grams
```

then receiving 2 kilograms results in a stock posting of 2000 grams.

The conversion must exist in the configured conversion data. The receipt workflow does not infer it from packaging information.

### Failure behavior

The receipt operation is rejected when:

- The product does not exist.
- The product has no inventory unit.
- The supplied unit is invalid.
- The quantity is invalid or outside supported limits.
- No valid conversion path exists.
- The converted quantity is invalid or exceeds supported precision.
- Inventory stock posting fails.

Failures trigger transaction rollback.

The current workflow does not create permanent receipt or stock-movement history.

## 6. Supplier Offers and Evidence

A supplier offer references a supplier, product, and package specification.

It also stores:

- Minimum order quantity.
- Purchase price.
- Active status.

The supplier-offer service contract treats purchase price as the price for one complete package specification and MOQ as the minimum count of those packages.

Supplier-offer review records textual package, price, and MOQ evidence, together with the review decision and related reviewer information.

This review evidence is not an immutable, structured snapshot of every package-content row.

The supplier-offer workflow must not be described as having completed historical purchase snapshot integration.

See [Supplier Offer Service](supplier-offer-service.md).

## 7. Verification and Validation Evidence

Structural validation, automated application testing, live database integration, and factual business verification are different forms of evidence.

### Focused automated test coverage

The following focused test modules were executed:

| Area                           | Test module                                |
| ------------------------------ | ------------------------------------------ |
| Package hierarchy and contents | `tests/test_package_content_service.py`    |
| Unit conversions               | `tests/test_unit_conversion_service.py`    |
| Loose-unit receipts            | `tests/test_loose_unit_receipt_service.py` |
| Inventory stock posting        | `tests/test_inventory_service.py`          |
| Package-content validator      | `tests/test_validate_package_contents.py`  |
| Legacy mapping validator       | `tests/test_validate_mappings.py`          |

**Recorded verification result:**

```text
98 passed, 48 subtests passed in 0.92s
```

The run used:

```powershell
$env:RUN_MYSQL_INTEGRATION_TESTS = "0"

python -m pytest -q `
    tests/test_package_content_service.py `
    tests/test_unit_conversion_service.py `
    tests/test_loose_unit_receipt_service.py `
    tests/test_inventory_service.py `
    tests/test_validate_package_contents.py `
    tests/test_validate_mappings.py
```

This result establishes that the selected automated tests passed in the recorded environment. It does not establish successful live MySQL integration or manual GUI verification.

### Package-content structural validator

The package-content validator checks structural relationships, including:

- Package specifications and contents.
- Valid units and positive quantities.
- Package forms and parent references.
- Parent-content cycles.
- Nested specification references and cycles.
- Nested contents using COUNT units.
- Supplier offers referencing package specifications with contents.

A successful structural validation does not prove that the recorded real-world package contents or quantities are correct.

### Legacy mapping validator

The legacy mapping validator checks:

- Mapping coverage against source products.
- Missing mappings and invalid references.
- Supported mapping statuses.
- Required notes for pending mappings.
- Valid unit references for approved mappings.

It does not establish that a selected inventory unit accurately represents the historical business meaning of a legacy quantity.

### Evidence limitations

The recorded focused test run used `RUN_MYSQL_INTEGRATION_TESTS=0`.

No live MySQL integration result or manual GUI verification is claimed by this test record.

Factual verification of package contents, quantities, and historical inventory units still requires reliable business records or explicit confirmation.

## 8. Known Limitations and Unresolved Areas

The following limitations must remain explicit:

1. Legacy product inventory units remain unresolved until supported by reliable evidence.
2. A missing or ambiguous conversion path blocks conversion; no factor is guessed.
3. Package contents describe package structure but do not automatically create conversion relationships.
4. Loose-unit receipts post stock but do not create permanent receipt or movement history.
5. Supplier-offer review evidence is textual and is not a complete immutable package snapshot.
6. Historical purchase snapshot integration remains future work.
7. The current purchase workflow must not be assumed to preserve package specifications, nested contents, supplier-offer identity, or conversion snapshots.

These limitations must not be represented as completed functionality.

## 9. Database and Testing Safety

Migration scripts are intended for guarded, isolated migration-test databases.

Do not run migrations, validators, seed scripts, or database-changing operations against the protected `inventory_db`.

Use only the repository's guarded migration and validation workflows against explicitly approved isolated test databases.

Unit tests using mocks establish the tested application behavior; they do not, by themselves, establish successful live MySQL integration or real-world package verification.

## 10. Related Documentation

- [Product Inventory Units](product-inventory-units.md)
- [Legacy Inventory Unit Mapping](legacy-inventory-unit-mapping.md)
- [Supplier Offer Service](supplier-offer-service.md)
- [Procurement Schema Design](procurement-schema-design.md)
- [Database Architecture](database-architecture.md)
