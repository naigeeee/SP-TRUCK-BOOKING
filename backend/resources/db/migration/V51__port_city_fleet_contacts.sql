-- V51: (1) Ports get a City. It is required in the app for new ports and when a port is
--      edited; ports saved before this change show "Missing" until an admin adds it.
--      (2) Fleet Management now holds the trucks and their Driver / Fleet accounts on one
--      page: a blank driver name / phone on a truck is filled from its account, and a blank
--      one on an account is filled from its truck (the app keeps doing this from now on).

ALTER TABLE ports ADD COLUMN city VARCHAR(100) NULL AFTER location;

UPDATE trucks t SET t.driver_name = (
    SELECT da.driver_name FROM driver_accounts da
    WHERE da.truck_id = t.id AND da.driver_name IS NOT NULL AND TRIM(da.driver_name) <> ''
    ORDER BY da.is_active DESC, da.id LIMIT 1)
WHERE (t.driver_name IS NULL OR TRIM(t.driver_name) = '')
  AND EXISTS (SELECT 1 FROM driver_accounts d2
              WHERE d2.truck_id = t.id AND d2.driver_name IS NOT NULL AND TRIM(d2.driver_name) <> '');

UPDATE trucks t SET t.driver_phone = (
    SELECT da.driver_phone FROM driver_accounts da
    WHERE da.truck_id = t.id AND da.driver_phone IS NOT NULL AND TRIM(da.driver_phone) <> ''
    ORDER BY da.is_active DESC, da.id LIMIT 1)
WHERE (t.driver_phone IS NULL OR TRIM(t.driver_phone) = '')
  AND EXISTS (SELECT 1 FROM driver_accounts d2
              WHERE d2.truck_id = t.id AND d2.driver_phone IS NOT NULL AND TRIM(d2.driver_phone) <> '');

UPDATE driver_accounts da JOIN trucks t ON da.truck_id = t.id SET da.driver_name = t.driver_name
WHERE (da.driver_name IS NULL OR TRIM(da.driver_name) = '')
  AND t.driver_name IS NOT NULL AND TRIM(t.driver_name) <> '';

UPDATE driver_accounts da JOIN trucks t ON da.truck_id = t.id SET da.driver_phone = t.driver_phone
WHERE (da.driver_phone IS NULL OR TRIM(da.driver_phone) = '')
  AND t.driver_phone IS NOT NULL AND TRIM(t.driver_phone) <> '';
