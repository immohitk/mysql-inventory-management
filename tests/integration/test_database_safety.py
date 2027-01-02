import os
import unittest
from unittest.mock import MagicMock, patch

from tests.integration.test_database import (
    _validate_required_schema,
    _validate_required_triggers,
    REQUIRED_MIGRATIONS,
    REQUIRED_TRIGGERS,
    connect_test_database,
)


class TestIntegrationDatabaseSafety(unittest.TestCase):
    def test_disabled_without_explicit_opt_in(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "disabled"):
                connect_test_database()

    def test_rejects_missing_database_name(self):
        with patch.dict(
            os.environ,
            {"RUN_MYSQL_INTEGRATION_TESTS": "1"},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "INVENTORY_TEST_DATABASE"):
                connect_test_database()

    def test_rejects_protected_database_name(self):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_db",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "INVENTORY_TEST_DATABASE"):
                connect_test_database()

    def test_rejects_non_integration_migration_database_name(self):
        database = "inventory_migration_v0455_test"
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": database,
                "INVENTORY_TEST_DATABASE_CONFIRM": database,
                "INVENTORY_TEST_DATABASE_DISPOSABLE": database,
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "inventory_migration_integration_"):
                connect_test_database()

    def test_rejects_application_database_even_in_integration_namespace(self):
        database = "inventory_migration_integration_gui"
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": database,
                "INVENTORY_TEST_DATABASE_CONFIRM": database,
                "INVENTORY_TEST_DATABASE_DISPOSABLE": database,
                "DB_NAME": database,
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "distinct from DB_NAME"):
                connect_test_database()

    def test_rejects_database_outside_test_namespace(self):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "production",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "INVENTORY_TEST_DATABASE"):
                connect_test_database()

    def test_rejects_missing_exact_name_confirmation(self):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(
                RuntimeError, "INVENTORY_TEST_DATABASE_CONFIRM"
            ):
                connect_test_database()

    def test_rejects_mismatched_name_confirmation(self):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_integration_other",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(
                RuntimeError, "INVENTORY_TEST_DATABASE_CONFIRM"
            ):
                connect_test_database()

    @patch("tests.integration.test_database.mysql.connector.connect")
    def test_rejects_missing_test_user_without_connecting(self, mock_connect):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_DISPOSABLE": "inventory_migration_integration_test",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(
                RuntimeError, "INVENTORY_TEST_DB_USER"
            ):
                connect_test_database()

        mock_connect.assert_not_called()



    def test_requires_migrations_through_014(self):
        self.assertIn(
            "013_purchase_snapshot_immutability.sql", REQUIRED_MIGRATIONS
        )
        self.assertIn(
            "014_purchase_inline_snapshot_immutability.sql", REQUIRED_MIGRATIONS
        )

    def test_trigger_validator_rejects_missing_snapshot_triggers(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = []

        with self.assertRaisesRegex(RuntimeError, "Required snapshot triggers"):
            _validate_required_triggers(cursor)

    def test_trigger_validator_accepts_all_snapshot_triggers(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [(name,) for name in REQUIRED_TRIGGERS]

        _validate_required_triggers(cursor)
        cursor.execute.assert_called_once()


    def test_schema_validator_rejects_missing_table_columns(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = []

        with self.assertRaisesRegex(RuntimeError, "categories"):
            _validate_required_schema(cursor)

    def test_schema_validator_accepts_required_columns(self):
        from tests.integration.test_database import REQUIRED_SCHEMA

        cursor = MagicMock()
        cursor.fetchall.side_effect = [
            [(column,) for column in columns]
            for columns in REQUIRED_SCHEMA.values()
        ]

        _validate_required_schema(cursor)
        self.assertEqual(
            cursor.execute.call_count,
            len(REQUIRED_SCHEMA),
        )


    @patch("tests.integration.test_database.mysql.connector.connect")
    def test_rejects_non_integer_port_without_connecting(self, mock_connect):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_DISPOSABLE": "inventory_migration_integration_test",
                "INVENTORY_TEST_DB_USER": "test_user",
                "INVENTORY_TEST_DB_PORT": "not-a-port",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "INVENTORY_TEST_DB_PORT"):
                connect_test_database()

        mock_connect.assert_not_called()

    @patch("tests.integration.test_database.mysql.connector.connect")
    def test_rejects_out_of_range_port_without_connecting(self, mock_connect):
        for port in ("0", "65536", "-1"):
            with self.subTest(port=port):
                with patch.dict(
                    os.environ,
                    {
                        "RUN_MYSQL_INTEGRATION_TESTS": "1",
                        "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
                        "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_integration_test",
                        "INVENTORY_TEST_DATABASE_DISPOSABLE": "inventory_migration_integration_test",
                        "INVENTORY_TEST_DB_USER": "test_user",
                        "INVENTORY_TEST_DB_PORT": port,
                    },
                    clear=True,
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "INVENTORY_TEST_DB_PORT"
                    ):
                        connect_test_database()

                mock_connect.assert_not_called()

    def test_rejects_missing_disposable_database_approval(self):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_integration_test",
                "INVENTORY_TEST_DB_USER": "inventory_test_user",
            },
            clear=True,
        ):
            with patch(
                "tests.integration.test_database.mysql.connector.connect"
            ) as mock_connect:
                with self.assertRaisesRegex(
                    RuntimeError, "INVENTORY_TEST_DATABASE_DISPOSABLE"
                ):
                    connect_test_database()

                mock_connect.assert_not_called()

    def test_rejects_mismatched_disposable_database_approval(self):
        with patch.dict(
            os.environ,
            {
                "RUN_MYSQL_INTEGRATION_TESTS": "1",
                "INVENTORY_TEST_DATABASE": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_integration_test",
                "INVENTORY_TEST_DATABASE_DISPOSABLE": "inventory_migration_integration_other",
                "INVENTORY_TEST_DB_USER": "inventory_test_user",
            },
            clear=True,
        ):
            with patch(
                "tests.integration.test_database.mysql.connector.connect"
            ) as mock_connect:
                with self.assertRaisesRegex(
                    RuntimeError, "INVENTORY_TEST_DATABASE_DISPOSABLE"
                ):
                    connect_test_database()

                mock_connect.assert_not_called()

    def test_rejects_administrative_test_user_without_connecting(self):
        for username in (
            "root",
            "ROOT",
            "admin",
            "administrator",
            "mysql.session",
            "mysql.sys",
        ):
            with self.subTest(username=username):
                with patch.dict(
                    os.environ,
                    {
                        "RUN_MYSQL_INTEGRATION_TESTS": "1",
                        "INVENTORY_TEST_DATABASE": (
                            "inventory_migration_integration_test"
                        ),
                        "INVENTORY_TEST_DATABASE_CONFIRM": (
                            "inventory_migration_integration_test"
                        ),
                        "INVENTORY_TEST_DATABASE_DISPOSABLE": (
                            "inventory_migration_integration_test"
                        ),
                        "INVENTORY_TEST_DB_USER": username,
                    },
                    clear=True,
                ):
                    with patch(
                        "tests.integration.test_database.mysql.connector.connect"
                    ) as mock_connect:
                        with self.assertRaisesRegex(
                            RuntimeError,
                            "non-administrative",
                        ):
                            connect_test_database()

                        mock_connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
