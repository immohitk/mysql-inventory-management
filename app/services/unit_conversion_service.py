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
                id,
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

        for conversion_id, from_id, to_id, raw_factor in conversions:
            source_factor = cls._validate_factor(raw_factor)
            factor = Fraction(source_factor)

            graph[from_id].append(
                (
                    to_id,
                    factor,
                    conversion_id,
                    "FORWARD",
                    source_factor,
                )
            )

            graph[to_id].append(
                (
                    from_id,
                    Fraction(1, 1) / factor,
                    conversion_id,
                    "REVERSE",
                    source_factor,
                )
            )

        return graph

    @staticmethod
    def _find_conversion_factor(graph, from_unit_id, to_unit_id):
        """Resolve conversion factors and preserve the selected path."""
        factors = {from_unit_id: Fraction(1, 1)}
        predecessors = {}
        queue = deque([from_unit_id])

        while queue:
            current_id = queue.popleft()
            current_factor = factors[current_id]

            for edge in graph.get(current_id, []):
                (
                    next_id,
                    edge_factor,
                    conversion_id,
                    direction,
                    source_factor,
                ) = edge

                candidate_factor = current_factor * edge_factor

                if next_id in factors:
                    if factors[next_id] != candidate_factor:
                        raise ValueError(
                            "Conversion is ambiguous because multiple paths "
                            "produce different factors."
                        )
                    continue

                factors[next_id] = candidate_factor
                predecessors[next_id] = (
                    current_id,
                    conversion_id,
                    direction,
                    source_factor,
                    edge_factor,
                )
                queue.append(next_id)

        if to_unit_id not in factors:
            raise ValueError(
                "No conversion path exists between these units."
            )

        path = []
        current_id = to_unit_id

        while current_id != from_unit_id:
            (
                previous_id,
                conversion_id,
                direction,
                source_factor,
                edge_factor,
            ) = predecessors[current_id]

            path.append(
                {
                    "source_unit_id": previous_id,
                    "target_unit_id": current_id,
                    "source_conversion_id": conversion_id,
                    "direction": direction,
                    "source_factor": source_factor,
                    "applied_factor": edge_factor,
                }
            )

            current_id = previous_id

        path.reverse()

        return factors[to_unit_id], path

    def convert(self, quantity, from_unit_id, to_unit_id):
        """Convert a non-negative quantity between compatible units."""
        result = self.convert_with_trace(
            quantity,
            from_unit_id,
            to_unit_id,
        )

        return result["target_quantity"]

    def convert_with_trace(self, quantity, from_unit_id, to_unit_id):
        """Convert a quantity and preserve the exact selected path."""
        quantity = self._validate_quantity(quantity)
        from_unit_id = self._validate_id(from_unit_id, "From unit ID")
        to_unit_id = self._validate_id(to_unit_id, "To unit ID")

        unit_type = self._load_units(from_unit_id, to_unit_id)

        if from_unit_id == to_unit_id:
            return {
                "source_quantity": quantity,
                "source_unit_id": from_unit_id,
                "target_quantity": quantity,
                "target_unit_id": to_unit_id,
                "conversion_steps": [],
            }

        conversions = self._load_conversions(unit_type)
        graph = self._build_graph(conversions)

        factor, path = self._find_conversion_factor(
            graph,
            from_unit_id,
            to_unit_id,
        )

        current_quantity = Fraction(quantity)
        steps = []

        for step_number, edge in enumerate(path, start=1):
            source_quantity = current_quantity
            current_quantity *= edge["applied_factor"]

            steps.append(
                {
                    "step_number": step_number,
                    "source_conversion_id": edge["source_conversion_id"],
                    "direction": edge["direction"],
                    "source_factor": edge["source_factor"],
                    "applied_factor": edge["applied_factor"],
                    "source_quantity": source_quantity,
                    "source_unit_id": edge["source_unit_id"],
                    "target_quantity": current_quantity,
                    "target_unit_id": edge["target_unit_id"],
                }
            )

        if current_quantity != Fraction(quantity) * factor:
            raise RuntimeError(
                "Conversion path reconciliation failed."
            )

        with localcontext() as context:
            context.prec = self.CALCULATION_PRECISION
            target_quantity = (
                Decimal(current_quantity.numerator)
                / Decimal(current_quantity.denominator)
            )

        return {
            "source_quantity": quantity,
            "source_unit_id": from_unit_id,
            "target_quantity": target_quantity,
            "target_unit_id": to_unit_id,
            "conversion_steps": steps,
        }

    def close(self):
        """Close the database connection only when owned by this service."""
        if self._owns_connection:
            self.db.close()
