
"""Service for managing direct and nested package contents."""

from decimal import Decimal, InvalidOperation
from hashlib import sha256


class PackageContentService:
    """Manage reusable package specifications and their content graph."""

    LOCK_TIMEOUT_SECONDS = 10
    LOCK_NAME_PREFIX = "pkg:"

    def __init__(self, db=None):
        if db is None:
            from app.db.connection import DatabaseConnection

            self.db = DatabaseConnection()
            self._owns_connection = True
        else:
            self.db = db
            self._owns_connection = False

    @staticmethod
    def _validate_id(value, field_name):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{field_name} must be a positive integer.")
        return value

    @staticmethod
    def _validate_quantity(value):
        if isinstance(value, bool):
            raise ValueError("Quantity must be a positive number.")

        try:
            quantity = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Quantity must be a valid decimal number.") from None

        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("Quantity must be a positive finite number.")

        if quantity.as_tuple().exponent < -4:
            raise ValueError("Quantity cannot have more than 4 decimal places.")

        if quantity >= Decimal("10000000000"):
            raise ValueError("Quantity exceeds the DECIMAL(14,4) limit.")

        return quantity

    @staticmethod
    def _close_cursor(cursor):
        if cursor is not None:
            cursor.close()

    def _fetchone(self, query, params=()):
        cursor = None
        try:
            cursor = self.db.execute(query, params)
            return cursor.fetchone()
        finally:
            self._close_cursor(cursor)

    def _fetchall(self, query, params=()):
        cursor = None
        try:
            cursor = self.db.execute(query, params)
            return cursor.fetchall()
        finally:
            self._close_cursor(cursor)

    def _execute_write(self, query, params=()):
        cursor = None
        try:
            cursor = self.db.execute(query, params)
            return cursor.lastrowid, cursor.rowcount
        finally:
            self._close_cursor(cursor)

    def _get_lock_name(self):
        row = self._fetchone("SELECT DATABASE()")

        if not row or not row[0]:
            raise RuntimeError("Unable to determine the active database.")

        database_name = str(row[0])
        digest = sha256(database_name.encode("utf-8")).hexdigest()[:59]

        # MySQL named lock names are limited to 64 characters.
        return f"{self.LOCK_NAME_PREFIX}{digest}"

    def _acquire_graph_lock(self, lock_name):
        result = self._fetchone(
            "SELECT GET_LOCK(%s, %s)",
            (lock_name, self.LOCK_TIMEOUT_SECONDS),
        )

        if result is None or result[0] != 1:
            raise RuntimeError(
                "Could not acquire the package graph lock. "
                "Another package operation may be in progress."
            )

    def _release_graph_lock(self, lock_name):
        result = self._fetchone(
            "SELECT RELEASE_LOCK(%s)",
            (lock_name,),
        )

        if result is None or result[0] != 1:
            raise RuntimeError("Failed to release the package graph lock.")

    def _run_locked_write(self, operation):
        """Run a graph mutation under a connection-scoped advisory lock."""
        lock_name = self._get_lock_name()
        self._acquire_graph_lock(lock_name)

        primary_error = None

        try:
            result = operation()
            self.db.commit()
            return result
        except BaseException as exc:
            primary_error = exc
            try:
                self.db.rollback()
            except Exception as rollback_error:
                exc.add_note(
                    f"Rollback also failed: {rollback_error!r}"
                )
            raise
        finally:
            try:
                self._release_graph_lock(lock_name)
            except Exception as release_error:
                if primary_error is None:
                    raise
                primary_error.add_note(
                    f"Advisory lock release also failed: {release_error!r}"
                )

    def _require_package_specification(self, specification_id):
        row = self._fetchone(
            "SELECT id FROM package_specifications WHERE id = %s",
            (specification_id,),
        )

        if row is None:
            raise ValueError("Package specification does not exist.")

    def _require_unit(self, unit_id):
        row = self._fetchone(
            "SELECT unit_type FROM units WHERE id = %s",
            (unit_id,),
        )

        if row is None:
            raise ValueError("Unit does not exist.")

        return row[0]

    def _require_package_form(self, package_form_id):
        if package_form_id is None:
            return

        row = self._fetchone(
            "SELECT id FROM package_forms WHERE id = %s",
            (package_form_id,),
        )

        if row is None:
            raise ValueError("Package form does not exist.")

    def _require_parent(self, parent_content_id, specification_id):
        if parent_content_id is None:
            return

        row = self._fetchone(
            """
            SELECT package_specification_id
            FROM package_contents
            WHERE id = %s
            """,
            (parent_content_id,),
        )

        if row is None:
            raise ValueError("Parent content does not exist.")

        if row[0] != specification_id:
            raise ValueError(
                "Parent content must belong to the same package specification."
            )

    def _validate_content_references(
        self,
        specification_id,
        unit_id,
        parent_content_id,
        package_form_id,
        nested_package_specification_id,
    ):
        if (
            package_form_id is not None
            and nested_package_specification_id is not None
        ):
            raise ValueError(
                "A content row cannot reference both a package form "
                "and a nested package specification."
            )

        self._require_package_specification(specification_id)
        unit_type = self._require_unit(unit_id)
        self._require_package_form(package_form_id)
        self._require_parent(parent_content_id, specification_id)

        if nested_package_specification_id is not None:
            self._require_package_specification(
                nested_package_specification_id
            )

            if unit_type != "COUNT":
                raise ValueError(
                    "Nested package contents must use a COUNT unit."
                )

    def _load_graph(self):
        return self._fetchall(
            """
            SELECT
                id,
                package_specification_id,
                parent_content_id,
                nested_package_specification_id
            FROM package_contents
            """
        )

    @staticmethod
    def _assert_parent_graph_acyclic(contents):
        """Check parent_content_id links between content rows."""
        parents = {
            row[0]: row[2]
            for row in contents
        }

        completed = set()

        for content_id in parents:
            current = content_id
            path = set()

            while current is not None and current in parents:
                if current in path:
                    raise ValueError(
                        "Parent-content cycle detected."
                    )

                if current in completed:
                    break

                path.add(current)
                current = parents[current]

            completed.update(path)

    @staticmethod
    def _assert_nested_graph_acyclic(contents, extra_edge=None):
        """Check package-specification-to-package-specification links."""
        graph = {}

        for row in contents:
            specification_id = row[1]
            nested_id = row[3]

            if nested_id is not None:
                graph.setdefault(specification_id, set()).add(nested_id)

        if extra_edge is not None:
            source, target = extra_edge
            graph.setdefault(source, set()).add(target)

        visited = set()

        for start_node in graph:
            if start_node in visited:
                continue

            visiting = set()
            stack = [(start_node, iter(graph.get(start_node, ())))]
            visiting.add(start_node)

            while stack:
                node, neighbours = stack[-1]

                try:
                    neighbour = next(neighbours)
                except StopIteration:
                    stack.pop()
                    visiting.remove(node)
                    visited.add(node)
                    continue

                if neighbour in visiting:
                    raise ValueError(
                        "Nested package specification cycle detected."
                    )

                if neighbour not in visited:
                    visiting.add(neighbour)
                    stack.append(
                        (neighbour, iter(graph.get(neighbour, ())))
                    )

    def add_content(
        self,
        package_specification_id,
        quantity,
        unit_id,
        parent_content_id=None,
        package_form_id=None,
        nested_package_specification_id=None,
    ):
        specification_id = self._validate_id(
            package_specification_id,
            "Package specification ID",
        )
        quantity = self._validate_quantity(quantity)
        unit_id = self._validate_id(unit_id, "Unit ID")

        if parent_content_id is not None:
            parent_content_id = self._validate_id(
                parent_content_id,
                "Parent content ID",
            )

        if package_form_id is not None:
            package_form_id = self._validate_id(
                package_form_id,
                "Package form ID",
            )

        if nested_package_specification_id is not None:
            nested_package_specification_id = self._validate_id(
                nested_package_specification_id,
                "Nested package specification ID",
            )

        def operation():
            self._validate_content_references(
                specification_id,
                unit_id,
                parent_content_id,
                package_form_id,
                nested_package_specification_id,
            )

            contents = self._load_graph()
            self._assert_parent_graph_acyclic(contents)

            if nested_package_specification_id is not None:
                self._assert_nested_graph_acyclic(
                    contents,
                    extra_edge=(
                        specification_id,
                        nested_package_specification_id,
                    ),
                )

            content_id, _ = self._execute_write(
                """
                INSERT INTO package_contents (
                    package_specification_id,
                    parent_content_id,
                    quantity,
                    unit_id,
                    package_form_id,
                    nested_package_specification_id
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    specification_id,
                    parent_content_id,
                    quantity,
                    unit_id,
                    package_form_id,
                    nested_package_specification_id,
                ),
            )

            return content_id

        return self._run_locked_write(operation)

    def update_content(
        self,
        content_id,
        quantity,
        unit_id,
        parent_content_id=None,
        package_form_id=None,
        nested_package_specification_id=None,
    ):
        content_id = self._validate_id(content_id, "Content ID")
        quantity = self._validate_quantity(quantity)
        unit_id = self._validate_id(unit_id, "Unit ID")

        if parent_content_id is not None:
            parent_content_id = self._validate_id(
                parent_content_id,
                "Parent content ID",
            )

        if package_form_id is not None:
            package_form_id = self._validate_id(
                package_form_id,
                "Package form ID",
            )

        if nested_package_specification_id is not None:
            nested_package_specification_id = self._validate_id(
                nested_package_specification_id,
                "Nested package specification ID",
            )

        def operation():
            existing = self._fetchone(
                """
                SELECT package_specification_id
                FROM package_contents
                WHERE id = %s
                """,
                (content_id,),
            )

            if existing is None:
                raise ValueError("Package content does not exist.")

            specification_id = existing[0]

            self._validate_content_references(
                specification_id,
                unit_id,
                parent_content_id,
                package_form_id,
                nested_package_specification_id,
            )

            contents = self._load_graph()
            updated_contents = []

            for row in contents:
                if row[0] == content_id:
                    updated_contents.append(
                        (
                            row[0],
                            row[1],
                            parent_content_id,
                            nested_package_specification_id,
                        )
                    )
                else:
                    updated_contents.append(row)

            self._assert_parent_graph_acyclic(updated_contents)
            self._assert_nested_graph_acyclic(updated_contents)

            _, rowcount = self._execute_write(
                """
                UPDATE package_contents
                SET
                    parent_content_id = %s,
                    quantity = %s,
                    unit_id = %s,
                    package_form_id = %s,
                    nested_package_specification_id = %s
                WHERE id = %s
                """,
                (
                    parent_content_id,
                    quantity,
                    unit_id,
                    package_form_id,
                    nested_package_specification_id,
                    content_id,
                ),
            )

            if rowcount == 0:
                # The row may be unchanged; existence was checked above.
                return 0

            return rowcount

        return self._run_locked_write(operation)

    def delete_content(self, content_id):
        content_id = self._validate_id(content_id, "Content ID")

        def operation():
            _, rowcount = self._execute_write(
                "DELETE FROM package_contents WHERE id = %s",
                (content_id,),
            )
            return rowcount

        return self._run_locked_write(operation)

    def list_contents(self, package_specification_id):
        specification_id = self._validate_id(
            package_specification_id,
            "Package specification ID",
        )

        return self._fetchall(
            """
            SELECT
                pc.id,
                pc.package_specification_id,
                pc.parent_content_id,
                pc.quantity,
                pc.unit_id,
                u.name AS unit_name,
                u.code AS unit_code,
                u.unit_type,
                pc.package_form_id,
                pf.name AS package_form_name,
                pc.nested_package_specification_id,
                nps.name AS nested_package_specification_name
            FROM package_contents AS pc
            INNER JOIN units AS u
                ON u.id = pc.unit_id
            LEFT JOIN package_forms AS pf
                ON pf.id = pc.package_form_id
            LEFT JOIN package_specifications AS nps
                ON nps.id = pc.nested_package_specification_id
            WHERE pc.package_specification_id = %s
            ORDER BY pc.id
            """,
            (specification_id,),
        )

    def get_package_snapshot_data(self, package_specification_id):
        """Return a validated, flattened capture of a package definition.

        Content nodes are emitted in deterministic depth-first order. Their
        ``parent_index`` points to an earlier node in the returned list, so a
        caller can persist parents before children. Ordering is explicitly
        marked as CAPTURE; package-content IDs do not imply business ordering.
        """
        root_id = self._validate_id(
            package_specification_id, "Package specification ID"
        )

        package_row = self._fetchone(
            """
            SELECT
                ps.id,
                ps.name,
                ps.package_form_id,
                pf.name AS package_form_name
            FROM package_specifications AS ps
            INNER JOIN package_forms AS pf
                ON pf.id = ps.package_form_id
            WHERE ps.id = %s
            """,
            (root_id,),
        )
        if package_row is None:
            raise ValueError("Package specification does not exist.")

        nodes = []

        def capture_specification(specification_id, parent_index, stack):
            if specification_id in stack:
                raise ValueError("Nested package specification cycle detected.")

            rows = self.list_contents(specification_id)
            # Validate the complete parent graph before traversing from its
            # roots. Otherwise a disconnected cycle could be silently omitted,
            # while a root-reachable cycle could recurse until RecursionError.
            self._assert_parent_graph_acyclic(rows)

            by_parent = {}
            row_ids = set()
            for row in rows:
                content_id = row[0]
                parent_content_id = row[2]
                if content_id in row_ids:
                    raise ValueError("Duplicate package content ID detected.")
                row_ids.add(content_id)
                by_parent.setdefault(parent_content_id, []).append(row)

            for row in rows:
                if row[2] is not None and row[2] not in row_ids:
                    raise ValueError("Package content has an unresolved parent.")

            def capture_children(local_parent_id, snapshot_parent_index):
                siblings = by_parent.get(local_parent_id, [])
                for sequence_number, row in enumerate(siblings, start=1):
                    node_index = len(nodes)
                    nodes.append(
                        {
                            "parent_index": snapshot_parent_index,
                            "source_package_content_id": row[0],
                            "sequence_number": sequence_number,
                            "quantity": row[3],
                            "unit_id": row[4],
                            "unit_name": row[5],
                            "unit_code": row[6],
                            "unit_type": row[7],
                            "package_form_id": row[8],
                            "package_form_name": row[9],
                            "nested_package_specification_id": row[10],
                            "nested_package_name": row[11],
                            "ordering_source": "CAPTURE",
                        }
                    )
                    capture_children(row[0], node_index)
                    nested_id = row[10]
                    if nested_id is not None:
                        capture_specification(
                            nested_id,
                            node_index,
                            stack | {specification_id},
                        )

            capture_children(None, parent_index)

        capture_specification(root_id, None, set())

        return {
            "source_package_specification_id": package_row[0],
            "package_name": package_row[1],
            "package_form_id": package_row[2],
            "package_form_name": package_row[3],
            "content_nodes": nodes,
        }

    def close(self):
        if self._owns_connection:
            self.db.close()
