-- V57: Fuel Surcharge % and VAT % get their own periods (Rate Card Management > Fuel Surcharge & VAT).
-- Each row is now one Type: kind = 'fuel' (Fuel Surcharge) or 'vat' (VAT), with its rate in pct.
-- Valid start date is required; Valid end date stays optional (no end).
ALTER TABLE rate_surcharges ADD COLUMN kind VARCHAR(10) NULL;
ALTER TABLE rate_surcharges ADD COLUMN pct DECIMAL(6,2) NULL;

-- A period saved as one row (Fuel % + VAT %) becomes a Fuel Surcharge row and a VAT row.
INSERT INTO rate_surcharges (kind, pct, fuel_surcharge_pct, vat_pct, valid_start, valid_end,
                             created_by, updated_by, created_at, updated_at)
SELECT 'vat', vat_pct, 0, vat_pct, valid_start, valid_end, created_by, updated_by, created_at, updated_at
  FROM rate_surcharges WHERE kind IS NULL;
UPDATE rate_surcharges SET kind = 'fuel', pct = fuel_surcharge_pct, vat_pct = 0 WHERE kind IS NULL;

ALTER TABLE rate_surcharges MODIFY kind VARCHAR(10) NOT NULL DEFAULT 'fuel';
ALTER TABLE rate_surcharges MODIFY pct DECIMAL(6,2) NOT NULL DEFAULT 0;
CREATE INDEX idx_rate_surcharges_kind ON rate_surcharges (kind, valid_start);
