-- V53: Vendor Truck Assignment changes before the Final Call.
--  (1) planned_driver_account_id: the driver a vendor picks for a trip that has no Final Call yet.
--      The trip is not sent to the driver app until the Final Call is set; the driver then
--      becomes the trip's driver (driver_account_id) and the trip leaves Vendor Truck Assignment.
--  (2) trip_change_log: vendor switches (with the reason typed by the user) and truck type
--      changes made on Vendor Truck Assignment, one row per request on the trip.

ALTER TABLE truck_requests
    ADD COLUMN planned_driver_account_id INT NULL;

CREATE TABLE IF NOT EXISTS trip_change_log (
    id INT AUTO_INCREMENT PRIMARY KEY,
    truck_request_id INT NOT NULL,
    change_type VARCHAR(30) NOT NULL,
    old_trip_id VARCHAR(50) NULL,
    new_trip_id VARCHAR(50) NULL,
    old_value VARCHAR(255) NULL,
    new_value VARCHAR(255) NULL,
    reason TEXT NULL,
    changed_by VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_tcl_request (truck_request_id)
);
