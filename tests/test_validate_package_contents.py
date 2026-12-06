"""Tests for isolated package-content migration validation."""

import unittest
from unittest.mock import patch

from database.validate_package_contents import main


class TestValidatePackageContents(unittest.TestCase):
    def run_validator(self, database="inventory_migration_test"):
        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = database
            with patch(
                "database.validate_package_contents.run_mysql"
            ) as run_mysql:
                return main(), run_mysql

    def setUp(self):
        self.valid_counts = {
            "package_specifications": 2,
            "package_contents": 2,
            "specifications_without_contents": 0,
            "contents_without_specification": 0,
            "contents_without_valid_unit": 0,
            "contents_with_invalid_quantity": 0,
            "contents_with_invalid_form": 0,
            "contents_with_invalid_parent": 0,
            "offers_without_package_contents": 0,
            "contents_with_invalid_nested_specification": 0,
            "contents_with_conflicting_package_references": 0,
            "nested_contents_without_count_unit": 0,
            "nested_specifications_with_cycles": 0,
        }

    @patch("database.validate_package_contents.run_mysql")
    def test_empty_specifications_are_blocked(self, run_mysql):
        run_mysql.return_value.returncode = 0
        run_mysql.return_value.stderr = ""
        run_mysql.return_value.stdout = "0"

        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = "inventory_migration_test"

            with self.assertRaisesRegex(
                SystemExit, "no package specifications exist"
            ):
                main()

        self.assertEqual(run_mysql.call_count, 14)

    @patch("database.validate_package_contents.run_mysql")
    def test_empty_contents_are_blocked(self, run_mysql):
        def query_result(database, sql):
            result = type("Result", (), {})()
            result.returncode = 0
            result.stderr = ""
            result.stdout = "2" if "package_specifications" in sql else "0"
            return result

        run_mysql.side_effect = query_result

        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = "inventory_migration_test"

            with self.assertRaisesRegex(
                SystemExit, "no package contents exist"
            ):
                main()

    @patch("database.validate_package_contents.run_mysql")
    def test_invalid_database_name_is_rejected_before_sql(self, run_mysql):
        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = "inventory_db"

            with self.assertRaises(SystemExit):
                main()

        run_mysql.assert_not_called()

    @patch("database.validate_package_contents.run_mysql")
    def test_database_query_failure_stops_validation(self, run_mysql):
        run_mysql.return_value.returncode = 1
        run_mysql.return_value.stderr = "simulated database error"

        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = "inventory_migration_test"

            with self.assertRaisesRegex(
                SystemExit, "simulated database error"
            ):
                main()

    def assert_nested_check_blocks(self, check_index, expected_name):
        counts = [2, 2] + [0] * 12
        counts[9 + check_index] = 1
        results = iter(counts)
        executed_queries = []

        def query_result(database, sql):
            executed_queries.append(sql)
            result = type("Result", (), {})()
            result.returncode = 0
            result.stderr = ""
            result.stdout = str(next(results))
            return result

        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = "inventory_migration_test"

            with patch(
                "database.validate_package_contents.run_mysql",
                side_effect=query_result,
            ) as run_mysql:
                with self.assertRaisesRegex(
                    SystemExit,
                    expected_name,
                ):
                    main()

        self.assertEqual(run_mysql.call_count, 14)
        self.assertEqual(len(executed_queries), 14)
        return executed_queries

    def test_invalid_nested_specification_blocks_validation(self):
        self.assert_nested_check_blocks(
            0,
            "contents_with_invalid_nested_specification",
        )

    def test_conflicting_package_references_block_validation(self):
        self.assert_nested_check_blocks(
            1,
            "contents_with_conflicting_package_references",
        )

    def test_nested_contents_require_count_units(self):
        self.assert_nested_check_blocks(
            2,
            "nested_contents_without_count_unit",
        )

    def test_nested_specification_cycles_block_validation(self):
        queries = self.assert_nested_check_blocks(
            3,
            "nested_specifications_with_cycles",
        )

        cycle_query = queries[12]

        self.assertIn("WITH RECURSIVE", cycle_query)
        self.assertIn("nested_package_specification_id", cycle_query)
        self.assertIn("package_specification_id", cycle_query)

    @patch("database.validate_package_contents.run_mysql")
    def test_valid_structure_passes_with_factual_verification_caveat(
        self, run_mysql
    ):
        counts = iter([
            2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
        ])

        def query_result(database, sql):
            result = type("Result", (), {})()
            result.returncode = 0
            result.stderr = ""
            result.stdout = str(next(counts))
            return result

        run_mysql.side_effect = query_result

        with patch(
            "database.validate_package_contents.argparse.ArgumentParser.parse_args"
        ) as parse_args:
            parse_args.return_value.database = "inventory_migration_test"

            with patch("builtins.print") as printed:
                main()

        output = " ".join(
            str(call.args[0]) for call in printed.call_args_list
        )
        self.assertIn("STRUCTURAL CHECKS PASSED", output)
        self.assertIn("does not prove", output)


if __name__ == "__main__":
    unittest.main()
