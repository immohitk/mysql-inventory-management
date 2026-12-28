
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from app.services.package_content_service import PackageContentService


class TestPackageContentService(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = PackageContentService(self.db)

    # ---------------------------------------------------------
    # ID validation
    # ---------------------------------------------------------

    def test_validate_id_accepts_positive_integer(self):
        self.assertEqual(
            self.service._validate_id(5, "Content ID"),
            5,
        )

    def test_validate_id_rejects_invalid_values(self):
        for value in (0, -1, True, False, "1", 1.5, None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service._validate_id(value, "Content ID")

    # ---------------------------------------------------------
    # Quantity validation
    # ---------------------------------------------------------

    def test_quantity_accepts_valid_boundaries(self):
        self.assertEqual(
            self.service._validate_quantity(Decimal("0.0001")),
            Decimal("0.0001"),
        )
        self.assertEqual(
            self.service._validate_quantity(Decimal("9999999999.9999")),
            Decimal("9999999999.9999"),
        )

    def test_quantity_rejects_invalid_values(self):
        invalid_values = (
            0,
            -1,
            True,
            False,
            None,
            "invalid",
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
            Decimal("1.12345"),
            Decimal("10000000000"),
        )

        for value in invalid_values:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.service._validate_quantity(value)

    # ---------------------------------------------------------
    # Parent-content cycle detection
    # ---------------------------------------------------------

    def test_parent_graph_accepts_valid_hierarchy(self):
        contents = [
            (1, 10, None, None),
            (2, 10, 1, None),
            (3, 10, 2, None),
        ]

        self.service._assert_parent_graph_acyclic(contents)

    def test_parent_graph_rejects_direct_cycle(self):
        contents = [
            (1, 10, 1, None),
        ]

        with self.assertRaisesRegex(ValueError, "Parent-content cycle"):
            self.service._assert_parent_graph_acyclic(contents)

    def test_parent_graph_rejects_indirect_cycle(self):
        contents = [
            (1, 10, 2, None),
            (2, 10, 3, None),
            (3, 10, 1, None),
        ]

        with self.assertRaisesRegex(ValueError, "Parent-content cycle"):
            self.service._assert_parent_graph_acyclic(contents)

    def test_parent_graph_accepts_independent_roots(self):
        contents = [
            (1, 10, None, None),
            (2, 10, None, None),
            (3, 20, None, None),
        ]

        self.service._assert_parent_graph_acyclic(contents)

    # ---------------------------------------------------------
    # Nested package cycle detection
    # ---------------------------------------------------------

    def test_nested_graph_accepts_valid_chain(self):
        contents = [
            (1, 10, None, 20),
            (2, 20, None, 30),
        ]

        self.service._assert_nested_graph_acyclic(contents)

    def test_nested_graph_rejects_direct_cycle(self):
        contents = [
            (1, 10, None, 10),
        ]

        with self.assertRaisesRegex(
            ValueError,
            "Nested package specification cycle",
        ):
            self.service._assert_nested_graph_acyclic(contents)

    def test_nested_graph_rejects_indirect_cycle(self):
        contents = [
            (1, 10, None, 20),
            (2, 20, None, 30),
            (3, 30, None, 10),
        ]

        with self.assertRaisesRegex(
            ValueError,
            "Nested package specification cycle",
        ):
            self.service._assert_nested_graph_acyclic(contents)

    def test_nested_graph_rejects_cycle_from_proposed_edge(self):
        contents = [
            (1, 10, None, 20),
            (2, 20, None, 30),
        ]

        with self.assertRaisesRegex(
            ValueError,
            "Nested package specification cycle",
        ):
            self.service._assert_nested_graph_acyclic(
                contents,
                extra_edge=(30, 10),
            )

    def test_nested_graph_accepts_separate_graphs(self):
        contents = [
            (1, 10, None, 20),
            (2, 30, None, 40),
        ]

        self.service._assert_nested_graph_acyclic(contents)

    # ---------------------------------------------------------
    # Nested package reference validation
    # ---------------------------------------------------------

    def test_nested_content_requires_count_unit(self):
        self.service._require_package_specification = MagicMock()
        self.service._require_unit = MagicMock(return_value="MASS")

        with self.assertRaisesRegex(ValueError, "COUNT"):
            self.service._validate_content_references(
                specification_id=10,
                unit_id=2,
                parent_content_id=None,
                package_form_id=None,
                nested_package_specification_id=20,
            )

    def test_nested_content_accepts_count_unit(self):
        self.service._require_package_specification = MagicMock()
        self.service._require_unit = MagicMock(return_value="COUNT")

        self.service._validate_content_references(
            specification_id=10,
            unit_id=2,
            parent_content_id=None,
            package_form_id=None,
            nested_package_specification_id=20,
        )

        self.assertEqual(
            self.service._require_package_specification.call_count,
            2,
        )

    def test_content_rejects_conflicting_package_references(self):
        with self.assertRaisesRegex(ValueError, "both a package form"):
            self.service._validate_content_references(
                specification_id=10,
                unit_id=2,
                parent_content_id=None,
                package_form_id=3,
                nested_package_specification_id=20,
            )

        self.db.execute.assert_not_called()

    # ---------------------------------------------------------
    # Advisory lock and transaction handling
    # ---------------------------------------------------------

    @staticmethod
    def _lock_cursor(value):
        cursor = MagicMock()
        cursor.fetchone.return_value = (value,)
        return cursor

    def test_lock_name_is_database_specific_and_within_limit(self):
        self.db.execute.return_value.fetchone.return_value = ("test_database",)

        lock_name = self.service._get_lock_name()

        self.assertTrue(lock_name.startswith("pkg:"))
        self.assertLessEqual(len(lock_name), 64)

    def test_locked_write_commits_and_releases_lock(self):
        self.db.execute.side_effect = [
            self._lock_cursor("test_database"),
            self._lock_cursor(1),
            self._lock_cursor(1),
        ]

        result = self.service._run_locked_write(lambda: 42)

        self.assertEqual(result, 42)
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()
        self.assertEqual(self.db.execute.call_count, 3)

        release_sql = self.db.execute.call_args_list[2].args[0]
        self.assertIn("RELEASE_LOCK", release_sql)

    def test_locked_write_rolls_back_and_releases_after_failure(self):
        self.db.execute.side_effect = [
            self._lock_cursor("test_database"),
            self._lock_cursor(1),
            self._lock_cursor(1),
        ]

        def failing_operation():
            raise ValueError("write failed")

        with self.assertRaisesRegex(ValueError, "write failed"):
            self.service._run_locked_write(failing_operation)

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.assertEqual(self.db.execute.call_count, 3)

        release_sql = self.db.execute.call_args_list[2].args[0]
        self.assertIn("RELEASE_LOCK", release_sql)

    def test_lock_acquisition_failure_does_not_run_operation(self):
        self.db.execute.side_effect = [
            self._lock_cursor("test_database"),
            self._lock_cursor(0),
        ]

        operation = MagicMock()

        with self.assertRaisesRegex(RuntimeError, "Could not acquire"):
            self.service._run_locked_write(operation)

        operation.assert_not_called()
        self.db.commit.assert_not_called()
        self.db.rollback.assert_not_called()
        self.assertEqual(self.db.execute.call_count, 2)

    def test_lock_release_failure_after_commit_is_reported(self):
        self.db.execute.side_effect = [
            self._lock_cursor("test_database"),
            self._lock_cursor(1),
            self._lock_cursor(None),
        ]

        with self.assertRaisesRegex(RuntimeError, "Failed to release"):
            self.service._run_locked_write(lambda: 7)

        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

    # ---------------------------------------------------------
    # Cursor cleanup and connection ownership
    # ---------------------------------------------------------

    def test_fetchall_closes_cursor(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [(1,), (2,)]
        self.db.execute.return_value = cursor

        result = self.service._fetchall("SELECT id FROM example")

        self.assertEqual(result, [(1,), (2,)])
        cursor.close.assert_called_once()

    def test_fetchone_closes_cursor(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)
        self.db.execute.return_value = cursor

        result = self.service._fetchone("SELECT id FROM example")

        self.assertEqual(result, (1,))
        cursor.close.assert_called_once()

    def test_injected_connection_is_not_owned(self):
        self.service.close()
        self.db.close.assert_not_called()



    # ---------------------------------------------------------
    # Public CRUD operations
    # ---------------------------------------------------------

    @staticmethod
    def _crud_cursor(
        fetchone=None,
        fetchall=None,
        lastrowid=0,
        rowcount=1,
    ):
        cursor = MagicMock()
        cursor.fetchone.return_value = fetchone
        cursor.fetchall.return_value = fetchall or []
        cursor.lastrowid = lastrowid
        cursor.rowcount = rowcount
        return cursor

    def _configure_add_content_database(
        self,
        graph=None,
        nested_specification_exists=True,
        insert_error=None,
    ):
        def execute(query, params=()):
            normalized = " ".join(query.split()).upper()

            if "SELECT DATABASE()" in normalized:
                return self._crud_cursor(fetchone=("test_database",))

            if "GET_LOCK(" in normalized:
                return self._crud_cursor(fetchone=(1,))

            if "RELEASE_LOCK(" in normalized:
                return self._crud_cursor(fetchone=(1,))

            if "SELECT ID FROM PACKAGE_SPECIFICATIONS" in normalized:
                if (
                    not nested_specification_exists
                    and params == (20,)
                ):
                    return self._crud_cursor(fetchone=None)
                return self._crud_cursor(fetchone=(params[0],))

            if "SELECT UNIT_TYPE FROM UNITS" in normalized:
                return self._crud_cursor(fetchone=("COUNT",))

            if "SELECT ID FROM PACKAGE_FORMS" in normalized:
                return self._crud_cursor(fetchone=(params[0],))

            if "SELECT PACKAGE_SPECIFICATION_ID FROM PACKAGE_CONTENTS" in normalized:
                return self._crud_cursor(fetchone=(params[0],))

            if "SELECT ID, PACKAGE_SPECIFICATION_ID, PARENT_CONTENT_ID" in normalized:
                return self._crud_cursor(fetchall=graph or [])

            if "INSERT INTO PACKAGE_CONTENTS" in normalized:
                if insert_error:
                    raise insert_error
                return self._crud_cursor(lastrowid=77)

            raise AssertionError(f"Unexpected SQL: {normalized}")

        self.db.execute.side_effect = execute

    def test_add_content_creates_direct_package_content(self):
        self._configure_add_content_database()

        result = self.service.add_content(
            package_specification_id=10,
            quantity=Decimal("12"),
            unit_id=2,
            package_form_id=3,
        )

        self.assertEqual(result, 77)
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

        insert_calls = [
            call for call in self.db.execute.call_args_list
            if "INSERT INTO package_contents" in call.args[0]
        ]
        self.assertEqual(len(insert_calls), 1)
        self.assertEqual(
            insert_calls[0].args[1],
            (10, None, Decimal("12"), 2, 3, None),
        )

    def test_add_content_creates_nested_package_content(self):
        self._configure_add_content_database()

        result = self.service.add_content(
            package_specification_id=10,
            quantity=10,
            unit_id=2,
            nested_package_specification_id=20,
        )

        self.assertEqual(result, 77)
        self.db.commit.assert_called_once()

        insert_calls = [
            call for call in self.db.execute.call_args_list
            if "INSERT INTO package_contents" in call.args[0]
        ]
        self.assertEqual(
            insert_calls[0].args[1],
            (10, None, Decimal("10"), 2, None, 20),
        )

    def test_add_content_rejects_nested_cycle_without_insert(self):
        existing_graph = [
            (1, 20, None, 10),
        ]
        self._configure_add_content_database(graph=existing_graph)

        with self.assertRaisesRegex(
            ValueError,
            "Nested package specification cycle",
        ):
            self.service.add_content(
                package_specification_id=10,
                quantity=10,
                unit_id=2,
                nested_package_specification_id=20,
            )

        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()

        insert_calls = [
            call for call in self.db.execute.call_args_list
            if "INSERT INTO package_contents" in call.args[0]
        ]
        self.assertEqual(insert_calls, [])

        release_calls = [
            call for call in self.db.execute.call_args_list
            if "RELEASE_LOCK" in call.args[0]
        ]
        self.assertEqual(len(release_calls), 1)

    def test_add_content_rolls_back_and_releases_lock_on_insert_error(self):
        self._configure_add_content_database(
            insert_error=RuntimeError("insert failed")
        )

        with self.assertRaisesRegex(RuntimeError, "insert failed"):
            self.service.add_content(
                package_specification_id=10,
                quantity=12,
                unit_id=2,
            )

        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()

        release_calls = [
            call for call in self.db.execute.call_args_list
            if "RELEASE_LOCK" in call.args[0]
        ]
        self.assertEqual(len(release_calls), 1)

    def test_update_content_updates_existing_content(self):
        def execute(query, params=()):
            normalized = " ".join(query.split()).upper()

            if "SELECT DATABASE()" in normalized:
                return self._crud_cursor(fetchone=("test_database",))

            if "GET_LOCK(" in normalized or "RELEASE_LOCK(" in normalized:
                return self._crud_cursor(fetchone=(1,))

            if "SELECT PACKAGE_SPECIFICATION_ID FROM PACKAGE_CONTENTS" in normalized:
                return self._crud_cursor(fetchone=(10,))

            if "SELECT ID FROM PACKAGE_SPECIFICATIONS" in normalized:
                return self._crud_cursor(fetchone=(10,))

            if "SELECT UNIT_TYPE FROM UNITS" in normalized:
                return self._crud_cursor(fetchone=("COUNT",))

            if "SELECT ID, PACKAGE_SPECIFICATION_ID, PARENT_CONTENT_ID" in normalized:
                return self._crud_cursor(
                    fetchall=[(7, 10, None, None)]
                )

            if "UPDATE PACKAGE_CONTENTS" in normalized:
                return self._crud_cursor(rowcount=1)

            raise AssertionError(f"Unexpected SQL: {normalized}")

        self.db.execute.side_effect = execute

        result = self.service.update_content(
            content_id=7,
            quantity=Decimal("24"),
            unit_id=2,
        )

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

        update_calls = [
            call for call in self.db.execute.call_args_list
            if "UPDATE package_contents" in call.args[0]
        ]
        self.assertEqual(len(update_calls), 1)
        self.assertEqual(
            update_calls[0].args[1],
            (None, Decimal("24"), 2, None, None, 7),
        )

    def test_update_content_rejects_nested_cycle(self):
        def execute(query, params=()):
            normalized = " ".join(query.split()).upper()

            if "SELECT DATABASE()" in normalized:
                return self._crud_cursor(fetchone=("test_database",))

            if "GET_LOCK(" in normalized or "RELEASE_LOCK(" in normalized:
                return self._crud_cursor(fetchone=(1,))

            if "SELECT PACKAGE_SPECIFICATION_ID FROM PACKAGE_CONTENTS" in normalized:
                return self._crud_cursor(fetchone=(10,))

            if "SELECT ID FROM PACKAGE_SPECIFICATIONS" in normalized:
                return self._crud_cursor(fetchone=(params[0],))

            if "SELECT UNIT_TYPE FROM UNITS" in normalized:
                return self._crud_cursor(fetchone=("COUNT",))

            if "SELECT ID, PACKAGE_SPECIFICATION_ID, PARENT_CONTENT_ID" in normalized:
                return self._crud_cursor(
                    fetchall=[
                        (7, 10, None, None),
                        (8, 20, None, 10),
                    ]
                )

            if "UPDATE PACKAGE_CONTENTS" in normalized:
                self.fail("Update must not execute after cycle detection.")

            raise AssertionError(f"Unexpected SQL: {normalized}")

        self.db.execute.side_effect = execute

        with self.assertRaisesRegex(
            ValueError,
            "Nested package specification cycle",
        ):
            self.service.update_content(
                content_id=7,
                quantity=10,
                unit_id=2,
                nested_package_specification_id=20,
            )

        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()

    def test_delete_content_returns_affected_rows(self):
        def execute(query, params=()):
            normalized = " ".join(query.split()).upper()

            if "SELECT DATABASE()" in normalized:
                return self._crud_cursor(fetchone=("test_database",))

            if "GET_LOCK(" in normalized or "RELEASE_LOCK(" in normalized:
                return self._crud_cursor(fetchone=(1,))

            if "DELETE FROM PACKAGE_CONTENTS" in normalized:
                self.assertEqual(params, (7,))
                return self._crud_cursor(rowcount=1)

            raise AssertionError(f"Unexpected SQL: {normalized}")

        self.db.execute.side_effect = execute

        result = self.service.delete_content(7)

        self.assertEqual(result, 1)
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

    def test_list_contents_uses_parameterized_query(self):
        cursor = self._crud_cursor(
            fetchall=[(7, 10, None, Decimal("12"), 2, "Piece", "pcs", "COUNT",
                       None, None, 20, "Box")]
        )
        self.db.execute.return_value = cursor

        result = self.service.list_contents(10)

        self.assertEqual(len(result), 1)
        query, params = self.db.execute.call_args.args

        self.assertIn("WHERE pc.package_specification_id = %s", query)
        self.assertEqual(params, (10,))
        cursor.close.assert_called_once()

    def test_package_snapshot_data_captures_nested_hierarchy(self):
        self.service._fetchone = MagicMock(
            return_value=(10, "Outer case", 3, "Case")
        )
        root_rows = [
            (7, 10, None, Decimal("2.0000"), 2, "Pack", "pk", "COUNT",
             None, None, 20, "Inner pack"),
        ]
        nested_rows = [
            (8, 20, None, Decimal("6.0000"), 1, "Bottle", "btl", "COUNT",
             None, None, None, None),
        ]
        self.service.list_contents = MagicMock(
            side_effect=[root_rows, nested_rows]
        )

        result = self.service.get_package_snapshot_data(10)

        self.assertEqual(result["package_name"], "Outer case")
        self.assertEqual(result["package_form_name"], "Case")
        self.assertEqual(len(result["content_nodes"]), 2)
        self.assertIsNone(result["content_nodes"][0]["parent_index"])
        self.assertEqual(result["content_nodes"][0]["ordering_source"], "CAPTURE")
        self.assertEqual(result["content_nodes"][1]["parent_index"], 0)
        self.assertEqual(result["content_nodes"][1]["unit_code"], "btl")

    def test_package_snapshot_data_rejects_parent_content_cycle(self):
        self.service._fetchone = MagicMock(
            return_value=(10, "Outer case", 3, "Case")
        )
        self.service.list_contents = MagicMock(
            return_value=[
                (7, 10, 8, Decimal("1"), 2, "Pack A", "pk", "COUNT",
                 None, None, None, None),
                (8, 10, 7, Decimal("1"), 2, "Pack B", "pk", "COUNT",
                 None, None, None, None),
            ]
        )

        with self.assertRaisesRegex(ValueError, "Parent-content cycle"):
            self.service.get_package_snapshot_data(10)

    def test_package_snapshot_data_rejects_nested_specification_cycle(self):
        self.service._fetchone = MagicMock(
            return_value=(10, "Outer case", 3, "Case")
        )
        self.service.list_contents = MagicMock(
            side_effect=[
                [(7, 10, None, Decimal("1"), 2, "Pack", "pk", "COUNT",
                  None, None, 20, "Inner pack")],
                [(8, 20, None, Decimal("1"), 2, "Outer", "out", "COUNT",
                  None, None, 10, "Outer case")],
            ]
        )

        with self.assertRaisesRegex(ValueError, "cycle"):
            self.service.get_package_snapshot_data(10)

    def test_package_snapshot_data_rejects_missing_package(self):
        self.service._fetchone = MagicMock(return_value=None)

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.service.get_package_snapshot_data(10)

        self.service.list_contents = MagicMock()
        self.service.list_contents.assert_not_called()

    def test_update_content_rejects_missing_record(self):
        def execute(query, params=()):
            normalized = " ".join(query.split()).upper()

            if "SELECT DATABASE()" in normalized:
                return self._crud_cursor(fetchone=("test_database",))

            if "GET_LOCK(" in normalized or "RELEASE_LOCK(" in normalized:
                return self._crud_cursor(fetchone=(1,))

            if "SELECT PACKAGE_SPECIFICATION_ID FROM PACKAGE_CONTENTS" in normalized:
                return self._crud_cursor(fetchone=None)

            raise AssertionError(f"Unexpected SQL: {normalized}")

        self.db.execute.side_effect = execute

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.service.update_content(7, 12, 2)

        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()

    def test_delete_content_rejects_invalid_id_before_lock(self):
        with self.assertRaises(ValueError):
            self.service.delete_content(True)

        self.db.execute.assert_not_called()
        self.db.commit.assert_not_called()
        self.db.rollback.assert_not_called()

    def test_locked_write_rolls_back_and_releases_on_keyboard_interrupt(self):
        self.db.execute.side_effect = [
            self._lock_cursor("test_database"),
            self._lock_cursor(1),
            self._lock_cursor(1),
        ]

        def interrupted_operation():
            raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            self.service._run_locked_write(interrupted_operation)

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.assertEqual(self.db.execute.call_count, 3)
        self.assertIn(
            "RELEASE_LOCK",
            self.db.execute.call_args_list[2].args[0],
        )

    def test_locked_write_rolls_back_and_releases_on_system_exit(self):
        self.db.execute.side_effect = [
            self._lock_cursor("test_database"),
            self._lock_cursor(1),
            self._lock_cursor(1),
        ]

        def interrupted_operation():
            raise SystemExit()

        with self.assertRaises(SystemExit):
            self.service._run_locked_write(interrupted_operation)

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.assertEqual(self.db.execute.call_count, 3)
        self.assertIn(
            "RELEASE_LOCK",
            self.db.execute.call_args_list[2].args[0],
        )

    def test_nested_graph_accepts_deep_valid_chain(self):
        depth = 1500
        contents = [
            (index, index, None, index + 1)
            for index in range(1, depth + 1)
        ]

        self.service._assert_nested_graph_acyclic(contents)

    def test_nested_graph_rejects_deep_cycle(self):
        depth = 1500
        contents = [
            (index, index, None, index + 1)
            for index in range(1, depth)
        ]
        contents.append((depth, depth, None, 1))

        with self.assertRaisesRegex(
            ValueError,
            "Nested package specification cycle",
        ):
            self.service._assert_nested_graph_acyclic(contents)


if __name__ == "__main__":
    unittest.main()
