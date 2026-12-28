-- PostgreSQL Schema for Shramii HomeCare Voice AI Scheduling System

CREATE TABLE IF NOT EXISTS customers (
    customer_id VARCHAR(20) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    phone VARCHAR(20) NOT NULL UNIQUE,
    preferred_language VARCHAR(20) NOT NULL DEFAULT 'en',
    do_not_call BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id VARCHAR(20) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    specialty VARCHAR(120) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id VARCHAR(20) PRIMARY KEY,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    visit_date DATE NOT NULL,
    original_slot VARCHAR(20) NOT NULL,
    appliance_type VARCHAR(60) NOT NULL,
    issue_summary TEXT NOT NULL,
    address_landmark TEXT NOT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'BOOKED',
    urgency VARCHAR(20) NOT NULL DEFAULT 'NORMAL',
    notes TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS waiting_list (
    wait_id VARCHAR(20) PRIMARY KEY,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    requested_date DATE NOT NULL,
    preferred_slot VARCHAR(20) NOT NULL,
    appliance_type VARCHAR(60) NOT NULL,
    issue_summary TEXT NOT NULL,
    address_landmark TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(30) NOT NULL DEFAULT 'WAITING',
    assigned_visit_id VARCHAR(20),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_responses (
    response_id SERIAL PRIMARY KEY,
    visit_id VARCHAR(20) REFERENCES visits(visit_id) ON DELETE SET NULL,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    dtmf_key VARCHAR(10),
    outcome VARCHAR(40) NOT NULL,
    raw_reply TEXT,
    agent_message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS final_schedule (
    schedule_id SERIAL PRIMARY KEY,
    technician_id VARCHAR(20) NOT NULL REFERENCES technicians(technician_id) ON DELETE RESTRICT,
    visit_date DATE NOT NULL,
    time_slot VARCHAR(20) NOT NULL,
    visit_id VARCHAR(20) UNIQUE REFERENCES visits(visit_id) ON DELETE CASCADE,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    source VARCHAR(30) NOT NULL DEFAULT 'ORIGINAL_BOOKING',
    decision_reason TEXT NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'CONFIRMED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Hard DB-level guarantee: the same technician slot cannot be booked twice!
    CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)
);

CREATE INDEX IF NOT EXISTS idx_visits_date_status ON visits(visit_date, status);
CREATE INDEX IF NOT EXISTS idx_waiting_list_status_priority ON waiting_list(requested_date, status, priority);
CREATE INDEX IF NOT EXISTS idx_final_schedule_tech_date ON final_schedule(technician_id, visit_date, time_slot);
