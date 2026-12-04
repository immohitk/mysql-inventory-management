
from mysql.connector import Error

from app.db.connection import DatabaseConnection


class BrandService:
    """Manage reusable product brands."""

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
    def _validate_name(name):
        if not isinstance(name, str):
            raise ValueError("Brand name must be a string.")

        name = name.strip()

        if not name:
            raise ValueError("Brand name cannot be empty.")

        if len(name) > 150:
            raise ValueError("Brand name must not exceed 150 characters.")

        return name

    def create_brand(self, name):
        """Create a brand and return its ID."""
        name = self._validate_name(name)

        try:
            cursor = self.db.execute(
                """
                INSERT INTO brands (name)
                VALUES (%s)
                """,
                (name,),
            )
            brand_id = cursor.lastrowid
            cursor.close()
            self.db.commit()
            return brand_id

        except Error as error:
            self.db.rollback()

            if error.errno == 1062:
                raise ValueError("Brand name already exists.") from error

            raise

    def get_brand(self, brand_id):
        """Return a brand by ID."""
        brand_id = self._validate_id(brand_id, "Brand ID")

        cursor = self.db.execute(
            """
            SELECT id, name, is_active, created_at, updated_at
            FROM brands
            WHERE id = %s
            """,
            (brand_id,),
        )
        try:
            return cursor.fetchone()
        finally:
            cursor.close()

    def list_brands(self, active_only=False):
        """List brands, optionally including active brands only."""
        query = """
            SELECT id, name, is_active, created_at, updated_at
            FROM brands
        """

        if active_only:
            query += " WHERE is_active = TRUE"

        query += " ORDER BY name, id"

        cursor = self.db.execute(query)
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def search_brands(self, search_term, active_only=False):
        """Search brands by name."""
        if not isinstance(search_term, str):
            raise ValueError("Search term must be a string.")

        search_term = search_term.strip()

        if not search_term:
            raise ValueError("Search term cannot be empty.")

        query = """
            SELECT id, name, is_active, created_at, updated_at
            FROM brands
            WHERE name LIKE %s
        """
        params = [f"%{search_term}%"]

        if active_only:
            query += " AND is_active = TRUE"

        query += " ORDER BY name, id"

        cursor = self.db.execute(query, tuple(params))
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def update_brand(self, brand_id, name):
        """Rename an existing brand."""
        brand_id = self._validate_id(brand_id, "Brand ID")
        name = self._validate_name(name)

        try:
            cursor = self.db.execute(
                """
                UPDATE brands
                SET name = %s
                WHERE id = %s
                """,
                (name, brand_id),
            )
            rows_affected = cursor.rowcount
            cursor.close()

            if rows_affected == 0:
                self.db.rollback()
                raise ValueError("Brand not found or unchanged.")

            self.db.commit()
            return rows_affected

        except Error as error:
            self.db.rollback()

            if error.errno == 1062:
                raise ValueError("Brand name already exists.") from error

            raise

    def set_brand_active(self, brand_id, is_active):
        """Activate or deactivate a brand."""
        brand_id = self._validate_id(brand_id, "Brand ID")

        if not isinstance(is_active, bool):
            raise ValueError("Active status must be a boolean.")

        cursor = self.db.execute(
            """
            UPDATE brands
            SET is_active = %s
            WHERE id = %s
            """,
            (is_active, brand_id),
        )

        try:
            rows_affected = cursor.rowcount
        finally:
            cursor.close()

        if rows_affected == 0:
            self.db.rollback()
            raise ValueError("Brand not found or unchanged.")

        self.db.commit()
        return rows_affected
