
import unittest
from decimal import Decimal, getcontext

from app.services.purchase_financial_service import (
    PurchaseFinancialService,
)


class TestPurchaseFinancialService(unittest.TestCase):

    def setUp(self):
        self.service = PurchaseFinancialService()

    # Decimal validation

    def test_validate_decimal_accepts_valid_value(self):
        result = self.service._validate_decimal(
            "125.50", "amount", scale=2
        )
        self.assertEqual(result, Decimal("125.50"))

    def test_validate_decimal_rejects_boolean(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                True, "amount", scale=2
            )

    def test_validate_decimal_rejects_invalid_string(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                "invalid", "amount", scale=2
            )

    def test_validate_decimal_rejects_nan(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                "NaN", "amount", scale=2
            )

    def test_validate_decimal_rejects_infinity(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                "Infinity", "amount", scale=2
            )

    def test_validate_decimal_rejects_excess_scale(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                "10.123", "amount", scale=2
            )

    # Monetary rounding

    def test_round_money_rounds_half_up(self):
        self.assertEqual(
            self.service.round_money("10.125"),
            Decimal("10.13"),
        )

    def test_round_money_rounds_negative_half_up(self):
        self.assertEqual(
            self.service.round_money("-10.125"),
            Decimal("-10.13"),
        )

    # Percentage calculation

    def test_calculate_percentage(self):
        self.assertEqual(
            self.service.calculate_percentage(
                Decimal("200.00"),
                Decimal("5"),
            ),
            Decimal("10"),
        )

    def test_calculate_percentage_with_zero_basis(self):
        self.assertEqual(
            self.service.calculate_percentage(
                Decimal("0"),
                Decimal("5"),
            ),
            Decimal("0"),
        )

    def test_calculate_percentage_rejects_negative_rate(self):
        with self.assertRaises(ValueError):
            self.service.calculate_percentage(
                Decimal("100"),
                Decimal("-5"),
            )

    # Header allocation

    def test_allocate_header_amount_proportionally(self):
        result = self.service.allocate_header_amount(
            Decimal("10.00"),
            [
                {"line_id": 1, "eligible_amount": Decimal("100.00")},
                {"line_id": 2, "eligible_amount": Decimal("60.00")},
                {"line_id": 3, "eligible_amount": Decimal("40.00")},
            ],
        )

        self.assertEqual(
            result,
            {
                1: Decimal("5.00"),
                2: Decimal("3.00"),
                3: Decimal("2.00"),
            },
        )

    def test_allocate_header_amount_reconciles_residual_cents(self):
        result = self.service.allocate_header_amount(
            Decimal("0.01"),
            [
                {"line_id": 1, "eligible_amount": Decimal("1.00")},
                {"line_id": 2, "eligible_amount": Decimal("1.00")},
                {"line_id": 3, "eligible_amount": Decimal("1.00")},
            ],
        )

        self.assertEqual(
            sum(result.values()),
            Decimal("0.01"),
        )

        self.assertEqual(
            result,
            {
                1: Decimal("0.01"),
                2: Decimal("0.00"),
                3: Decimal("0.00"),
            },
        )

    def test_allocate_header_amount_preserves_zero_lines(self):
        result = self.service.allocate_header_amount(
            Decimal("1.00"),
            [
                {"line_id": 1, "eligible_amount": Decimal("0.00")},
                {"line_id": 2, "eligible_amount": Decimal("10.00")},
            ],
        )

        self.assertEqual(result[1], Decimal("0.00"))
        self.assertEqual(result[2], Decimal("1.00"))

    def test_allocate_header_amount_rejects_excess_amount(self):
        with self.assertRaises(ValueError):
            self.service.allocate_header_amount(
                Decimal("11.00"),
                [
                    {"line_id": 1, "eligible_amount": Decimal("10.00")},
                ],
            )

    def test_allocate_header_amount_rejects_duplicate_ids(self):
        with self.assertRaises(ValueError):
            self.service.allocate_header_amount(
                Decimal("1.00"),
                [
                    {"line_id": 1, "eligible_amount": Decimal("10.00")},
                    {"line_id": 1, "eligible_amount": Decimal("20.00")},
                ],
            )

    def test_allocate_header_amount_rejects_zero_eligible_lines(self):
        with self.assertRaises(ValueError):
            self.service.allocate_header_amount(
                Decimal("1.00"),
                [
                    {"line_id": 1, "eligible_amount": Decimal("0.00")},
                ],
            )

    def test_allocate_zero_amount_returns_zero_allocations(self):
        result = self.service.allocate_header_amount(
            Decimal("0.00"),
            [
                {"line_id": 1, "eligible_amount": Decimal("10.00")},
                {"line_id": 2, "eligible_amount": Decimal("0.00")},
            ],
        )

        self.assertEqual(
            result,
            {
                1: Decimal("0.00"),
                2: Decimal("0.00"),
            },
        )

    def test_round_money_accepts_minimum_negative_storage_value(self):
        result = self.service.round_money(Decimal("-9999999999.99"))
        self.assertEqual(result, Decimal("-9999999999.99"))


    def test_round_money_rejects_negative_value_outside_range(self):
        with self.assertRaises(ValueError):
            self.service.round_money(Decimal("-1000000000000.00"))


    def test_round_money_rejects_positive_value_outside_range(self):
        with self.assertRaises(ValueError):
            self.service.round_money(Decimal("1000000000000.00"))

    def test_round_money_rejects_value_that_rounds_beyond_storage_limit(self):
        with self.assertRaises(ValueError):
            self.service.round_money(Decimal("9999999999.995"))

    def test_calculations_are_independent_of_global_decimal_precision(self):
        original_precision = getcontext().prec

        try:
            getcontext().prec = 6
            service = PurchaseFinancialService()

            percentage = service.calculate_percentage(
                Decimal("123456789.12345678"),
                Decimal("12.345678"),
            )
            self.assertEqual(
                percentage,
                Decimal("15241577.6543209965279684"),
            )

            rounded = service.round_money(Decimal("123456789.125"))
            self.assertEqual(rounded, Decimal("123456789.13"))

            allocation = service.allocate_header_amount(
                Decimal("10.00"),
                [
                    {"line_id": 1, "eligible_amount": Decimal("33.33333333")},
                    {"line_id": 2, "eligible_amount": Decimal("66.66666667")},
                ],
            )
            self.assertEqual(
                allocation,
                {
                    1: Decimal("3.33"),
                    2: Decimal("6.67"),
                },
            )

            header_discounts = service.calculate_header_discounts(
                [
                    {"line_id": 1, "net_amount": Decimal("100.00")},
                    {"line_id": 2, "net_amount": Decimal("200.00")},
                ],
                [
                    {"type": "fixed", "value": Decimal("10.00")},
                    {"type": "fixed", "value": Decimal("20.00")},
                ],
            )
            self.assertEqual(
                header_discounts["total_discount"],
                Decimal("30.00"),
            )

            header_charges = service.calculate_header_charges(
                [
                    {"line_id": 1, "net_amount": Decimal("100.00")},
                    {"line_id": 2, "net_amount": Decimal("200.00")},
                ],
                [
                    {"type": "freight", "amount": Decimal("10.00")},
                    {"type": "handling", "amount": Decimal("20.00")},
                ],
            )
            self.assertEqual(
                header_charges["total_charges"],
                Decimal("30.00"),
            )

            line_taxes = service.calculate_line_taxes([
                {
                    "line_id": 1,
                    "taxes": [
                        {
                            "taxable_basis": "100.00",
                            "tax_type": "fixed",
                            "value": "10.00",
                        },
                        {
                            "taxable_basis": "100.00",
                            "tax_type": "fixed",
                            "value": "20.00",
                        },
                    ],
                }
            ])
            self.assertEqual(
                line_taxes["total_tax"],
                Decimal("30.00"),
            )

        finally:
            getcontext().prec = original_precision

    def test_one_cent_allocation_uses_stable_line_order(self):
        result = self.service.allocate_header_amount(
            Decimal("0.01"),
            [
                {"line_id": 1, "eligible_amount": Decimal("1.00")},
                {"line_id": 2, "eligible_amount": Decimal("1.00")},
                {"line_id": 3, "eligible_amount": Decimal("1.00")},
                {"line_id": 4, "eligible_amount": Decimal("1.00")},
            ],
        )

        self.assertEqual(
            result,
            {
                1: Decimal("0.01"),
                2: Decimal("0.00"),
                3: Decimal("0.00"),
                4: Decimal("0.00"),
            },
        )

    def test_negative_residual_uses_stable_line_order(self):
        result = self.service.allocate_header_amount(
            Decimal("0.03"),
            [
                {"line_id": 1, "eligible_amount": Decimal("1.00")},
                {"line_id": 2, "eligible_amount": Decimal("1.00")},
                {"line_id": 3, "eligible_amount": Decimal("1.00")},
                {"line_id": 4, "eligible_amount": Decimal("1.00")},
            ],
        )

        self.assertEqual(
            result,
            {
                1: Decimal("0.00"),
                2: Decimal("0.01"),
                3: Decimal("0.01"),
                4: Decimal("0.01"),
            },
        )

    def test_allocation_at_exact_eligible_limit(self):
        result = self.service.allocate_header_amount(
            Decimal("4.00"),
            [
                {"line_id": 1, "eligible_amount": Decimal("1.00")},
                {"line_id": 2, "eligible_amount": Decimal("1.00")},
                {"line_id": 3, "eligible_amount": Decimal("1.00")},
                {"line_id": 4, "eligible_amount": Decimal("1.00")},
            ],
        )

        self.assertEqual(
            result,
            {
                1: Decimal("1.00"),
                2: Decimal("1.00"),
                3: Decimal("1.00"),
                4: Decimal("1.00"),
            },
        )

    def test_allocation_rejects_boolean_line_id(self):
        with self.assertRaises(ValueError):
            self.service.allocate_header_amount(
                Decimal("0.01"),
                [{"line_id": True, "eligible_amount": Decimal("1.00")}],
            )

    def test_allocation_rejects_unhashable_line_id(self):
        with self.assertRaises(ValueError):
            self.service.allocate_header_amount(
                Decimal("0.01"),
                [{"line_id": [], "eligible_amount": Decimal("1.00")}],
            )

    def test_calculates_fixed_discount(self):
        result = self.service.calculate_discount(
            Decimal("100.00"), "fixed", Decimal("15.00")
        )
        self.assertEqual(result, Decimal("15.00"))

    def test_calculates_percentage_discount(self):
        result = self.service.calculate_discount(
            Decimal("100.00"), "percentage", Decimal("12.5")
        )
        self.assertEqual(result, Decimal("12.50"))

    def test_rounds_percentage_discount_half_up(self):
        result = self.service.calculate_discount(
            Decimal("10.00"), "percentage", Decimal("12.5")
        )
        self.assertEqual(result, Decimal("1.25"))

    def test_allows_full_discount(self):
        result = self.service.calculate_discount(
            Decimal("100.00"), "percentage", Decimal("100")
        )
        self.assertEqual(result, Decimal("100.00"))

    def test_rejects_discount_above_basis(self):
        with self.assertRaises(ValueError):
            self.service.calculate_discount(
                Decimal("100.00"), "fixed", Decimal("100.01")
            )

    def test_rejects_percentage_above_100(self):
        with self.assertRaises(ValueError):
            self.service.calculate_discount(
                Decimal("100.00"), "percentage", Decimal("100.01")
            )

    def test_rejects_unknown_discount_type(self):
        with self.assertRaises(ValueError):
            self.service.calculate_discount(
                Decimal("100.00"), "unknown", Decimal("10.00")
            )

    def test_percentage_discount_uses_half_up_rounding(self):
        result = self.service.calculate_discount(
            Decimal("0.10"),
            "percentage",
            Decimal("5"),
        )
        self.assertEqual(result, Decimal("0.01"))

    def test_zero_discount(self):
        result = self.service.calculate_discount(
            Decimal("100.00"),
            "fixed",
            Decimal("0.00"),
        )
        self.assertEqual(result, Decimal("0.00"))

    def test_rejects_fixed_discount_with_excess_precision(self):
        with self.assertRaises(ValueError):
            self.service.calculate_discount(
                Decimal("100.00"),
                "fixed",
                Decimal("10.001"),
            )

    def test_calculates_fixed_tax(self):
        result = self.service.calculate_tax(
            Decimal("100.00"), "fixed", Decimal("5.00")
        )
        self.assertEqual(result, Decimal("5.00"))

    def test_calculates_percentage_tax(self):
        result = self.service.calculate_tax(
            Decimal("100.00"), "percentage", Decimal("18")
        )
        self.assertEqual(result, Decimal("18.00"))

    def test_percentage_tax_uses_half_up_rounding(self):
        result = self.service.calculate_tax(
            Decimal("0.10"), "percentage", Decimal("5")
        )
        self.assertEqual(result, Decimal("0.01"))

    def test_allows_tax_rate_above_100_percent(self):
        result = self.service.calculate_tax(
            Decimal("100.00"), "percentage", Decimal("125")
        )
        self.assertEqual(result, Decimal("125.00"))

    def test_allows_zero_tax(self):
        result = self.service.calculate_tax(
            Decimal("100.00"), "fixed", Decimal("0.00")
        )
        self.assertEqual(result, Decimal("0.00"))

    def test_rejects_negative_tax_rate(self):
        with self.assertRaises(ValueError):
            self.service.calculate_tax(
                Decimal("100.00"), "percentage", Decimal("-1")
            )

    def test_rejects_fixed_tax_with_excess_precision(self):
        with self.assertRaises(ValueError):
            self.service.calculate_tax(
                Decimal("100.00"), "fixed", Decimal("5.001")
            )

    def test_rejects_unknown_tax_type(self):
        with self.assertRaises(ValueError):
            self.service.calculate_tax(
                Decimal("100.00"), "unknown", Decimal("5.00")
            )

    def test_validates_freight_charge(self):
        result = self.service.validate_additional_charge(
            "freight", Decimal("150.00")
        )
        self.assertEqual(result, Decimal("150.00"))

    def test_validates_handling_charge(self):
        result = self.service.validate_additional_charge(
            "handling", Decimal("25.50")
        )
        self.assertEqual(result, Decimal("25.50"))

    def test_validates_other_charge(self):
        result = self.service.validate_additional_charge(
            "other", Decimal("10.00")
        )
        self.assertEqual(result, Decimal("10.00"))

    def test_allows_zero_additional_charge(self):
        result = self.service.validate_additional_charge(
            "freight", Decimal("0.00")
        )
        self.assertEqual(result, Decimal("0.00"))

    def test_rejects_negative_additional_charge(self):
        with self.assertRaises(ValueError):
            self.service.validate_additional_charge(
                "freight", Decimal("-10.00")
            )

    def test_rejects_unknown_additional_charge_type(self):
        with self.assertRaises(ValueError):
            self.service.validate_additional_charge(
                "delivery", Decimal("10.00")
            )

    def test_line_financials_without_discounts(self):
        result = self.service.calculate_line_financials(
            Decimal("1000.00")
        )
        self.assertEqual(result["original_amount"], Decimal("1000.00"))
        self.assertEqual(result["total_discount"], Decimal("0.00"))
        self.assertEqual(result["net_amount"], Decimal("1000.00"))

    def test_applies_sequential_fixed_and_percentage_discounts(self):
        result = self.service.calculate_line_financials(
            Decimal("1000.00"),
            [
                {"type": "fixed", "value": Decimal("100.00")},
                {"type": "percentage", "value": Decimal("10")},
            ],
        )

        self.assertEqual(result["total_discount"], Decimal("190.00"))
        self.assertEqual(result["net_amount"], Decimal("810.00"))

    def test_preserves_discount_application_order(self):
        result = self.service.calculate_line_financials(
            Decimal("1000.00"),
            [
                {"type": "percentage", "value": Decimal("10")},
                {"type": "fixed", "value": Decimal("100.00")},
            ],
        )

        self.assertEqual(result["total_discount"], Decimal("200.00"))
        self.assertEqual(result["net_amount"], Decimal("800.00"))

    def test_rejects_sequential_discount_exceeding_remaining_amount(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_financials(
                Decimal("100.00"),
                [
                    {"type": "fixed", "value": Decimal("80.00")},
                    {"type": "fixed", "value": Decimal("30.00")},
                ],
            )

    def test_rejects_invalid_discount_entry(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_financials(
                Decimal("100.00"),
                ["invalid"],
            )

    def test_preserves_each_discount_amount(self):
        result = self.service.calculate_line_financials(
            Decimal("1000.00"),
            [
                {"type": "fixed", "value": Decimal("100.00")},
                {"type": "percentage", "value": Decimal("10")},
            ],
        )

        self.assertEqual(
            [item["amount"] for item in result["discounts"]],
            [Decimal("100.00"), Decimal("90.00")],
        )

    def test_header_fixed_discount_allocation(self):
        result = self.service.calculate_header_discounts(
            [
                {"line_id": 1, "net_amount": Decimal("600.00")},
                {"line_id": 2, "net_amount": Decimal("400.00")},
            ],
            [{"type": "fixed", "value": Decimal("100.00")}],
        )

        self.assertEqual(result["total_discount"], Decimal("100.00"))
        self.assertEqual(
            [line["net_amount"] for line in result["lines"]],
            [Decimal("540.00"), Decimal("360.00")],
        )

    def test_header_percentage_discount(self):
        result = self.service.calculate_header_discounts(
            [
                {"line_id": 1, "net_amount": Decimal("600.00")},
                {"line_id": 2, "net_amount": Decimal("400.00")},
            ],
            [{"type": "percentage", "value": Decimal("10")}],
        )

        self.assertEqual(result["total_discount"], Decimal("100.00"))


    def test_sequential_header_discounts_use_remaining_basis(self):
        result = self.service.calculate_header_discounts(
            [
                {"line_id": 1, "net_amount": Decimal("600.00")},
                {"line_id": 2, "net_amount": Decimal("400.00")},
            ],
            [
                {"type": "fixed", "value": Decimal("100.00")},
                {"type": "percentage", "value": Decimal("10")},
            ],
        )

        self.assertEqual(result["total_discount"], Decimal("190.00"))
        self.assertEqual(
            sum(line["net_amount"] for line in result["lines"]),
            Decimal("810.00"),
        )

    def test_zero_value_line_receives_no_header_discount(self):
        result = self.service.calculate_header_discounts(
            [
                {"line_id": 1, "net_amount": Decimal("0.00")},
                {"line_id": 2, "net_amount": Decimal("100.00")},
            ],
            [{"type": "fixed", "value": Decimal("10.00")}],
        )

        self.assertEqual(result["lines"][0]["total_discount"], Decimal("0.00"))
        self.assertEqual(result["lines"][1]["total_discount"], Decimal("10.00"))

    def test_rejects_header_discount_exceeding_eligible_amount(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_discounts(
                [{"line_id": 1, "net_amount": Decimal("100.00")}],
                [{"type": "fixed", "value": Decimal("101.00")}],
            )

    def test_rejects_duplicate_header_discount_line_ids(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_discounts(
                [
                    {"line_id": 1, "net_amount": Decimal("100.00")},
                    {"line_id": 1, "net_amount": Decimal("200.00")},
                ]
            )

    def test_rejects_header_discount_aggregate_overflow(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_discounts(
                [
                    {"line_id": 1, "net_amount": Decimal("6000000000.00")},
                    {"line_id": 2, "net_amount": Decimal("6000000000.00")},
                ],
                [
                    {"type": "fixed", "value": Decimal("6000000000.00")},
                    {"type": "fixed", "value": Decimal("6000000000.00")},
                ],
            )

    def test_header_freight_allocation(self):
        result = self.service.calculate_header_charges(
            [
                {"line_id": 1, "net_amount": Decimal("600.00")},
                {"line_id": 2, "net_amount": Decimal("400.00")},
            ],
            [{"type": "freight", "amount": Decimal("100.00")}],
        )

        self.assertEqual(result["total_charges"], Decimal("100.00"))
        self.assertEqual(
            result["lines"][0]["allocated_charges"],
            Decimal("60.00"),
        )
        self.assertEqual(
            result["lines"][1]["allocated_charges"],
            Decimal("40.00"),
        )


    def test_header_charge_can_exceed_merchandise_total(self):
        result = self.service.calculate_header_charges(
            [
                {"line_id": 1, "net_amount": Decimal("300.00")},
                {"line_id": 2, "net_amount": Decimal("200.00")},
            ],
            [{"type": "freight", "amount": Decimal("1000.00")}],
        )

        self.assertEqual(result["total_charges"], Decimal("1000.00"))
        self.assertEqual(
            sum(
                line["allocated_charges"]
                for line in result["lines"]
            ),
            Decimal("1000.00"),
        )

    def test_multiple_header_charges_remain_separate(self):
        result = self.service.calculate_header_charges(
            [
                {"line_id": 1, "net_amount": Decimal("600.00")},
                {"line_id": 2, "net_amount": Decimal("400.00")},
            ],
            [
                {"type": "freight", "amount": Decimal("100.00")},
                {"type": "handling", "amount": Decimal("50.00")},
            ],
        )

        self.assertEqual(len(result["charges"]), 2)
        self.assertEqual(result["total_charges"], Decimal("150.00"))

    def test_rejects_header_charge_aggregate_overflow(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_charges(
                [
                    {"line_id": 1, "net_amount": Decimal("6000000000.00")},
                    {"line_id": 2, "net_amount": Decimal("6000000000.00")},
                ],
                [
                    {"type": "freight", "amount": Decimal("6000000000.00")},
                    {"type": "handling", "amount": Decimal("6000000000.00")},
                ],
            )

    def test_zero_value_line_receives_no_header_charge(self):
        result = self.service.calculate_header_charges(
            [
                {"line_id": 1, "net_amount": Decimal("0.00")},
                {"line_id": 2, "net_amount": Decimal("100.00")},
            ],
            [{"type": "freight", "amount": Decimal("10.00")}],
        )

        self.assertEqual(
            result["lines"][0]["allocated_charges"],
            Decimal("0.00"),
        )
        self.assertEqual(
            result["lines"][1]["allocated_charges"],
            Decimal("10.00"),
        )

    def test_zero_header_charge(self):
        result = self.service.calculate_header_charges(
            [{"line_id": 1, "net_amount": Decimal("100.00")}],
            [{"type": "freight", "amount": Decimal("0.00")}],
        )

        self.assertEqual(result["total_charges"], Decimal("0.00"))

    def test_rejects_unknown_header_charge_type(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_charges(
                [{"line_id": 1, "net_amount": Decimal("100.00")}],
                [{"type": "unknown", "amount": Decimal("10.00")}],
            )

    def test_rejects_header_charge_without_positive_eligible_lines(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_charges(
                [{"line_id": 1, "net_amount": Decimal("0.00")}],
                [{"type": "freight", "amount": Decimal("10.00")}],
            )

    # Line tax orchestration

    def test_calculates_percentage_line_tax(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [
                    {
                        "taxable_basis": "100.00",
                        "tax_type": "percentage",
                        "value": "10",
                    }
                ],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("10.00"),
        )
        self.assertEqual(result["total_tax"], Decimal("10.00"))

    def test_calculates_fixed_line_tax(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [
                    {
                        "taxable_basis": "100.00",
                        "tax_type": "fixed",
                        "value": "12.50",
                    }
                ],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("12.50"),
        )

    def test_calculates_multiple_independent_line_taxes(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [
                    {
                        "taxable_basis": "100.00",
                        "tax_type": "percentage",
                        "value": "10",
                    },
                    {
                        "taxable_basis": "100.00",
                        "tax_type": "percentage",
                        "value": "5",
                    },
                ],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("15.00"),
        )
        self.assertEqual(result["total_tax"], Decimal("15.00"))

    def test_rejects_line_tax_aggregate_overflow(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_taxes([
                {
                    "line_id": 1,
                    "taxes": [
                        {
                            "taxable_basis": "0.00",
                            "tax_type": "fixed",
                            "value": "6000000000.00",
                        },
                        {
                            "taxable_basis": "0.00",
                            "tax_type": "fixed",
                            "value": "6000000000.00",
                        },
                    ],
                }
            ])

    def test_rejects_overall_line_tax_aggregate_overflow(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_taxes([
                {
                    "line_id": 1,
                    "taxes": [
                        {
                            "taxable_basis": "0.00",
                            "tax_type": "fixed",
                            "value": "6000000000.00",
                        },
                    ],
                },
                {
                    "line_id": 2,
                    "taxes": [
                        {
                            "taxable_basis": "0.00",
                            "tax_type": "fixed",
                            "value": "6000000000.00",
                        },
                    ],
                },
            ])

    def test_preserves_separate_taxable_bases(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [
                    {
                        "taxable_basis": "100.00",
                        "tax_type": "percentage",
                        "value": "10",
                    },
                    {
                        "taxable_basis": "50.00",
                        "tax_type": "percentage",
                        "value": "5",
                    },
                ],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("12.50"),
        )

    def test_rounds_line_tax_using_half_up(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [
                    {
                        "taxable_basis": "10.05",
                        "tax_type": "percentage",
                        "value": "10",
                    }
                ],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("1.01"),
        )

    def test_zero_taxable_basis_produces_zero_tax(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [
                    {
                        "taxable_basis": "0.00",
                        "tax_type": "percentage",
                        "value": "10",
                    }
                ],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("0.00"),
        )

    def test_line_without_tax_components_has_zero_tax(self):
        result = self.service.calculate_line_taxes([
            {
                "line_id": 1,
                "taxes": [],
            }
        ])

        self.assertEqual(
            result["lines"][0]["total_tax"],
            Decimal("0.00"),
        )

    def test_rejects_duplicate_line_ids(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_taxes([
                {"line_id": 1, "taxes": []},
                {"line_id": 1, "taxes": []},
            ])

    def test_rejects_missing_taxable_basis(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_taxes([
                {
                    "line_id": 1,
                    "taxes": [
                        {
                            "tax_type": "percentage",
                            "value": "10",
                        }
                    ],
                }
            ])

    def test_rejects_invalid_tax_collection(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_taxes([
                {
                    "line_id": 1,
                    "taxes": "invalid",
                }
            ])

    def test_rejects_invalid_line_collection(self):
        with self.assertRaises(ValueError):
            self.service.calculate_line_taxes("invalid")

    # Header tax orchestration

    def test_calculates_percentage_header_tax_from_explicit_basis(self):
        result = self.service.calculate_header_taxes(
            eligible_lines=[],
            taxes=[
                {
                    "tax_type": "percentage",
                    "taxable_basis": "250.00",
                    "value": "10",
                }
            ],
        )

        self.assertEqual(result["total_tax"], Decimal("25.00"))
        self.assertEqual(result["taxes"][0]["amount"], Decimal("25.00"))
        self.assertEqual(result["taxes"][0]["allocations"], {})

    def test_allocates_fixed_header_tax_proportionally(self):
        result = self.service.calculate_header_taxes(
            eligible_lines=[
                {"line_id": 1, "eligible_amount": "100.00"},
                {"line_id": 2, "eligible_amount": "300.00"},
            ],
            taxes=[
                {
                    "tax_type": "fixed",
                    "value": "20.00",
                }
            ],
        )

        self.assertEqual(
            result["taxes"][0]["allocations"],
            {
                1: Decimal("5.00"),
                2: Decimal("15.00"),
            },
        )
        self.assertEqual(result["total_tax"], Decimal("20.00"))

    def test_fixed_header_tax_allocation_reconciles_rounding(self):
        result = self.service.calculate_header_taxes(
            eligible_lines=[
                {"line_id": 1, "eligible_amount": "1.00"},
                {"line_id": 2, "eligible_amount": "1.00"},
                {"line_id": 3, "eligible_amount": "1.00"},
            ],
            taxes=[
                {
                    "tax_type": "fixed",
                    "value": "10.00",
                }
            ],
        )

        allocations = result["taxes"][0]["allocations"]

        self.assertEqual(
            sum(allocations.values(), Decimal("0.00")),
            Decimal("10.00"),
        )

    def test_fixed_header_tax_zero_amount_needs_no_positive_basis(self):
        result = self.service.calculate_header_taxes(
            eligible_lines=[
                {"line_id": 1, "eligible_amount": "0.00"},
            ],
            taxes=[
                {
                    "tax_type": "fixed",
                    "value": "0.00",
                }
            ],
        )

        self.assertEqual(result["total_tax"], Decimal("0.00"))
        self.assertEqual(
            result["taxes"][0]["allocations"],
            {1: Decimal("0.00")},
        )

    def test_rejects_positive_fixed_tax_without_eligible_lines(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines=[],
                taxes=[
                    {
                        "tax_type": "fixed",
                        "value": "10.00",
                    }
                ],
            )

    def test_rejects_percentage_header_tax_without_explicit_basis(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines=[],
                taxes=[
                    {
                        "tax_type": "percentage",
                        "value": "10",
                    }
                ],
            )

    def test_calculates_multiple_independent_header_taxes(self):
        result = self.service.calculate_header_taxes(
            eligible_lines=[
                {"line_id": 1, "eligible_amount": "100.00"},
            ],
            taxes=[
                {
                    "tax_type": "percentage",
                    "taxable_basis": "100.00",
                    "value": "10",
                },
                {
                    "tax_type": "fixed",
                    "value": "5.00",
                },
            ],
        )

        self.assertEqual(result["total_tax"], Decimal("15.00"))
        self.assertEqual(
            result["taxes"][0]["amount"],
            Decimal("10.00"),
        )
        self.assertEqual(
            result["taxes"][1]["amount"],
            Decimal("5.00"),
        )
        self.assertEqual(
            result["lines"][0]["allocated_tax"],
            Decimal("5.00"),
        )

    def test_rejects_header_tax_aggregate_overflow(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines=[],
                taxes=[
                    {
                        "tax_type": "percentage",
                        "taxable_basis": "6000000000.00",
                        "value": "100",
                    },
                    {
                        "tax_type": "percentage",
                        "taxable_basis": "6000000000.00",
                        "value": "100",
                    },
                ],
            )

    def test_rejects_duplicate_header_tax_line_ids(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines=[
                    {"line_id": 1, "eligible_amount": "100.00"},
                    {"line_id": 1, "eligible_amount": "200.00"},
                ],
                taxes=[],
            )

    def test_rejects_negative_header_tax_eligible_amount(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines=[
                    {"line_id": 1, "eligible_amount": "-10.00"},
                ],
                taxes=[],
            )

    def test_rejects_invalid_header_tax_collection(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines=[],
                taxes="invalid",
            )

    def test_rejects_invalid_header_line_collection(self):
        with self.assertRaises(ValueError):
            self.service.calculate_header_taxes(
                eligible_lines="invalid",
                taxes=[],
            )

    # Invoice total reconciliation

    def test_calculates_invoice_total_without_adjustments(self):
        result = self.service.calculate_invoice_total(
            line_amounts=["100.00", "50.00"],
        )

        self.assertEqual(
            result["merchandise_subtotal"],
            Decimal("150.00"),
        )
        self.assertEqual(result["invoice_total"], Decimal("150.00"))

    def test_calculates_invoice_total_with_all_components(self):
        result = self.service.calculate_invoice_total(
            line_amounts=["100.00", "50.00"],
            line_discounts="5.00",
            header_discounts="10.00",
            line_taxes="8.00",
            header_taxes="4.00",
            line_charges="3.00",
            header_charges="2.00",
        )

        self.assertEqual(result["merchandise_subtotal"], Decimal("150.00"))
        self.assertEqual(result["total_discounts"], Decimal("15.00"))
        self.assertEqual(result["net_merchandise"], Decimal("135.00"))
        self.assertEqual(result["total_taxes"], Decimal("12.00"))
        self.assertEqual(result["total_charges"], Decimal("5.00"))
        self.assertEqual(result["invoice_total"], Decimal("152.00"))

    def test_calculates_invoice_total_with_zero_components(self):
        result = self.service.calculate_invoice_total(
            line_amounts=["75.25"],
            line_discounts="0.00",
            header_discounts="0.00",
            line_taxes="0.00",
            header_taxes="0.00",
            line_charges="0.00",
            header_charges="0.00",
        )

        self.assertEqual(result["invoice_total"], Decimal("75.25"))

    def test_allows_discounts_equal_to_merchandise_subtotal(self):
        result = self.service.calculate_invoice_total(
            line_amounts=["100.00"],
            line_discounts="60.00",
            header_discounts="40.00",
        )

        self.assertEqual(result["net_merchandise"], Decimal("0.00"))
        self.assertEqual(result["invoice_total"], Decimal("0.00"))

    def test_rejects_discounts_exceeding_merchandise_subtotal(self):
        with self.assertRaises(ValueError):
            self.service.calculate_invoice_total(
                line_amounts=["100.00"],
                line_discounts="60.00",
                header_discounts="40.01",
            )

    def test_rejects_empty_invoice_lines(self):
        with self.assertRaises(ValueError):
            self.service.calculate_invoice_total(line_amounts=[])

    def test_rejects_invalid_line_amount_collection(self):
        with self.assertRaises(ValueError):
            self.service.calculate_invoice_total(line_amounts="100.00")

    def test_rejects_negative_financial_component(self):
        with self.assertRaises(ValueError):
            self.service.calculate_invoice_total(
                line_amounts=["100.00"],
                line_taxes="-1.00",
            )

    def test_rejects_excess_precision_in_financial_component(self):
        with self.assertRaises(ValueError):
            self.service.calculate_invoice_total(
                line_amounts=["100.00"],
                header_charges="1.001",
            )

    def test_does_not_double_count_component_allocations(self):
        # The method accepts component totals, not their allocation breakdowns.
        result = self.service.calculate_invoice_total(
            line_amounts=["100.00", "100.00"],
            header_discounts="10.00",
            header_taxes="5.00",
            header_charges="3.00",
        )

        self.assertEqual(result["invoice_total"], Decimal("198.00"))

    def test_invoice_total_rejects_merchandise_subtotal_overflow(self):
        with self.assertRaisesRegex(
            ValueError,
            "merchandise subtotal exceeds the allowed range",
        ):
            self.service.calculate_invoice_total(
                line_amounts=[
                    Decimal("6000000000.00"),
                    Decimal("6000000000.00"),
                ]
            )

    def test_invoice_total_rejects_final_total_overflow(self):
        with self.assertRaisesRegex(
            ValueError,
            "invoice total exceeds the allowed range",
        ):
            self.service.calculate_invoice_total(
                line_amounts=[Decimal("9999999999.00")],
                line_charges=Decimal("1.00"),
                header_charges=Decimal("1.00"),
            )

    def test_allocation_rejects_rounding_that_exceeds_individual_caps(self):
        with self.assertRaisesRegex(
            ValueError,
            "Unable to reconcile header allocation",
        ):
            self.service.allocate_header_amount(
                Decimal("0.01"),
                [
                    {"line_id": 1, "eligible_amount": Decimal("0.005")},
                    {"line_id": 2, "eligible_amount": Decimal("0.005")},
                ],
                enforce_eligible_caps=True,
            )

    def test_invoice_total_accepts_matching_supplied_header_total(self):
        result = self.service.calculate_invoice_total(
            line_amounts=[Decimal("100.00")],
            supplied_invoice_total=Decimal("100.00"),
        )

        self.assertEqual(
            result["invoice_total"],
            Decimal("100.00"),
        )

    def test_invoice_total_rejects_mismatching_supplied_header_total(self):
        with self.assertRaisesRegex(
            ValueError,
            "Supplied invoice total does not match calculated",
        ):
            self.service.calculate_invoice_total(
                line_amounts=[Decimal("100.00")],
                supplied_invoice_total=Decimal("99.00"),
            )

    def test_invoice_total_rejects_invalid_supplied_header_total(self):
        with self.assertRaises(ValueError):
            self.service.calculate_invoice_total(
                line_amounts=[Decimal("100.00")],
                supplied_invoice_total=Decimal("100.001"),
            )

    # Derived package and base-unit costs

    def test_calculate_derived_costs_for_ordered_and_received_quantities(self):
        result = self.service.calculate_derived_costs(
            net_purchase_amount="900.00",
            landed_amount="960.00",
            ordered_package_quantity="10",
            ordered_base_quantity="100",
            received_package_quantity="8",
            received_base_quantity="80",
        )

        self.assertEqual(
            result["net_purchase_amount"],
            Decimal("900.00"),
        )
        self.assertEqual(
            result["landed_amount"],
            Decimal("960.00"),
        )

        self.assertEqual(
            result["net"]["ordered"]["package_cost"],
            Decimal("90.00000000"),
        )
        self.assertEqual(
            result["net"]["ordered"]["base_unit_cost"],
            Decimal("9.00000000"),
        )
        self.assertEqual(
            result["net"]["received"]["package_cost"],
            Decimal("112.50000000"),
        )
        self.assertEqual(
            result["net"]["received"]["base_unit_cost"],
            Decimal("11.25000000"),
        )

        self.assertEqual(
            result["landed"]["ordered"]["package_cost"],
            Decimal("96.00000000"),
        )
        self.assertEqual(
            result["landed"]["ordered"]["base_unit_cost"],
            Decimal("9.60000000"),
        )
        self.assertEqual(
            result["landed"]["received"]["package_cost"],
            Decimal("120.00000000"),
        )
        self.assertEqual(
            result["landed"]["received"]["base_unit_cost"],
            Decimal("12.00000000"),
        )

    def test_calculate_derived_costs_preserves_precision(self):
        result = self.service.calculate_derived_costs(
            net_purchase_amount="100.00",
            landed_amount="100.00",
            ordered_package_quantity="3",
        )

        self.assertEqual(
            result["net"]["ordered"]["package_cost"],
            Decimal("33.33333333"),
        )
        self.assertEqual(
            result["landed"]["ordered"]["package_cost"],
            Decimal("33.33333333"),
        )

    def test_calculate_derived_costs_returns_none_for_missing_quantities(self):
        result = self.service.calculate_derived_costs(
            net_purchase_amount="100.00",
            landed_amount="110.00",
            ordered_package_quantity="2",
        )

        self.assertIsNotNone(result["net"]["ordered"]["package_cost"])
        self.assertIsNone(result["net"]["ordered"]["base_unit_cost"])
        self.assertIsNotNone(result["landed"]["ordered"]["package_cost"])
        self.assertIsNone(result["landed"]["ordered"]["base_unit_cost"])

        self.assertIsNone(result["net"]["received"]["package_cost"])
        self.assertIsNone(result["net"]["received"]["base_unit_cost"])
        self.assertIsNone(result["landed"]["received"]["package_cost"])
        self.assertIsNone(result["landed"]["received"]["base_unit_cost"])

    def test_calculate_derived_costs_rejects_zero_quantity(self):
        with self.assertRaises(ValueError):
            self.service.calculate_derived_costs(
                net_purchase_amount="100.00",
                landed_amount="100.00",
                ordered_package_quantity="0",
            )

    def test_calculate_derived_costs_rejects_negative_quantity(self):
        with self.assertRaises(ValueError):
            self.service.calculate_derived_costs(
                net_purchase_amount="100.00",
                landed_amount="100.00",
                ordered_package_quantity="-2",
            )

    def test_calculate_derived_costs_rejects_landed_amount_below_net(self):
        with self.assertRaises(ValueError):
            self.service.calculate_derived_costs(
                net_purchase_amount="100.00",
                landed_amount="90.00",
                ordered_package_quantity="2",
            )

    def test_calculate_derived_costs_preserves_net_and_landed_bases(self):
        result = self.service.calculate_derived_costs(
            net_purchase_amount=Decimal("900.00"),
            landed_amount=Decimal("960.00"),
            ordered_package_quantity=Decimal("10"),
            ordered_base_quantity=Decimal("100"),
            received_package_quantity=Decimal("8"),
            received_base_quantity=Decimal("80"),
        )

        self.assertEqual(
            result["net"]["ordered"]["package_cost"],
            Decimal("90.00000000"),
        )
        self.assertEqual(
            result["net"]["ordered"]["base_unit_cost"],
            Decimal("9.00000000"),
        )
        self.assertEqual(
            result["net"]["received"]["package_cost"],
            Decimal("112.50000000"),
        )
        self.assertEqual(
            result["net"]["received"]["base_unit_cost"],
            Decimal("11.25000000"),
        )
        self.assertEqual(
            result["landed"]["ordered"]["package_cost"],
            Decimal("96.00000000"),
        )
        self.assertEqual(
            result["landed"]["ordered"]["base_unit_cost"],
            Decimal("9.60000000"),
        )
        self.assertEqual(
            result["landed"]["received"]["package_cost"],
            Decimal("120.00000000"),
        )
        self.assertEqual(
            result["landed"]["received"]["base_unit_cost"],
            Decimal("12.00000000"),
        )

    def test_calculate_derived_costs_rounds_to_eight_decimal_places(self):
        result = self.service.calculate_derived_costs(
            net_purchase_amount=Decimal("100.00"),
            landed_amount=Decimal("100.00"),
            ordered_package_quantity=Decimal("3"),
        )

        self.assertEqual(
            result["net"]["ordered"]["package_cost"],
            Decimal("33.33333333"),
        )

    def test_calculate_derived_costs_rejects_invalid_amount(self):
        with self.assertRaises(ValueError):
            self.service.calculate_derived_costs(
                net_purchase_amount=Decimal("NaN"),
                landed_amount=Decimal("100.00"),
                ordered_package_quantity=Decimal("10"),
            )

    def test_calculate_derived_costs_rejects_derived_cost_overflow(self):
        with self.assertRaises(ValueError):
            self.service.calculate_derived_costs(
                net_purchase_amount=Decimal("9999999999.99"),
                landed_amount=Decimal("9999999999.99"),
                ordered_package_quantity=Decimal("0.00000001"),
            )

    def test_validate_decimal_rejects_float_input(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                12.5,
                "test amount",
                scale=2,
            )

    def test_validate_decimal_rejects_boolean_input(self):
        with self.assertRaises(ValueError):
            self.service._validate_decimal(
                True,
                "test amount",
                scale=2,
            )

    def test_round_money_accepts_maximum_positive_storage_value(self):
        result = self.service.round_money(
            Decimal("9999999999.99")
        )

        self.assertEqual(
            result,
            Decimal("9999999999.99"),
        )

    def test_round_money_accepts_maximum_negative_storage_value(self):
        result = self.service.round_money(
            Decimal("-9999999999.99")
        )

        self.assertEqual(
            result,
            Decimal("-9999999999.99"),
        )

    def test_rejects_unhashable_additional_charge_type(self):
        with self.assertRaises(ValueError):
            self.service.validate_additional_charge(
                [],
                Decimal("10.00"),
            )

    def test_rejects_unhashable_additional_charge_type(self):
        with self.assertRaises(ValueError):
            self.service.validate_additional_charge(
                [],
                Decimal("10.00"),
            )


if __name__ == "__main__":
    unittest.main()


class TestPurchaseFinancialInvoiceReview(unittest.TestCase):

    def setUp(self):
        self.service = PurchaseFinancialService()

    def test_prepare_invoice_review_calculates_components_and_allocations(self):
        result = self.service.prepare_invoice_review(
            lines=[
                {
                    "invoice_amount": "100.00",
                    "discounts": [
                        {"name": "Trade discount", "type": "percentage", "value": "10"}
                    ],
                    "taxes": [],
                    "charges": [
                        {"name": "Packing", "type": "handling", "amount": "1.00"}
                    ],
                },
                {
                    "invoice_amount": "50.00",
                    "discounts": [],
                    "taxes": [
                        {
                            "name": "Line GST", "tax_code": "GST18",
                            "tax_type": "percentage", "value": "18",
                            "taxable_basis": "50.00",
                        }
                    ],
                },
            ],
            header_discounts=[
                {"name": "Invoice discount", "type": "fixed", "value": "10.00"}
            ],
            header_taxes=[
                {
                    "name": "Header cess", "tax_type": "percentage",
                    "value": "5", "taxable_basis": "100.00",
                },
                {"name": "Fixed tax", "tax_type": "fixed", "value": "3.00"},
            ],
            header_charges=[
                {"name": "Freight", "type": "freight", "amount": "4.00"}
            ],
            supplied_invoice_total="152.00",
        )

        self.assertEqual(result["summary"]["merchandise_subtotal"], Decimal("150.00"))
        self.assertEqual(result["summary"]["line_discounts"], Decimal("10.00"))
        self.assertEqual(result["summary"]["header_discounts"], Decimal("10.00"))
        self.assertEqual(result["summary"]["line_taxes"], Decimal("9.00"))
        self.assertEqual(result["summary"]["header_taxes"], Decimal("8.00"))
        self.assertEqual(result["summary"]["line_charges"], Decimal("1.00"))
        self.assertEqual(result["summary"]["total_charges"], Decimal("5.00"))
        self.assertEqual(result["summary"]["invoice_total"], Decimal("152.00"))
        self.assertEqual(result["lines"][0]["line_charge"], Decimal("1.00"))

        header_percentage_tax = next(
            component for component in result["components"]
            if component["component_level"] == "HEADER"
            and component["component_type"] == "TAX"
            and component["calculation_method"] == "PERCENTAGE"
        )
        self.assertEqual(header_percentage_tax["taxable_basis"], Decimal("100.00"))
        self.assertEqual(header_percentage_tax["allocations"], [])

        for component in result["components"]:
            if component["component_level"] == "HEADER" and component["component_type"] != "TAX":
                self.assertEqual(
                    sum((a["allocated_amount"] for a in component["allocations"]), Decimal("0.00")),
                    component["amount"],
                )

        self.assertEqual(result["lines"][0]["invoice_amount"], Decimal("100.00"))
        self.assertEqual(result["lines"][0]["line_discount"], Decimal("10.00"))

    def test_prepare_invoice_review_rejects_percentage_tax_without_explicit_basis(self):
        with self.assertRaisesRegex(ValueError, "taxable_basis"):
            self.service.prepare_invoice_review(
                lines=[{
                    "invoice_amount": "100.00",
                    "taxes": [{
                        "name": "GST", "tax_type": "percentage", "value": "18"
                    }],
                }]
            )

    def test_prepare_invoice_review_rejects_supplied_total_mismatch(self):
        with self.assertRaisesRegex(ValueError, "does not match calculated"):
            self.service.prepare_invoice_review(
                lines=[{"invoice_amount": "100.00"}],
                supplied_invoice_total="101.00",
            )
