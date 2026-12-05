
from mysql.connector import Error

from app.db.connection import DatabaseConnection


class ProductBrandService:
    """Manage associations between product varieties and brands."""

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

    def associate_brand(self, product_id, brand_id):
        """Associate an active brand with an existing product."""
        product_id = self._validate_id(product_id, "Product ID")
        brand_id = self._validate_id(brand_id, "Brand ID")

        cursor = self.db.execute(
            """
            SELECT is_active
            FROM brands
            WHERE id = %s
            """,
            (brand_id,),
        )
        try:
            brand = cursor.fetchone()
        finally:
            cursor.close()

        if brand is None:
            raise ValueError("Brand does not exist.")

        if not brand[0]:
            raise ValueError("Inactive brands cannot be associated.")

        try:
            cursor = self.db.execute(
                """
                INSERT INTO product_brands (product_id, brand_id)
                VALUES (%s, %s)
                """,
                (product_id, brand_id),
            )
            cursor.close()
            self.db.commit()
            return True

        except Error as error:
            self.db.rollback()

            if error.errno == 1062:
                raise ValueError(
                    "This brand is already associated with the product."
                ) from error

            if error.errno == 1452:
                raise ValueError(
                    "Product or brand does not exist."
                ) from error

            raise

    def remove_brand(self, product_id, brand_id):
        """Remove an association that has no dependent variants."""
        product_id = self._validate_id(product_id, "Product ID")
        brand_id = self._validate_id(brand_id, "Brand ID")

        try:
            cursor = self.db.execute(
                """
                DELETE FROM product_brands
                WHERE product_id = %s AND brand_id = %s
                """,
                (product_id, brand_id),
            )

            rows_affected = cursor.rowcount
            cursor.close()

            if rows_affected == 0:
                self.db.rollback()
                raise ValueError("Product-brand association not found.")

            self.db.commit()
            return rows_affected

        except Error as error:
            self.db.rollback()

            if error.errno == 1451:
                raise ValueError(
                    "Association cannot be removed because product "
                    "variants depend on it."
                ) from error

            raise

    def list_brands_for_product(self, product_id):
        """List all brands associated with a product."""
        product_id = self._validate_id(product_id, "Product ID")

        cursor = self.db.execute(
            """
            SELECT
                b.id,
                b.name,
                b.is_active,
                pb.created_at
            FROM product_brands AS pb
            INNER JOIN brands AS b ON b.id = pb.brand_id
            WHERE pb.product_id = %s
            ORDER BY b.name, b.id
            """,
            (product_id,),
        )
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_products_for_brand(self, brand_id):
        """List all products associated with a brand."""
        brand_id = self._validate_id(brand_id, "Brand ID")

        cursor = self.db.execute(
            """
            SELECT
                p.id,
                p.category_id,
                p.sku,
                p.name,
                p.description
            FROM product_brands AS pb
            INNER JOIN products AS p ON p.id = pb.product_id
            WHERE pb.brand_id = %s
            ORDER BY p.name, p.id
            """,
            (brand_id,),
        )
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def test_list_products_for_brand_filters_by_brand(db):
        service = ProductBrandService(db)

        service.list_products_for_brand(17)

        query, params = db.execute.call_args.args
        assert "WHERE pb.brand_id = %s" in query
        assert params == (17,)
