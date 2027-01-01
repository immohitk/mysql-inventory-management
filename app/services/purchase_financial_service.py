
from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_HALF_UP,
    localcontext,
)


class PurchaseFinancialService:
    """Pure Decimal-based financial calculations for purchase processing."""

    PRECISION = 28
    MONEY_SCALE = 2
    MONEY_QUANTUM = Decimal("0.01")

    DEFAULT_MAX_DIGITS = 12

    def _validate_decimal(
        self,
        value,
        field_name,
        scale,
        minimum=Decimal("0"),
        max_digits=12,
    ):
        """Validate a decimal input without accepting floats or booleans."""

        if isinstance(value, (bool, float)):
            raise ValueError(
                f"{field_name} must be a valid decimal number."
            )

        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(
                f"{field_name} must be a valid decimal number."
            ) from None

        if not number.is_finite():
            raise ValueError(f"{field_name} must be finite.")

        if number < minimum:
            raise ValueError(
                f"{field_name} must be at least {minimum}."
            )

        if scale < 0 or max_digits <= 0 or scale > max_digits:
            raise ValueError(
                "Invalid decimal precision configuration."
            )

        exponent = number.as_tuple().exponent

        if exponent < -scale:
            raise ValueError(
                f"{field_name} supports at most {scale} decimal places."
            )

        maximum_exclusive = Decimal(10) ** (max_digits - scale)

        if abs(number) >= maximum_exclusive:
            raise ValueError(
                f"{field_name} exceeds the allowed range."
            )

        return number

    def _validate_money_range(self, amount, field_name):
        """Validate a monetary amount against DECIMAL(12,2) storage limits."""

        return self._validate_decimal(
            amount,
            field_name,
            scale=self.MONEY_SCALE,
            minimum=Decimal("-9999999999.99"),
            max_digits=self.DEFAULT_MAX_DIGITS,
        )

    def round_money(self, amount):
        """Round a monetary amount to two decimal places."""

        number = self._validate_decimal(
            amount,
            "amount",
            scale=8,
            max_digits=20,
            minimum=Decimal("-999999999999999999"),
        )

        with localcontext() as context:
            context.prec = self.PRECISION
            rounded = number.quantize(
                self.MONEY_QUANTUM,
                rounding=ROUND_HALF_UP,
            )

        return self._validate_money_range(rounded, "amount")

    def calculate_percentage(self, basis, rate):
        """Calculate a percentage without prematurely rounding the result."""

        basis_value = self._validate_decimal(
            basis,
            "basis",
            scale=8,
            minimum=Decimal("0"),
            max_digits=18,
        )

        rate_value = self._validate_decimal(
            rate,
            "rate",
            scale=6,
            minimum=Decimal("0"),
            max_digits=9,
        )

        with localcontext() as context:
            context.prec = self.PRECISION
            return basis_value * rate_value / Decimal("100")

    def calculate_discount(self, basis, discount_type, value):
        """Calculate a fixed or percentage discount on a monetary basis."""

        basis_value = self._validate_decimal(
            basis,
            "discount basis",
            scale=2,
            minimum=Decimal("0"),
        )

        if discount_type == "fixed":
            discount = self._validate_decimal(
                value,
                "fixed discount",
                scale=2,
                minimum=Decimal("0"),
            )

        elif discount_type == "percentage":
            rate = self._validate_decimal(
                value,
                "discount rate",
                scale=6,
                minimum=Decimal("0"),
                max_digits=9,
            )

            if rate > Decimal("100"):
                raise ValueError("Discount rate cannot exceed 100 percent.")

            discount = self.calculate_percentage(basis_value, rate)
            discount = self.round_money(discount)

        else:
            raise ValueError(
                "discount_type must be 'fixed' or 'percentage'."
            )

        if discount > basis_value:
            raise ValueError("Discount cannot exceed the eligible basis.")

        return discount

    def calculate_line_financials(self, invoice_amount, discounts=None):
        """Calculate sequential line discounts and the resulting net amount."""

        original_amount = self._validate_decimal(
            invoice_amount,
            "invoice amount",
            scale=2,
            minimum=Decimal("0"),
        )

        if discounts is None:
            discounts = []

        if not isinstance(discounts, (list, tuple)):
            raise ValueError("discounts must be a list or tuple.")

        remaining_amount = original_amount
        total_discount = Decimal("0.00")
        discount_results = []

        with localcontext() as context:
            context.prec = self.PRECISION

            for index, discount in enumerate(discounts):
                if not isinstance(discount, dict):
                    raise ValueError(
                        f"Discount at position {index} must be a dictionary."
                    )

                discount_type = discount.get("type")
                value = discount.get("value")

                discount_amount = self.calculate_discount(
                    remaining_amount,
                    discount_type,
                    value,
                )

                remaining_amount -= discount_amount
                total_discount += discount_amount

                discount_results.append({
                    "sequence": index + 1,
                    "type": discount_type,
                    "value": value,
                    "amount": discount_amount,
                })

        return {
            "original_amount": original_amount,
            "discounts": discount_results,
            "total_discount": total_discount,
            "net_amount": remaining_amount,
        }

    def calculate_header_discounts(self, eligible_lines, discounts=None):
        """Apply header discounts sequentially and allocate them across eligible lines."""

        if not isinstance(eligible_lines, (list, tuple)):
            raise ValueError("eligible_lines must be a list or tuple.")

        if discounts is None:
            discounts = []

        if not isinstance(discounts, (list, tuple)):
            raise ValueError("discounts must be a list or tuple.")

        remaining_lines = []

        for index, line in enumerate(eligible_lines):
            if not isinstance(line, dict):
                raise ValueError(
                    f"Eligible line at position {index} must be a dictionary."
                )

            if "line_id" not in line or "net_amount" not in line:
                raise ValueError(
                    f"Eligible line at position {index} requires line_id and net_amount."
                )

            net_amount = self._validate_decimal(
                line["net_amount"],
                "net amount",
                scale=2,
                minimum=Decimal("0"),
            )

            remaining_lines.append({
                "line_id": line["line_id"],
                "remaining_amount": net_amount,
                "total_discount": Decimal("0.00"),
            })

        # Validate line IDs and uniqueness, including when no discounts exist.
        self.allocate_header_amount(
            Decimal("0.00"),
            [
                {
                    "line_id": line["line_id"],
                    "eligible_amount": line["remaining_amount"],
                }
                for line in remaining_lines
            ],
        )

        discount_results = []

        for index, discount in enumerate(discounts):
            if not isinstance(discount, dict):
                raise ValueError(
                    f"Header discount at position {index} must be a dictionary."
                )

            discount_type = discount.get("type")
            value = discount.get("value")

            eligible_basis = sum(
                (line["remaining_amount"] for line in remaining_lines),
                Decimal("0.00"),
            )

            discount_amount = self.calculate_discount(
                eligible_basis,
                discount_type,
                value,
            )

            allocations = self.allocate_header_amount(
                discount_amount,
                [
                    {
                        "line_id": line["line_id"],
                        "eligible_amount": line["remaining_amount"],
                    }
                    for line in remaining_lines
                ],
            )

            allocation_by_id = allocations

            for line in remaining_lines:
                allocated = allocation_by_id[line["line_id"]]
                line["remaining_amount"] -= allocated
                line["total_discount"] += allocated

            discount_results.append({
                "sequence": index + 1,
                "type": discount_type,
                "value": value,
                "amount": discount_amount,
                "allocations": allocations,
            })

        # Validate the combined header discount after all discounts are applied.
        total_discount = sum(
            (item["amount"] for item in discount_results),
            Decimal("0.00"),
        )

        self._validate_money_range(
            total_discount,
            "total header discount",
        )

        return {
            "discounts": discount_results,
            "total_discount": total_discount,
            "lines": [
                {
                    "line_id": line["line_id"],
                    "total_discount": line["total_discount"],
                    "net_amount": line["remaining_amount"],
                }
                for line in remaining_lines
            ],
        }

    def calculate_header_charges(self, eligible_lines, charges=None):
        """Calculate and allocate header charges against post-discount net amounts."""

        if not isinstance(eligible_lines, (list, tuple)):
            raise ValueError("eligible_lines must be a list or tuple.")

        if charges is None:
            charges = []

        if not isinstance(charges, (list, tuple)):
            raise ValueError("charges must be a list or tuple.")

        normalized_lines = []

        for index, line in enumerate(eligible_lines):
            if not isinstance(line, dict):
                raise ValueError(
                    f"Eligible line at position {index} must be a dictionary."
                )

            if "line_id" not in line or "net_amount" not in line:
                raise ValueError(
                    f"Eligible line at position {index} requires line_id and net_amount."
                )

            net_amount = self._validate_decimal(
                line["net_amount"],
                "net amount",
                scale=2,
                minimum=Decimal("0"),
            )

            normalized_lines.append({
                "line_id": line["line_id"],
                "net_amount": net_amount,
            })

        # Validate IDs and duplicates even when no charges are supplied.
        self.allocate_header_amount(
            Decimal("0.00"),
            [
                {
                    "line_id": line["line_id"],
                    "eligible_amount": line["net_amount"],
                }
                for line in normalized_lines
            ],
        )

        charge_results = []

        for index, charge in enumerate(charges):
            if not isinstance(charge, dict):
                raise ValueError(
                    f"Header charge at position {index} must be a dictionary."
                )

            charge_type = charge.get("type")
            amount = self.validate_additional_charge(
                charge_type,
                charge.get("amount"),
            )

            allocations = self.allocate_header_amount(
                amount,
                [
                    {
                        "line_id": line["line_id"],
                        "eligible_amount": line["net_amount"],
                    }
                    for line in normalized_lines
                ],
                enforce_eligible_caps=False,
            )

            charge_results.append({
                "sequence": index + 1,
                "type": charge_type,
                "amount": amount,
                "allocations": allocations,
            })

        total_charges = sum(
            (item["amount"] for item in charge_results),
            Decimal("0.00"),
        )

        self._validate_money_range(
            total_charges,
            "total header charges",
        )

        line_results = []

        for line in normalized_lines:
            allocated_charges = sum(
                (
                    charge["allocations"][line["line_id"]]
                    for charge in charge_results
                ),
                Decimal("0.00"),
            )

            self._validate_money_range(
                allocated_charges,
                f"allocated header charges for line {line['line_id']}",
            )

            line_results.append({
                "line_id": line["line_id"],
                "allocated_charges": allocated_charges,
            })

        return {
            "charges": charge_results,
            "total_charges": total_charges,
            "lines": line_results,
        }

    def calculate_line_taxes(self, lines):
        """Calculate explicitly defined tax components for purchase lines.

        Each line must contain:
            {
                "line_id": ...,
                "taxes": [
                    {
                        "taxable_basis": ...,
                        "tax_type": "fixed" or "percentage",
                        "value": ...,
                    }
                ],
            }

        Taxable bases are supplied independently for every component.
        No taxability or tax-on-tax treatment is inferred.
        """

        if not isinstance(lines, (list, tuple)):
            raise ValueError("lines must be a list or tuple.")

        normalized_ids = []
        line_results = []

        for index, line in enumerate(lines):
            if not isinstance(line, dict):
                raise ValueError(
                    f"Line at position {index} must be a dictionary."
                )

            if "line_id" not in line or "taxes" not in line:
                raise ValueError(
                    f"Line at position {index} requires line_id and taxes."
                )

            if not isinstance(line["taxes"], (list, tuple)):
                raise ValueError(
                    f"Taxes for line at position {index} must be a list or tuple."
                )

            normalized_ids.append({
                "line_id": line["line_id"],
                "eligible_amount": Decimal("0"),
            })

            tax_results = []

            for tax_index, tax in enumerate(line["taxes"]):
                if not isinstance(tax, dict):
                    raise ValueError(
                        f"Tax at position {tax_index} on line "
                        f"{line['line_id']} must be a dictionary."
                    )

                required_fields = {
                    "taxable_basis",
                    "tax_type",
                    "value",
                }

                if not required_fields.issubset(tax):
                    raise ValueError(
                        f"Tax at position {tax_index} on line "
                        f"{line['line_id']} requires taxable_basis, "
                        "tax_type, and value."
                    )

                taxable_basis = self._validate_decimal(
                    tax["taxable_basis"],
                    "taxable basis",
                    scale=2,
                    minimum=Decimal("0"),
                )

                tax_amount = self.calculate_tax(
                    taxable_basis,
                    tax["tax_type"],
                    tax["value"],
                )

                tax_results.append({
                    "sequence": tax_index + 1,
                    "tax_type": tax["tax_type"],
                    "taxable_basis": taxable_basis,
                    "value": tax["value"],
                    "amount": tax_amount,
                })

            line_total_tax = sum(
                (tax["amount"] for tax in tax_results),
                Decimal("0.00"),
            )

            self._validate_money_range(
                line_total_tax,
                f"total tax for line {line['line_id']}",
            )

            line_results.append({
                "line_id": line["line_id"],
                "taxes": tax_results,
                "total_tax": line_total_tax,
            })

        # Validate line IDs and reject duplicates, including when taxes are empty.
        self.allocate_header_amount(
            Decimal("0.00"),
            normalized_ids,
        )

        total_tax = sum(
            (line["total_tax"] for line in line_results),
            Decimal("0.00"),
        )

        self._validate_money_range(
            total_tax,
            "total line taxes",
        )

        return {
            "lines": line_results,
            "total_tax": total_tax,
        }

    def calculate_header_taxes(self, eligible_lines, taxes=None):
        """Calculate independent header taxes and allocate fixed components.

        eligible_lines:
            [
                {"line_id": 1, "eligible_amount": "100.00"},
                {"line_id": 2, "eligible_amount": "200.00"},
            ]

        taxes:
            [
                {
                    "tax_type": "percentage",
                    "taxable_basis": "300.00",
                    "value": "10",
                },
                {
                    "tax_type": "fixed",
                    "value": "5.00",
                },
            ]

        Percentage taxes use only their explicit taxable_basis.
        Fixed taxes are allocated proportionally across eligible lines.
        """

        if not isinstance(eligible_lines, (list, tuple)):
            raise ValueError("eligible_lines must be a list or tuple.")

        if taxes is None:
            taxes = []

        if not isinstance(taxes, (list, tuple)):
            raise ValueError("taxes must be a list or tuple.")

        normalized_lines = []

        for index, line in enumerate(eligible_lines):
            if not isinstance(line, dict):
                raise ValueError(
                    f"Eligible line at position {index} must be a dictionary."
                )

            if "line_id" not in line or "eligible_amount" not in line:
                raise ValueError(
                    f"Eligible line at position {index} requires "
                    "line_id and eligible_amount."
                )

            eligible_amount = self._validate_decimal(
                line["eligible_amount"],
                f"eligible amount at position {index}",
                scale=8,
                minimum=Decimal("0"),
                max_digits=18,
            )

            normalized_lines.append({
                "line_id": line["line_id"],
                "eligible_amount": eligible_amount,
            })

        # Validate IDs and duplicates even when no taxes are supplied.
        self.allocate_header_amount(
            Decimal("0.00"),
            normalized_lines,
        )

        tax_results = []

        for index, tax in enumerate(taxes):
            if not isinstance(tax, dict):
                raise ValueError(
                    f"Header tax at position {index} must be a dictionary."
                )

            if "tax_type" not in tax or "value" not in tax:
                raise ValueError(
                    f"Header tax at position {index} requires "
                    "tax_type and value."
                )

            tax_type = tax["tax_type"]

            if tax_type == "percentage":
                if "taxable_basis" not in tax:
                    raise ValueError(
                        f"Percentage header tax at position {index} "
                        "requires an explicit taxable_basis."
                    )

                taxable_basis = self._validate_decimal(
                    tax["taxable_basis"],
                    "header taxable basis",
                    scale=2,
                    minimum=Decimal("0"),
                )

                amount = self.calculate_tax(
                    taxable_basis,
                    tax_type,
                    tax["value"],
                )

                allocations = {}

            elif tax_type == "fixed":
                amount = self.calculate_tax(
                    Decimal("0.00"),
                    tax_type,
                    tax["value"],
                )

                allocations = self.allocate_header_amount(
                    amount,
                    normalized_lines,
                    enforce_eligible_caps=False,
                )

                taxable_basis = None

            else:
                # Preserve calculate_tax's existing tax-type validation.
                self.calculate_tax(
                    Decimal("0.00"),
                    tax_type,
                    tax["value"],
                )

            tax_results.append({
                "sequence": index + 1,
                "tax_type": tax_type,
                "taxable_basis": taxable_basis,
                "value": tax["value"],
                "amount": amount,
                "allocations": allocations,
            })

        line_results = []

        for line in normalized_lines:
            allocated_tax = sum(
                (
                    tax["allocations"].get(line["line_id"], Decimal("0.00"))
                    for tax in tax_results
                ),
                Decimal("0.00"),
            )

            self._validate_money_range(
                allocated_tax,
                f"allocated header tax for line {line['line_id']}",
            )

            line_results.append({
                "line_id": line["line_id"],
                "allocated_tax": allocated_tax,
            })

        total_tax = sum(
            (tax["amount"] for tax in tax_results),
            Decimal("0.00"),
        )

        self._validate_money_range(
            total_tax,
            "total header taxes",
        )

        total_allocated_fixed_tax = sum(
            (
                sum(
                    tax["allocations"].values(),
                    Decimal("0.00"),
                )
                for tax in tax_results
            ),
            Decimal("0.00"),
        )

        self._validate_money_range(
            total_allocated_fixed_tax,
            "total allocated fixed header taxes",
        )

        if total_allocated_fixed_tax != sum(
            (
                tax["amount"]
                for tax in tax_results
                if tax["tax_type"] == "fixed"
            ),
            Decimal("0.00"),
        ):
            raise ValueError("Fixed header tax allocations do not reconcile.")

        return {
            "taxes": tax_results,
            "total_tax": total_tax,
            "lines": line_results,
        }

    def calculate_invoice_total(
        self,
        line_amounts,
        line_discounts=Decimal("0.00"),
        header_discounts=Decimal("0.00"),
        line_taxes=Decimal("0.00"),
        header_taxes=Decimal("0.00"),
        line_charges=Decimal("0.00"),
        header_charges=Decimal("0.00"),
        supplied_invoice_total=None,
    ):
        """Reconcile a purchase invoice from previously calculated totals.

        Allocation breakdowns must not be passed here. Supply each financial
        component's total exactly once.

        If supplied_invoice_total is provided, it must match the
        calculated invoice total.
        """

        if not isinstance(line_amounts, (list, tuple)):
            raise ValueError("line_amounts must be a list or tuple.")

        if not line_amounts:
            raise ValueError("At least one invoice line amount is required.")

        normalized_line_amounts = [
            self._validate_decimal(
                amount,
                f"line amount at position {index}",
                scale=2,
                minimum=Decimal("0"),
            )
            for index, amount in enumerate(line_amounts)
        ]

        component_values = {
            "line_discounts": line_discounts,
            "header_discounts": header_discounts,
            "line_taxes": line_taxes,
            "header_taxes": header_taxes,
            "line_charges": line_charges,
            "header_charges": header_charges,
        }

        normalized_components = {
            name: self._validate_decimal(
                value,
                name.replace("_", " "),
                scale=2,
                minimum=Decimal("0"),
            )
            for name, value in component_values.items()
        }

        with localcontext() as context:
            context.prec = self.PRECISION

            merchandise_subtotal = self._validate_decimal(
                sum(normalized_line_amounts, Decimal("0.00")),
                "merchandise subtotal",
                scale=2,
                minimum=Decimal("0"),
                max_digits=self.DEFAULT_MAX_DIGITS,
            )

            total_discounts = self._validate_decimal(
                normalized_components["line_discounts"]
                + normalized_components["header_discounts"],
                "total discounts",
                scale=2,
                minimum=Decimal("0"),
                max_digits=self.DEFAULT_MAX_DIGITS,
            )

            if total_discounts > merchandise_subtotal:
                raise ValueError(
                    "Total discounts cannot exceed the merchandise subtotal."
                )

            net_merchandise = self._validate_decimal(
                merchandise_subtotal - total_discounts,
                "net merchandise",
                scale=2,
                minimum=Decimal("0"),
                max_digits=self.DEFAULT_MAX_DIGITS,
            )

            total_taxes = self._validate_decimal(
                normalized_components["line_taxes"]
                + normalized_components["header_taxes"],
                "total taxes",
                scale=2,
                minimum=Decimal("0"),
                max_digits=self.DEFAULT_MAX_DIGITS,
            )

            total_charges = self._validate_decimal(
                normalized_components["line_charges"]
                + normalized_components["header_charges"],
                "total charges",
                scale=2,
                minimum=Decimal("0"),
                max_digits=self.DEFAULT_MAX_DIGITS,
            )

            invoice_total = self._validate_money_range(
                net_merchandise + total_taxes + total_charges,
                "invoice total",
            )

            if supplied_invoice_total is not None:
                supplied_total = self._validate_decimal(
                    supplied_invoice_total,
                    "supplied invoice total",
                    scale=2,
                    minimum=Decimal("0"),
                    max_digits=self.DEFAULT_MAX_DIGITS,
                )

                if supplied_total != invoice_total:
                    raise ValueError(
                        "Supplied invoice total does not match calculated "
                        f"invoice total: supplied={supplied_total}, "
                        f"calculated={invoice_total}."
                    )

            return {
                "merchandise_subtotal": self.round_money(
                    merchandise_subtotal
                ),
                "line_discounts": normalized_components["line_discounts"],
                "header_discounts": normalized_components["header_discounts"],
                "total_discounts": total_discounts,
                "net_merchandise": net_merchandise,
                "line_taxes": normalized_components["line_taxes"],
                "header_taxes": normalized_components["header_taxes"],
                "total_taxes": total_taxes,
                "line_charges": normalized_components["line_charges"],
                "header_charges": normalized_components["header_charges"],
                "total_charges": total_charges,
                "invoice_total": invoice_total,
            }

    def prepare_invoice_review(
        self, lines, header_discounts=None, header_taxes=None,
        header_charges=None, supplied_invoice_total=None,
    ):
        """Calculate an invoice review and produce purchase snapshot payloads.

        Each line is ``{"invoice_amount": ..., "discounts": [...],
        "taxes": [...]}``. Discount entries use ``name``, optional ``code``,
        ``type`` (fixed/percentage), and ``value``. Tax entries use ``name``,
        optional ``code``/``tax_code``/``tax_name``, ``tax_type`` and ``value``;
        percentage taxes must also provide ``taxable_basis``. Header charges
        use ``name``, optional ``code``, ``type`` (freight/handling/other),
        and ``amount``. Line indexes are temporary purchase-item indexes.

        Taxability is never inferred. Percentage header taxes are not allocated;
        fixed header taxes, discounts and charges use the existing allocation
        methods. The returned component payload is ready for index-to-ID binding.
        """
        if not isinstance(lines, (list, tuple)) or not lines:
            raise ValueError("At least one invoice line is required.")
        header_discounts = [] if header_discounts is None else header_discounts
        header_taxes = [] if header_taxes is None else header_taxes
        header_charges = [] if header_charges is None else header_charges
        for name, value in (("header_discounts", header_discounts),
                            ("header_taxes", header_taxes),
                            ("header_charges", header_charges)):
            if not isinstance(value, (list, tuple)):
                raise ValueError(f"{name} must be a list or tuple.")

        def details(source, label):
            if not isinstance(source, dict):
                raise ValueError(f"{label} must be a dictionary.")
            name = source.get("name")
            code = source.get("code")
            if not isinstance(name, str) or not name.strip() or len(name) > 100:
                raise ValueError(f"{label} requires a name of 1 to 100 characters.")
            if code is not None and (
                not isinstance(code, str) or not code.strip() or len(code) > 40
            ):
                raise ValueError(f"{label} code must contain 1 to 40 characters.")
            return name.strip(), code

        def method_for(kind):
            if kind == "fixed":
                return "FIXED"
            if kind == "percentage":
                return "PERCENTAGE"
            raise ValueError("Calculation type must be 'fixed' or 'percentage'.")

        amounts, line_discounts, line_tax_inputs = [], [], []
        line_sequences = [0] * len(lines)
        header_sequence = 0
        components = []
        for index, line in enumerate(lines):
            if not isinstance(line, dict):
                raise ValueError(f"Invoice line at position {index} must be a dictionary.")
            amount = self._validate_decimal(
                line.get("invoice_amount"), f"invoice amount at position {index}",
                scale=2, minimum=Decimal("0"),
            )
            discounts, taxes = line.get("discounts", []), line.get("taxes", [])
            charges = line.get("charges", [])
            if (
                not isinstance(discounts, (list, tuple))
                or not isinstance(taxes, (list, tuple))
                or not isinstance(charges, (list, tuple))
            ):
                raise ValueError("Line discounts, taxes and charges must be lists or tuples.")
            amounts.append(amount)
            discount_result = self.calculate_line_financials(amount, discounts)
            line_discounts.append(discount_result)
            line_tax_inputs.append({"line_id": index, "taxes": taxes})
            for result in discount_result["discounts"]:
                source = discounts[result["sequence"] - 1]
                name, code = details(source, "Line discount")
                method = method_for(result["type"])
                line_sequences[index] += 1
                components.append({
                    "component_level": "LINE", "component_type": "DISCOUNT",
                    "component_name_snapshot": name, "component_code_snapshot": code,
                    "calculation_method": method,
                    "rate_snapshot": result["value"] if method == "PERCENTAGE" else None,
                    "amount": result["amount"],
                    "component_sequence": line_sequences[index],
                    "purchase_item_index": index,
                })
            for charge in charges:
                name, code = details(charge, "Line charge")
                charge_amount = self.validate_additional_charge(
                    charge.get("type"), charge.get("amount")
                )
                line_sequences[index] += 1
                components.append({
                    "component_level": "LINE", "component_type": "CHARGE",
                    "component_name_snapshot": name, "component_code_snapshot": code,
                    "calculation_method": "FIXED", "rate_snapshot": None,
                    "amount": charge_amount,
                    "component_sequence": line_sequences[index],
                    "purchase_item_index": index,
                })

        header_discount_result = self.calculate_header_discounts(
            [{"line_id": i, "net_amount": result["net_amount"]}
             for i, result in enumerate(line_discounts)],
            header_discounts,
        )
        remaining_basis = [result["net_amount"] for result in line_discounts]
        for result in header_discount_result["discounts"]:
            source = header_discounts[result["sequence"] - 1]
            name, code = details(source, "Header discount")
            method = method_for(result["type"])
            allocations = []
            for index, allocated in result["allocations"].items():
                allocations.append({
                    "purchase_item_index": index,
                    "allocation_basis": "NET_MERCHANDISE",
                    "allocation_basis_amount": remaining_basis[index],
                    "allocated_amount": allocated,
                })
                remaining_basis[index] -= allocated
            header_sequence += 1
            components.append({
                "component_level": "HEADER", "component_type": "DISCOUNT",
                "component_name_snapshot": name, "component_code_snapshot": code,
                "calculation_method": method,
                "rate_snapshot": result["value"] if method == "PERCENTAGE" else None,
                "amount": result["amount"], "component_sequence": header_sequence,
                "allocations": allocations,
            })

        line_tax_result = self.calculate_line_taxes(line_tax_inputs)
        for line_result in line_tax_result["lines"]:
            index = line_result["line_id"]
            source_taxes = line_tax_inputs[index]["taxes"]
            for result in line_result["taxes"]:
                source = source_taxes[result["sequence"] - 1]
                name, code = details(source, "Line tax")
                method = method_for(result["tax_type"])
                tax_code = source.get("tax_code", code)
                tax_name = source.get("tax_name", name)
                if tax_code is not None and (not isinstance(tax_code, str) or not tax_code.strip() or len(tax_code) > 30):
                    raise ValueError("Tax code must contain 1 to 30 characters.")
                if tax_name is not None and (not isinstance(tax_name, str) or not tax_name.strip() or len(tax_name) > 100):
                    raise ValueError("Tax name must contain 1 to 100 characters.")
                line_sequences[index] += 1
                components.append({
                    "component_level": "LINE", "component_type": "TAX",
                    "component_name_snapshot": name, "component_code_snapshot": code,
                    "calculation_method": method,
                    "rate_snapshot": result["value"] if method == "PERCENTAGE" else None,
                    "tax_code_snapshot": tax_code, "tax_name_snapshot": tax_name,
                    "taxable_basis": result["taxable_basis"] if method == "PERCENTAGE" else None,
                    "amount": result["amount"],
                    "component_sequence": line_sequences[index],
                    "purchase_item_index": index,
                })

        net_lines = header_discount_result["lines"]
        net_amounts = [line["net_amount"] for line in net_lines]
        eligible = [{"line_id": i, "eligible_amount": amount}
                    for i, amount in enumerate(net_amounts)]
        header_tax_result = self.calculate_header_taxes(eligible, header_taxes)
        for result in header_tax_result["taxes"]:
            source = header_taxes[result["sequence"] - 1]
            name, code = details(source, "Header tax")
            method = method_for(result["tax_type"])
            tax_code = source.get("tax_code", code)
            tax_name = source.get("tax_name", name)
            if tax_code is not None and (not isinstance(tax_code, str) or not tax_code.strip() or len(tax_code) > 30):
                raise ValueError("Tax code must contain 1 to 30 characters.")
            if tax_name is not None and (not isinstance(tax_name, str) or not tax_name.strip() or len(tax_name) > 100):
                raise ValueError("Tax name must contain 1 to 100 characters.")
            allocations = [{
                "purchase_item_index": index,
                "allocation_basis": "NET_MERCHANDISE",
                "allocation_basis_amount": net_amounts[index],
                "allocated_amount": allocated,
            } for index, allocated in result["allocations"].items()]
            header_sequence += 1
            components.append({
                "component_level": "HEADER", "component_type": "TAX",
                "component_name_snapshot": name, "component_code_snapshot": code,
                "calculation_method": method,
                "rate_snapshot": result["value"] if method == "PERCENTAGE" else None,
                "tax_code_snapshot": tax_code, "tax_name_snapshot": tax_name,
                "taxable_basis": result["taxable_basis"] if method == "PERCENTAGE" else None,
                "amount": result["amount"], "component_sequence": header_sequence,
                "allocations": allocations,
            })

        header_charge_result = self.calculate_header_charges(net_lines, header_charges)
        for result in header_charge_result["charges"]:
            source = header_charges[result["sequence"] - 1]
            name, code = details(source, "Header charge")
            allocations = [{
                "purchase_item_index": index,
                "allocation_basis": "NET_MERCHANDISE",
                "allocation_basis_amount": net_amounts[index],
                "allocated_amount": allocated,
            } for index, allocated in result["allocations"].items()]
            header_sequence += 1
            components.append({
                "component_level": "HEADER", "component_type": "CHARGE",
                "component_name_snapshot": name, "component_code_snapshot": code,
                "calculation_method": "FIXED", "rate_snapshot": None,
                "amount": result["amount"], "component_sequence": header_sequence,
                "allocations": allocations,
            })

        line_discount_total = sum(
            (result["total_discount"] for result in line_discounts), Decimal("0.00")
        )
        line_charge_total = sum(
            (
                component["amount"] for component in components
                if component["component_level"] == "LINE"
                and component["component_type"] == "CHARGE"
            ),
            Decimal("0.00"),
        )
        summary = self.calculate_invoice_total(
            line_amounts=amounts,
            line_discounts=line_discount_total,
            header_discounts=header_discount_result["total_discount"],
            line_taxes=line_tax_result["total_tax"],
            header_taxes=header_tax_result["total_tax"],
            line_charges=line_charge_total,
            header_charges=header_charge_result["total_charges"],
            supplied_invoice_total=supplied_invoice_total,
        )
        reviewed_lines = []
        for index, amount in enumerate(amounts):
            reviewed_lines.append({
                "purchase_item_index": index,
                "invoice_amount": amount,
                "line_discount": line_discounts[index]["total_discount"],
                "header_discount_allocation": net_lines[index]["total_discount"],
                "net_merchandise": net_lines[index]["net_amount"],
                "line_tax": line_tax_result["lines"][index]["total_tax"],
                "line_charge": sum(
                    (component["amount"] for component in components
                     if component["component_level"] == "LINE"
                     and component["component_type"] == "CHARGE"
                     and component["purchase_item_index"] == index),
                    Decimal("0.00"),
                ),
                "header_tax_allocation": header_tax_result["lines"][index]["allocated_tax"],
                "header_charge_allocation": header_charge_result["lines"][index]["allocated_charges"],
            })
        return {"summary": summary, "lines": reviewed_lines, "components": components}

    def calculate_derived_costs(
        self,
        net_purchase_amount,
        landed_amount,
        ordered_package_quantity,
        ordered_base_quantity=None,
        received_package_quantity=None,
        received_base_quantity=None,
    ):
        """
        Calculate net and landed costs using ordered and received quantities.

        Quantities must already be validated by the caller, including
        any required package-to-base-unit conversion.

        Derived costs are rounded to 8 decimal places using ROUND_HALF_UP.
        Missing quantity bases produce None.
        """
        cost_quantum = Decimal("0.00000001")

        net_amount = self._validate_decimal(
            net_purchase_amount,
            "net_purchase_amount",
            scale=self.MONEY_SCALE,
            max_digits=self.DEFAULT_MAX_DIGITS,
        )

        landed_value = self._validate_decimal(
            landed_amount,
            "landed_amount",
            scale=self.MONEY_SCALE,
            max_digits=self.DEFAULT_MAX_DIGITS,
        )

        if landed_value < net_amount:
            raise ValueError(
                "landed_amount cannot be less than net_purchase_amount."
            )

        def calculate_unit_cost(amount, quantity, field_name):
            if quantity is None:
                return None

            validated_quantity = self._validate_decimal(
                quantity,
                field_name,
                scale=8,
                minimum=Decimal("0"),
                max_digits=18,
            )

            if validated_quantity == 0:
                raise ValueError(
                    f"{field_name} must be greater than zero."
                )

            with localcontext() as context:
                context.prec = self.PRECISION
                result = amount / validated_quantity
                result = result.quantize(
                    cost_quantum,
                    rounding=ROUND_HALF_UP,
                )

            return self._validate_decimal(
                result,
                f"{field_name}_derived_cost",
                scale=8,
                minimum=Decimal("0"),
                max_digits=18,
            )

        def calculate_basis(amount):
            return {
                "ordered": {
                    "package_cost": calculate_unit_cost(
                        amount,
                        ordered_package_quantity,
                        "ordered_package_quantity",
                    ),
                    "base_unit_cost": calculate_unit_cost(
                        amount,
                        ordered_base_quantity,
                        "ordered_base_quantity",
                    ),
                },
                "received": {
                    "package_cost": calculate_unit_cost(
                        amount,
                        received_package_quantity,
                        "received_package_quantity",
                    ),
                    "base_unit_cost": calculate_unit_cost(
                        amount,
                        received_base_quantity,
                        "received_base_quantity",
                    ),
                },
            }

        return {
            "net_purchase_amount": net_amount,
            "landed_amount": landed_value,
            "net": calculate_basis(net_amount),
            "landed": calculate_basis(landed_value),
        }

    def calculate_tax(self, taxable_basis, tax_type, value):
        """Calculate an explicitly defined fixed or percentage tax."""

        basis_value = self._validate_decimal(
            taxable_basis,
            "taxable basis",
            scale=2,
            minimum=Decimal("0"),
        )

        if tax_type == "fixed":
            tax_amount = self._validate_decimal(
                value,
                "fixed tax",
                scale=2,
                minimum=Decimal("0"),
            )

        elif tax_type == "percentage":
            rate = self._validate_decimal(
                value,
                "tax rate",
                scale=6,
                minimum=Decimal("0"),
                max_digits=9,
            )

            tax_amount = self.round_money(
                self.calculate_percentage(basis_value, rate)
            )

        else:
            raise ValueError(
                "tax_type must be 'fixed' or 'percentage'."
            )

        return tax_amount

    def validate_additional_charge(self, charge_type, amount):
        """Validate an explicitly supplied additional purchase charge."""

        allowed_types = {"freight", "handling", "other"}

        if not isinstance(charge_type, str) or charge_type not in allowed_types:
            raise ValueError(
                "charge_type must be 'freight', 'handling', or 'other'."
            )

        return self._validate_decimal(
            amount,
            f"{charge_type} amount",
            scale=2,
            minimum=Decimal("0"),
        )

    def allocate_header_amount(
        self,
        amount,
        eligible_lines,
        enforce_eligible_caps=True,
    ):
        """Allocate proportionally, optionally limiting allocations to line values."""

        total = self._validate_decimal(
            amount,
            "amount",
            scale=2,
            minimum=Decimal("0"),
        )

        if not isinstance(eligible_lines, (list, tuple)):
            raise ValueError("eligible_lines must be a list or tuple.")

        if not isinstance(enforce_eligible_caps, bool):
            raise ValueError("enforce_eligible_caps must be a boolean.")

        normalized = []
        seen_ids = set()

        for index, line in enumerate(eligible_lines):
            if not isinstance(line, dict):
                raise ValueError("Each eligible line must be a dictionary.")

            line_id = line.get("line_id")

            if line_id is None or isinstance(line_id, bool):
                raise ValueError("Each eligible line requires a valid line_id.")

            try:
                hash(line_id)
            except TypeError:
                raise ValueError("line_id must be hashable.") from None

            if line_id in seen_ids:
                raise ValueError("Duplicate line_id in eligible_lines.")

            seen_ids.add(line_id)

            eligible_amount = self._validate_decimal(
                line.get("eligible_amount"),
                f"eligible_amount for line {line_id}",
                scale=8,
                minimum=Decimal("0"),
                max_digits=18,
            )

            normalized.append((line_id, eligible_amount, index))

        if total == 0:
            return {
                line_id: Decimal("0.00")
                for line_id, _, _ in normalized
            }

        positive_lines = [
            item for item in normalized if item[1] > 0
        ]

        if not positive_lines:
            raise ValueError("No positive eligible amounts are available.")

        with localcontext() as context:
            context.prec = self.PRECISION

            eligible_total = sum(
                (value for _, value, _ in positive_lines),
                Decimal("0"),
            )

            if enforce_eligible_caps and total > eligible_total:
                raise ValueError(
                    "Allocation amount exceeds the eligible total."
                )

            raw_shares = {
                line_id: total * value / eligible_total
                for line_id, value, _ in positive_lines
            }

            allocations = {
                line_id: share.quantize(
                    self.MONEY_QUANTUM,
                    rounding=ROUND_HALF_UP,
                )
                for line_id, share in raw_shares.items()
            }

            residual = total - sum(
                allocations.values(),
                Decimal("0.00"),
            )

            if residual != 0:
                if residual > 0:
                    # Only lines rounded down may receive a positive cent.
                    ordered_lines = sorted(
                        (
                            item
                            for item in positive_lines
                            if raw_shares[item[0]] > allocations[item[0]]
                        ),
                        key=lambda item: (
                            -(raw_shares[item[0]] - allocations[item[0]]),
                            item[2],
                        ),
                    )
                    adjustment = self.MONEY_QUANTUM
                else:
                    # Only lines rounded up may lose a cent.
                    ordered_lines = sorted(
                        (
                            item
                            for item in positive_lines
                            if raw_shares[item[0]] < allocations[item[0]]
                        ),
                        key=lambda item: (
                            raw_shares[item[0]] - allocations[item[0]],
                            item[2],
                        ),
                    )
                    adjustment = -self.MONEY_QUANTUM

                remaining_cents = int(
                    abs(residual) / self.MONEY_QUANTUM
                )

                for line_id, eligible_amount, _ in ordered_lines:
                    if remaining_cents == 0:
                        break

                    candidate = allocations[line_id] + adjustment

                    if candidate < 0:
                        continue

                    if enforce_eligible_caps and candidate > eligible_amount:
                        continue

                    allocations[line_id] = candidate
                    remaining_cents -= 1

                if remaining_cents:
                    raise ValueError(
                        "Unable to reconcile header allocation."
                    )

            # Enforce individual caps even when no residual adjustment was needed.
            if enforce_eligible_caps:
                for line_id, eligible_amount, _ in positive_lines:
                    if allocations[line_id] > eligible_amount:
                        raise ValueError(
                            "Unable to reconcile header allocation."
                        )

            result = {
                line_id: Decimal("0.00")
                for line_id, _, _ in normalized
            }
            result.update(allocations)

            if sum(result.values(), Decimal("0.00")) != total:
                raise ValueError("Header allocation does not reconcile.")

            return result
