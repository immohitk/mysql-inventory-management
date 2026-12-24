import unittest
from decimal import Decimal
from unittest.mock import MagicMock
from fractions import Fraction

from app.services.unit_conversion_service import UnitConversionService


class TestUnitConversionService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = UnitConversionService(self.db)

    def configure_database(self, units, conversions):
        unit_cursor = MagicMock()
        unit_cursor.fetchall.return_value = units

        conversion_cursor = MagicMock()
        conversion_cursor.fetchall.return_value = conversions

        self.db.execute.side_effect = [
            unit_cursor,
            conversion_cursor,
        ]

        return unit_cursor, conversion_cursor

    def test_direct_conversion(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        result = self.service.convert(Decimal("2"), 1, 2)

        self.assertEqual(result, Decimal("2000"))

    def test_reverse_conversion(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        result = self.service.convert(Decimal("2000"), 2, 1)

        self.assertEqual(result, Decimal("2"))

    def test_multi_step_conversion(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS"), (3, "MASS")],
            [
                (101, 1, 2, Decimal("1000")),
                (102, 2, 3, Decimal("1000")),
            ],
        )

        result = self.service.convert(Decimal("2"), 1, 3)

        self.assertEqual(result, Decimal("2000000"))

    def test_conversion_accepts_zero_quantity(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        result = self.service.convert(Decimal("0"), 1, 2)

        self.assertEqual(result, Decimal("0"))

    def test_same_unit_conversion_returns_original_quantity(self):
        self.configure_database(
            [(1, "MASS")],
            [],
        )

        result = self.service.convert(Decimal("12.5"), 1, 1)

        self.assertEqual(result, Decimal("12.5"))

    def test_conversion_rejects_incompatible_dimensions(self):
        self.configure_database(
            [(1, "MASS"), (2, "VOLUME")],
            [],
        )

        with self.assertRaisesRegex(ValueError, "incompatible"):
            self.service.convert(Decimal("1"), 1, 2)

    def test_conversion_rejects_missing_unit(self):
        self.configure_database(
            [(1, "MASS")],
            [],
        )

        with self.assertRaisesRegex(ValueError, "exist"):
            self.service.convert(Decimal("1"), 1, 2)

    def test_conversion_rejects_missing_path(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS"), (3, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        with self.assertRaisesRegex(ValueError, "path"):
            self.service.convert(Decimal("1"), 1, 3)

    def test_conversion_rejects_ambiguous_paths(self):
        self.configure_database(
            [
                (1, "MASS"),
                (2, "MASS"),
                (3, "MASS"),
                (4, "MASS"),
            ],
            [
                (101, 1, 2, Decimal("2")),
                (102, 2, 4, Decimal("3")),
                (103, 1, 3, Decimal("4")),
                (104, 3, 4, Decimal("2")),
            ],
        )

        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.service.convert(Decimal("1"), 1, 4)

    def test_conversion_accepts_consistent_multiple_paths(self):
        self.configure_database(
            [
                (1, "MASS"),
                (2, "MASS"),
                (3, "MASS"),
                (4, "MASS"),
            ],
            [
                (101, 1, 2, Decimal("2")),
                (102, 2, 4, Decimal("3")),
                (103, 1, 3, Decimal("3")),
                (104, 3, 4, Decimal("2")),
            ],
        )

        result = self.service.convert(Decimal("5"), 1, 4)

        self.assertEqual(result, Decimal("30"))

    def test_conversion_trace_selects_deterministic_bfs_path(self):
        self.configure_database(
            [
                (1, "MASS"),
                (2, "MASS"),
                (3, "MASS"),
                (4, "MASS"),
            ],
            [
                (101, 1, 2, Decimal("2")),
                (102, 2, 4, Decimal("3")),
                (103, 1, 3, Decimal("3")),
                (104, 3, 4, Decimal("2")),
            ],
        )

        result = self.service.convert_with_trace(
            Decimal("5"),
            1,
            4,
        )

        self.assertEqual(result["target_quantity"], Decimal("30"))

        steps = result["conversion_steps"]

        self.assertEqual(len(steps), 2)
        self.assertEqual(
            [step["source_conversion_id"] for step in steps],
            [101, 102],
        )
        self.assertEqual(
            [step["source_unit_id"] for step in steps],
            [1, 2],
        )
        self.assertEqual(
            [step["target_unit_id"] for step in steps],
            [2, 4],
        )

    def test_conversion_rejects_invalid_quantity(self):
        invalid_values = (
            True,
            False,
            -1,
            None,
            "invalid",
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        )

        for quantity in invalid_values:
            with self.subTest(quantity=quantity):
                self.db.reset_mock()

                with self.assertRaises(ValueError):
                    self.service.convert(quantity, 1, 2)

                self.db.execute.assert_not_called()

    def test_conversion_rejects_invalid_unit_ids(self):
        for from_id, to_id in (
            (0, 2),
            (-1, 2),
            (True, 2),
            (1, False),
            (1, 0),
        ):
            with self.subTest(from_id=from_id, to_id=to_id):
                self.db.reset_mock()

                with self.assertRaises(ValueError):
                    self.service.convert(Decimal("1"), from_id, to_id)

                self.db.execute.assert_not_called()

    def test_conversion_closes_both_cursors(self):
        unit_cursor, conversion_cursor = self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        self.service.convert(Decimal("1"), 1, 2)

        unit_cursor.close.assert_called_once()
        conversion_cursor.close.assert_called_once()

    def test_conversion_does_not_write_or_commit(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        self.service.convert(Decimal("1"), 1, 2)

        self.assertEqual(self.db.execute.call_count, 2)
        self.db.commit.assert_not_called()
        self.db.rollback.assert_not_called()

    def test_reverse_conversion_preserves_decimal_precision(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("3"))],
        )

        result = self.service.convert(Decimal("1"), 2, 1)

        self.assertEqual(
            result,
            Decimal("1") / Decimal("3"),
        )

    def test_conversion_rejects_inconsistent_cycle(self):
        self.configure_database(
            [
                (1, "MASS"),
                (2, "MASS"),
                (3, "MASS"),
            ],
            [
                (101, 1, 2, Decimal("2")),
                (102, 2, 3, Decimal("3")),
                (103, 1, 3, Decimal("5")),
            ],
        )

        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.service.convert(Decimal("1"), 1, 3)

    def test_conversion_uses_fixed_decimal_precision(self):
        from decimal import getcontext

        original_precision = getcontext().prec

        try:
            getcontext().prec = 6

            self.configure_database(
                [(1, "MASS"), (2, "MASS")],
                [(101, 1, 2, Decimal("3"))],
            )

            result = self.service.convert(Decimal("1"), 2, 1)

            self.assertEqual(
                result,
                Decimal("0.3333333333333333333333333333"),
            )
        finally:
            getcontext().prec = original_precision

    def test_direct_conversion_returns_trace(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("1000"))],
        )

        result = self.service.convert_with_trace(
            Decimal("2"),
            1,
            2,
        )

        self.assertEqual(result["source_quantity"], Decimal("2"))
        self.assertEqual(result["source_unit_id"], 1)
        self.assertEqual(result["target_quantity"], Decimal("2000"))
        self.assertEqual(result["target_unit_id"], 2)

        self.assertEqual(len(result["conversion_steps"]), 1)

        step = result["conversion_steps"][0]

        self.assertEqual(step["step_number"], 1)
        self.assertEqual(step["source_conversion_id"], 101)
        self.assertEqual(step["direction"], "FORWARD")
        self.assertEqual(step["source_factor"], Decimal("1000"))
        self.assertEqual(step["applied_factor"], Fraction(1000, 1))
        self.assertEqual(step["source_quantity"], Fraction(2, 1))
        self.assertEqual(step["source_unit_id"], 1)
        self.assertEqual(step["target_quantity"], Fraction(2000, 1))
        self.assertEqual(step["target_unit_id"], 2)

    def test_reverse_conversion_returns_trace(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS")],
            [(101, 1, 2, Decimal("3"))],
        )

        result = self.service.convert_with_trace(
            Decimal("1"),
            2,
            1,
        )

        self.assertEqual(result["source_quantity"], Decimal("1"))
        self.assertEqual(result["source_unit_id"], 2)
        self.assertEqual(
            result["target_quantity"],
            Decimal("0.3333333333333333333333333333"),
        )
        self.assertEqual(result["target_unit_id"], 1)

        self.assertEqual(len(result["conversion_steps"]), 1)

        step = result["conversion_steps"][0]

        self.assertEqual(step["step_number"], 1)
        self.assertEqual(step["source_conversion_id"], 101)
        self.assertEqual(step["direction"], "REVERSE")
        self.assertEqual(step["source_factor"], Decimal("3"))
        self.assertEqual(step["applied_factor"], Fraction(1, 3))
        self.assertEqual(step["source_unit_id"], 2)
        self.assertEqual(step["target_unit_id"], 1)

    def test_multi_step_conversion_returns_ordered_trace(self):
        self.configure_database(
            [(1, "MASS"), (2, "MASS"), (3, "MASS")],
            [
                (101, 1, 2, Decimal("1000")),
                (102, 2, 3, Decimal("1000")),
            ],
        )

        result = self.service.convert_with_trace(
            Decimal("2"),
            1,
            3,
        )

        self.assertEqual(result["source_quantity"], Decimal("2"))
        self.assertEqual(result["source_unit_id"], 1)
        self.assertEqual(result["target_quantity"], Decimal("2000000"))
        self.assertEqual(result["target_unit_id"], 3)

        steps = result["conversion_steps"]

        self.assertEqual(len(steps), 2)

        self.assertEqual(steps[0]["step_number"], 1)
        self.assertEqual(steps[0]["source_conversion_id"], 101)
        self.assertEqual(steps[0]["direction"], "FORWARD")
        self.assertEqual(steps[0]["source_unit_id"], 1)
        self.assertEqual(steps[0]["target_unit_id"], 2)
        self.assertEqual(steps[0]["source_quantity"], Fraction(2, 1))
        self.assertEqual(steps[0]["target_quantity"], Fraction(2000, 1))

        self.assertEqual(steps[1]["step_number"], 2)
        self.assertEqual(steps[1]["source_conversion_id"], 102)
        self.assertEqual(steps[1]["direction"], "FORWARD")
        self.assertEqual(steps[1]["source_unit_id"], 2)
        self.assertEqual(steps[1]["target_unit_id"], 3)
        self.assertEqual(steps[1]["source_quantity"], Fraction(2000, 1))
        self.assertEqual(steps[1]["target_quantity"], Fraction(2000000, 1))

        self.assertEqual(
            steps[0]["target_unit_id"],
            steps[1]["source_unit_id"],
        )
        self.assertEqual(
            steps[0]["target_quantity"],
            steps[1]["source_quantity"],
        )

    def test_same_unit_conversion_returns_empty_trace(self):
        self.configure_database(
            [(1, "MASS")],
            [],
        )

        result = self.service.convert_with_trace(
            Decimal("12.5"),
            1,
            1,
        )

        self.assertEqual(result["source_quantity"], Decimal("12.5"))
        self.assertEqual(result["source_unit_id"], 1)
        self.assertEqual(result["target_quantity"], Decimal("12.5"))
        self.assertEqual(result["target_unit_id"], 1)
        self.assertEqual(result["conversion_steps"], [])

        self.assertEqual(self.db.execute.call_count, 1)

    def test_multi_step_conversion_returns_reverse_edge_trace(self):
        self.configure_database(
            [
                (1, "MASS"),
                (2, "MASS"),
                (3, "MASS"),
            ],
            [
                (101, 1, 2, Decimal("1000")),
                (102, 3, 2, Decimal("10")),
            ],
        )

        result = self.service.convert_with_trace(
            Decimal("20000"),
            1,
            3,
        )

        self.assertEqual(result["target_quantity"], Decimal("2000000"))
        self.assertEqual(result["target_unit_id"], 3)

        steps = result["conversion_steps"]

        self.assertEqual(len(steps), 2)

        self.assertEqual(steps[0]["source_conversion_id"], 101)
        self.assertEqual(steps[0]["direction"], "FORWARD")
        self.assertEqual(steps[0]["source_unit_id"], 1)
        self.assertEqual(steps[0]["target_unit_id"], 2)

        self.assertEqual(steps[1]["source_conversion_id"], 102)
        self.assertEqual(steps[1]["direction"], "REVERSE")
        self.assertEqual(steps[1]["source_factor"], Decimal("10"))
        self.assertEqual(steps[1]["applied_factor"], Fraction(1, 10))
        self.assertEqual(steps[1]["source_unit_id"], 2)
        self.assertEqual(steps[1]["target_unit_id"], 3)
        self.assertEqual(steps[1]["source_quantity"], Fraction(20000000, 1))
        self.assertEqual(steps[1]["target_quantity"], Fraction(2000000, 1))


if __name__ == "__main__":
    unittest.main()
