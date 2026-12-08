-- V55: trips that pick up at several origin ports of the same city (Pending Allocation now groups
-- by origin port city). Each pickup stop (origin port) has its own pickup scan link, and each
-- pickup-scanned bag records the pickup stop it was scanned at. NULL = a trip with one origin.

ALTER TABLE scan_pickup_items ADD COLUMN origin_port_id BIGINT NULL;
