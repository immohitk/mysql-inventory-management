
from decimal import Decimal, InvalidOperation

from app.db.connection import DatabaseConnection
from app.services.inventory_service import InventoryService
from app.services.unit_conversion_service import UnitConversionService


class LooseUnitReceiptService:
    """Receive explicitly measured quantities directly into product stock."""

    MAX_QUANTITY = Decimal("10000000000")

    def __init__(self, db=None):
        self.db = db if db is not None else DatabaseConnection()
        self._owns_connection = db is None

        # Both services share this connection. Neither owns or closes it.
        self.inventory_service = InventoryService(self.db)
        self.conversion_service = UnitConversionService(self.db)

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
            raise ValueError("Receipt quantity must be a positive number.")

        try:
            quantity = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Receipt quantity must be a valid number.") from None

        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("Receipt quantity must be a positive number.")

        if quantity >= cls.MAX_QUANTITY:
            raise ValueError("Receipt quantity exceeds the supported range.")

        return quantity

    @staticmethod
    def _validate_inventory_quantity(quantity):
        """Enforce the precision and range supported by inventory stock."""
        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("Converted receipt quantity must be positive.")

        if quantity.as_tuple().exponent < -4:
            raise ValueError(
                "Converted quantity must have at most 4 decimal places."
            )

        if quantity >= LooseUnitReceiptService.MAX_QUANTITY:
            raise ValueError(
                "Converted quantity exceeds the supported inventory range."
            )

    def receive(self, product_id, quantity, supplied_unit_id):
        """Convert and post a loose-unit receipt as one transaction."""
        product_id = self._validate_id(product_id, "Product ID")
        supplied_unit_id = self._validate_id(
            supplied_unit_id,
            "Supplied unit ID",
        )
        quantity = self._validate_quantity(quantity)

        self.db.start_transaction()

        try:
            cursor = self.db.execute(
                """
                SELECT inventory_unit_id
                FROM products
                WHERE id = %s
                """,
                (product_id,),
            )

            try:
                product = cursor.fetchone()
            finally:
                cursor.close()

            if product is None:
                raise ValueError("Product does not exist.")

            inventory_unit_id = product[0]

            if inventory_unit_id is None:
                raise ValueError(
                    "Product has no assigned inventory unit."
                )

            converted_quantity = self.conversion_service.convert(
                quantity,
                supplied_unit_id,
                inventory_unit_id,
            )

            self._validate_inventory_quantity(converted_quantity)

            self.inventory_service.stock_in(
                product_id,
                converted_quantity,
            )

            self.db.commit()
            return converted_quantity

        except Exception:
            try:
                self.db.rollback()
            except Exception:
                # Preserve the original processing or commit failure.
                pass

            raise

    def close(self):
        """Close the database connection only when owned by this service."""
        if self._owns_connection:
            self.db.close()
