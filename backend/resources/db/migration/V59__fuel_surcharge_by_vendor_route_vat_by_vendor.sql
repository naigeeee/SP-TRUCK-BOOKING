-- V59: Rate Card Management - Fuel Surcharge and VAT become separate tabs.
--   * VAT %: each period lists the vendors it applies to (vendor_ids, comma separated).
--   * Fuel Surcharge %: per vendor and rate-card Origin City -> Destination City pair, per period
--     (every truck type of the pair). Periods are matched on the trip's Arrived pickup date.

ALTER TABLE rate_surcharges ADD COLUMN vendor_ids TEXT NULL;

-- Existing VAT periods applied to every vendor: they keep doing so for the vendors there today.
UPDATE rate_surcharges
   SET vendor_ids = (SELECT GROUP_CONCAT(v.id ORDER BY v.id) FROM vendors v)
 WHERE kind = 'vat' AND (vendor_ids IS NULL OR vendor_ids = '');

CREATE TABLE IF NOT EXISTS fuel_surcharges (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    vendor_id BIGINT NOT NULL,
    origin_city VARCHAR(100) NOT NULL,
    destination_city VARCHAR(100) NOT NULL,
    pct DECIMAL(6,2) NOT NULL DEFAULT 0,
    valid_start DATE NOT NULL,
    valid_end DATE NULL,
    created_by VARCHAR(255) NULL,
    updated_by VARCHAR(255) NULL,
    created_at DATETIME NULL,
    updated_at DATETIME NULL,
    INDEX idx_fuel_vendor_route (vendor_id, origin_city, destination_city, valid_start)
);

-- Existing Fuel Surcharge periods (all vendors) become the same % on every vendor's rate-card route.
INSERT INTO fuel_surcharges (vendor_id, origin_city, destination_city, pct, valid_start, valid_end,
                             created_by, updated_by, created_at, updated_at)
SELECT DISTINCT vr.vendor_id, vr.origin_city, vr.destination_city, rs.pct, rs.valid_start, rs.valid_end,
       rs.created_by, rs.updated_by, rs.created_at, rs.updated_at
  FROM rate_surcharges rs
  JOIN vendor_rates vr ON vr.is_active = 1 AND vr.vendor_id IS NOT NULL AND vr.origin_city IS NOT NULL AND vr.origin_city <> ''
                      AND vr.destination_city IS NOT NULL AND vr.destination_city <> ''
 WHERE rs.kind = 'fuel';

DELETE FROM rate_surcharges WHERE kind = 'fuel';
