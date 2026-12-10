-- V58: Masterlist attachments grouped by where they came from, and Edit Cost of a trip's Foul Trip Cost.

-- source: 'pickup' (pickup scan), 'unload' (unloading scan), 'pod' (POD / DO - step c of a drop in
-- the scanning app), 'manual' (uploaded on the request in the web app).
ALTER TABLE truck_request_attachments ADD COLUMN source VARCHAR(10) NULL;
UPDATE truck_request_attachments SET source = 'pickup' WHERE source IS NULL AND original_filename LIKE 'Pickup scan - %';
UPDATE truck_request_attachments SET source = 'unload' WHERE source IS NULL AND original_filename LIKE 'Unloading scan - %';
UPDATE truck_request_attachments SET source = 'pod'
 WHERE source IS NULL AND uploaded_by IN (SELECT username FROM driver_accounts);
UPDATE truck_request_attachments SET source = 'pod'
 WHERE source IS NULL AND uploaded_by NOT LIKE '%@%';
UPDATE truck_request_attachments SET source = 'manual' WHERE source IS NULL;

-- Edit Cost: the trip's Foul Trip Cost (PHP) in place of Rate x Foul Trip % x count (NULL = worked out).
ALTER TABLE trip_costs ADD COLUMN foul_trip_cost DECIMAL(12,2) NULL;
