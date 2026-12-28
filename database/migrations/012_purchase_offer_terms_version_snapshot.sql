-- Preserve the exact supplier-offer terms version used by each purchase line.
-- Existing rows remain NULL because their historical terms version cannot be
-- reconstructed safely from the current supplier offer.
ALTER TABLE purchase_item_offer_snapshots
    ADD COLUMN offer_terms_version_snapshot INT UNSIGNED NULL AFTER source_supplier_offer_id,
    ADD CONSTRAINT chk_purchase_offer_snapshot_terms_version
        CHECK (offer_terms_version_snapshot IS NULL OR offer_terms_version_snapshot > 0);
