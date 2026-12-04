
from decimal import Decimal, InvalidOperation

from mysql.connector import Error

from app.db.connection import DatabaseConnection


class ProductVariantService:
    """Manage reusable sellable product variants."""

    def __init__(self, db=None):
        self.db = db if db is not None else DatabaseConnection()

    @staticmethod
    def _validate_id(value, field_name):
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
        ):
            raise ValueError(f"{field_name} must be a positive integer.")
        return value

    @staticmethod
    def _validate_text(value, field_name, max_length):
        if not isinstance(value, str):
            raise ValueError(f"{field_name} must be a string.")

        value = value.strip()

        if not value:
            raise ValueError(f"{field_name} cannot be empty.")

        if len(value) > max_length:
            raise ValueError(
                f"{field_name} must not exceed {max_length} characters."
            )

        return value

    @classmethod
    def _validate_sku(cls, sku):
        return cls._validate_text(sku, "SKU", 50)

    @classmethod
    def _validate_name(cls, name):
        return cls._validate_text(name, "Variant name", 150)

    @staticmethod
    def _validate_barcode(barcode):
        if barcode is None:
            return None

        if not isinstance(barcode, str):
            raise ValueError("Barcode must be a string.")

        barcode = barcode.strip()

        if not barcode:
            return None

        if len(barcode) > 100:
            raise ValueError("Barcode must not exceed 100 characters.")

        return barcode

    @staticmethod
    def _validate_content_quantity(value):
        if isinstance(value, bool):
            raise ValueError(
                "Content quantity must be a positive decimal number."
            )

        try:
            quantity = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(
                "Content quantity must be a valid number."
            ) from None

        if not quantity.is_finite() or quantity <= 0:
            raise ValueError(
                "Content quantity must be a positive decimal number."
            )

        if quantity.as_tuple().exponent < -4:
            raise ValueError(
                "Content quantity must have at most 4 decimal places."
            )

        if quantity >= Decimal("10000000000"):
            raise ValueError("Content quantity exceeds the supported range.")

        return quantity

    @staticmethod
    def _validate_content_pair(content_quantity, content_unit_id):
        if content_quantity is None and content_unit_id is None:
            return None, None

        if content_quantity is None or content_unit_id is None:
            raise ValueError(
                "Content quantity and content unit must be provided together."
            )

        quantity = ProductVariantService._validate_content_quantity(
            content_quantity
        )
        unit_id = ProductVariantService._validate_id(
            content_unit_id,
            "Content unit ID",
        )

        return quantity, unit_id

    def _validate_association(self, product_id, brand_id):
        cursor = self.db.execute(
            """
            SELECT b.is_active
            FROM product_brands AS pb
            INNER JOIN brands AS b ON b.id = pb.brand_id
            WHERE pb.product_id = %s
              AND pb.brand_id = %s
            """,
            (product_id, brand_id),
        )
        try:
            association = cursor.fetchone()
        finally:
            cursor.close()

        if association is None:
            raise ValueError(
                "The brand is not associated with this product."
            )

        if not association[0]:
            raise ValueError("Inactive brands cannot have new variants.")

    def _validate_content_unit(self, content_unit_id):
        if content_unit_id is None:
            return

        cursor = self.db.execute(
            """
            SELECT id
            FROM units
            WHERE id = %s
            """,
            (content_unit_id,),
        )
        try:
            unit = cursor.fetchone()
        finally:
            cursor.close()

        if unit is None:
            raise ValueError("Content unit does not exist.")

    @staticmethod
    def _handle_database_error(error):
        if error.errno == 1062:
            raise ValueError(
                "Variant SKU or barcode already exists."
            ) from error

        if error.errno == 1452:
            raise ValueError(
                "Product-brand association or content unit does not exist."
            ) from error

        raise error

    def create_variant(
        self,
        product_id,
        brand_id,
        name,
        sku,
        barcode=None,
        content_quantity=None,
        content_unit_id=None,
    ):
        """Create a sellable variant and return its ID."""
        product_id = self._validate_id(product_id, "Product ID")
        brand_id = self._validate_id(brand_id, "Brand ID")
        name = self._validate_name(name)
        sku = self._validate_sku(sku)
        barcode = self._validate_barcode(barcode)

        content_quantity, content_unit_id = self._validate_content_pair(
            content_quantity,
            content_unit_id,
        )

        self._validate_association(product_id, brand_id)
        self._validate_content_unit(content_unit_id)

        cursor = None
        try:
            cursor = self.db.execute(
                """
                INSERT INTO product_variants (
                    product_id,
                    brand_id,
                    name,
                    sku,
                    barcode,
                    content_quantity,
                    content_unit_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    product_id,
                    brand_id,
                    name,
                    sku,
                    barcode,
                    content_quantity,
                    content_unit_id,
                ),
            )
            variant_id = cursor.lastrowid
            cursor.close()
            cursor = None
            self.db.commit()
            return variant_id

        except Error as error:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            self._handle_database_error(error)

        except Exception:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            raise

    def get_variant(self, variant_id):
        """Return a variant by ID."""
        variant_id = self._validate_id(variant_id, "Variant ID")

        cursor = self.db.execute(
            """
            SELECT
                id,
                product_id,
                brand_id,
                name,
                sku,
                barcode,
                content_quantity,
                content_unit_id,
                is_active,
                created_at,
                updated_at
            FROM product_variants
            WHERE id = %s
            """,
            (variant_id,),
        )
        try:
            return cursor.fetchone()
        finally:
            cursor.close()

    def list_variants(
        self,
        product_id=None,
        brand_id=None,
        active_only=False,
    ):
        """List variants with optional product and brand filters."""
        if product_id is not None:
            product_id = self._validate_id(product_id, "Product ID")

        if brand_id is not None:
            brand_id = self._validate_id(brand_id, "Brand ID")

        query = """
            SELECT
                id,
                product_id,
                brand_id,
                name,
                sku,
                barcode,
                content_quantity,
                content_unit_id,
                is_active,
                created_at,
                updated_at
            FROM product_variants
            WHERE 1 = 1
        """
        params = []

        if product_id is not None:
            query += " AND product_id = %s"
            params.append(product_id)

        if brand_id is not None:
            query += " AND brand_id = %s"
            params.append(brand_id)

        if active_only:
            query += " AND is_active = TRUE"

        query += " ORDER BY name, id"

        cursor = self.db.execute(query, tuple(params))
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def search_variants(self, search_term, active_only=False):
        """Search variants by name, SKU or barcode."""
        if not isinstance(search_term, str):
            raise ValueError("Search term must be a string.")

        search_term = search_term.strip()

        if not search_term:
            raise ValueError("Search term cannot be empty.")

        pattern = f"%{search_term}%"

        query = """
            SELECT
                id,
                product_id,
                brand_id,
                name,
                sku,
                barcode,
                content_quantity,
                content_unit_id,
                is_active,
                created_at,
                updated_at
            FROM product_variants
            WHERE (
                name LIKE %s
                OR sku LIKE %s
                OR barcode LIKE %s
            )
        """
        params = [pattern, pattern, pattern]

        if active_only:
            query += " AND is_active = TRUE"

        query += " ORDER BY name, id"

        cursor = self.db.execute(query, tuple(params))
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def update_variant(
        self,
        variant_id,
        name,
        sku,
        barcode=None,
        content_quantity=None,
        content_unit_id=None,
    ):
        """Update a variant's sellable presentation and content metadata."""
        variant_id = self._validate_id(variant_id, "Variant ID")
        name = self._validate_name(name)
        sku = self._validate_sku(sku)
        barcode = self._validate_barcode(barcode)

        content_quantity, content_unit_id = self._validate_content_pair(
            content_quantity,
            content_unit_id,
        )

        self._validate_content_unit(content_unit_id)

        cursor = None
        try:
            cursor = self.db.execute(
                """
                UPDATE product_variants
                SET
                    name = %s,
                    sku = %s,
                    barcode = %s,
                    content_quantity = %s,
                    content_unit_id = %s
                WHERE id = %s
                """,
                (
                    name,
                    sku,
                    barcode,
                    content_quantity,
                    content_unit_id,
                    variant_id,
                ),
            )
            rows_affected = cursor.rowcount
            cursor.close()
            cursor = None

            if rows_affected == 0:
                self.db.rollback()
                raise ValueError("Variant not found or unchanged.")

            self.db.commit()
            return rows_affected

        except Error as error:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            self._handle_database_error(error)

        except Exception:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            raise

    def set_variant_active(self, variant_id, is_active):
        """Activate or deactivate a variant."""
        variant_id = self._validate_id(variant_id, "Variant ID")

        if not isinstance(is_active, bool):
            raise ValueError("Active status must be a boolean.")

        cursor = None

        try:
            cursor = self.db.execute(
                """
                UPDATE product_variants
                SET is_active = %s
                WHERE id = %s
                """,
                (is_active, variant_id),
            )

            rows_affected = cursor.rowcount
            cursor.close()
            cursor = None

            if rows_affected == 0:
                self.db.rollback()
                raise ValueError("Variant not found or unchanged.")

            self.db.commit()
            return rows_affected

        except Error:
            if cursor is not None:
                cursor.close()

            self.db.rollback()
            raise

        except Exception:
            if cursor is not None:
                cursor.close()

            self.db.rollback()
            raise
