-- V50: Bags not on the manifest (override bags) are no longer forced through with a
--      driver's override code. The driver confirms each one, and before the pickup scan
--      can be ended an internal user approves or rejects them (with a reason).

-- One approval request per ask: the trip, the override bags it covers, and the decision.
CREATE TABLE override_reviews (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    trip_base VARCHAR(64) NOT NULL,
    pickup_scan_key VARCHAR(64) NULL,
    bags_json TEXT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    requested_by VARCHAR(255) NULL,
    requested_at DATETIME NOT NULL,
    decided_by_email VARCHAR(255) NULL,
    decided_by_name VARCHAR(255) NULL,
    decided_at DATETIME NULL,
    reason VARCHAR(1000) NULL,
    KEY idx_override_reviews_trip (trip_base)
);

-- In-website alerts can point at the approval request they are about.
ALTER TABLE web_alerts ADD COLUMN ref_id BIGINT NULL;
