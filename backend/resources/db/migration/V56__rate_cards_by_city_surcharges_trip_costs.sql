-- V56: Rate Card Management - rate cards by origin CITY -> destination CITY, Fuel Surcharge % and
-- VAT % per period (all vendors, all truck types), and Edit Cost per trip (Cost Analysis by trip).

-- Rate cards: the cities they price. Existing cards take their ports' cities (a port with no city:
-- its own name); the ports stay on the card for older reports but are no longer required.
-- At start-up the app also retires duplicate current cards of the same vendor / truck type /
-- origin city / destination city (the most recently updated one stays current).
ALTER TABLE vendor_rates ADD COLUMN origin_city VARCHAR(100) NULL;
ALTER TABLE vendor_rates ADD COLUMN destination_city VARCHAR(100) NULL;
ALTER TABLE vendor_rates MODIFY origin_port_id BIGINT NULL;
ALTER TABLE vendor_rates MODIFY destination_port_id BIGINT NULL;
UPDATE vendor_rates vr LEFT JOIN ports po ON po.id = vr.origin_port_id
   SET vr.origin_city = COALESCE(NULLIF(TRIM(po.city), ''), po.name)
 WHERE vr.origin_city IS NULL;
UPDATE vendor_rates vr LEFT JOIN ports pd ON pd.id = vr.destination_port_id
   SET vr.destination_city = COALESCE(NULLIF(TRIM(pd.city), ''), pd.name)
 WHERE vr.destination_city IS NULL;

-- Fuel Surcharge % and VAT %: one row per validity period (matched on the trip's Arrived pickup date).
CREATE TABLE IF NOT EXISTS rate_surcharges (
    id INT AUTO_INCREMENT PRIMARY KEY,
    fuel_surcharge_pct DECIMAL(6,2) NOT NULL DEFAULT 0,
    vat_pct DECIMAL(6,2) NOT NULL DEFAULT 0,
    valid_start DATE NOT NULL,
    valid_end DATE NULL,
    created_by VARCHAR(255) NULL,
    updated_by VARCHAR(255) NULL,
    created_at DATETIME NULL,
    updated_at DATETIME NULL,
    INDEX idx_rate_surcharges_start (valid_start)
);

-- Edit Cost per trip: Rate/Trip and Additional drops amounts that replace the rate card's (NULL = rate card).
CREATE TABLE IF NOT EXISTS trip_costs (
    trip_base VARCHAR(50) PRIMARY KEY,
    rate_per_trip DECIMAL(12,2) NULL,
    additional_drop_amount DECIMAL(12,2) NULL,
    updated_by VARCHAR(255) NULL,
    updated_at DATETIME NULL
);
