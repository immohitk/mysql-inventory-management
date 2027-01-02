"""Create and list reusable package specifications."""

from mysql.connector import Error

from app.db.connection import DatabaseConnection


class PackageSpecificationService:
    def __init__(self, db=None):
        self.db = db or DatabaseConnection()

    @staticmethod
    def _name(value, field, maximum):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required.")
        value = value.strip()
        if len(value) > maximum:
            raise ValueError(f"{field} must not exceed {maximum} characters.")
        return value

    def get_all(self):
        cursor = self.db.execute(
            """SELECT ps.id, ps.name, ps.package_form_id, pf.name
               FROM package_specifications ps
               JOIN package_forms pf ON pf.id = ps.package_form_id
               ORDER BY ps.name, ps.id"""
        )
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_all_units(self):
        cursor = self.db.execute("SELECT id, name, code, unit_type FROM units ORDER BY name")
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def create(self, package_form_name, specification_name):
        package_form_name = self._name(package_form_name, "Package form", 100)
        specification_name = self._name(specification_name, "Package specification", 150)
        cursor = None
        try:
            cursor = self.db.execute(
                "SELECT id FROM package_forms WHERE name = %s",
                (package_form_name,),
            )
            row = cursor.fetchone()
            cursor.close()
            cursor = None
            if row:
                form_id = row[0]
            else:
                cursor = self.db.execute(
                    "INSERT INTO package_forms (name) VALUES (%s)",
                    (package_form_name,),
                )
                form_id = cursor.lastrowid
                cursor.close()
                cursor = None
            cursor = self.db.execute(
                "INSERT INTO package_specifications (package_form_id, name) VALUES (%s, %s)",
                (form_id, specification_name),
            )
            specification_id = cursor.lastrowid
            cursor.close()
            cursor = None
            self.db.commit()
            return specification_id
        except Error as error:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            if error.errno == 1062:
                raise ValueError("That package specification already exists for this package form.") from error
            raise
        except Exception:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            raise

    def delete_empty_specification(self, specification_id):
        """Remove a just-created specification if its initial contents failed."""
        if isinstance(specification_id, bool) or not isinstance(specification_id, int) or specification_id <= 0:
            raise ValueError("Package specification ID must be a positive integer.")
        cursor = None
        try:
            cursor = self.db.execute(
                "DELETE FROM package_specifications WHERE id = %s AND NOT EXISTS (SELECT 1 FROM package_contents WHERE package_specification_id = %s)",
                (specification_id, specification_id),
            )
            deleted = cursor.rowcount
            cursor.close()
            cursor = None
            self.db.commit()
            return deleted == 1
        except Exception:
            if cursor is not None:
                cursor.close()
            self.db.rollback()
            raise
