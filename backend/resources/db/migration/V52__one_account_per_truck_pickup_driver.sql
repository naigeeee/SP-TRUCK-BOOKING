-- V52: (1) A Driver / Fleet account follows its truck: one account per truck plate #, created
--      after the truck, and its driver name, phone and vendor are always the truck's.
--      Existing accounts take their truck's values now. (Trucks that already have more than
--      one account keep them; Fleet Management flags those so the extra one can be deleted.)
--      (2) When the truck has no driver name, the person signed in on the scanning app when
--      the pickup scan is ended (name and email) is kept on the trip's requests and shown as
--      the driver name in the Masterlist.

ALTER TABLE truck_requests
    ADD COLUMN pickup_driver_name VARCHAR(255) NULL,
    ADD COLUMN pickup_driver_email VARCHAR(255) NULL;

UPDATE driver_accounts da JOIN trucks t ON da.truck_id = t.id
SET da.driver_name = NULLIF(TRIM(COALESCE(t.driver_name, '')), ''),
    da.driver_phone = NULLIF(TRIM(COALESCE(t.driver_phone, '')), ''),
    da.vendor_id = COALESCE(t.vendor_id, da.vendor_id);
