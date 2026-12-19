
import re
import unittest
from pathlib import Path


def split_sql_values(value):
    """Split SQL expressions on commas outside single-quoted strings."""
    parts = []
    current = []
    in_string = False
    i = 0

    while i < len(value):
        char = value[i]

        if char == "'":
            current.append(char)

            # SQL escapes a single quote inside a string by doubling it.
            if in_string and i + 1 < len(value) and value[i + 1] == "'":
                current.append(value[i + 1])
                i += 2
                continue

            in_string = not in_string

        elif char == "," and not in_string:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)

        i += 1

    if current:
        parts.append("".join(current).strip())

    return parts


class TestLegacyProductMappingMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        migration_path = (
            Path(__file__).resolve().parents[1]
            / "database"
            / "migrations"
            / "003_create_legacy_product_mapping.sql"
        )
        cls.sql = migration_path.read_text(encoding="utf-8")

    def test_insert_columns_match_select_expressions(self):
        match = re.search(
            r"INSERT INTO legacy_product_mapping\s*\((.*?)\)\s*"
            r"SELECT\s+(.*?)\s+FROM products AS p",
            self.sql,
            re.IGNORECASE | re.DOTALL,
        )
        self.assertIsNotNone(match, "Expected INSERT ... SELECT statement not found")

        columns = [
            item.strip()
            for item in match.group(1).split(",")
        ]
        expressions = split_sql_values(match.group(2))

        self.assertEqual(len(columns), 15)
        self.assertEqual(len(columns), len(expressions))
        self.assertEqual(expressions[12], "NULL")
        self.assertEqual(expressions[13], "'PENDING'")
        self.assertEqual(
            expressions[14],
            "'Awaiting verified inventory unit, quantity basis, and supplier price basis.'",
        )

    def test_insert_avoids_duplicate_product_mappings(self):
        self.assertRegex(
            self.sql,
            r"WHERE NOT EXISTS\s*\(\s*SELECT 1\s+"
            r"FROM legacy_product_mapping AS m\s+"
            r"WHERE m\.product_id = p\.id\s*\)",
        )


if __name__ == "__main__":
    unittest.main()
