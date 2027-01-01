from decimal import Decimal, InvalidOperation

from app.db.connection import DatabaseConnection


class PurchaseRepository:
    """Data access layer for purchase-related database operations."""

    def __init__(self, db=None):
        self.db = db or DatabaseConnection()
        self._owns_connection = db is None

    def create_purchase(self, supplier_id, purchase_date, total_amount, status="COMPLETED"):
        """Create a purchase record and return the new purchase ID."""
        query = """
            INSERT INTO purchases (
                supplier_id,
                purchase_date,
                total_amount,
                status
            )
            VALUES (%s, %s, %s, %s)
        """

        cursor = self.db.execute(
            query,
            (supplier_id, purchase_date, total_amount, status),
        )

        purchase_id = cursor.lastrowid
        cursor.close()

        return purchase_id

    def update_purchase_commercial_identity(
        self, purchase_id, supplier_name_snapshot, currency_code=None
    ):
        """Persist transaction-time purchase-header identity."""
        query = """
            UPDATE purchases
            SET
                supplier_name_snapshot = %s,
                currency_code = %s,
                purchase_workflow_type = 'PACKAGE_AWARE'
            WHERE id = %s
        """
        cursor = None
        try:
            cursor = self.db.execute(
                query, (supplier_name_snapshot, currency_code, purchase_id)
            )
            return cursor.rowcount
        finally:
            if cursor is not None:
                cursor.close()

    def create_purchase_item(
        self,
        purchase_id,
        product_id,
        quantity,
        unit_cost,
        subtotal,
    ):
        """Create a purchase item record and return its ID."""
        query = """
            INSERT INTO purchase_items (
                purchase_id,
                product_id,
                quantity,
                unit_cost,
                subtotal
            )
            VALUES (%s, %s, %s, %s, %s)
        """

        cursor = self.db.execute(
            query,
            (
                purchase_id,
                product_id,
                quantity,
                unit_cost,
                subtotal,
            ),
        )

        item_id = cursor.lastrowid
        cursor.close()

        return item_id

    def persist_purchase_item_inline_snapshots(
        self,
        purchase_item_id,
        product_sku_snapshot,
        product_name_snapshot,
        variant_id=None,
        variant_name_snapshot=None,
        variant_sku_snapshot=None,
        variant_barcode_snapshot=None,
        variant_brand_id_snapshot=None,
        variant_brand_name_snapshot=None,
        variant_content_quantity_snapshot=None,
        variant_content_unit_id_snapshot=None,
        variant_content_unit_name_snapshot=None,
        variant_content_unit_code_snapshot=None,
        variant_content_unit_type_snapshot=None,
        supplier_offer_id=None,
        package_specification_id=None,
        ordered_package_count=None,
        invoice_line_amount=None,
        price_basis=None,
        package_aware=False,
    ):
        """Write all inline historical identity fields in one initial update."""
        query = """
            UPDATE purchase_items
            SET
                purchase_workflow_type = CASE
                    WHEN %s THEN 'PACKAGE_AWARE'
                    ELSE purchase_workflow_type
                END,
                supplier_offer_id = %s,
                package_specification_id = %s,
                ordered_package_count = %s,
                invoice_line_amount = %s,
                price_basis = %s,
                product_sku_snapshot = %s,
                product_name_snapshot = %s,
                variant_id = %s,
                variant_name_snapshot = %s,
                variant_sku_snapshot = %s,
                variant_barcode_snapshot = %s,
                variant_brand_id_snapshot = %s,
                variant_brand_name_snapshot = %s,
                variant_content_quantity_snapshot = %s,
                variant_content_unit_id_snapshot = %s,
                variant_content_unit_name_snapshot = %s,
                variant_content_unit_code_snapshot = %s,
                variant_content_unit_type_snapshot = %s
            WHERE id = %s
        """
        params = (
            package_aware, supplier_offer_id, package_specification_id,
            ordered_package_count, invoice_line_amount, price_basis,
            product_sku_snapshot, product_name_snapshot, variant_id,
            variant_name_snapshot, variant_sku_snapshot, variant_barcode_snapshot,
            variant_brand_id_snapshot, variant_brand_name_snapshot,
            variant_content_quantity_snapshot, variant_content_unit_id_snapshot,
            variant_content_unit_name_snapshot, variant_content_unit_code_snapshot,
            variant_content_unit_type_snapshot, purchase_item_id,
        )
        cursor = None
        try:
            cursor = self.db.execute(query, params)
            return cursor.rowcount
        finally:
            if cursor is not None:
                cursor.close()

    def update_purchase_item_package_identity(
        self,
        purchase_item_id,
        supplier_offer_id,
        package_specification_id,
        ordered_package_count,
        invoice_line_amount,
        price_basis,
    ):
        """Persist the selected package-aware commercial line identity."""
        query = """
            UPDATE purchase_items
            SET
                purchase_workflow_type = 'PACKAGE_AWARE',
                supplier_offer_id = %s,
                package_specification_id = %s,
                ordered_package_count = %s,
                invoice_line_amount = %s,
                price_basis = %s
            WHERE id = %s
        """
        cursor = None
        try:
            cursor = self.db.execute(
                query,
                (
                    supplier_offer_id,
                    package_specification_id,
                    ordered_package_count,
                    invoice_line_amount,
                    price_basis,
                    purchase_item_id,
                ),
            )
            return cursor.rowcount
        finally:
            if cursor is not None:
                cursor.close()

    def update_purchase_item_identity_snapshots(
        self,
        purchase_item_id,
        product_sku_snapshot,
        product_name_snapshot,
        variant_id=None,
        variant_name_snapshot=None,
        variant_sku_snapshot=None,
        variant_barcode_snapshot=None,
        variant_brand_id_snapshot=None,
        variant_brand_name_snapshot=None,
        variant_content_quantity_snapshot=None,
        variant_content_unit_id_snapshot=None,
        variant_content_unit_name_snapshot=None,
        variant_content_unit_code_snapshot=None,
        variant_content_unit_type_snapshot=None,
    ):
        """Persist transaction-time product and optional variant identity."""
        query = """
            UPDATE purchase_items
            SET
                product_sku_snapshot = %s,
                product_name_snapshot = %s,
                variant_id = %s,
                variant_name_snapshot = %s,
                variant_sku_snapshot = %s,
                variant_barcode_snapshot = %s,
                variant_brand_id_snapshot = %s,
                variant_brand_name_snapshot = %s,
                variant_content_quantity_snapshot = %s,
                variant_content_unit_id_snapshot = %s,
                variant_content_unit_name_snapshot = %s,
                variant_content_unit_code_snapshot = %s,
                variant_content_unit_type_snapshot = %s
            WHERE id = %s
        """
        cursor = None
        try:
            cursor = self.db.execute(
                query,
                (
                    product_sku_snapshot,
                    product_name_snapshot,
                    variant_id,
                    variant_name_snapshot,
                    variant_sku_snapshot,
                    variant_barcode_snapshot,
                    variant_brand_id_snapshot,
                    variant_brand_name_snapshot,
                    variant_content_quantity_snapshot,
                    variant_content_unit_id_snapshot,
                    variant_content_unit_name_snapshot,
                    variant_content_unit_code_snapshot,
                    variant_content_unit_type_snapshot,
                    purchase_item_id,
                ),
            )
            return cursor.rowcount
        finally:
            if cursor is not None:
                cursor.close()

    @staticmethod
    def _execute_insert(db, query, params):
        """Execute one insert and always close its cursor."""
        cursor = None
        try:
            cursor = db.execute(query, params)
            return cursor.lastrowid
        finally:
            if cursor is not None:
                cursor.close()

    def create_purchase_item_offer_snapshot(
        self,
        purchase_item_id,
        source_supplier_offer_id,
        offer_price_snapshot,
        offer_moq_snapshot,
        offer_price_basis_snapshot,
        offer_terms_version_snapshot=None,
    ):
        """Persist the selected supplier-offer terms for a purchase line."""
        query = """
            INSERT INTO purchase_item_offer_snapshots (
                purchase_item_id,
                source_supplier_offer_id,
                offer_terms_version_snapshot,
                offer_price_snapshot,
                offer_moq_snapshot,
                offer_price_basis_snapshot
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        return self._execute_insert(
            self.db,
            query,
            (
                purchase_item_id,
                source_supplier_offer_id,
                offer_terms_version_snapshot,
                offer_price_snapshot,
                offer_moq_snapshot,
                offer_price_basis_snapshot,
            ),
        )

    def create_purchase_financial_component_snapshot(
        self,
        purchase_id,
        component_level,
        component_type,
        component_name_snapshot,
        calculation_method,
        amount,
        component_sequence,
        purchase_item_id=None,
        component_code_snapshot=None,
        rate_snapshot=None,
        tax_code_snapshot=None,
        tax_name_snapshot=None,
        taxable_basis=None,
        allocation_basis_snapshot=None,
    ):
        """Persist one explicitly calculated header- or line-level component."""
        query = """
            INSERT INTO purchase_financial_components (
                purchase_id, purchase_item_id, component_level, component_type,
                component_code_snapshot, component_name_snapshot,
                calculation_method, rate_snapshot, tax_code_snapshot,
                tax_name_snapshot, taxable_basis, amount, component_sequence,
                allocation_basis_snapshot
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        return self._execute_insert(
            self.db,
            query,
            (
                purchase_id, purchase_item_id, component_level, component_type,
                component_code_snapshot, component_name_snapshot,
                calculation_method, rate_snapshot, tax_code_snapshot,
                tax_name_snapshot, taxable_basis, amount, component_sequence,
                allocation_basis_snapshot,
            ),
        )

    def create_purchase_financial_component_allocation(
        self,
        financial_component_id,
        purchase_item_id,
        purchase_id,
        allocation_basis,
        allocated_amount,
        allocation_basis_amount=None,
    ):
        """Persist an actual header-component allocation to one purchase line."""
        query = """
            INSERT INTO purchase_financial_component_allocations (
                financial_component_id, purchase_item_id, purchase_id,
                allocation_basis, allocation_basis_amount, allocated_amount
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        return self._execute_insert(
            self.db,
            query,
            (
                financial_component_id, purchase_item_id, purchase_id,
                allocation_basis, allocation_basis_amount, allocated_amount,
            ),
        )

    def persist_purchase_financial_snapshots(self, purchase_id, components):
        """Validate and persist explicitly calculated financial components.

        Header-component allocations must reconcile exactly to the parent
        component amount. Line-level components cannot be allocated again.
        This method deliberately does not commit or roll back the caller's
        transaction.
        """
        if not isinstance(components, (list, tuple)):
            raise ValueError("Financial components must be a list or tuple.")

        normalized = []
        used_sequences = set()

        def decimal_value(
            value, field_name, scale, max_digits, allow_none=False
        ):
            if value is None and allow_none:
                return None
            if isinstance(value, (bool, float)):
                raise ValueError(f"{field_name} must be a Decimal-compatible value.")
            try:
                result = Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError):
                raise ValueError(f"{field_name} must be a Decimal-compatible value.") from None
            if not result.is_finite() or result < 0:
                raise ValueError(f"{field_name} must be finite and non-negative.")
            quantum = Decimal(1).scaleb(-scale)
            try:
                normalized_value = result.quantize(quantum)
            except InvalidOperation:
                raise ValueError(f"{field_name} exceeds supported decimal precision.") from None
            if normalized_value != result:
                raise ValueError(
                    f"{field_name} supports at most {scale} decimal places."
                )
            if result >= Decimal(10) ** (max_digits - scale):
                raise ValueError(f"{field_name} exceeds supported decimal precision.")
            return normalized_value

        # Validate the complete payload before issuing the first write.
        for index, component in enumerate(components):
            if not isinstance(component, dict):
                raise ValueError(f"Financial component at position {index} must be a dictionary.")

            level = component.get("component_level")
            component_type = component.get("component_type")
            method = component.get("calculation_method")
            sequence = component.get("component_sequence")
            item_id = component.get("purchase_item_id")
            amount = decimal_value(
                component.get("amount"), "component amount", scale=2, max_digits=12
            )
            rate = decimal_value(
                component.get("rate_snapshot"), "component rate",
                scale=6, max_digits=9, allow_none=True
            )
            taxable_basis = decimal_value(
                component.get("taxable_basis"), "taxable basis",
                scale=8, max_digits=18, allow_none=True
            )
            allocation_basis_snapshot = decimal_value(
                component.get("allocation_basis_snapshot"),
                "component allocation basis snapshot",
                scale=8, max_digits=18, allow_none=True,
            )
            allocations = component.get("allocations", [])

            if level not in {"HEADER", "LINE"}:
                raise ValueError("component_level must be HEADER or LINE.")
            if component_type not in {"DISCOUNT", "CHARGE", "TAX"}:
                raise ValueError("component_type must be DISCOUNT, CHARGE or TAX.")
            if method not in {"FIXED", "PERCENTAGE"}:
                raise ValueError("calculation_method must be FIXED or PERCENTAGE.")
            if (method == "FIXED" and rate is not None) or (method == "PERCENTAGE" and rate is None):
                raise ValueError("Rate snapshot must match the calculation method.")
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence <= 0:
                raise ValueError("component_sequence must be a positive integer.")
            if (level == "HEADER" and item_id is not None) or (level == "LINE" and (not isinstance(item_id, int) or isinstance(item_id, bool) or item_id <= 0)):
                raise ValueError("purchase_item_id must match the component level.")
            scope = (level, item_id, sequence)
            if scope in used_sequences:
                raise ValueError("Financial component sequences must be unique within their owner.")
            used_sequences.add(scope)
            text_limits = {
                "component_name_snapshot": (100, True),
                "component_code_snapshot": (40, False),
                "tax_code_snapshot": (30, False),
                "tax_name_snapshot": (100, False),
            }
            for field_name, (max_length, required) in text_limits.items():
                value = component.get(field_name)
                if value is None and not required:
                    continue
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{field_name} must be a non-empty string.")
                if len(value) > max_length:
                    raise ValueError(
                        f"{field_name} exceeds the {max_length}-character schema limit."
                    )
            if not isinstance(allocations, (list, tuple)):
                raise ValueError("component allocations must be a list or tuple.")
            if level == "LINE" and allocations:
                raise ValueError("Line-level financial components cannot have allocations.")

            normalized_allocations = []
            allocation_total = Decimal("0.00")
            seen_items = set()
            for allocation in allocations:
                if not isinstance(allocation, dict):
                    raise ValueError("Each financial allocation must be a dictionary.")
                allocation_item_id = allocation.get("purchase_item_id")
                if not isinstance(allocation_item_id, int) or isinstance(allocation_item_id, bool) or allocation_item_id <= 0:
                    raise ValueError("Allocation purchase_item_id must be a positive integer.")
                if allocation_item_id in seen_items:
                    raise ValueError("A header component cannot allocate twice to the same purchase line.")
                seen_items.add(allocation_item_id)
                allocated_amount = decimal_value(
                    allocation.get("allocated_amount"), "allocated amount",
                    scale=2, max_digits=12
                )
                allocation_basis = allocation.get("allocation_basis")
                if not isinstance(allocation_basis, str) or not allocation_basis.strip():
                    raise ValueError("allocation_basis is required.")
                if len(allocation_basis) > 40:
                    raise ValueError("allocation_basis exceeds the 40-character schema limit.")
                basis_amount = decimal_value(
                    allocation.get("allocation_basis_amount"),
                    "allocation basis amount", scale=8, max_digits=18,
                    allow_none=True
                )
                normalized_allocations.append((allocation_item_id, allocation_basis, basis_amount, allocated_amount))
                allocation_total += allocated_amount

            if level == "HEADER" and allocation_total != amount:
                unallocated_percentage_tax = (
                    component_type == "TAX"
                    and method == "PERCENTAGE"
                    and taxable_basis is not None
                    and not normalized_allocations
                )
                if not unallocated_percentage_tax:
                    raise ValueError(
                        "Header component allocations must reconcile exactly "
                        "to the component amount."
                    )

            normalized.append((
                component, amount, rate, taxable_basis,
                allocation_basis_snapshot, normalized_allocations,
            ))

        persisted_ids = []
        for component, amount, rate, taxable_basis, allocation_basis_snapshot, allocations in normalized:
            component_id = self.create_purchase_financial_component_snapshot(
                purchase_id=purchase_id,
                component_level=component["component_level"],
                component_type=component["component_type"],
                component_name_snapshot=component["component_name_snapshot"],
                calculation_method=component["calculation_method"],
                amount=amount,
                component_sequence=component["component_sequence"],
                purchase_item_id=component.get("purchase_item_id"),
                component_code_snapshot=component.get("component_code_snapshot"),
                rate_snapshot=rate,
                tax_code_snapshot=component.get("tax_code_snapshot"),
                tax_name_snapshot=component.get("tax_name_snapshot"),
                taxable_basis=taxable_basis,
                allocation_basis_snapshot=allocation_basis_snapshot,
            )
            persisted_ids.append(component_id)
            for item_id, basis, basis_amount, allocated_amount in allocations:
                self.create_purchase_financial_component_allocation(
                    financial_component_id=component_id,
                    purchase_item_id=item_id,
                    purchase_id=purchase_id,
                    allocation_basis=basis,
                    allocated_amount=allocated_amount,
                    allocation_basis_amount=basis_amount,
                )

        return persisted_ids

    def create_purchase_item_package_snapshot(
        self,
        purchase_item_id,
        snapshot_version,
        source_package_specification_id,
        package_name_snapshot,
        package_form_id_snapshot,
        package_form_name_snapshot,
    ):
        """Persist one immutable package-definition snapshot version."""
        query = """
            INSERT INTO purchase_item_package_snapshots (
                purchase_item_id,
                snapshot_version,
                source_package_specification_id,
                package_name_snapshot,
                package_form_id_snapshot,
                package_form_name_snapshot
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        return self._execute_insert(
            self.db,
            query,
            (
                purchase_item_id,
                snapshot_version,
                source_package_specification_id,
                package_name_snapshot,
                package_form_id_snapshot,
                package_form_name_snapshot,
            ),
        )

    def select_purchase_item_package_snapshot_version(
        self, purchase_item_id, snapshot_version
    ):
        """Link a purchase line to its exact package snapshot version."""
        query = """
            UPDATE purchase_items
            SET selected_package_snapshot_version = %s
            WHERE id = %s
        """
        cursor = None
        try:
            cursor = self.db.execute(
                query, (snapshot_version, purchase_item_id)
            )
            return cursor.rowcount
        finally:
            if cursor is not None:
                cursor.close()

    def create_purchase_item_package_content_snapshot(
        self,
        package_snapshot_id,
        parent_snapshot_id,
        source_package_content_id,
        sequence_number,
        quantity,
        unit_id_snapshot,
        unit_name_snapshot,
        unit_code_snapshot,
        unit_type_snapshot,
        package_form_id_snapshot=None,
        package_form_name_snapshot=None,
        nested_package_specification_id_snapshot=None,
        nested_package_name_snapshot=None,
        ordering_source=None,
    ):
        """Persist one node in a captured package-content hierarchy."""
        query = """
            INSERT INTO purchase_item_package_content_snapshots (
                package_snapshot_id,
                parent_snapshot_id,
                source_package_content_id,
                sequence_number,
                quantity,
                unit_id_snapshot,
                unit_name_snapshot,
                unit_code_snapshot,
                unit_type_snapshot,
                package_form_id_snapshot,
                package_form_name_snapshot,
                nested_package_specification_id_snapshot,
                nested_package_name_snapshot,
                ordering_source
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s
            )
        """
        return self._execute_insert(
            self.db,
            query,
            (
                package_snapshot_id,
                parent_snapshot_id,
                source_package_content_id,
                sequence_number,
                quantity,
                unit_id_snapshot,
                unit_name_snapshot,
                unit_code_snapshot,
                unit_type_snapshot,
                package_form_id_snapshot,
                package_form_name_snapshot,
                nested_package_specification_id_snapshot,
                nested_package_name_snapshot,
                ordering_source,
            ),
        )

    def persist_purchase_item_package_snapshot(
        self, purchase_item_id, snapshot_version, snapshot_data
    ):
        """Persist a captured package graph and select its version on a line.

        This method deliberately does not commit or roll back. Its caller owns
        the surrounding transaction so the purchase line and all snapshot rows
        can be made durable together.
        """
        if not isinstance(snapshot_data, dict):
            raise ValueError("Package snapshot data must be a dictionary.")

        required = (
            "source_package_specification_id",
            "package_name",
            "package_form_id",
            "package_form_name",
            "content_nodes",
        )
        missing = [key for key in required if key not in snapshot_data]
        if missing:
            raise ValueError(
                "Package snapshot data is missing: " + ", ".join(missing)
            )

        content_nodes = snapshot_data["content_nodes"]
        if not isinstance(content_nodes, list):
            raise ValueError("Package snapshot content_nodes must be a list.")

        node_required = ("quantity", "unit_name", "unit_code", "unit_type")
        for index, node in enumerate(content_nodes):
            if not isinstance(node, dict):
                raise ValueError("Each package content node must be a dictionary.")
            missing_node_fields = [
                key for key in node_required if key not in node
            ]
            if missing_node_fields:
                raise ValueError(
                    "Package content node is missing: "
                    + ", ".join(missing_node_fields)
                )
            parent_index = node.get("parent_index")
            if parent_index is not None and (
                isinstance(parent_index, bool)
                or not isinstance(parent_index, int)
                or parent_index < 0
                or parent_index >= index
            ):
                raise ValueError(
                    "Package content parent_index must reference an earlier node."
                )

        package_snapshot_id = self.create_purchase_item_package_snapshot(
            purchase_item_id=purchase_item_id,
            snapshot_version=snapshot_version,
            source_package_specification_id=(
                snapshot_data["source_package_specification_id"]
            ),
            package_name_snapshot=snapshot_data["package_name"],
            package_form_id_snapshot=snapshot_data["package_form_id"],
            package_form_name_snapshot=snapshot_data["package_form_name"],
        )

        content_snapshot_ids = []
        for index, node in enumerate(content_nodes):
            parent_index = node.get("parent_index")
            parent_snapshot_id = (
                None
                if parent_index is None
                else content_snapshot_ids[parent_index]
            )

            content_snapshot_id = (
                self.create_purchase_item_package_content_snapshot(
                    package_snapshot_id=package_snapshot_id,
                    parent_snapshot_id=parent_snapshot_id,
                    source_package_content_id=(
                        node.get("source_package_content_id")
                    ),
                    sequence_number=node.get("sequence_number"),
                    quantity=node["quantity"],
                    unit_id_snapshot=node.get("unit_id"),
                    unit_name_snapshot=node["unit_name"],
                    unit_code_snapshot=node["unit_code"],
                    unit_type_snapshot=node["unit_type"],
                    package_form_id_snapshot=node.get("package_form_id"),
                    package_form_name_snapshot=node.get("package_form_name"),
                    nested_package_specification_id_snapshot=node.get(
                        "nested_package_specification_id"
                    ),
                    nested_package_name_snapshot=node.get("nested_package_name"),
                    ordering_source=node.get("ordering_source"),
                )
            )
            content_snapshot_ids.append(content_snapshot_id)

        updated = self.select_purchase_item_package_snapshot_version(
            purchase_item_id, snapshot_version
        )
        if updated != 1:
            raise RuntimeError(
                "Could not select the package snapshot version for the purchase line."
            )

        return package_snapshot_id

    def get_purchase(self, purchase_id):
        """Retrieve a purchase by ID."""
        query = """
            SELECT
                id,
                supplier_id,
                purchase_date,
                total_amount,
                status
            FROM purchases
            WHERE id = %s
        """

        cursor = self.db.execute(query, (purchase_id,))
        purchase = cursor.fetchone()
        cursor.close()

        return purchase

    def get_purchase_items(self, purchase_id):
        """Retrieve all items belonging to a purchase."""
        query = """
            SELECT
                pi.id,
                pi.purchase_id,
                pi.product_id,
                p.sku,
                p.name,
                pi.quantity,
                pi.unit_cost,
                pi.subtotal
            FROM purchase_items pi
            JOIN products p
                ON p.id = pi.product_id
            WHERE pi.purchase_id = %s
            ORDER BY pi.id
        """

        cursor = self.db.execute(query, (purchase_id,))
        items = cursor.fetchall()
        cursor.close()

        return items

    def get_purchase_history(self):
        """Retrieve purchase history with supplier information."""
        query = """
            SELECT
                pu.id,
                pu.purchase_date,
                pu.supplier_id,
                s.name AS supplier_name,
                pu.total_amount,
                pu.status
            FROM purchases pu
            JOIN suppliers s
                ON s.id = pu.supplier_id
            ORDER BY pu.purchase_date DESC, pu.id DESC
        """

        cursor = self.db.execute(query)
        purchases = cursor.fetchall()
        cursor.close()

        return purchases

    def get_products_by_purchase(self, purchase_id):
        """Retrieve products included in a purchase."""
        query = """
            SELECT
                p.id,
                p.sku,
                p.name,
                pi.quantity,
                pi.unit_cost,
                pi.subtotal
            FROM purchase_items pi
            JOIN products p
                ON p.id = pi.product_id
            WHERE pi.purchase_id = %s
            ORDER BY p.name
        """

        cursor = self.db.execute(query, (purchase_id,))
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_purchase_historical_snapshot(self, purchase_id):
        """Read persisted purchase-time facts without mutable master joins.

        Returned rows are raw database tuples, grouped by their snapshot role.
        Legacy purchase lines are included, but their snapshot-only collections
        will naturally be empty when no snapshot rows were captured.
        """
        queries = {
            "purchase": (
                """SELECT id, supplier_id, supplier_name_snapshot,
                          purchase_date, currency_code, total_amount, status,
                          purchase_workflow_type
                   FROM purchases WHERE id = %s""",
                (purchase_id,),
            ),
            "items": (
                """SELECT id, product_id, quantity, unit_cost, subtotal,
                          purchase_workflow_type, variant_id, supplier_offer_id,
                          package_specification_id, ordered_package_count,
                          invoice_line_amount, price_basis, product_sku_snapshot,
                          product_name_snapshot, selected_package_snapshot_version,
                          variant_name_snapshot, variant_sku_snapshot,
                          variant_barcode_snapshot, variant_brand_id_snapshot,
                          variant_brand_name_snapshot,
                          variant_content_quantity_snapshot,
                          variant_content_unit_id_snapshot,
                          variant_content_unit_name_snapshot,
                          variant_content_unit_code_snapshot,
                          variant_content_unit_type_snapshot
                   FROM purchase_items WHERE purchase_id = %s ORDER BY id""",
                (purchase_id,),
            ),
            "offer_snapshots": (
                """SELECT os.id, os.purchase_item_id,
                          os.source_supplier_offer_id,
                          os.offer_terms_version_snapshot,
                          os.offer_price_snapshot, os.offer_moq_snapshot,
                          os.offer_price_basis_snapshot, os.captured_at
                   FROM purchase_item_offer_snapshots os
                   JOIN purchase_items pi ON pi.id = os.purchase_item_id
                   WHERE pi.purchase_id = %s ORDER BY os.purchase_item_id""",
                (purchase_id,),
            ),
            "package_snapshots": (
                """SELECT ps.id, ps.purchase_item_id, ps.snapshot_version,
                          ps.source_package_specification_id,
                          ps.package_name_snapshot, ps.package_form_id_snapshot,
                          ps.package_form_name_snapshot, ps.captured_at
                   FROM purchase_item_package_snapshots ps
                   JOIN purchase_items pi ON pi.id = ps.purchase_item_id
                   WHERE pi.purchase_id = %s ORDER BY ps.purchase_item_id,
                          ps.snapshot_version""",
                (purchase_id,),
            ),
            "package_content_snapshots": (
                """SELECT cs.id, cs.package_snapshot_id, cs.parent_snapshot_id,
                          cs.source_package_content_id, cs.sequence_number,
                          cs.quantity, cs.unit_id_snapshot, cs.unit_name_snapshot,
                          cs.unit_code_snapshot, cs.unit_type_snapshot,
                          cs.package_form_id_snapshot, cs.package_form_name_snapshot,
                          cs.nested_package_specification_id_snapshot,
                          cs.nested_package_name_snapshot, cs.ordering_source
                   FROM purchase_item_package_content_snapshots cs
                   JOIN purchase_item_package_snapshots ps
                     ON ps.id = cs.package_snapshot_id
                   JOIN purchase_items pi ON pi.id = ps.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY ps.purchase_item_id, ps.snapshot_version,
                            cs.parent_snapshot_id, cs.sequence_number, cs.id""",
                (purchase_id,),
            ),
            "financial_components": (
                """SELECT id, purchase_id, purchase_item_id, component_level,
                          component_type, component_code_snapshot,
                          component_name_snapshot, calculation_method,
                          rate_snapshot, tax_code_snapshot, tax_name_snapshot,
                          taxable_basis, amount, captured_at, component_sequence,
                          allocation_basis_snapshot
                   FROM purchase_financial_components
                   WHERE purchase_id = %s
                   ORDER BY component_level, purchase_item_id, component_sequence""",
                (purchase_id,),
            ),
            "financial_allocations": (
                """SELECT id, financial_component_id, purchase_item_id,
                          purchase_id, allocation_basis, allocation_basis_amount,
                          allocated_amount, captured_at
                   FROM purchase_financial_component_allocations
                   WHERE purchase_id = %s
                   ORDER BY financial_component_id, purchase_item_id""",
                (purchase_id,),
            ),
            "receipt_snapshots": (
                """SELECT rs.id, rs.purchase_item_id, rs.receipt_sequence,
                          rs.revision_number, rs.corrects_receipt_snapshot_id,
                          rs.received_package_count, rs.verification_status,
                          rs.received_at, rs.captured_at, rs.notes
                   FROM purchase_item_receipt_snapshots rs
                   JOIN purchase_items pi ON pi.id = rs.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY rs.purchase_item_id, rs.receipt_sequence,
                            rs.revision_number""",
                (purchase_id,),
            ),
            "delivery_discrepancy_snapshots": (
                """SELECT ds.id, ds.purchase_item_id, ds.receipt_snapshot_id,
                          ds.discrepancy_sequence, ds.revision_number,
                          ds.corrects_discrepancy_snapshot_id, ds.discrepancy_type,
                          ds.expected_package_count, ds.received_package_count,
                          ds.discrepancy_package_count, ds.verification_status,
                          ds.resolution_status, ds.notes, ds.captured_at
                   FROM purchase_item_delivery_discrepancy_snapshots ds
                   JOIN purchase_items pi ON pi.id = ds.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY ds.purchase_item_id, ds.receipt_snapshot_id,
                            ds.discrepancy_sequence, ds.revision_number""",
                (purchase_id,),
            ),
            "condition_classification_snapshots": (
                """SELECT cc.id, cc.receipt_snapshot_id, cc.revision_number,
                          cc.supersedes_classification_id, cc.classification_status,
                          cc.notes, cc.captured_at
                   FROM purchase_item_condition_classification_snapshots cc
                   JOIN purchase_item_receipt_snapshots rs
                     ON rs.id = cc.receipt_snapshot_id
                   JOIN purchase_items pi ON pi.id = rs.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY rs.purchase_item_id, cc.receipt_snapshot_id,
                            cc.revision_number""",
                (purchase_id,),
            ),
            "condition_snapshots": (
                """SELECT cs.id, cs.classification_snapshot_id,
                          cs.receipt_snapshot_id, cs.condition_code,
                          cs.package_count, cs.notes, cs.captured_at
                   FROM purchase_item_condition_snapshots cs
                   JOIN purchase_item_receipt_snapshots rs
                     ON rs.id = cs.receipt_snapshot_id
                   JOIN purchase_items pi ON pi.id = rs.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY rs.purchase_item_id, cs.receipt_snapshot_id,
                            cs.classification_snapshot_id, cs.condition_code""",
                (purchase_id,),
            ),
            "actual_content_snapshots": (
                """SELECT cs.id, cs.purchase_item_id, cs.receipt_snapshot_id,
                          cs.condition_snapshot_id, cs.package_snapshot_id,
                          cs.source_package_content_snapshot_id,
                          cs.content_identity_sequence, cs.revision_number,
                          cs.corrects_content_snapshot_id, cs.content_name_snapshot,
                          cs.content_quantity, cs.content_unit_id_snapshot,
                          cs.content_unit_name_snapshot, cs.content_unit_code_snapshot,
                          cs.content_unit_type_snapshot, cs.notes, cs.captured_at
                   FROM purchase_item_content_snapshots cs
                   JOIN purchase_items pi ON pi.id = cs.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY cs.purchase_item_id, cs.receipt_snapshot_id,
                            cs.content_identity_sequence, cs.revision_number""",
                (purchase_id,),
            ),
            "conversion_chains": (
                """SELECT cc.id, cc.purchase_item_id, cc.receipt_snapshot_id,
                          cc.conversion_chain_sequence, cc.revision_number,
                          cc.supersedes_conversion_chain_id, cc.conversion_status,
                          cc.source_quantity_numerator, cc.source_quantity_denominator,
                          cc.target_quantity_numerator, cc.target_quantity_denominator,
                          cc.source_unit_id_snapshot, cc.source_unit_name_snapshot,
                          cc.source_unit_code_snapshot, cc.source_unit_type_snapshot,
                          cc.target_unit_id_snapshot, cc.target_unit_name_snapshot,
                          cc.target_unit_code_snapshot, cc.target_unit_type_snapshot,
                          cc.total_factor_numerator, cc.total_factor_denominator,
                          cc.notes, cc.captured_at
                   FROM purchase_item_conversion_chains cc
                   JOIN purchase_items pi ON pi.id = cc.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY cc.purchase_item_id, cc.receipt_snapshot_id,
                            cc.conversion_chain_sequence, cc.revision_number""",
                (purchase_id,),
            ),
            "conversion_steps": (
                """SELECT cs.id, cs.conversion_chain_id, cs.purchase_item_id,
                          cs.step_sequence, cs.source_unit_id_snapshot,
                          cs.source_unit_name_snapshot, cs.source_unit_code_snapshot,
                          cs.source_unit_type_snapshot, cs.target_unit_id_snapshot,
                          cs.target_unit_name_snapshot, cs.target_unit_code_snapshot,
                          cs.target_unit_type_snapshot, cs.conversion_factor,
                          cs.conversion_direction, cs.source_conversion_id_snapshot,
                          cs.applied_factor_numerator, cs.applied_factor_denominator,
                          cs.notes, cs.captured_at
                   FROM purchase_item_conversion_snapshots cs
                   JOIN purchase_item_conversion_chains cc
                     ON cc.id = cs.conversion_chain_id
                   JOIN purchase_items pi ON pi.id = cs.purchase_item_id
                   WHERE pi.purchase_id = %s
                   ORDER BY cs.purchase_item_id, cs.conversion_chain_id,
                            cs.step_sequence""",
                (purchase_id,),
            ),
        }

        result = {}
        for key, (query, params) in queries.items():
            cursor = None
            try:
                cursor = self.db.execute(query, params)
                rows = cursor.fetchall()
                if key == "purchase":
                    if not rows:
                        return None
                    result[key] = rows[0]
                else:
                    result[key] = rows
            finally:
                if cursor is not None:
                    cursor.close()
        return result

    def close(self):
        """Close the database connection when owned by this repository."""
        if self._owns_connection:
            self.db.close()
