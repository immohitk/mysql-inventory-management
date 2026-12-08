# Product Inventory Base Units

**Roadmap scope:** v0.4.4.1 — Unit catalogue and product base unit
**Migration:** `008_product_inventory_units.sql`

## Product unit contract

Create reusable unit definitions in the application's **Units** tab. Each unit has a name, unique code, and one explicit dimension: `COUNT`, `MASS`, or `VOLUME`.

Every newly created product must select one existing inventory unit from the unit catalogue. The selected unit is the product's stock-counting basis; package labels and supplier packaging do not imply a conversion.

`products.inventory_unit_id` is nullable only to preserve legacy products whose historical stock-counting basis has not been verified. A null value means the product is not eligible for unit-based stock receipt until its mapping is verified.

## Quantity representation

`products.quantity` and `products.reorder_level` use `DECIMAL(14, 4) UNSIGNED`. Migration 008 changes the numeric representation without multiplying, dividing, rounding, or otherwise reinterpreting existing integer values. Existing values remain unchanged and existing products remain unassigned.

## Legacy product safety

- Never infer a legacy inventory unit from a product name, description, category, supplier, package label, or product type.
- Existing products with a null inventory unit remain visibly `Unassigned`.
- Stock quantity for an unassigned legacy product cannot be edited through the product service.
- A product's inventory unit cannot be changed while its stock quantity or reorder level is non-zero.
- Assigning a unit to a legacy product with non-zero stock or reorder level requires a separately verified mapping workflow; this screen does not approve or infer that mapping.

## Conversion contract

Unit definitions remain in `units`; conversion relationships remain in `unit_conversions`. The existing `UnitConversionService` continues to calculate conversions only between compatible dimensions and known paths. This scope does not post stock movements, create receipt history, or alter the Purchases workflow.

## Migration safety

Migration 008 is additive with respect to product identity and preserves legacy quantity values. The migration runner requires the exact pre-migration product column state and validates the resulting nullable unit column, decimal quantity columns, foreign key, and index before recording migration history. A partial DDL state must be inspected manually; do not blindly rerun the migration.

Never run migrations against the protected `inventory_db`. Any future real-MySQL migration verification requires an explicitly verified disposable database and dedicated least-privileged credentials.
