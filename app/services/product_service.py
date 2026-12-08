from decimal import Decimal

from mysql.connector import Error

from app.db.connection import DatabaseConnection


class ProductService:
    """Provide CRUD operations for products."""

    MAX_QUANTITY = Decimal("10000000000")

    def __init__(self, db=None):
        self.db = db or DatabaseConnection()

    def _validate_inventory_unit(self, inventory_unit_id):
        inventory_unit_id = self._validate_id(
            inventory_unit_id, "Inventory unit ID"
        )
        cursor = self.db.execute(
            "SELECT id FROM units WHERE id = %s",
            (inventory_unit_id,),
        )
        try:
            unit = cursor.fetchone()
        finally:
            cursor.close()
        if unit is None:
            raise ValueError("Selected inventory unit does not exist.")
        return inventory_unit_id

    def create_product(
        self,
        category_id,
        supplier_id,
        sku,
        name,
        description=None,
        cost_price=0,
        selling_price=0,
        quantity=0,
        reorder_level=0,
        inventory_unit_id=None,
    ):
        """Create a new product with an explicit inventory base unit."""
        category_id = self._validate_id(category_id, "Category ID")
        supplier_id = self._validate_id(supplier_id, "Supplier ID")
        sku = self._validate_sku(sku)
        name = self._validate_name(name)
        description = self._validate_description(description)
        cost_price = self._validate_price(cost_price, "Cost price")
        selling_price = self._validate_price(selling_price, "Selling price")
        quantity = self._validate_quantity(quantity, "Quantity")
        reorder_level = self._validate_quantity(reorder_level, "Reorder level")
        if inventory_unit_id is None:
            raise ValueError("An inventory unit is required for a new product.")
        inventory_unit_id = self._validate_inventory_unit(inventory_unit_id)

        if selling_price < cost_price:
            raise ValueError("Selling price cannot be lower than cost price.")

        try:
            cursor = self.db.execute(
                """
                INSERT INTO products (
                    category_id,
                    supplier_id,
                    inventory_unit_id,
                    sku,
                    name,
                    description,
                    cost_price,
                    selling_price,
                    quantity,
                    reorder_level
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    category_id,
                    supplier_id,
                    inventory_unit_id,
                    sku,
                    name,
                    description,
                    cost_price,
                    selling_price,
                    quantity,
                    reorder_level,
                ),
            )

            product_id = cursor.lastrowid
            cursor.close()
            self.db.commit()

            return product_id

        except Error as error:
            self.db.rollback()

            if error.errno == 1062:
                raise ValueError("Product SKU already exists.") from error

            if error.errno == 1452:
                raise ValueError(
                    "Category, supplier, or inventory unit does not exist."
                ) from error

            raise

    def get_product(self, product_id):
        """Return a product by ID."""
        product_id = self._validate_id(product_id, "Product ID")

        cursor = self.db.execute(
            """
            SELECT
                p.id,
                p.category_id,
                p.supplier_id,
                p.sku,
                p.name,
                p.description,
                p.cost_price,
                p.selling_price,
                p.quantity,
                p.reorder_level,
                p.inventory_unit_id,
                u.name,
                u.code,
                u.unit_type
            FROM products AS p
            LEFT JOIN units AS u ON u.id = p.inventory_unit_id
            WHERE p.id = %s
            """,
            (product_id,),
        )

        product = cursor.fetchone()
        cursor.close()

        return product

    def get_all_products(self):
        """Return all products."""
        cursor = self.db.execute(
            """
            SELECT
                p.id,
                p.category_id,
                p.supplier_id,
                p.sku,
                p.name,
                p.description,
                p.cost_price,
                p.selling_price,
                p.quantity,
                p.reorder_level,
                p.inventory_unit_id,
                u.name,
                u.code,
                u.unit_type
            FROM products AS p
            LEFT JOIN units AS u ON u.id = p.inventory_unit_id
            ORDER BY p.id
            """
        )

        products = cursor.fetchall()
        cursor.close()

        return products

    def search_products(self, search_term):
        """Search products by SKU or name."""
        if not isinstance(search_term, str):
            raise ValueError("Search term must be a string.")

        search_term = search_term.strip()

        if not search_term:
            raise ValueError("Search term cannot be empty.")

        pattern = f"%{search_term}%"

        cursor = self.db.execute(
            """
            SELECT
                p.id,
                p.category_id,
                p.supplier_id,
                p.sku,
                p.name,
                p.description,
                p.cost_price,
                p.selling_price,
                p.quantity,
                p.reorder_level,
                p.inventory_unit_id,
                u.name,
                u.code,
                u.unit_type
            FROM products AS p
            LEFT JOIN units AS u ON u.id = p.inventory_unit_id
            WHERE p.sku LIKE %s
               OR p.name LIKE %s
            ORDER BY p.name
            """,
            (pattern, pattern),
        )

        products = cursor.fetchall()
        cursor.close()

        return products

    def filter_by_category(self, category_id):
        """Return products belonging to a category."""
        category_id = self._validate_id(category_id, "Category ID")

        cursor = self.db.execute(
            """
            SELECT
                p.id,
                p.category_id,
                p.supplier_id,
                p.sku,
                p.name,
                p.description,
                p.cost_price,
                p.selling_price,
                p.quantity,
                p.reorder_level,
                p.inventory_unit_id,
                u.name,
                u.code,
                u.unit_type
            FROM products AS p
            LEFT JOIN units AS u ON u.id = p.inventory_unit_id
            WHERE p.category_id = %s
            ORDER BY p.name
            """,
            (category_id,),
        )

        products = cursor.fetchall()
        cursor.close()

        return products

    def filter_by_supplier(self, supplier_id):
        """Return products belonging to a supplier."""
        supplier_id = self._validate_id(supplier_id, "Supplier ID")

        cursor = self.db.execute(
            """
            SELECT
                p.id,
                p.category_id,
                p.supplier_id,
                p.sku,
                p.name,
                p.description,
                p.cost_price,
                p.selling_price,
                p.quantity,
                p.reorder_level,
                p.inventory_unit_id,
                u.name,
                u.code,
                u.unit_type
            FROM products AS p
            LEFT JOIN units AS u ON u.id = p.inventory_unit_id
            WHERE p.supplier_id = %s
            ORDER BY p.name
            """,
            (supplier_id,),
        )

        products = cursor.fetchall()
        cursor.close()

        return products

    def update_product(
        self,
        product_id,
        category_id,
        supplier_id,
        sku,
        name,
        description=None,
        cost_price=0,
        selling_price=0,
        quantity=0,
        reorder_level=0,
        inventory_unit_id=None,
    ):
        """Update product details without silently reinterpreting stock."""
        product_id = self._validate_id(product_id, "Product ID")
        category_id = self._validate_id(category_id, "Category ID")
        supplier_id = self._validate_id(supplier_id, "Supplier ID")
        sku = self._validate_sku(sku)
        name = self._validate_name(name)
        description = self._validate_description(description)
        cost_price = self._validate_price(cost_price, "Cost price")
        selling_price = self._validate_price(selling_price, "Selling price")
        quantity = self._validate_quantity(quantity, "Quantity")
        reorder_level = self._validate_quantity(reorder_level, "Reorder level")

        if selling_price < cost_price:
            raise ValueError("Selling price cannot be lower than cost price.")

        current_cursor = self.db.execute(
            "SELECT inventory_unit_id, quantity, reorder_level FROM products WHERE id = %s",
            (product_id,),
        )
        try:
            current = current_cursor.fetchone()
        finally:
            current_cursor.close()
        if current is None:
            raise ValueError("Product not found.")

        current_unit_id, current_quantity, current_reorder_level = current
        current_quantity = Decimal(str(current_quantity))
        current_reorder_level = Decimal(str(current_reorder_level))
        if current_unit_id is None and (
            quantity != current_quantity
            or reorder_level != current_reorder_level
        ):
            raise ValueError(
                "Stock quantity or reorder level cannot be changed until this "
                "product has a verified inventory unit."
            )

        if inventory_unit_id is not None:
            inventory_unit_id = self._validate_inventory_unit(inventory_unit_id)
            if inventory_unit_id != current_unit_id and (
                current_quantity != 0 or current_reorder_level != 0
            ):
                raise ValueError(
                    "Inventory unit cannot be changed while stock or reorder "
                    "level is non-zero. Verify and map the legacy unit first."
                )

        try:
            cursor = self.db.execute(
                """
                UPDATE products
                SET
                    category_id = %s,
                    supplier_id = %s,
                    inventory_unit_id = COALESCE(%s, inventory_unit_id),
                    sku = %s,
                    name = %s,
                    description = %s,
                    cost_price = %s,
                    selling_price = %s,
                    quantity = %s,
                    reorder_level = %s
                WHERE id = %s
                """,
                (
                    category_id,
                    supplier_id,
                    inventory_unit_id,
                    sku,
                    name,
                    description,
                    cost_price,
                    selling_price,
                    quantity,
                    reorder_level,
                    product_id,
                ),
            )

            rows_affected = cursor.rowcount
            cursor.close()

            if rows_affected == 0:
                self.db.rollback()
                raise ValueError("Product not found.")

            self.db.commit()

            return rows_affected

        except Error as error:
            self.db.rollback()

            if error.errno == 1062:
                raise ValueError("Product SKU already exists.") from error

            if error.errno == 1452:
                raise ValueError(
                    "Category, supplier, or inventory unit does not exist."
                ) from error

            raise

    def delete_product(self, product_id):
        """Delete an existing product."""
        product_id = self._validate_id(product_id, "Product ID")

        try:
            cursor = self.db.execute(
                """
                DELETE FROM products
                WHERE id = %s
                """,
                (product_id,),
            )

            rows_affected = cursor.rowcount
            cursor.close()

            if rows_affected == 0:
                self.db.rollback()
                raise ValueError("Product not found.")

            self.db.commit()

            return rows_affected

        except Error as error:
            self.db.rollback()

            if error.errno == 1451:
                raise ValueError(
                    "Product cannot be deleted because it is used "
                    "in purchase or sale records."
                ) from error

            raise

    @staticmethod
    def _validate_id(value, field_name):
        """Validate a positive integer ID."""
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"{field_name} must be a positive integer.")

        return value

    @staticmethod
    def _validate_sku(sku):
        """Validate and normalize a product SKU."""
        if not isinstance(sku, str):
            raise ValueError("SKU must be a string.")

        sku = sku.strip()

        if not sku:
            raise ValueError("SKU cannot be empty.")

        if len(sku) > 50:
            raise ValueError("SKU must not exceed 50 characters.")

        return sku

    @staticmethod
    def _validate_name(name):
        """Validate and normalize a product name."""
        if not isinstance(name, str):
            raise ValueError("Product name must be a string.")

        name = name.strip()

        if not name:
            raise ValueError("Product name cannot be empty.")

        if len(name) > 150:
            raise ValueError("Product name must not exceed 150 characters.")

        return name

    @staticmethod
    def _validate_description(description):
        """Validate and normalize a product description."""
        if description is None:
            return None

        if not isinstance(description, str):
            raise ValueError("Product description must be a string.")

        description = description.strip()

        if not description:
            return None

        return description

    @staticmethod
    def _validate_price(value, field_name):
        """Validate a non-negative monetary value."""
        try:
            value = Decimal(str(value))
        except (TypeError, ValueError, ArithmeticError) as error:
            raise ValueError(f"{field_name} must be a valid number.") from error

        if value < 0:
            raise ValueError(f"{field_name} cannot be negative.")

        return value

    @classmethod
    def _validate_quantity(cls, value, field_name):
        """Validate a finite non-negative quantity to four decimal places."""
        if isinstance(value, bool):
            raise ValueError(f"{field_name} must be a non-negative number.")
        try:
            quantity = Decimal(str(value))
        except (TypeError, ValueError, ArithmeticError):
            raise ValueError(f"{field_name} must be a valid number.") from None
        if not quantity.is_finite() or quantity < 0:
            raise ValueError(f"{field_name} must be a finite non-negative number.")
        if quantity.as_tuple().exponent < -4:
            raise ValueError(f"{field_name} must have at most 4 decimal places.")
        if quantity >= cls.MAX_QUANTITY:
            raise ValueError(f"{field_name} exceeds the supported range.")
        return quantity