-- Demo SQL Query: List tomorrow's final schedule grouped/ordered by technician and time slot
SELECT
    t.technician_id,
    t.name AS technician_name,
    t.specialty,
    fs.visit_date,
    fs.time_slot,
    fs.status AS schedule_status,
    fs.source AS booking_source,
    c.customer_id,
    c.name AS customer_name,
    c.phone AS customer_phone,
    v.appliance_type,
    v.issue_summary,
    v.address_landmark,
    fs.decision_reason
FROM final_schedule fs
JOIN technicians t ON t.technician_id = fs.technician_id
JOIN customers c ON c.customer_id = fs.customer_id
LEFT JOIN visits v ON v.visit_id = fs.visit_id
WHERE fs.visit_date = CURRENT_DATE + INTERVAL '1 day'
ORDER BY t.technician_id ASC, fs.time_slot ASC;
