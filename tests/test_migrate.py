import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

from database import migrate


class TestRunMysql(unittest.TestCase):
    def test_rejects_missing_or_conflicting_sql_arguments(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            migrate.run_mysql("inventory_migration_test")

        with self.assertRaisesRegex(ValueError, "exactly one"):
            migrate.run_mysql(
                "inventory_migration_test",
                sql="SELECT 1",
                file=Path("example.sql"),
            )

    @patch("database.migrate.subprocess.run")
    @patch("database.migrate.tempfile.NamedTemporaryFile")
    def test_rejects_missing_credentials_before_creating_file(
        self, temporary_file, subprocess_run
    ):
        with patch.dict(
            os.environ,
            {
                "INVENTORY_TEST_DB_USER": "",
                "INVENTORY_TEST_DB_PASSWORD": "",
            },
        ):
            with self.assertRaisesRegex(RuntimeError, "INVENTORY_TEST_DB_USER"):
                migrate.run_mysql(
                    "inventory_migration_test", sql="SELECT 1"
                )

        temporary_file.assert_not_called()
        subprocess_run.assert_not_called()

    @patch("database.migrate.subprocess.run")
    def test_executes_sql_file_through_stdin_and_cleans_up(self, subprocess_run):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):
                sql_file = Path(directory) / "example.sql"
                sql_file.write_text("SELECT 1;\n", encoding="utf-8")

                subprocess_run.side_effect = [
                    MagicMock(returncode=0, stdout="TEST\\user\n", stderr=""),
                    MagicMock(returncode=0, stdout="", stderr=""),
                    MagicMock(returncode=0, stdout="1\n", stderr=""),
                ]

                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    result = migrate.run_mysql(
                        "inventory_migration_test", file=sql_file
                    )

                self.assertEqual(result.returncode, 0)
                self.assertEqual(subprocess_run.call_count, 3)

                mysql_call = subprocess_run.call_args
                command = mysql_call.args[0]

                self.assertIn("--database", command)
                self.assertIn("--no-login-paths", command)

                # MySQL requires --defaults-extra-file before other client options.
                self.assertTrue(command[1].startswith("--defaults-extra-file="))
                self.assertLess(
                    command.index("--no-login-paths"),
                    command.index("--default-character-set=utf8mb4"),
                )
                self.assertIn("inventory_migration_test", command)
                self.assertNotIn("--execute", command)
                self.assertIsNotNone(mysql_call.kwargs.get("stdin"))
                self.assertTrue(mysql_call.kwargs["stdin"].closed)
                self.assertNotIn(
                    "unit-test-secret",
                    " ".join(str(argument) for argument in command),
                )
                self.assertEqual(list(Path(directory).glob("inventory-migration-*.cnf")), [])

    @patch("database.migrate.subprocess.run")
    def test_rejects_control_characters_in_credentials(self, subprocess_run):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):
                for invalid_password in ("line1\nline2", "line1\rline2"):
                    with self.subTest(password=repr(invalid_password)):
                        subprocess_run.reset_mock()

                        with patch.dict(
                            os.environ,
                            {
                                "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                                "INVENTORY_TEST_DB_PASSWORD": invalid_password,
                                "INVENTORY_TEST_DB_HOST": "localhost",
                                "INVENTORY_TEST_DB_PORT": "",
                            },
                        ):
                            with self.assertRaisesRegex(
                                RuntimeError, "control characters"
                            ):
                                migrate.run_mysql(
                                    "inventory_migration_test", sql="SELECT 1"
                                )

                        self.assertEqual(list(Path(directory).iterdir()), [])
                        subprocess_run.assert_not_called()

    @patch("database.migrate.subprocess.run")
    def test_cleans_up_credentials_file_when_whoami_fails(self, subprocess_run):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):
                subprocess_run.return_value = MagicMock(
                    returncode=1, stdout="", stderr="whoami failed"
                )

                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    with self.assertRaisesRegex(RuntimeError, "Windows account"):
                        migrate.run_mysql(
                            "inventory_migration_test", sql="SELECT 1"
                        )

                self.assertEqual(subprocess_run.call_count, 1)
                self.assertEqual(list(Path(directory).iterdir()), [])

    @patch("database.migrate.Path.write_text", side_effect=OSError("write failed"))
    @patch("database.migrate.subprocess.run")
    def test_cleans_up_credentials_file_when_write_fails(
        self, subprocess_run, write_text
    ):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):
                subprocess_run.side_effect = [
                    MagicMock(returncode=0, stdout="TEST\\\\user\n", stderr=""),
                    MagicMock(returncode=0, stdout="", stderr=""),
                ]

                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    with self.assertRaisesRegex(OSError, "write failed"):
                        migrate.run_mysql(
                            "inventory_migration_test", sql="SELECT 1"
                        )

                write_text.assert_called_once()
                self.assertEqual(subprocess_run.call_count, 2)
                self.assertEqual(list(Path(directory).iterdir()), [])

    @patch("database.migrate.Path.unlink", side_effect=OSError("cleanup failed"))
    @patch("database.migrate.subprocess.run")
    def test_warns_when_credentials_file_cleanup_fails(
        self, subprocess_run, unlink
    ):
        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):
                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    subprocess_run.side_effect = [
                        MagicMock(
                            returncode=0, stdout="TEST\\\\user\n", stderr=""
                        ),
                        MagicMock(returncode=0, stdout="", stderr=""),
                        MagicMock(returncode=0, stdout="1\n", stderr=""),
                    ]

                    with self.assertWarnsRegex(
                        RuntimeWarning,
                        "Could not remove the temporary MySQL credentials file",
                    ) as warning:
                        result = migrate.run_mysql(
                            "inventory_migration_test", sql="SELECT 1"
                        )

                self.assertEqual(result.returncode, 0)
                self.assertEqual(subprocess_run.call_count, 3)
                unlink.assert_called_once_with(missing_ok=True)
                self.assertNotIn(
                    "unit-test-secret", str(warning.warning)
                )

    @patch("database.migrate.subprocess.run")
    @patch("database.migrate.tempfile.NamedTemporaryFile")
    def test_rejects_administrative_account_before_side_effects(
        self, temporary_file, subprocess_run
    ):
        for username in ("root", "admin", "administrator", "ROOT"):
            with self.subTest(username=username):
                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": username,
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-password",
                    },
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "administrative database account"
                    ):
                        migrate.run_mysql(
                            "inventory_migration_test",
                            sql="SELECT 1",
                        )

                temporary_file.assert_not_called()
                subprocess_run.assert_not_called()


class TestMigrationRunner(unittest.TestCase):

    def setUp(self):
        self.credentials_patcher = patch.dict(
            os.environ,
            {
                "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                "INVENTORY_TEST_DB_PASSWORD": "unit-test-only-password",
                "INVENTORY_TEST_DATABASE": "inventory_migration_test",
                "INVENTORY_TEST_DATABASE_CONFIRM": "inventory_migration_test",
                "INVENTORY_TEST_DATABASE_DISPOSABLE": "inventory_migration_test",
            },
        )
        self.credentials_patcher.start()

    def tearDown(self):
        self.credentials_patcher.stop()

    def run_main(self, database="inventory_migration_test", mysql_exists=True):
        with patch("sys.argv", ["migrate.py", "--database", database]):
            if mysql_exists:
                with patch("database.migrate.MYSQL") as mysql:
                    mysql.is_file.return_value = True
                    migrate.main()
            else:
                migrate.main()

    def successful_schema_inspection(self):
        return MagicMock(
            returncode=0,
            stdout=(
                "categories\n"
                "products\n"
                "purchase_items\n"
                "purchases\n"
                "sale_items\n"
                "sales\n"
                "suppliers\n"
            ),
            stderr="",
        )

    def clean_supplier_offer_review_history_inspection(self):
        return MagicMock(
            returncode=0,
            stdout="0\t0\t0\t0\t0\t0\t0",
            stderr="",
        )

    @patch("database.migrate.run_mysql")
    def test_rejects_protected_database_before_sql(self, run_mysql):
        with self.assertRaises(SystemExit) as error:
            self.run_main("inventory_db")

        self.assertEqual(error.exception.code, 2)
        run_mysql.assert_not_called()

    @patch("database.migrate.run_mysql")
    def test_rejects_invalid_database_name_before_sql(self, run_mysql):
        with self.assertRaises(SystemExit) as error:
            self.run_main("production")

        self.assertEqual(error.exception.code, 2)
        run_mysql.assert_not_called()

    @patch("database.migrate.MYSQL")
    @patch("database.migrate.run_mysql")
    def test_rejects_missing_mysql_client(self, run_mysql, mysql):
        mysql.is_file.return_value = False

        with self.assertRaises(SystemExit) as error:
            self.run_main(mysql_exists=False)

        self.assertEqual(error.exception.code, 2)
        run_mysql.assert_not_called()

    @patch("database.migrate.run_mysql")
    def test_reports_connection_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="connection failed",
        )

        with patch("database.migrate.MYSQL") as mysql:
            mysql.is_file.return_value = True

            with self.assertRaises(SystemExit) as error:
                with patch("sys.stderr") as stderr:
                    self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertIn("connection failed", str(stderr.write.call_args_list))

    @patch("database.migrate.run_mysql")
    def test_rejects_unexpected_connected_database(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="inventory_migration_other\tinventory_test_v043@localhost",
            stderr="",
        )

        with patch("database.migrate.MYSQL") as mysql:
            mysql.is_file.return_value = True

            with self.assertRaises(SystemExit) as error:
                self.run_main("inventory_migration_test")

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 1)

    @patch("database.migrate.run_mysql")
    def test_rejects_unexpected_connected_account(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout=(
                "inventory_migration_test\t"
                "unexpected_user@localhost"
            ),
            stderr="",
        )

        with patch("database.migrate.MYSQL") as mysql:
            mysql.is_file.return_value = True

            with self.assertRaises(SystemExit) as error:
                with patch("sys.stderr"):
                    self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 1)

    @patch("database.migrate.run_mysql")
    def test_rejects_schema_inspection_failure_before_writes(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=1,
                stdout="",
                stderr="schema inspection failed",
            ),
        ]

        with patch("database.migrate.MYSQL") as mysql:
            mysql.is_file.return_value = True

            with self.assertRaises(SystemExit) as error:
                with patch("sys.stderr"):
                    self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 2)

    @patch("database.migrate.run_mysql")
    def test_rejects_missing_base_tables_before_writes(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout="categories\nproducts\n",
                stderr="",
            ),
        ]

        with patch("database.migrate.MYSQL") as mysql:
            mysql.is_file.return_value = True

            with self.assertRaises(SystemExit) as error:
                with patch("sys.stderr"):
                    self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 2)

    @patch("database.migrate.run_mysql")
    def test_applies_migrations_in_order_and_skips_recorded_files(
        self, run_mysql
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),  # History table
            MagicMock(returncode=0, stdout="1", stderr=""),  # 001 recorded
            MagicMock(returncode=0, stdout="0", stderr=""),  # 002 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 002
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 002
            MagicMock(returncode=0, stdout="0", stderr=""),  # 003 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 003
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 003
            MagicMock(returncode=0, stdout="0", stderr=""),  # 004 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 004
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 004
            MagicMock(returncode=0, stdout="0", stderr=""),  # 005 not recorded
            MagicMock(returncode=0, stdout="0\t0\t0\t0\t2", stderr=""),  # 005 preflight: both expected legacy FKs
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 005
            MagicMock(returncode=0, stdout="1\t2\t2\t1\t1\t0", stderr=""),  # 005 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 005
            MagicMock(returncode=0, stdout="0", stderr=""),  # 006 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),   # Apply 006
            MagicMock(returncode=0, stdout="", stderr=""),   # Record 006
            MagicMock(returncode=0, stdout="0", stderr=""),  # 007 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 007 preflight
            MagicMock(returncode=0, stdout="", stderr=""),   # Apply 007
            MagicMock(
                returncode=0,
                stdout="1\t1\t1",
                stderr="",
            ),  # 007 post-migration validation
            MagicMock(returncode=0, stdout="", stderr=""),   # Record 007
            MagicMock(returncode=0, stdout="0", stderr=""),  # 008 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t1\t1\t0\t0",
                stderr="",
            ),  # 008 exact legacy-schema preflight
            MagicMock(returncode=0, stdout="", stderr=""),   # Apply 008
            MagicMock(
                returncode=0,
                stdout="1\t1\t1\t1\t1",
                stderr="",
            ),  # 008 post-migration validation
            MagicMock(returncode=0, stdout="", stderr=""),   # Record 008
            MagicMock(returncode=0, stdout="0", stderr=""),  # 009 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 009 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 009
            MagicMock(
                returncode=0,
                stdout="5\t23\t3\t15\t9\t16",
                stderr="",
            ),  # 009 postflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 009
            MagicMock(returncode=0, stdout="0", stderr=""),  # 010 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0",
                stderr="",
            ),  # 010 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 010
            MagicMock(
                returncode=0,
                stdout="7\t98\t1\t28\t18\t19",
                stderr="",
            ),  # 010 postflight validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 010
            MagicMock(returncode=0, stdout="0", stderr=""),  # 011 not recorded
            self.clean_supplier_offer_review_history_inspection(),  # 011 artifact preflight
            MagicMock(
                returncode=0,
                stdout="2\t9\t10\t7\t3\t4\t3\t0",
                stderr="",
            ),  # 011 source-schema preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 011
            MagicMock(
                returncode=0,
                stdout="1\t1\t12\t1\t1\t1\t3\t3\t0",
                stderr="",
            ),  # 011 schema postflight validation
            MagicMock(
                returncode=0,
                stdout="0\t0",
                stderr="",
            ),  # 011 backfill postflight validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 011
            MagicMock(returncode=0, stdout="0", stderr=""),  # 012 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 012
            MagicMock(returncode=0, stdout="1\t1", stderr=""),  # 012 postflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 012
            MagicMock(returncode=0, stdout="0", stderr=""),  # 013 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 013
            MagicMock(returncode=0, stdout="24", stderr=""),  # 013 trigger validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 013
            MagicMock(returncode=0, stdout="0", stderr=""),  # 014 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 014
            MagicMock(returncode=0, stdout="5", stderr=""),  # 014 trigger validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 014
            MagicMock(returncode=0, stdout="0", stderr=""),  # 015 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 015
            MagicMock(returncode=0, stdout="3\t28\t4", stderr=""),  # 015 postflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 015
        ]

        with patch(
            "database.migrate.MIGRATIONS_DIR",
            Path("database/migrations"),
        ):
            self.run_main()

        applied_files = [
            invocation.kwargs["file"].name
            for invocation in run_mysql.call_args_list
            if invocation.kwargs.get("file") is not None
        ]

        self.assertEqual(
            applied_files,
            [
                "002_create_package_and_supplier_tables.sql",
                "003_create_legacy_product_mapping.sql",
                "004_supplier_offer_evidence.sql",
                "005_unit_conversion_dimension_integrity.sql",
                "006_create_product_brand_variant_catalogue.sql",
                "007_nested_package_specifications.sql",
                "008_product_inventory_units.sql",
                "009_purchase_commercial_snapshots.sql",
                "010_purchase_receipt_and_conversion_snapshots.sql",
                "011_supplier_offer_review_history.sql",
                "012_purchase_offer_terms_version_snapshot.sql",
                "013_purchase_snapshot_immutability.sql",
                "014_purchase_inline_snapshot_immutability.sql",
                "015_indian_gst_purchase_documents.sql",
            ],
        )

        migration_011_schema_validation_calls = [
            invocation
            for invocation in run_mysql.call_args_list
            if len(invocation.args) >= 2
            and isinstance(invocation.args[1], str)
            and "exact_history_index" in invocation.args[1]
            and "expected_clause" in invocation.args[1]
            and "trigger_rows" in invocation.args[1]
        ]
        self.assertEqual(len(migration_011_schema_validation_calls), 1)
        migration_011_schema_sql = (
            migration_011_schema_validation_calls[0].args[1]
        )
        self.assertIn("INFORMATION_SCHEMA.CHECK_CONSTRAINTS", migration_011_schema_sql)
        self.assertIn("INFORMATION_SCHEMA.TRIGGERS", migration_011_schema_sql)

    @patch("database.migrate.validate_supplier_offer_review_history_backfill")
    @patch("database.migrate.validate_supplier_offer_review_history_schema")
    @patch(
        "database.migrate.inspect_supplier_offer_review_history_state",
        return_value=True,
    )
    @patch("database.migrate.run_mysql")
    def test_recorded_011_validates_schema_without_rechecking_legacy_backfill(
        self,
        run_mysql,
        inspect_state,
        validate_schema,
        validate_backfill,
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\nproducts\npurchase_items\npurchases\n"
                    "sale_items\nsales\nsuppliers\nschema_migrations\n"
                    "supplier_offer_review_history\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\tvarchar\t255\tNO\tPRI\t\n"
                    "applied_at\ttimestamp\t\tNO\t\tCURRENT_TIMESTAMP\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout="011_supplier_offer_review_history.sql\n",
                stderr="",
            ),
            MagicMock(returncode=0, stdout="", stderr=""),  # Ensure history table
            MagicMock(returncode=0, stdout="1", stderr=""),  # 011 recorded
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            migration_dir = Path(temp_dir)
            (migration_dir / "011_supplier_offer_review_history.sql").write_text(
                "-- Recorded migration fixture\n", encoding="utf-8"
            )
            with patch("database.migrate.MIGRATIONS_DIR", migration_dir):
                self.run_main()

        validate_schema.assert_called_once_with("inventory_migration_test")
        validate_backfill.assert_not_called()
        self.assertEqual(run_mysql.call_count, 6)

    @patch("database.migrate.validate_supplier_offer_review_history_backfill")
    @patch("database.migrate.validate_supplier_offer_review_history_schema")
    @patch(
        "database.migrate.inspect_supplier_offer_review_history_state",
        return_value=True,
    )
    @patch("database.migrate.run_mysql")
    def test_recovers_completed_011_without_reexecuting_sql(
        self,
        run_mysql,
        inspect_state,
        validate_schema,
        validate_backfill,
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "suppliers\n"
                    "schema_migrations\n"
                    "supplier_offer_review_history\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\tvarchar\t255\tNO\tPRI\t\n"
                    "applied_at\ttimestamp\t\tNO\t\tCURRENT_TIMESTAMP\n"
                ),
                stderr="",
            ),
            MagicMock(returncode=0, stdout="", stderr=""),
            MagicMock(returncode=0, stdout="", stderr=""),
            MagicMock(returncode=0, stdout="0", stderr=""),
            MagicMock(returncode=0, stdout="", stderr=""),
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            migration_dir = Path(temp_dir)
            migration_file = (
                migration_dir / "011_supplier_offer_review_history.sql"
            )
            migration_file.write_text("-- Recovery test fixture\n")

            with patch(
                "database.migrate.MIGRATIONS_DIR",
                migration_dir,
            ):
                self.run_main()

        # Artifact inspection occurs before history checks,
        # during missing-history consistency checks,
        # and immediately before recovery.
        self.assertEqual(inspect_state.call_count, 3)

        validate_schema.assert_called_once_with(
            "inventory_migration_test"
        )
        validate_backfill.assert_called_once_with(
            "inventory_migration_test"
        )

        # The migration SQL file must never be executed again.
        applied_files = [
            invocation.kwargs["file"]
            for invocation in run_mysql.call_args_list
            if invocation.kwargs.get("file") is not None
        ]
        self.assertEqual(applied_files, [])

        # Recovery must record Migration 011.
        final_sql = run_mysql.call_args_list[-1].args[1]
        self.assertIn("INSERT INTO schema_migrations", final_sql)
        self.assertIn(
            "011_supplier_offer_review_history.sql",
            final_sql,
        )

    @patch("database.migrate.run_mysql")
    def test_does_not_record_failed_migration(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),  # History table
            MagicMock(returncode=0, stdout="0", stderr=""),  # Not recorded
            MagicMock(
                returncode=1,
                stdout="",
                stderr="simulated SQL failure",
            ),
        ]

        with patch(
            "database.migrate.MIGRATIONS_DIR",
            Path("database/migrations"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "may retain partial DDL"
            ):
                self.run_main()

        self.assertEqual(run_mysql.call_count, 6)

    @patch("database.migrate.run_mysql")
    def test_does_not_record_008_when_postflight_validation_fails(
        self, run_mysql
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout=(
                    "inventory_migration_test\t"
                    "inventory_test_v043@localhost"
                ),
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),  # History table
            MagicMock(returncode=0, stdout="1", stderr=""),  # 001 recorded
            MagicMock(returncode=0, stdout="0", stderr=""),  # 002 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 002
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 002
            MagicMock(returncode=0, stdout="0", stderr=""),  # 003 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 003
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 003
            MagicMock(returncode=0, stdout="0", stderr=""),  # 004 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 004
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 004
            MagicMock(returncode=0, stdout="0", stderr=""),  # 005 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0\t0\t2",
                stderr="",
            ),  # 005 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 005
            MagicMock(
                returncode=0,
                stdout="1\t2\t2\t1\t1\t0",
                stderr="",
            ),  # 005 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 005
            MagicMock(returncode=0, stdout="0", stderr=""),  # 006 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 006
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 006
            MagicMock(returncode=0, stdout="0", stderr=""),  # 007 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 007 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 007
            MagicMock(
                returncode=0,
                stdout="1\t1\t1",
                stderr="",
            ),  # 007 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 007
            MagicMock(returncode=0, stdout="0", stderr=""),  # 008 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t1\t1\t0\t0",
                stderr="",
            ),  # 008 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 008
            MagicMock(
                returncode=0,
                stdout="1\t0\t1\t1\t1",
                stderr="",
            ),  # 008 postflight failure
        ]

        with patch(
            "database.migrate.MIGRATIONS_DIR",
            Path("database/migrations"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "schema validation failed"
            ):
                self.run_main()

        self.assertEqual(run_mysql.call_count, 31)

        final_call = run_mysql.call_args_list[-1]
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", str(final_call))

    @patch("database.migrate.run_mysql")
    def test_does_not_record_009_when_postflight_validation_fails(
        self, run_mysql
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout=(
                    "inventory_migration_test\t"
                    "inventory_test_v043@localhost"
                ),
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),  # History table
            MagicMock(returncode=0, stdout="1", stderr=""),  # 001 recorded
            MagicMock(returncode=0, stdout="0", stderr=""),  # 002 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 002
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 002
            MagicMock(returncode=0, stdout="0", stderr=""),  # 003 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 003
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 003
            MagicMock(returncode=0, stdout="0", stderr=""),  # 004 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 004
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 004
            MagicMock(returncode=0, stdout="0", stderr=""),  # 005 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0\t0\t2",
                stderr="",
            ),  # 005 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 005
            MagicMock(
                returncode=0,
                stdout="1\t2\t2\t1\t1\t0",
                stderr="",
            ),  # 005 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 005
            MagicMock(returncode=0, stdout="0", stderr=""),  # 006 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 006
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 006
            MagicMock(returncode=0, stdout="0", stderr=""),  # 007 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 007 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 007
            MagicMock(
                returncode=0,
                stdout="1\t1\t1",
                stderr="",
            ),  # 007 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 007
            MagicMock(returncode=0, stdout="0", stderr=""),  # 008 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t1\t1\t0\t0",
                stderr="",
            ),  # 008 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 008
            MagicMock(
                returncode=0,
                stdout="1\t1\t1\t1\t1",
                stderr="",
            ),  # 008 postflight success
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 008
            MagicMock(returncode=0, stdout="0", stderr=""),  # 009 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 009 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 009
            MagicMock(
                returncode=0,
                stdout="5\t24\t3\t15\t9\t15",
                stderr="",
            ),  # 009 postflight failure: only 15 of 16 checks
        ]

        with patch(
            "database.migrate.MIGRATIONS_DIR",
            Path("database/migrations"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "schema validation failed"
            ):
                self.run_main()

        self.assertEqual(run_mysql.call_count, 36)

        final_call = run_mysql.call_args_list[-1]
        self.assertIn("INFORMATION_SCHEMA.CHECK_CONSTRAINTS", str(final_call))

    @patch("database.migrate.run_mysql")
    def test_does_not_record_010_when_postflight_validation_fails(
        self, run_mysql
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout=(
                    "inventory_migration_test\t"
                    "inventory_test_v043@localhost"
                ),
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),  # History table
            MagicMock(returncode=0, stdout="1", stderr=""),  # 001 recorded
            MagicMock(returncode=0, stdout="0", stderr=""),  # 002 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 002
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 002
            MagicMock(returncode=0, stdout="0", stderr=""),  # 003 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 003
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 003
            MagicMock(returncode=0, stdout="0", stderr=""),  # 004 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 004
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 004
            MagicMock(returncode=0, stdout="0", stderr=""),  # 005 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0\t0\t2",
                stderr="",
            ),  # 005 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 005
            MagicMock(
                returncode=0,
                stdout="1\t2\t2\t1\t1\t0",
                stderr="",
            ),  # 005 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 005
            MagicMock(returncode=0, stdout="0", stderr=""),  # 006 not recorded
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 006
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 006
            MagicMock(returncode=0, stdout="0", stderr=""),  # 007 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 007 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 007
            MagicMock(
                returncode=0,
                stdout="1\t1\t1",
                stderr="",
            ),  # 007 validation
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 007
            MagicMock(returncode=0, stdout="0", stderr=""),  # 008 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t1\t1\t0\t0",
                stderr="",
            ),  # 008 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 008
            MagicMock(
                returncode=0,
                stdout="1\t1\t1\t1\t1",
                stderr="",
            ),  # 008 postflight success
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 008
            MagicMock(returncode=0, stdout="0", stderr=""),  # 009 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0\t0",
                stderr="",
            ),  # 009 postflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 009
            MagicMock(
                returncode=0,
                stdout="5\t23\t3\t15\t9\t16",
                stderr="",
            ),  # 009 postflight success
            MagicMock(returncode=0, stdout="", stderr=""),  # Record 009
            MagicMock(returncode=0, stdout="0", stderr=""),  # 010 not recorded
            MagicMock(
                returncode=0,
                stdout="0\t0",
                stderr="",
            ),  # 010 preflight
            MagicMock(returncode=0, stdout="", stderr=""),  # Apply 010
            MagicMock(
                returncode=0,
                stdout="7\t98\t1\t28\t18\t18",
                stderr="",
            ),  # 010 postflight failure: only 18 of 19 checks
        ]

        with patch(
            "database.migrate.MIGRATIONS_DIR",
            Path("database/migrations"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "schema validation failed"
            ):
                self.run_main()

        self.assertEqual(run_mysql.call_count, 41)

        final_call = run_mysql.call_args_list[-1]
        self.assertIn("INFORMATION_SCHEMA.CHECK_CONSTRAINTS", str(final_call))

    @patch("database.migrate.run_mysql")
    def test_reports_migration_tracking_failure(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),
            MagicMock(returncode=0, stdout="0", stderr=""),
            MagicMock(returncode=0, stdout="", stderr=""),
            MagicMock(
                returncode=1,
                stdout="",
                stderr="tracking insert failed",
            ),
        ]

        with patch("database.migrate.MIGRATIONS_DIR", Path("database/migrations")):
            with self.assertRaisesRegex(
                RuntimeError, "executed but tracking failed"
            ):
                self.run_main()

        self.assertEqual(run_mysql.call_count, 7)

    @patch("database.migrate.run_mysql")
    def test_reports_empty_migrations_directory(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(returncode=0, stdout="", stderr=""),
        ]

        with patch("database.migrate.MIGRATIONS_DIR", Path("missing_migrations")):
            with self.assertRaisesRegex(RuntimeError, "No migration files"):
                self.run_main()

    @patch("database.migrate.run_mysql")
    def test_rejects_migration_without_expected_table_mapping(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            self.successful_schema_inspection(),
            self.clean_supplier_offer_review_history_inspection(),
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            migration_dir = Path(temp_dir)
            (migration_dir / "999_unmapped_migration.sql").write_text(
                "SELECT 1;",
                encoding="utf-8",
            )

            with patch("database.migrate.MIGRATIONS_DIR", migration_dir):
                with self.assertRaises(SystemExit) as error:
                    with patch("sys.stderr"):
                        self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 2)

    @patch("database.migrate.run_mysql")
    def test_rejects_partial_first_migration_before_writes(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                    "units\n"
                ),
                stderr="",
            ),
            MagicMock(returncode=0, stdout="", stderr=""),
        ]

        with patch("database.migrate.MYSQL") as mysql:
            mysql.is_file.return_value = True

            with self.assertRaises(SystemExit) as error:
                with patch("sys.stderr"):
                    self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 2)

    @patch("database.migrate.run_mysql")
    def test_allows_only_exact_recoverable_006_partial_state(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "brands\n"
                    "categories\n"
                    "product_brands\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
            self.clean_supplier_offer_review_history_inspection(),
            MagicMock(
                returncode=0,
              stdout="version\tvarchar\t255\tNO\tPRI\t\n",
                stderr="",
            ),
        ]

        with patch("sys.stderr") as stderr:
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 4)
        self.assertIn("applied_at", str(stderr.write.call_args_list))

    @patch("database.migrate.run_mysql")
    def test_rejects_nonrecoverable_partial_006_state_before_history_inspection(
        self, run_mysql
    ):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "brands\n"
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
        ]

        with patch("sys.stderr") as stderr:
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 2)
        self.assertIn(
            "Partial migration state detected for",
            str(stderr.write.call_args_list),
        )

    @patch("database.migrate.run_mysql")
    def test_rejects_recorded_migration_with_missing_tables(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout="001_create_base_procurement_tables.sql\n",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\tvarchar\t255\tNO\tPRI\t\n"
                    "applied_at\ttimestamp\tNULL\tNO\tCURRENT_TIMESTAMP\n"
                ),
                stderr="",
            ),
        ]

        with patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 3)

    @patch("database.migrate.run_mysql")
    def test_rejects_migration_tables_without_history(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "package_forms\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "suppliers\n"
                    "unit_conversions\n"
                    "units\n"
                ),
                stderr="",
            ),
            self.clean_supplier_offer_review_history_inspection(),
        ]

        with patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 3)

    @patch("database.migrate.run_mysql")
    def test_rejects_unknown_recorded_migration(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout="999_unknown_migration.sql\n",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\tvarchar\t255\tNO\tPRI\t\n"
                    "applied_at\ttimestamp\tNULL\tNO\tCURRENT_TIMESTAMP\n"
                ),
                stderr="",
            ),
        ]

        with patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 3)

    @patch("database.migrate.run_mysql")
    def test_rejects_history_version_without_primary_key(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\tvarchar\t255\tNO\t\t\n"
                    "applied_at\ttimestamp\tNULL\tNO\tCURRENT_TIMESTAMP\n"
                ),
                stderr="",
            ),
        ]

        with patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 3)

    @patch("database.migrate.run_mysql")
    def test_rejects_history_version_with_wrong_type(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\ttext\tNULL\tNO\tPRI\t\n"
                    "applied_at\ttimestamp\tNULL\tNO\tCURRENT_TIMESTAMP\n"
                ),
                stderr="",
            ),
        ]

        with patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 3)

    @patch("database.migrate.run_mysql")
    def test_rejects_history_applied_at_without_default(self, run_mysql):
        run_mysql.side_effect = [
            MagicMock(
                returncode=0,
                stdout="inventory_migration_test\tinventory_test_v043@localhost",
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "categories\n"
                    "products\n"
                    "purchase_items\n"
                    "purchases\n"
                    "sale_items\n"
                    "sales\n"
                    "schema_migrations\n"
                    "suppliers\n"
                ),
                stderr="",
            ),
            MagicMock(
                returncode=0,
                stdout=(
                    "version\tvarchar\t255\tNO\tPRI\t\n"
                    "applied_at\ttimestamp\tNULL\tNO\t\t\n"
                ),
                stderr="",
            ),
        ]

        with patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                self.run_main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(run_mysql.call_count, 3)

    @patch("database.migrate.subprocess.run")
    def test_does_not_write_credentials_when_acl_fails(self, subprocess_run):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):

                subprocess_run.side_effect = [
                    MagicMock(returncode=0, stdout="TEST\\user\n", stderr=""),
                    MagicMock(
                        returncode=1,
                        stdout="",
                        stderr="Access is denied",
                    ),
                ]

                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    with self.assertRaisesRegex(RuntimeError, "permissions"):
                        migrate.run_mysql(
                            "inventory_migration_test", sql="SELECT 1"
                        )

                self.assertEqual(
                    list(Path(directory).iterdir()), []
                )
                self.assertEqual(subprocess_run.call_count, 2)

    @patch("database.migrate.subprocess.run")
    def test_executes_sql_and_cleans_up_credentials_file(self, subprocess_run):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):

                subprocess_run.side_effect = [
                    MagicMock(returncode=0, stdout="TEST\\user\n", stderr=""),
                    MagicMock(returncode=0, stdout="", stderr=""),
                    MagicMock(returncode=0, stdout="1\n", stderr=""),
                ]

                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    result = migrate.run_mysql(
                        "inventory_migration_test", sql="SELECT 1"
                    )

                self.assertEqual(result.returncode, 0)
                self.assertEqual(subprocess_run.call_count, 3)

                mysql_call = subprocess_run.call_args
                mysql_command = mysql_call.args[0]

                self.assertIn("--database", mysql_command)
                self.assertIn("inventory_migration_test", mysql_command)
                self.assertNotIn("--execute", mysql_command)
                self.assertEqual(mysql_call.kwargs["input"], "SELECT 1")
                self.assertEqual(list(Path(directory).iterdir()), [])

    @patch("database.migrate.subprocess.run")
    def test_cleans_up_credentials_file_when_mysql_fails(self, subprocess_run):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            with patch("database.migrate.tempfile.tempdir", directory):

                subprocess_run.side_effect = [
                    MagicMock(returncode=0, stdout="TEST\\user\n", stderr=""),
                    MagicMock(returncode=0, stdout="", stderr=""),
                    MagicMock(
                        returncode=1,
                        stdout="",
                        stderr="simulated MySQL failure",
                    ),
                ]

                with patch.dict(
                    os.environ,
                    {
                        "INVENTORY_TEST_DB_USER": "inventory_test_v043",
                        "INVENTORY_TEST_DB_PASSWORD": "unit-test-secret",
                        "INVENTORY_TEST_DB_HOST": "localhost",
                        "INVENTORY_TEST_DB_PORT": "",
                    },
                ):
                    result = migrate.run_mysql(
                        "inventory_migration_test", sql="SELECT 1"
                    )

                self.assertEqual(result.returncode, 1)
                self.assertEqual(list(Path(directory).iterdir()), [])


class TestRunMysqlDatabaseGuard(unittest.TestCase):
    @patch("database.migrate.subprocess.run")
    @patch("database.migrate.tempfile.NamedTemporaryFile")
    def test_rejects_original_database_before_side_effects(
        self, temporary_file, subprocess_run
    ):
        with self.assertRaisesRegex(ValueError, "isolated"):
            migrate.run_mysql("inventory_db", sql="SELECT 1")

        temporary_file.assert_not_called()
        subprocess_run.assert_not_called()

    @patch("database.migrate.subprocess.run")
    @patch("database.migrate.tempfile.NamedTemporaryFile")
    def test_rejects_invalid_database_name_before_side_effects(
        self, temporary_file, subprocess_run
    ):
        with self.assertRaisesRegex(ValueError, "isolated"):
            migrate.run_mysql("unsafe-db", sql="SELECT 1")

        temporary_file.assert_not_called()
        subprocess_run.assert_not_called()

    def test_preflight_rejects_invalid_conversion_rows(self):
        with patch(
            "database.migrate.run_mysql",
            return_value=MagicMock(
                returncode=0,
                stdout="1\t0\t0\t0\t2",
                stderr="",
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "found 1 invalid"
            ):
                migrate.check_unit_conversion_preflight(
                    "inventory_migration_test"
                )

    def test_preflight_rejects_existing_dimension_columns(self):
        with patch(
            "database.migrate.run_mysql",
            return_value=MagicMock(
                returncode=0,
                stdout="0\t1\t0\t0\t2",
                stderr="",
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "schema objects already exist"
            ):
                migrate.check_unit_conversion_preflight(
                    "inventory_migration_test"
                )

    def test_preflight_accepts_both_expected_legacy_foreign_keys(self):
        with patch(
            "database.migrate.run_mysql",
            return_value=MagicMock(
                returncode=0,
                stdout="0\t0\t0\t0\t2",
                stderr="",
            ),
        ):
            migrate.check_unit_conversion_preflight(
                "inventory_migration_test"
            )

    def test_preflight_rejects_missing_or_unexpected_legacy_foreign_keys(self):
        for legacy_foreign_key_count in (0, 1, 3):
            with self.subTest(count=legacy_foreign_key_count):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=f"0\t0\t0\t0\t{legacy_foreign_key_count}",
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "legacy foreign-key state is unexpected"
                    ):
                        migrate.check_unit_conversion_preflight(
                            "inventory_migration_test"
                        )

    def test_postflight_rejects_invalid_schema(self):
        with patch(
            "database.migrate.run_mysql",
            return_value=MagicMock(
                returncode=0,
                stdout="0\t2\t2\t1\t1\t0",
                stderr="",
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "schema validation failed"
            ):
                migrate.validate_unit_conversion_migration(
                    "inventory_migration_test"
                )


class TestPurchaseCommercialSnapshotMigration(unittest.TestCase):
    @patch("database.migrate.run_mysql")
    def test_preflight_accepts_clean_schema(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="0\t0\t0",
            stderr="",
        )

        migrate.check_purchase_commercial_snapshot_preflight(
            "inventory_migration_test"
        )

        run_mysql.assert_called_once()

    def test_preflight_rejects_existing_schema_objects(self):
        invalid_results = (
            "1\t0\t0",
            "0\t1\t0",
            "0\t0\t1",
            "1\t1\t1",
        )

        for output in invalid_results:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "schema objects already exist",
                    ):
                        migrate.check_purchase_commercial_snapshot_preflight(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_preflight_rejects_inspection_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="inspection failed",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "preflight inspection failed",
        ):
            migrate.check_purchase_commercial_snapshot_preflight(
                "inventory_migration_test"
            )

    def test_preflight_rejects_unexpected_result_shape(self):
        invalid_outputs = ("", "0\t0", "0\t0\t0\t0")

        for output in invalid_outputs:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "unexpected result",
                    ):
                        migrate.check_purchase_commercial_snapshot_preflight(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_preflight_rejects_non_integer_counts(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="invalid\t0\t0",
            stderr="",
        )

        with self.assertRaisesRegex(
            RuntimeError, "preflight returned invalid counts"
        ):
            migrate.check_purchase_commercial_snapshot_preflight(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_postflight_queries_required_schema_metadata(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="5\t23\t3\t15\t9\t16",
            stderr="",
        )

        migrate.validate_purchase_commercial_snapshot_migration(
            "inventory_migration_test"
        )

        sql = run_mysql.call_args.args[1]

        self.assertIn("INFORMATION_SCHEMA.TABLES", sql)
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", sql)
        self.assertIn("GENERATION_EXPRESSION", sql)
        self.assertRegex(
            sql,
            re.compile(
                r"LOWER\(REPLACE\(REPLACE\(REPLACE\(REPLACE\(\s*"
                r"actual\.GENERATION_EXPRESSION,\s*' ', ''\),\s*'`', ''\),\s*"
                r"'\(', ''\),\s*'\)', ''\)\)\s*=\s*"
                r"LOWER\(REPLACE\(REPLACE\(REPLACE\(REPLACE\(\s*"
                r"expected\.expression,\s*' ', ''\),\s*'`', ''\),\s*"
                r"'\(', ''\),\s*'\)', ''\)\)",
                re.IGNORECASE,
            ),
        )
        self.assertIn("INFORMATION_SCHEMA.KEY_COLUMN_USAGE", sql)
        self.assertIn("INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS", sql)
        self.assertIn("INFORMATION_SCHEMA.CHECK_CONSTRAINTS", sql)
        self.assertIn("CHECK_CLAUSE", sql)
        self.assertIn(
            "((sequence_numberisnull)and(ordering_sourceisnull))"
            "or((sequence_numberisnotnull)and(ordering_source=''CAPTURE''))",
            sql,
        )
        self.assertIn(
            "((component_level=''HEADER'')and(purchase_item_idisnull))"
            "or((component_level=''LINE'')and(purchase_item_idisnotnull))",
            sql,
        )
        self.assertIn(
            "((calculation_method=''FIXED'')and(rate_snapshotisnull))"
            "or((calculation_method=''PERCENTAGE'')and(rate_snapshotisnotnull))",
            sql,
        )
        self.assertIn(
            "(taxable_basisisnull)or(taxable_basis>=0)",
            sql,
        )
        self.assertIn(
            "(allocation_basis_amountisnull)or(allocation_basis_amount>=0)",
            sql,
        )
        self.assertIn("LOWER(actual.COLUMN_TYPE) = expected.column_type", sql)


class TestPurchaseReceiptSnapshotMigration(unittest.TestCase):
    @patch("database.migrate.run_mysql")
    def test_preflight_accepts_clean_schema(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="0\t0",
            stderr="",
        )

        migrate.check_purchase_receipt_snapshot_preflight(
            "inventory_migration_test"
        )

        run_mysql.assert_called_once()

    def test_preflight_rejects_existing_schema_objects(self):
        invalid_results = (
            "1\t0",
            "0\t1",
            "1\t1",
        )

        for output in invalid_results:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "schema objects already exist",
                    ):
                        migrate.check_purchase_receipt_snapshot_preflight(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_preflight_rejects_inspection_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="inspection failed",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "preflight inspection failed",
        ):
            migrate.check_purchase_receipt_snapshot_preflight(
                "inventory_migration_test"
            )

    def test_preflight_rejects_unexpected_result_shape(self):
        invalid_outputs = ("", "0", "0\t0\t0")

        for output in invalid_outputs:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "unexpected result",
                    ):
                        migrate.check_purchase_receipt_snapshot_preflight(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_preflight_rejects_non_integer_counts(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="invalid\t0",
            stderr="",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "preflight returned invalid counts",
        ):
            migrate.check_purchase_receipt_snapshot_preflight(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_postflight_queries_required_schema_metadata(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="7\t98\t1\t28\t18\t19",
            stderr="",
        )

        migrate.validate_purchase_receipt_snapshot_migration(
            "inventory_migration_test"
        )

        sql = run_mysql.call_args.args[1]

        self.assertIn("INFORMATION_SCHEMA.TABLES", sql)
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", sql)
        self.assertIn("GENERATION_EXPRESSION", sql)
        self.assertIn(
            "actual.COLUMN_NAME = 'discrepancy_scope_id'",
            sql,
        )
        self.assertIn(
            "AND actual.IS_NULLABLE = 'NO'",
            sql,
        )
        self.assertIn(
            "AND actual.EXTRA = 'STORED GENERATED'",
            sql,
        )
        self.assertIn("INFORMATION_SCHEMA.STATISTICS", sql)
        self.assertIn("INFORMATION_SCHEMA.KEY_COLUMN_USAGE", sql)
        self.assertIn(
            "'fk_purchase_conversion_chain_supersession',4,1,"
            "'supersedes_conversion_chain_id','purchase_item_conversion_chains','id'",
            sql,
        )
        self.assertIn(
            "'fk_purchase_conversion_chain_supersession',4,2,"
            "'purchase_item_id','purchase_item_conversion_chains','purchase_item_id'",
            sql,
        )
        self.assertIn(
            "'fk_purchase_conversion_chain_supersession',4,3,"
            "'receipt_snapshot_id','purchase_item_conversion_chains','receipt_snapshot_id'",
            sql,
        )
        self.assertIn(
            "'fk_purchase_conversion_chain_supersession',4,4,"
            "'conversion_chain_sequence','purchase_item_conversion_chains','conversion_chain_sequence'",
            sql,
        )
        self.assertIn("INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS", sql)
        self.assertIn("INFORMATION_SCHEMA.CHECK_CONSTRAINTS", sql)
        self.assertIn("CHECK_CLAUSE", sql)
        self.assertIn("COUNT(DISTINCT CONCAT(", sql)
        self.assertIn(") = 28", sql)
        self.assertIn(
            "LOWER(REPLACE(REPLACE(",
            sql,
        )

    @patch("database.migrate.run_mysql")
    def test_postflight_rejects_incorrect_schema_counts(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="7\t98\t1\t27\t18\t19",
            stderr="",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "schema validation failed",
        ):
            migrate.validate_purchase_receipt_snapshot_migration(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_postflight_rejects_inspection_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="validation inspection failed",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "post-migration validation failed",
        ):
            migrate.validate_purchase_receipt_snapshot_migration(
                "inventory_migration_test"
            )


class TestPurchaseOfferTermsSnapshotMigration(unittest.TestCase):
    @patch("database.migrate.run_mysql")
    def test_postflight_validates_nullable_unsigned_version_and_check(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t1\n",
            stderr="",
        )

        migrate.validate_purchase_offer_terms_snapshot_migration(
            "inventory_migration_test"
        )

        sql = run_mysql.call_args.args[1]
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", sql)
        self.assertIn("offer_terms_version_snapshot", sql)
        self.assertIn("int unsigned", sql)
        self.assertIn("IS_NULLABLE = 'YES'", sql)
        self.assertIn("INFORMATION_SCHEMA.TABLE_CONSTRAINTS", sql)
        self.assertIn("chk_purchase_offer_snapshot_terms_version", sql)

    @patch("database.migrate.run_mysql")
    def test_postflight_rejects_incomplete_schema(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t0\n",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "schema validation failed"):
            migrate.validate_purchase_offer_terms_snapshot_migration(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_postflight_rejects_inspection_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="inspection failed",
        )

        with self.assertRaisesRegex(RuntimeError, "post-migration validation failed"):
            migrate.validate_purchase_offer_terms_snapshot_migration(
                "inventory_migration_test"
            )


class TestProductInventoryUnitMigration(unittest.TestCase):
    @patch("database.migrate.run_mysql")
    def test_preflight_accepts_exact_legacy_products_schema(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="0\t1\t1\t0\t0",
            stderr="",
        )

        migrate.check_product_inventory_unit_preflight(
            "inventory_migration_test"
        )

        run_mysql.assert_called_once()

    def test_preflight_rejects_each_unexpected_schema_condition(self):
        invalid_results = (
            "1\t1\t1\t0\t0",
            "0\t0\t1\t0\t0",
            "0\t1\t0\t0\t0",
            "0\t1\t1\t1\t0",
            "0\t1\t1\t0\t1",
        )

        for output in invalid_results:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "unexpected or partial products schema"
                    ):
                        migrate.check_product_inventory_unit_preflight(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_preflight_rejects_mysql_command_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="simulated MySQL failure",
        )

        with self.assertRaisesRegex(
            RuntimeError, "preflight inspection failed"
        ):
            migrate.check_product_inventory_unit_preflight(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_preflight_rejects_unexpected_result_length(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="0\t1\t1\t0",
            stderr="",
        )

        with self.assertRaisesRegex(
            RuntimeError, "unexpected result"
        ):
            migrate.check_product_inventory_unit_preflight(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_postflight_accepts_complete_product_inventory_unit_schema(
        self, run_mysql
    ):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t1\t1\t1\t1",
            stderr="",
        )

        migrate.validate_product_inventory_unit_migration(
            "inventory_migration_test"
        )

    def test_postflight_rejects_each_invalid_schema_condition(self):
        invalid_results = (
            "0\t1\t1\t1\t1",
            "1\t0\t1\t1\t1",
            "1\t1\t0\t1\t1",
            "1\t1\t1\t0\t1",
            "1\t1\t1\t1\t0",
        )

        for output in invalid_results:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "schema validation failed"
                    ):
                        migrate.validate_product_inventory_unit_migration(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_postflight_rejects_mysql_command_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="simulated MySQL failure",
        )

        with self.assertRaisesRegex(
            RuntimeError, "post-migration validation failed"
        ):
            migrate.validate_product_inventory_unit_migration(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_postflight_rejects_unexpected_result_length(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t1\t1\t1",
            stderr="",
        )

        with self.assertRaisesRegex(
            RuntimeError, "unexpected result"
        ):
            migrate.validate_product_inventory_unit_migration(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_migration_011_schema_accepts_valid_result(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t1\t12\t1\t1\t1\t3\t3\t0",
            stderr="",
        )

        migrate.validate_supplier_offer_review_history_schema(
            "inventory_migration_test"
        )

        run_mysql.assert_called_once()
        sql = run_mysql.call_args.args[1]
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", sql)
        self.assertIn("INFORMATION_SCHEMA.CHECK_CONSTRAINTS", sql)
        self.assertIn("INFORMATION_SCHEMA.TRIGGERS", sql)

    def test_migration_011_schema_rejects_invalid_counts(self):
        invalid_results = (
            "0\t1\t12\t1\t1\t1\t3\t3\t0",
            "1\t0\t12\t1\t1\t1\t3\t3\t0",
            "1\t1\t11\t1\t1\t1\t3\t3\t0",
            "1\t1\t12\t0\t1\t1\t3\t3\t0",
            "1\t1\t12\t1\t0\t1\t3\t3\t0",
            "1\t1\t12\t1\t1\t0\t3\t3\t0",
            "1\t1\t12\t1\t1\t1\t2\t3\t0",
            "1\t1\t12\t1\t1\t1\t3\t2\t0",
            "1\t1\t12\t1\t1\t1\t3\t3\t1",
        )

        for output in invalid_results:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "schema validation failed",
                    ):
                        migrate.validate_supplier_offer_review_history_schema(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_migration_011_schema_rejects_mysql_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="simulated MySQL failure",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "schema validation failed",
        ):
            migrate.validate_supplier_offer_review_history_schema(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_migration_011_schema_rejects_unexpected_result(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t1\t12",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "unexpected result"):
            migrate.validate_supplier_offer_review_history_schema(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_migration_011_schema_rejects_non_integer_counts(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="1\t1\tinvalid\t1\t1\t1\t3\t3\t0",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "invalid counts"):
            migrate.validate_supplier_offer_review_history_schema(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_migration_011_backfill_accepts_valid_result(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="0\t0",
            stderr="",
        )

        migrate.validate_supplier_offer_review_history_backfill(
            "inventory_migration_test"
        )

        run_mysql.assert_called_once()
        sql = run_mysql.call_args.args[1]
        self.assertIn("supplier_offer_reviews", sql)
        self.assertIn("supplier_offer_review_history", sql)

    def test_migration_011_backfill_rejects_invalid_counts(self):
        for output in ("1\t0", "0\t1", "1\t1"):
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "legacy review backfill is incomplete",
                    ):
                        migrate.validate_supplier_offer_review_history_backfill(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_migration_011_backfill_rejects_mysql_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="simulated MySQL failure",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "backfill validation failed",
        ):
            migrate.validate_supplier_offer_review_history_backfill(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_migration_011_backfill_rejects_unexpected_result(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="0",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "unexpected result"):
            migrate.validate_supplier_offer_review_history_backfill(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_migration_011_backfill_rejects_non_integer_counts(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="invalid\t0",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "invalid counts"):
            migrate.validate_supplier_offer_review_history_backfill(
                "inventory_migration_test"
            )


class TestSupplierOfferReviewHistorySourcePreflight(unittest.TestCase):
    @patch("database.migrate.run_mysql")
    def test_accepts_valid_legacy_source_schema(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="2\t9\t10\t7\t3\t4\t3\t0",
            stderr="",
        )

        migrate.validate_supplier_offer_review_history_source_schema(
            "inventory_migration_test"
        )

        run_mysql.assert_called_once()
        sql = run_mysql.call_args.args[1]

        for expected in (
            "supplier_offers",
            "supplier_offer_reviews",
            "INFORMATION_SCHEMA.COLUMNS",
            "INFORMATION_SCHEMA.TABLE_CONSTRAINTS",
            "INFORMATION_SCHEMA.KEY_COLUMN_USAGE",
            "INFORMATION_SCHEMA.CHECK_CONSTRAINTS",
            "LEFT JOIN",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, sql)

    def test_rejects_invalid_source_schema_counts(self):
        invalid_outputs = (
            "1\t9\t10\t7\t3\t4\t3\t0",
            "2\t8\t10\t7\t3\t4\t3\t0",
            "2\t9\t9\t7\t3\t4\t3\t0",
            "2\t9\t10\t6\t3\t4\t3\t0",
            "2\t9\t10\t7\t2\t4\t3\t0",
            "2\t9\t10\t7\t3\t3\t3\t0",
            "2\t9\t10\t7\t3\t4\t2\t0",
            "2\t9\t10\t7\t3\t4\t3\t1",
        )

        for output in invalid_outputs:
            with self.subTest(output=output):
                with patch(
                    "database.migrate.run_mysql",
                    return_value=MagicMock(
                        returncode=0,
                        stdout=output,
                        stderr="",
                    ),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "source schema or data is invalid",
                    ):
                        migrate.validate_supplier_offer_review_history_source_schema(
                            "inventory_migration_test"
                        )

    @patch("database.migrate.run_mysql")
    def test_rejects_mysql_failure(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="simulated SQL failure",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "source-schema preflight failed",
        ):
            migrate.validate_supplier_offer_review_history_source_schema(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_rejects_unexpected_result(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="2\t9\t10",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "unexpected result"):
            migrate.validate_supplier_offer_review_history_source_schema(
                "inventory_migration_test"
            )

    @patch("database.migrate.run_mysql")
    def test_rejects_non_integer_counts(self, run_mysql):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="2\t9\tinvalid\t7\t3\t4\t3\t0",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "invalid counts"):
            migrate.validate_supplier_offer_review_history_source_schema(
                "inventory_migration_test"
            )

    @patch(
        "database.migrate.validate_supplier_offer_review_history_source_schema"
    )
    @patch(
        "database.migrate.inspect_supplier_offer_review_history_state",
        return_value=False,
    )
    def test_preflight_validates_source_after_clean_artifact_check(
        self,
        inspect_state,
        validate_source,
    ):
        migrate.check_supplier_offer_review_history_preflight(
            "inventory_migration_test"
        )

        inspect_state.assert_called_once_with("inventory_migration_test")
        validate_source.assert_called_once_with("inventory_migration_test")

    @patch(
        "database.migrate.validate_supplier_offer_review_history_source_schema"
    )
    @patch(
        "database.migrate.inspect_supplier_offer_review_history_state",
        return_value=True,
    )
    def test_preflight_rejects_existing_migration_artifacts(
        self,
        inspect_state,
        validate_source,
    ):
        with self.assertRaisesRegex(RuntimeError, "artifacts already exist"):
            migrate.check_supplier_offer_review_history_preflight(
                "inventory_migration_test"
            )

        validate_source.assert_not_called()


class TestSupplierOfferReviewHistoryRecovery(unittest.TestCase):
    @patch("database.migrate.run_mysql")
    @patch(
        "database.migrate.validate_supplier_offer_review_history_backfill"
    )
    @patch(
        "database.migrate.validate_supplier_offer_review_history_schema"
    )
    def test_recovery_validates_and_records_migration(
        self,
        validate_schema,
        validate_backfill,
        run_mysql,
    ):
        run_mysql.return_value = MagicMock(
            returncode=0,
            stdout="",
            stderr="",
        )

        migrate.recover_supplier_offer_review_history_migration(
            "inventory_migration_test",
            "011_supplier_offer_review_history.sql",
        )

        validate_schema.assert_called_once_with(
            "inventory_migration_test"
        )
        validate_backfill.assert_called_once_with(
            "inventory_migration_test"
        )
        run_mysql.assert_called_once()

        sql = run_mysql.call_args.args[1]
        self.assertIn("INSERT INTO schema_migrations", sql)
        self.assertIn("011_supplier_offer_review_history.sql", sql)

    @patch("database.migrate.run_mysql")
    @patch(
        "database.migrate.validate_supplier_offer_review_history_backfill"
    )
    @patch(
        "database.migrate.validate_supplier_offer_review_history_schema",
        side_effect=RuntimeError("schema validation failed"),
    )
    def test_recovery_stops_when_schema_validation_fails(
        self,
        validate_schema,
        validate_backfill,
        run_mysql,
    ):
        with self.assertRaisesRegex(RuntimeError, "schema validation failed"):
            migrate.recover_supplier_offer_review_history_migration(
                "inventory_migration_test",
                "011_supplier_offer_review_history.sql",
            )

        validate_schema.assert_called_once_with(
            "inventory_migration_test"
        )
        validate_backfill.assert_not_called()
        run_mysql.assert_not_called()

    @patch("database.migrate.run_mysql")
    @patch(
        "database.migrate.validate_supplier_offer_review_history_backfill",
        side_effect=RuntimeError("backfill validation failed"),
    )
    @patch(
        "database.migrate.validate_supplier_offer_review_history_schema"
    )
    def test_recovery_stops_when_backfill_validation_fails(
        self,
        validate_schema,
        validate_backfill,
        run_mysql,
    ):
        with self.assertRaisesRegex(RuntimeError, "backfill validation failed"):
            migrate.recover_supplier_offer_review_history_migration(
                "inventory_migration_test",
                "011_supplier_offer_review_history.sql",
            )

        validate_schema.assert_called_once_with(
            "inventory_migration_test"
        )
        validate_backfill.assert_called_once_with(
            "inventory_migration_test"
        )
        run_mysql.assert_not_called()

    @patch("database.migrate.run_mysql")
    @patch(
        "database.migrate.validate_supplier_offer_review_history_backfill"
    )
    @patch(
        "database.migrate.validate_supplier_offer_review_history_schema"
    )
    def test_recovery_reports_tracking_insert_failure(
        self,
        validate_schema,
        validate_backfill,
        run_mysql,
    ):
        run_mysql.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="tracking insert failed",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "migration tracking failed",
        ):
            migrate.recover_supplier_offer_review_history_migration(
                "inventory_migration_test",
                "011_supplier_offer_review_history.sql",
            )

        validate_schema.assert_called_once_with(
            "inventory_migration_test"
        )
        validate_backfill.assert_called_once_with(
            "inventory_migration_test"
        )
        run_mysql.assert_called_once()


if __name__ == "__main__":
    unittest.main()
