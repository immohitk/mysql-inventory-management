# Purchase Money and Invoice Totals

## 1. Overview

This document defines the financial calculation and persistence model for purchase transactions in the MySQL Inventory Management system.

It establishes consistent rules for:

- Invoice line amounts.
- Package and base-unit costs.
- Fixed and percentage discounts.
- Tax calculations.
- Freight and additional purchase charges.
- Financial allocations.
- Monetary precision and rounding.
- Purchase total reconciliation.
- Historical financial preservation.

The objective is to ensure that purchase financial information remains accurate, reproducible and auditable.

Purchase invoice calculations and inventory valuation are treated as separate concerns.

## 2. Financial Terminology

The following financial concepts must remain distinct.

| Term                | Description                                                                                 |
| ------------------- | ------------------------------------------------------------------------------------------- |
| Invoice line amount | Original monetary amount recorded for a purchase line                                       |
| Line discount       | Discount applied to an individual purchase line                                             |
| Header discount     | Discount applied across the purchase                                                        |
| Taxable base        | Amount on which a specified tax is calculated                                               |
| Tax amount          | Explicitly supplied or calculated tax                                                       |
| Additional charge   | Freight, handling or another purchase-related charge                                        |
| Net line amount     | Invoice line amount after applicable discounts                                              |
| Landed cost         | Net merchandise purchase cost plus applicable allocated additional charges, excluding taxes |
| Package cost        | Cost associated with one complete package                                                   |
| Base-unit cost      | Cost associated with one inventory base unit                                                |
| Purchase total      | Reconciled final purchase amount                                                            |

A supplier offer price represents the price associated with a supplier's package specification. It is not automatically the historical invoice line amount.

## 3. Monetary Representation and Precision

All financial calculations must use Python's `Decimal` type.

### Calculation rules

- Never convert financial values to binary floating-point numbers.
- Use a calculation context precision of 28 significant digits.
- Retain intermediate calculation precision.
- Apply currency rounding only at explicitly defined monetary boundaries.
- Use `ROUND_HALF_UP` for final currency rounding.
- Reject malformed, non-finite and out-of-range values.

### Database precision

| Financial value           | Proposed representation |
| ------------------------- | ----------------------- |
| Invoice line amount       | `DECIMAL(12,2)`         |
| Purchase header total     | `DECIMAL(12,2)`         |
| Discount and tax amounts  | `DECIMAL(12,2)`         |
| Additional charge amounts | `DECIMAL(12,2)`         |
| Derived package cost      | `DECIMAL(18,8)`         |
| Derived base-unit cost    | `DECIMAL(18,8)`         |
| Discount and tax rates    | `DECIMAL(9,6)`          |

The proposed database definitions must be validated against the existing schema before implementation.

### Currency rounding

Use:

`Decimal("0.01")`

for currency quantization.

Examples using `ROUND_HALF_UP`:

|   Input | Rounded result |
| ------: | -------------: |
| 125.234 |         125.23 |
| 125.235 |         125.24 |
| 125.236 |         125.24 |

Intermediate calculations must not be rounded prematurely.

For `DECIMAL(12,2)`, the maximum positive amount is:

`9,999,999,999.99`

Values exceeding the supported database precision must be rejected rather than silently truncated.

## 4. Invoice Line Amounts

An explicitly supplied invoice line amount takes priority.

Rules:

1. Preserve explicitly supplied invoice amounts to the approved currency precision.
2. Never silently substitute the current supplier offer price.
3. Derive an invoice amount only when the pricing basis and corresponding quantity basis are explicitly known.
4. Reject ambiguous pricing or quantity bases.
5. Preserve original invoice amounts independently from subsequently calculated financial components.

### Example

Five packages are purchased at an explicitly supplied price of ₹240 per package.

`5 × ₹240 = ₹1,200`

The invoice line amount is ₹1,200.

If the price is expressed per litre but the purchased quantity is expressed in cartons, the package-to-volume conversion must be established before deriving the invoice amount.

## 5. Package and Base-Unit Costs

Package cost and base-unit cost are different financial values.

A derived unit cost requires:

- A known financial amount.
- A known quantity.
- A compatible quantity basis.
- A valid package-to-base-unit conversion when necessary.

Do not derive unit costs from unknown pricing bases or incompatible quantity dimensions.

### Derived cost precision

Derived package and base-unit costs may require greater precision than ordinary currency amounts.

For example:

`₹100 ÷ 3 = ₹33.333333...`

Rounding this value immediately to ₹33.33 would lose precision.

Therefore:

- Retain calculation precision.
- Store derived package and base-unit costs separately.
- Use `DECIMAL(18,8)` as the proposed persistence precision.
- Preserve the underlying financial amount and quantity basis.
- Reject values exceeding the defined precision.
- Do not automatically update product master cost prices from purchase invoices.

### 5.1 Net Purchase Amount and Landed Amount

The financial model distinguishes net merchandise purchase amount from landed
amount.

Net purchase amount is calculated after applicable line-level discounts and
allocated header-level discounts.

Landed amount is calculated as:

`Landed Amount = Net Purchase Amount + Applicable Allocated Additional Charges`

Applicable additional charges include explicitly recorded freight, handling
and other purchase-related charges.

**Taxes are excluded from landed amount.** Taxes remain separately calculated,
represented and preserved as financial components.

Taxes must not be silently included in derived package or base-unit costs.

### 5.2 Ordered and Received Cost Bases

When ordered and received quantities differ, preserve both calculation bases.

For each purchase line:

- Ordered package cost uses the applicable financial amount divided by the
  ordered package quantity.
- Ordered base-unit cost uses the applicable financial amount divided by the
  verified base quantity corresponding to ordered packages.
- Received package cost uses the applicable financial amount divided by the
  received package quantity.
- Received base-unit cost uses the applicable financial amount divided by the
  verified actual received base quantity.

Calculate both net purchase costs and landed costs separately.

The corresponding net purchase amount or landed amount must be used consistently
for each calculation.

All quantities must have an established and compatible calculation basis.
Missing or unverified quantities produce unavailable derived costs rather than
guessed values.

Derived costs retain eight-decimal precision using ROUND_HALF_UP at the
defined persistence boundary.

These calculations do not change inventory valuation or automatically update
product master cost prices.

Derived costs are calculated independently for each purchase line.

For each line:

- Net line amount is the original invoice line amount after its line
  discount and allocated header discounts.
- Landed line amount is the net line amount plus applicable line-level
  charges and allocated header-level additional charges.
- Tax amounts are excluded from both cost bases.

The financial amount and quantity used in each derived cost calculation
must refer to the same purchase line and compatible quantity basis.

## 6. Discounts

Support the following discount types:

- Fixed-amount line discounts.
- Percentage line discounts.
- Fixed-amount header discounts.
- Percentage header discounts.

### Calculation rules

1. Apply line discounts to their respective purchase lines.
2. Apply header discounts after line discounts.
3. Allocate header discounts proportionally across eligible lines for cost calculations.
4. Reject discounts exceeding eligible amounts.
5. Require explicitly supplied discount values.
6. Ensure allocated discounts reconcile exactly to the original header discount.

Percentage rates use the proposed precision:

`DECIMAL(9,6)`

When multiple discounts exist at the same scope, their application sequence must be explicit and preserved. Calculations must not depend on unspecified database row ordering.

## 7. Taxes

Use a generic, explicitly supplied tax model.

Supported tax inputs:

- Percentage tax rates.
- Fixed tax amounts.
- Line-level taxes.
- Header-level taxes with explicitly defined calculation bases.

### Calculation rules

- Calculate percentage taxes after applicable discounts.
- Do not infer tax rates from products or suppliers.
- Keep taxes separate from discounts and additional charges.
- Require an explicitly defined taxable base.
- Ensure tax amounts reconcile between line-level and header-level records.

### Fixed header-level tax allocation

Fixed header-level taxes are allocated proportionally using eligible purchase lines' net amounts after discounts.

The same deterministic allocation and rounding method used for other header-level financial components must be applied.

This is a generic financial allocation method. It does not imply statutory tax treatment.

This model does not provide GST statutory accounting, GST classification, statutory tax slab determination, input-tax-credit treatment or e-invoicing compliance.

## 8. Additional Charges and Freight

Supported purchase-related charges include:

- Freight.
- Handling.
- Other explicitly recorded purchase-related charges.

Charges may be recorded at purchase-line level or purchase-header level.

### Header-level charge allocation

The default allocation method is proportional allocation using eligible purchase lines' net amounts after discounts.

Example:

| Purchase line | Net amount | Allocation of ₹100 |
| ------------- | ---------: | -----------------: |
| Product A     |       ₹600 |                ₹60 |
| Product B     |       ₹400 |                ₹40 |
| **Total**     | **₹1,000** |           **₹100** |

Preserve explicitly supplied line-level charges.

Do not silently substitute quantity-based or manually supplied allocation methods for the default proportional method.

## 9. Allocation Eligibility

Only positive-net-value purchase lines participate in proportional allocation.

Rules:

1. Zero-value lines receive zero allocation.
2. Fully discounted lines receive zero allocation.
3. If all candidate lines have zero net value, proportional allocation must fail with a clear validation error.
4. Never distribute header amounts arbitrarily to zero-value lines.
5. A charge or financial component intended for a specific line must be explicitly assigned to that line.
6. Allocation must use a compatible and explicitly defined financial basis.

These rules apply to header discounts, fixed header-level taxes and additional charges, subject to their respective calculation bases.

## 10. Allocation Rounding and Reconciliation

Proportional allocation may produce fractions of a paisa.

Use the following deterministic process:

1. Calculate proportional allocation shares using `Decimal` with 28 significant digits of calculation precision.
2. Round individual monetary allocations to two decimal places using `ROUND_HALF_UP`.
3. Calculate the difference between the original header amount and the sum of rounded allocations.
4. If the allocations are below the original amount, distribute the positive remainder in one-cent increments to allocations that were rounded down, prioritizing the largest fractional remainders.
5. If the allocations exceed the original amount, reconcile the negative remainder in one-cent decrements from allocations that were rounded up, prioritizing the smallest fractional remainders among those allocations.
6. Resolve ties using stable purchase-line order.
7. Ensure no allocation becomes negative and guarantee that allocated amounts sum exactly to the original header amount.

This algorithm applies to:

- Header discounts.
- Fixed header-level taxes.
- Additional charges.

Allocated amounts represent distributions of existing financial components. They must not be counted again as independent financial components when calculating the purchase total.

## 11. Purchase Calculation Order

The purchase calculation sequence is:

1. Original invoice line amounts.
2. Line-level discounts.
3. Header-discount allocation.
4. Net line amounts.
5. Calculate and allocate additional charges.
6. Determine taxable bases using explicitly defined rules.
7. Calculate taxes.
8. Calculate the reconciled purchase total.

### Purchase total formula

\[
\begin{aligned}
\text{Purchase Total} ={}&
\text{Invoice Line Amounts}\\
&-\text{Line Discounts}\\
&-\text{Header Discounts}\\
&+\text{Taxes}\\
&+\text{Additional Charges}
\end{aligned}
\]

The taxable base must follow its explicitly defined calculation basis.

Additional charges must not automatically be included in or excluded from taxable bases. Their treatment must be explicitly defined.

Tax-on-tax or compound tax calculations must not be inferred. They require an explicitly defined calculation basis.

No tax treatment or calculation basis may be inferred.

## 12. Purchase Total Reconciliation

The purchase total must be calculated from detailed financial components.

Rules:

- Do not independently calculate and persist an unrelated header total.
- Validate any supplied invoice header total against the calculated amount.
- Report discrepancies rather than silently adjusting them.
- Persist the reconciled amount in the purchase header.
- Ensure line-level and header-level components reconcile.
- Reject inconsistent financial data before persistence.

The sum of component allocations must not introduce duplicate financial amounts into the final purchase total.

## 13. Currency Handling

Support one currency per purchase.

Rules:

- All invoice amounts, discounts, taxes, charges and totals must use the same currency.
- Currency must be explicitly represented.
- Use a three-letter ISO 4217 currency code.
- Do not infer currency from supplier location.
- Do not perform automatic currency conversion or exchange-rate lookups.
- Multi-currency accounting is not supported by this model.

## 14. Historical Financial Preservation

Purchase financial values represent historical transaction snapshots.

Preserve:

- Original invoice line amounts.
- Discounts.
- Taxes.
- Additional charges.
- Purchase-time supplier references.
- Purchase-time product and package references.
- Relevant quantity and conversion bases.
- Derived package and base-unit costs.
- Financial values required to reproduce the original purchase total.

Historical purchases must never be recalculated using current:

- Supplier offer prices.
- Product prices.
- Package specifications.

Later changes to suppliers, products or package specifications must not alter historical purchase financial values.

Financial history must not be silently deleted through cascading deletion of referenced master records.

## 15. Inventory Valuation Boundary

Purchase invoice calculations and inventory valuation are separate concerns.

The financial calculation model must not:

- Automatically update product `cost_price`.
- Automatically include freight in inventory valuation.
- Change the existing inventory valuation method.
- Introduce inventory cost-layer management.

Calculated package and base-unit costs may be preserved for future inventory-cost integration.

## 16. Financial Persistence Design

Use the existing purchase header and purchase-line tables together with a normalized financial component model.

### Existing tables

**`purchases`**

Responsible for:

- Purchase identity.
- Supplier reference.
- Purchase date.
- Currency code.
- Reconciled purchase total.

**`purchase_items`**

Responsible for:

- Purchase-line identity.
- Product and quantity references.
- Original invoice line amount.
- Purchase-time financial snapshots.
- Derived package and base-unit cost snapshots where applicable.

Existing `subtotal` and `unit_cost` fields must not be repurposed until their current meanings and compatibility have been established.

### Proposed new table: `purchase_financial_components`

Stores:

- Purchase reference.
- Optional purchase-line reference.
- Component type.
- Calculation method.
- Component amount or rate.
- Explicit calculation basis.
- Relevant historical calculation information.

Supported component types include:

- Discount.
- Tax.
- Freight.
- Handling.
- Other charge.

The record must distinguish header-level components from line-level components.

### Proposed new table: `purchase_financial_component_allocations`

Stores:

- Source financial component reference.
- Target purchase-line reference.
- Allocated amount.
- Relevant allocation information.

### Persistence constraints

- Use real foreign-key relationships.
- Prevent allocations from becoming detached from their source components.
- Ensure a header component and its target purchase line belong to the same purchase.
- Prevent duplicate or inconsistent allocation records.
- Preserve original component amounts separately from allocated amounts.
- Do not count allocation records as additional independent charges when calculating the purchase total.

This is a logical persistence design. Exact SQL columns, constraints, indexes and migration order must be established through schema analysis.

## 17. Existing Schema Compatibility

Existing purchase schemas may differ in quantity and monetary precision.

The following definitions have been identified:

| Schema             | Quantity        | Unit cost       | Subtotal        | Header total    |
| ------------------ | --------------- | --------------- | --------------- | --------------- |
| `schema.sql`       | `INT UNSIGNED`  | `DECIMAL(10,2)` | `DECIMAL(12,2)` | `DECIMAL(12,2)` |
| `schema_base.sql`  | `INT UNSIGNED`  | `DECIMAL(10,2)` | `DECIMAL(12,2)` | `DECIMAL(12,2)` |
| `schema_fresh.sql` | `DECIMAL(14,4)` | `DECIMAL(12,2)` | `DECIMAL(12,2)` | `DECIMAL(12,2)` |

Before implementation, establish:

1. The authoritative schema and migration path.
2. Required financial fields and their precision.
3. How higher-precision derived unit costs will be stored.
4. How existing purchase records will remain compatible.
5. Whether additional historical snapshot fields are necessary.
6. How normalized financial tables will be introduced.
7. How existing purchase totals and subtotals will be interpreted.

No existing financial column should be changed or repurposed without a compatibility analysis.

## 18. Transaction and Persistence Boundary

Financial validation and calculations must complete before persistence begins.

The purchase persistence workflow must preserve atomicity across:

- Purchase header.
- Purchase lines.
- Financial components.
- Financial allocations.
- Corresponding inventory stock updates.

If persistence fails, the transaction must roll back.

Financial calculations must remain separate from inventory stock updates.

## 19. Validation Requirements

Reject:

- Invalid or malformed monetary values.
- Non-finite Decimal values.
- Negative amounts where prohibited.
- Discounts exceeding eligible amounts.
- Missing pricing or quantity bases needed for derivation.
- Incompatible quantity dimensions.
- Invalid tax calculation bases.
- Invalid allocation totals.
- Allocation attempts with no eligible lines.
- Inconsistent supplied invoice totals.
- Mixed currencies within one purchase.
- Values exceeding database precision.
- Financial components referencing unrelated purchases or lines.

Use explicit validation errors rather than silently correcting invalid financial inputs.

## 20. Scope Boundaries

The financial model does not provide:

- GST statutory accounting or e-invoicing.
- Multi-currency accounting.
- Exchange-rate conversion.
- Inventory valuation changes.
- Cost-layer accounting.
- Automatic product cost-price updates.
- Automatic supplier-offer price substitution.
- Historical purchase recalculation.

## 21. Design Principles

The implementation should follow these principles:

1. Financial calculations must be deterministic.
2. Historical invoice information must be preserved.
3. Financial components must remain independently identifiable.
4. Allocations must reconcile exactly.
5. Monetary calculations must use Decimal arithmetic.
6. Invalid or ambiguous financial inputs must be rejected.
7. Database precision must be respected.
8. Purchase financial calculations must remain separate from inventory valuation.
9. Persistence must preserve transaction atomicity.
10. Financial records must remain auditable and reproducible.
