from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction

from app.db.connection import DatabaseConnection


class UnitConversionService:
    """Calculate dimension-safe unit conversions without changing inventory."""

    MAX_QUANTITY = Decimal("10000000000")
    CALCULATION_PRECISION = 28

    def __init__(self, db=None):
        self.db = db if db is not None else DatabaseConnection()
        self._owns_connection = db is None

    @staticmethod
    def _validate_id(value, field_name):
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
        ):
            raise ValueError(f"{field_name} must be a positive integer.")
        return value

    @classmethod
    def _validate_quantity(cls, value):
        if isinstance(value, bool):
            raise ValueError("Quantity must be a valid non-negative number.")

        try:
            quantity = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Quantity must be a valid number.") from None

        if not quantity.is_finite() or quantity < 0:
            raise ValueError("Quantity must be a valid non-negative number.")

        if quantity >= cls.MAX_QUANTITY:
            raise ValueError("Quantity exceeds the supported range.")

        return quantity

    @staticmethod
    def _validate_factor(value):
        if isinstance(value, bool):
            raise ValueError("Conversion factor must be positive.")

        try:
            factor = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Invalid conversion factor.") from None

        if not factor.is_finite() or factor <= 0:
            raise ValueError("Conversion factor must be positive.")

        return factor

    def _load_units(self, from_unit_id, to_unit_id):
        cursor = self.db.execute(
            """
            SELECT id, unit_type
            FROM units
            WHERE id IN (%s, %s)
            ORDER BY id
            """,
            (from_unit_id, to_unit_id),
        )

        try:
            rows = cursor.fetchall()
        finally:
            cursor.close()

        units = {row[0]: row[1] for row in rows}

        if from_unit_id not in units or to_unit_id not in units:
            raise ValueError("Both conversion units must exist.")

        if units[from_unit_id] != units[to_unit_id]:
            raise ValueError(
                "Cannot convert between incompatible unit dimensions."
            )

        return units[from_unit_id]

    def _load_conversions(self, unit_type):
        cursor = self.db.execute(
            """
            SELECT
                from_unit_id,
                to_unit_id,
                conversion_factor
            FROM unit_conversions
            WHERE from_unit_type = %s
              AND to_unit_type = %s
            ORDER BY id
            """,
            (unit_type, unit_type),
        )

        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    @classmethod
    def _build_graph(cls, conversions):
        graph = defaultdict(list)

        for from_id, to_id, raw_factor in conversions:
            factor = Fraction(cls._validate_factor(raw_factor))

            graph[from_id].append((to_id, factor))
            graph[to_id].append((from_id, Fraction(1, 1) / factor))

        return graph

    @staticmethod
    def _find_conversion_factor(graph, from_unit_id, to_unit_id):
        """Resolve conversion factors and reject inconsistent cycles."""
        factors = {from_unit_id: Fraction(1, 1)}
        queue = deque([from_unit_id])

        while queue:
            current_id = queue.popleft()
            current_factor = factors[current_id]

            for next_id, edge_factor in graph.get(current_id, []):
                candidate_factor = current_factor * edge_factor

                if next_id in factors:
                    if factors[next_id] != candidate_factor:
                        raise ValueError(
                            "Conversion is ambiguous because multiple paths "
                            "produce different factors."
                        )
                    continue

                factors[next_id] = candidate_factor
                queue.append(next_id)

        if to_unit_id not in factors:
            raise ValueError(
                "No conversion path exists between these units."
            )

        return factors[to_unit_id]

    def convert(self, quantity, from_unit_id, to_unit_id):
        """Convert a non-negative quantity between compatible units."""
        quantity = self._validate_quantity(quantity)
        from_unit_id = self._validate_id(from_unit_id, "From unit ID")
        to_unit_id = self._validate_id(to_unit_id, "To unit ID")

        unit_type = self._load_units(from_unit_id, to_unit_id)

        if from_unit_id == to_unit_id:
            return quantity

        conversions = self._load_conversions(unit_type)
        graph = self._build_graph(conversions)

        factor = self._find_conversion_factor(
            graph,
            from_unit_id,
            to_unit_id,
        )

        result = Fraction(quantity) * factor

        with localcontext() as context:
            context.prec = self.CALCULATION_PRECISION
            return Decimal(result.numerator) / Decimal(result.denominator)

    def close(self):
        """Close the database connection only when owned by this service."""
        if self._owns_connection:
            self.db.close()
