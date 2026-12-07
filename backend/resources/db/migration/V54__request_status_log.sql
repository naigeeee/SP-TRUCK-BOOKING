-- V54: status history of every truck request - each change of status with when, who and from
-- where (Masterlist edit, scanning app Depart / Finish, Pending Allocation, Cancel Trip, system
-- repairs ...), shown under "Status history" when a request is viewed on the Masterlist.

CREATE TABLE IF NOT EXISTS request_status_log (
    id INT AUTO_INCREMENT PRIMARY KEY,
    truck_request_id INT NOT NULL,
    old_status_id INT NULL,
    new_status_id INT NOT NULL,
    source VARCHAR(100) NULL,
    changed_by VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_rsl_request (truck_request_id)
);
