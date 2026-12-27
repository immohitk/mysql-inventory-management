from decimal import Decimal

from app.db.connection import DatabaseConnection
from app.db.purchase_repository import PurchaseRepository
from app.services.inventory_service import InventoryService
from app.services.supplier_offer_service import SupplierOfferService


class PurchaseService:
    """Business logic for purchase creation and calculation."""

    def __init__(self, db=None):
        self.db = db if db is not None else DatabaseConnection()
        self._owns_connection = db is None

        self.repository = PurchaseRepository(self.db)
        self.inventory = InventoryService(self.db)
        self.supplier_offers = SupplierOfferService(self.db)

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

    def calculate_total(self, items):
        """Calculate total purchase amount from item data."""
        if not items:
            raise ValueError("Purchase must contain at least one item.")

        total = Decimal("0.00")

        for item in items:
            quantity = item["quantity"]
            unit_cost = item["unit_cost"]

            subtotal = self.calculate_item_subtotal(
                quantity,
                unit_cost,
            )

            total += subtotal

        return total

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

            prepared_items.append(
                {
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_cost": cost,
                    "subtotal": subtotal,
                }
            )

        return prepared_items

    def create_purchase(self, supplier_id, purchase_date, items):
        """Prepare a purchase and calculate its total."""
        self._validate_supplier(supplier_id)

        prepared_items = self.prepare_purchase_items(
            items,
            supplier_id,
        )

        total_amount = self.calculate_total(prepared_items)

        return {
            "supplier_id": supplier_id,
            "purchase_date": purchase_date,
            "items": prepared_items,
            "total_amount": total_amount,
        }

    def save_purchase(self, supplier_id, purchase_date, items):
        """Create a purchase and update stock atomically."""
        self.db.start_transaction()

        try:
            purchase = self.create_purchase(
                supplier_id,
                purchase_date,
                items,
            )

            purchase_id = self.repository.create_purchase(
                supplier_id=purchase["supplier_id"],
                purchase_date=purchase["purchase_date"],
                total_amount=purchase["total_amount"],
            )

            for item in purchase["items"]:
                self.repository.create_purchase_item(
                    purchase_id=purchase_id,
                    product_id=item["product_id"],
                    quantity=item["quantity"],
                    unit_cost=item["unit_cost"],
                    subtotal=item["subtotal"],
                )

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
