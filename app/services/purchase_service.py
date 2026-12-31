from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.db.connection import DatabaseConnection
from app.db.purchase_repository import PurchaseRepository
from app.services.inventory_service import InventoryService
from app.services.package_content_service import PackageContentService
from app.services.supplier_offer_service import SupplierOfferService
from app.services.unit_conversion_service import UnitConversionService


class PurchaseService:
    """Business logic for purchase creation and calculation."""

    def __init__(self, db=None):
        self.db = db if db is not None else DatabaseConnection()
        self._owns_connection = db is None

        self.repository = PurchaseRepository(self.db)
        self.inventory = InventoryService(self.db)
        self.supplier_offers = SupplierOfferService(self.db)
        self.package_contents = PackageContentService(self.db)
        self.unit_conversions = UnitConversionService(self.db)

    def _validate_supplier(self, supplier_id):
        """Validate that the supplier exists."""
        if (
            isinstance(supplier_id, bool)
            or not isinstance(supplier_id, int)
            or supplier_id <= 0
        ):
            raise ValueError("Supplier ID must be a positive integer.")

        cursor = self.db.execute(
            "SELECT id FROM suppliers WHERE id = %s",
            (supplier_id,),
        )
        supplier = cursor.fetchone()
        cursor.close()

        if supplier is None:
            raise ValueError("Supplier does not exist.")

    def _get_supplier_name_snapshot(self, supplier_id):
        """Read the supplier name to preserve on the purchase header."""
        cursor = None
        try:
            cursor = self.db.execute(
                "SELECT name FROM suppliers WHERE id = %s", (supplier_id,)
            )
            row = cursor.fetchone()
        finally:
            if cursor is not None:
                cursor.close()

        if row is None or not row[0]:
            raise ValueError("Supplier name is unavailable for purchase snapshot.")
        return row[0]

    def _validate_product(self, product_id):
        """Validate that the product exists."""
        if (
            isinstance(product_id, bool)
            or not isinstance(product_id, int)
            or product_id <= 0
        ):
            raise ValueError("Product ID must be a positive integer.")

        cursor = self.db.execute(
            "SELECT id FROM products WHERE id = %s",
            (product_id,),
        )
        product = cursor.fetchone()
        cursor.close()

        if product is None:
            raise ValueError("Product does not exist.")

    def _validate_supplier_offer(
        self,
        supplier_offer_id,
        supplier_id,
        product_id,
        package_specification_id,
    ):
        """Validate supplier-offer identity and active status."""

        identifiers = {
            "Supplier offer ID": supplier_offer_id,
            "Supplier ID": supplier_id,
            "Product ID": product_id,
            "Package specification ID": package_specification_id,
        }

        for label, value in identifiers.items():
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value <= 0
            ):
                raise ValueError(
                    f"{label} must be a positive integer."
                )

        offer = self.supplier_offers.get_offer_for_update(
            supplier_offer_id
        )

        if offer is None:
            raise ValueError("Supplier offer does not exist.")

        if offer[1] != supplier_id:
            raise ValueError(
                "Supplier offer does not belong to the selected supplier."
            )

        if offer[2] != product_id:
            raise ValueError(
                "Supplier offer does not belong to the selected product."
            )

        if offer[3] != package_specification_id:
            raise ValueError(
                "Supplier offer does not match the selected package specification."
            )

        if not offer[6]:
            raise ValueError("Supplier offer is inactive.")

        review_status = (
            self.supplier_offers.get_effective_review_status(
                supplier_offer_id
            )
        )

        if review_status != "APPROVED":
            raise ValueError(
                "Supplier offer does not have a current approved review."
            )

        if len(offer) <= 9:
            raise ValueError(
                "Supplier offer is missing its terms version."
            )

        terms_version = offer[9]

        if (
            isinstance(terms_version, bool)
            or not isinstance(terms_version, int)
            or terms_version <= 0
        ):
            raise ValueError(
                "Supplier offer terms version must be a positive integer."
            )

        return offer

    def _validate_duplicate_purchase_lines(self, items):
        """Reject purchase lines with duplicate domain identities."""

        seen_identities = set()

        for item in items:
            if not isinstance(item, dict):
                raise ValueError(
                    "Each purchase item must be a dictionary."
                )

            supplier_offer_id = item.get("supplier_offer_id")
            package_specification_id = item.get(
                "package_specification_id"
            )
            variant_id = item.get("variant_id")

            identifiers = {
                "Supplier offer ID": supplier_offer_id,
                "Package specification ID": package_specification_id,
            }

            for label, value in identifiers.items():
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value <= 0
                ):
                    raise ValueError(
                        f"{label} must be a positive integer."
                    )

            if variant_id is not None and (
                isinstance(variant_id, bool)
                or not isinstance(variant_id, int)
                or variant_id <= 0
            ):
                raise ValueError(
                    "Variant ID must be a positive integer when supplied."
                )

            identity = (
                supplier_offer_id,
                package_specification_id,
                variant_id,
            )

            if identity in seen_identities:
                raise ValueError(
                    "Duplicate purchase line detected."
                )

            seen_identities.add(identity)

    def _validate_quantity(self, quantity):
        """Validate purchase quantity."""
        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity <= 0
        ):
            raise ValueError("Quantity must be a positive integer.")

    def _validate_unit_cost(self, unit_cost):
        """Validate purchase unit cost."""
        try:
            cost = Decimal(str(unit_cost))
        except (ValueError, TypeError):
            raise ValueError("Unit cost must be a valid number.")

        if cost < 0:
            raise ValueError("Unit cost cannot be negative.")

        return cost

    def calculate_item_subtotal(self, quantity, unit_cost):
        """Calculate subtotal for one purchase item."""
        self._validate_quantity(quantity)
        cost = self._validate_unit_cost(unit_cost)

        return Decimal(quantity) * cost

    def calculate_package_quantity_preview(
        self,
        product_id,
        package_specification_id,
        package_count,
        unit_cost,
        package_snapshot_data=None,
    ):
        """Calculate package cost and a nominal catalogue-based quantity preview.

        The preview multiplies quantities along each nested-package path and
        converts terminal contents into the product's configured inventory
        unit. Catalogue contents remain unverified for an actual delivery; any
        unresolved terminal conversion suppresses the aggregate quantity.
        """
        if (
            isinstance(product_id, bool)
            or not isinstance(product_id, int)
            or product_id <= 0
        ):
            raise ValueError("Product ID must be a positive integer.")
        if (
            isinstance(package_specification_id, bool)
            or not isinstance(package_specification_id, int)
            or package_specification_id <= 0
        ):
            raise ValueError("Package specification ID must be a positive integer.")

        self._validate_quantity(package_count)
        cost = self._validate_unit_cost(unit_cost)
        subtotal = self.calculate_item_subtotal(package_count, cost)

        cursor = self.db.execute(
            """
            SELECT p.inventory_unit_id, u.name, u.code
            FROM products AS p
            LEFT JOIN units AS u ON u.id = p.inventory_unit_id
            WHERE p.id = %s
            """,
            (product_id,),
        )
        try:
            product = cursor.fetchone()
        finally:
            cursor.close()

        if product is None:
            raise ValueError("Product does not exist.")

        snapshot = package_snapshot_data
        if snapshot is None:
            snapshot = self.package_contents.get_package_snapshot_data(
                package_specification_id
            )
        if not isinstance(snapshot, dict):
            raise ValueError("The saved package definition is unavailable.")
        if snapshot.get("source_package_specification_id") != package_specification_id:
            raise ValueError("Package snapshot does not match the selected specification.")

        nodes = snapshot.get("content_nodes")
        if not isinstance(nodes, list):
            raise ValueError("The saved package definition is invalid.")

        result = {
            "package_count": package_count,
            "price_basis": "PACKAGE_SPECIFICATION",
            "unit_cost": cost,
            "subtotal": subtotal,
            "base_quantity": None,
            "quantity_basis": "CATALOGUE_NOMINAL",
            "content_verification_status": "UNVERIFIED",
            "base_unit_name": product[1],
            "base_unit_code": product[2],
            "conversion_status": "UNRESOLVED",
            "unresolved_reason": None,
        }

        inventory_unit_id = product[0]
        if inventory_unit_id is None:
            result["unresolved_reason"] = (
                "The product has no configured inventory unit."
            )
            return result
        if product[1] is None or product[2] is None:
            result["unresolved_reason"] = (
                "The product inventory unit details are incomplete."
            )
            return result
        if not nodes:
            result["unresolved_reason"] = (
                "The saved package specification has no defined contents."
            )
            return result

        children = {}
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                raise ValueError("The saved package definition contains an invalid node.")
            parent_index = node.get("parent_index")
            if parent_index is not None and (
                not isinstance(parent_index, int)
                or isinstance(parent_index, bool)
                or parent_index < 0
                or parent_index >= index
            ):
                raise ValueError("The saved package definition has an invalid hierarchy.")
            children.setdefault(parent_index, []).append(index)

        terminal_indexes = [
            index for index in range(len(nodes))
            if not children.get(index)
        ]
        if not terminal_indexes:
            result["unresolved_reason"] = (
                "The saved package specification has no terminal contents."
            )
            return result

        total_base_quantity = Decimal("0")
        unresolved_reasons = []
        for terminal_index in terminal_indexes:
            terminal = nodes[terminal_index]
            if terminal.get("nested_package_specification_id") is not None:
                unresolved_reasons.append(
                    "A nested package has no captured contents."
                )
                continue

            path_quantity = Decimal("1")
            current_index = terminal_index
            while current_index is not None:
                node = nodes[current_index]
                try:
                    node_quantity = Decimal(str(node["quantity"]))
                except (KeyError, TypeError, ValueError):
                    unresolved_reasons.append(
                        "A package content quantity is invalid."
                    )
                    path_quantity = None
                    break
                if not node_quantity.is_finite() or node_quantity <= 0:
                    unresolved_reasons.append(
                        "A package content quantity is invalid."
                    )
                    path_quantity = None
                    break
                path_quantity *= node_quantity
                current_index = node.get("parent_index")

            if path_quantity is None:
                continue

            source_unit_id = terminal.get("unit_id")
            if (
                isinstance(source_unit_id, bool)
                or not isinstance(source_unit_id, int)
                or source_unit_id <= 0
            ):
                unresolved_reasons.append(
                    "A terminal package content has no valid unit."
                )
                continue

            try:
                converted = self.unit_conversions.convert_with_trace(
                    path_quantity,
                    source_unit_id,
                    inventory_unit_id,
                )["target_quantity"]
            except ValueError as error:
                unresolved_reasons.append(str(error))
                continue

            total_base_quantity += converted

        if unresolved_reasons:
            result["unresolved_reason"] = "; ".join(dict.fromkeys(unresolved_reasons))
            return result

        package_total = total_base_quantity * Decimal(package_count)
        supported_quantity = package_total.quantize(Decimal("0.0001"))
        if supported_quantity != package_total:
            result["unresolved_reason"] = (
                "The calculated base quantity exceeds the supported 4-decimal precision."
            )
            return result
        if supported_quantity <= 0 or supported_quantity >= Decimal("10000000000"):
            result["unresolved_reason"] = (
                "The calculated base quantity is outside the supported inventory range."
            )
            return result

        result["base_quantity"] = supported_quantity
        result["conversion_status"] = "RESOLVED"
        return result

    def _validate_invoice_line_amount(self, amount):
        """Validate an explicitly supplied invoice line amount."""
        if isinstance(amount, (bool, float)) or amount is None:
            raise ValueError("Invoice line amount must be an explicit Decimal-compatible value.")
        try:
            value = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Invoice line amount must be a valid number.") from None
        if not value.is_finite() or value < 0:
            raise ValueError("Invoice line amount must be finite and non-negative.")
        try:
            value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise ValueError("Invoice line amount exceeds supported monetary precision.") from None
        if value > Decimal("9999999999.99"):
            raise ValueError("Invoice line amount exceeds supported monetary precision.")
        return value

    def calculate_total(self, items):
        """Calculate total from explicit invoice amounts when supplied.

        Legacy items retain their existing quantity-times-unit-cost behavior.
        Package-aware items must provide invoice_line_amount explicitly; an
        offer price is never substituted for an invoice amount.
        """
        if not items:
            raise ValueError("Purchase must contain at least one item.")

        total = Decimal("0.00")
        for item in items:
            if item.get("invoice_line_amount") is not None:
                line_amount = self._validate_invoice_line_amount(
                    item["invoice_line_amount"]
                )
            else:
                line_amount = self.calculate_item_subtotal(
                    item["quantity"], item["unit_cost"]
                )
            total += line_amount

        if total > Decimal("9999999999.99"):
            raise ValueError("Purchase total exceeds supported monetary precision.")
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def _get_identity_snapshot_data(self, product_id, variant_id=None):
        """Read and validate product/variant descriptions for a purchase snapshot."""
        cursor = self.db.execute(
            "SELECT sku, name FROM products WHERE id = %s",
            (product_id,),
        )
        try:
            product = cursor.fetchone()
        finally:
            cursor.close()

        if product is None:
            raise ValueError("Product does not exist.")

        snapshot = {
            "product_sku_snapshot": product[0],
            "product_name_snapshot": product[1],
        }
        if variant_id is None:
            return snapshot

        if (
            isinstance(variant_id, bool)
            or not isinstance(variant_id, int)
            or variant_id <= 0
        ):
            raise ValueError("Variant ID must be a positive integer when supplied.")

        cursor = self.db.execute(
            """
            SELECT
                pv.product_id, pv.brand_id, pv.name, pv.sku, pv.barcode,
                pv.content_quantity, pv.content_unit_id,
                b.name, u.name, u.code, u.unit_type
            FROM product_variants AS pv
            JOIN brands AS b ON b.id = pv.brand_id
            LEFT JOIN units AS u ON u.id = pv.content_unit_id
            WHERE pv.id = %s
            """,
            (variant_id,),
        )
        try:
            variant = cursor.fetchone()
        finally:
            cursor.close()

        if variant is None:
            raise ValueError("Selected variant does not exist.")
        if variant[0] != product_id:
            raise ValueError("Selected variant does not belong to the purchase product.")

        content_quantity = variant[5]
        content_unit_id = variant[6]
        if (content_quantity is None) != (content_unit_id is None):
            raise ValueError(
                "Variant content quantity and unit must be supplied together."
            )
        if content_quantity is not None and (
            variant[8] is None or variant[9] is None or variant[10] is None
        ):
            raise ValueError("Variant content unit details are incomplete.")

        snapshot.update(
            {
                "variant_id": variant_id,
                "variant_name_snapshot": variant[2],
                "variant_sku_snapshot": variant[3],
                "variant_barcode_snapshot": variant[4],
                "variant_brand_id_snapshot": variant[1],
                "variant_brand_name_snapshot": variant[7],
                "variant_content_quantity_snapshot": content_quantity,
                "variant_content_unit_id_snapshot": content_unit_id,
                "variant_content_unit_name_snapshot": variant[8] if content_quantity is not None else None,
                "variant_content_unit_code_snapshot": variant[9] if content_quantity is not None else None,
                "variant_content_unit_type_snapshot": variant[10] if content_quantity is not None else None,
            }
        )
        return snapshot

    def prepare_purchase_items(self, items, supplier_id):
        """Validate purchase items and calculate their subtotals."""
        if not items:
            raise ValueError("Purchase must contain at least one item.")

        self._validate_duplicate_purchase_lines(items)

        prepared_items = []

        for item in items:
            product_id = item["product_id"]
            quantity = item["quantity"]
            unit_cost = item["unit_cost"]

            supplier_offer = self._validate_supplier_offer(
                supplier_offer_id=item["supplier_offer_id"],
                supplier_id=supplier_id,
                product_id=product_id,
                package_specification_id=item["package_specification_id"],
            )

            self._validate_product(product_id)
            self._validate_quantity(quantity)

            minimum_order_quantity = Decimal(
                str(supplier_offer[4])
            )

            if Decimal(quantity) < minimum_order_quantity:
                raise ValueError(
                    "Purchase quantity is below the supplier offer "
                    "minimum order quantity."
                )

            cost = self._validate_unit_cost(unit_cost)

            subtotal = self.calculate_item_subtotal(
                quantity,
                cost,
            )
            if "invoice_line_amount" not in item:
                raise ValueError(
                    "Package-aware purchase items require an explicit invoice_line_amount."
                )
            invoice_line_amount = self._validate_invoice_line_amount(
                item["invoice_line_amount"]
            )

            prepared_items.append(
                {
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_cost": cost,
                    "subtotal": subtotal,
                    "invoice_line_amount": invoice_line_amount,
                    # Keep the selected commercial identity and terms intact
                    # for the historical snapshot stage. The supplier offer
                    # price is for one complete package specification.
                    "supplier_offer_id": supplier_offer[0],
                    "package_specification_id": supplier_offer[3],
                    "variant_id": item.get("variant_id"),
                    "offer_price_snapshot": Decimal(
                        str(supplier_offer[5])
                    ),
                    "offer_moq_snapshot": minimum_order_quantity,
                    "offer_price_basis_snapshot": "PACKAGE_SPECIFICATION",
                    "offer_terms_version": supplier_offer[9],
                    "package_snapshot_data": (
                        self.package_contents.get_package_snapshot_data(
                            supplier_offer[3]
                        )
                    ),
                    **self._get_identity_snapshot_data(
                        product_id, item.get("variant_id")
                    ),
                }
            )

        return prepared_items

    def _validate_currency_code(self, currency_code):
        """Validate an explicitly supplied three-letter currency code.

        Currency is never inferred from supplier location or application locale.
        None remains supported for legacy callers that have no currency data.
        """
        if currency_code is None:
            return None
        if (
            not isinstance(currency_code, str)
            or len(currency_code) != 3
            or not currency_code.isascii()
            or not currency_code.isalpha()
            or currency_code != currency_code.upper()
        ):
            raise ValueError(
                "Currency code must be a three-letter uppercase ASCII code."
            )
        return currency_code

    def create_purchase(
        self, supplier_id, purchase_date, items, currency_code=None
    ):
        """Prepare a purchase and calculate its total."""
        currency_code = self._validate_currency_code(currency_code)
        self._validate_supplier(supplier_id)
        supplier_name_snapshot = self._get_supplier_name_snapshot(supplier_id)

        prepared_items = self.prepare_purchase_items(
            items,
            supplier_id,
        )

        total_amount = self.calculate_total(prepared_items)

        return {
            "supplier_id": supplier_id,
            "supplier_name_snapshot": supplier_name_snapshot,
            "purchase_date": purchase_date,
            "currency_code": currency_code,
            "items": prepared_items,
            "total_amount": total_amount,
        }

    def save_purchase(
        self, supplier_id, purchase_date, items, currency_code=None
    ):
        """Create a purchase and update stock atomically."""
        self.db.start_transaction()

        try:
            purchase = self.create_purchase(
                supplier_id,
                purchase_date,
                items,
                currency_code=currency_code,
            )

            purchase_id = self.repository.create_purchase(
                supplier_id=purchase["supplier_id"],
                purchase_date=purchase["purchase_date"],
                total_amount=purchase["total_amount"],
            )

            header_updated = self.repository.update_purchase_commercial_identity(
                purchase_id=purchase_id,
                supplier_name_snapshot=purchase["supplier_name_snapshot"],
                currency_code=purchase.get("currency_code"),
            )
            if header_updated != 1:
                raise RuntimeError(
                    "Could not persist purchase supplier identity snapshot."
                )

            for item in purchase["items"]:
                purchase_item_id = self.repository.create_purchase_item(
                    purchase_id=purchase_id,
                    product_id=item["product_id"],
                    quantity=item["quantity"],
                    unit_cost=item["unit_cost"],
                    subtotal=item["subtotal"],
                )

                package_aware = "package_snapshot_data" in item
                identity_snapshot_keys = (
                    "product_sku_snapshot",
                    "product_name_snapshot",
                    "variant_id",
                    "variant_name_snapshot",
                    "variant_sku_snapshot",
                    "variant_barcode_snapshot",
                    "variant_brand_id_snapshot",
                    "variant_brand_name_snapshot",
                    "variant_content_quantity_snapshot",
                    "variant_content_unit_id_snapshot",
                    "variant_content_unit_name_snapshot",
                    "variant_content_unit_code_snapshot",
                    "variant_content_unit_type_snapshot",
                )
                inline_snapshot_fields = {
                    key: item.get(key) for key in identity_snapshot_keys
                }
                updated = self.repository.persist_purchase_item_inline_snapshots(
                    purchase_item_id=purchase_item_id,
                    **inline_snapshot_fields,
                    supplier_offer_id=item.get("supplier_offer_id"),
                    package_specification_id=item.get("package_specification_id"),
                    ordered_package_count=(
                        Decimal(item["quantity"]) if package_aware else None
                    ),
                    invoice_line_amount=item.get("invoice_line_amount"),
                    price_basis=item.get("offer_price_basis_snapshot"),
                    package_aware=package_aware,
                )
                if updated != 1:
                    raise RuntimeError(
                        "Could not persist purchase item inline identity snapshots."
                    )

                if package_aware:
                    self.repository.persist_purchase_item_package_snapshot(
                        purchase_item_id=purchase_item_id,
                        snapshot_version=1,
                        snapshot_data=item["package_snapshot_data"],
                    )

                # Persist selected offer terms alongside the purchase line.
                # The repository method participates in this transaction and
                # deliberately does not commit independently.
                if "supplier_offer_id" in item:
                    self.repository.create_purchase_item_offer_snapshot(
                        purchase_item_id=purchase_item_id,
                        source_supplier_offer_id=item["supplier_offer_id"],
                        offer_price_snapshot=item["offer_price_snapshot"],
                        offer_moq_snapshot=item["offer_moq_snapshot"],
                        offer_price_basis_snapshot=(
                            item["offer_price_basis_snapshot"]
                        ),
                        offer_terms_version_snapshot=(
                            item.get("offer_terms_version")
                        ),
                    )

                # A package-aware purchase records ordered commercial quantity,
                # not verified received inventory quantity. Stock is posted only
                # after a receipt workflow establishes actual contents/conversion.
                # Preserve legacy stock-in behaviour for legacy purchase items.
                if "package_snapshot_data" not in item:
                    self.inventory.stock_in(
                        product_id=item["product_id"],
                        quantity=item["quantity"],
                    )

            self.db.commit()

            return purchase_id

        except Exception as original_error:
            try:
                self.db.rollback()
            except Exception as rollback_error:
                raise original_error from rollback_error

            raise

    def close(self):
        """Close the database connection only when owned by this service."""
        if self._owns_connection:
            self.db.close()
