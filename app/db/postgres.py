from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings
from app.schemas import VALID_TIME_SLOTS

SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "db" / "schema.sql"


def _pg_dsn() -> str:
    settings = get_settings()
    # psycopg uses postgresql:// (not postgresql+psycopg://)
    return settings.database_url.replace("postgresql+psycopg://", "postgresql://")


def get_pg_connection() -> psycopg.Connection:
    return psycopg.connect(_pg_dsn(), row_factory=dict_row)


def tomorrow_date() -> date:
    return date.today() + timedelta(days=1)


def init_schema() -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


def reset_and_seed_mock_data() -> Dict[str, Any]:
    """Reset tables and seed the exact assignment scenario:
    - 10 visits booked for tomorrow
    - 3 technicians
    - 4 waiting list customers
    """
    init_schema()
    t_date = tomorrow_date()

    technicians = [
        ("TECH-01", "Ramesh Verma", "AC & Refrigerator", "+91-9810000101", True),
        ("TECH-02", "Suresh Yadav", "Washing Machine & Microwave", "+91-9810000102", True),
        ("TECH-03", "Vikram Singh", "RO Purifier & All Appliances", "+91-9810000103", True),
    ]

    # 10 booked customers + 4 waiting-list customers = 14 mock customers
    customers = [
        ("CUST-01", "Aarav Sharma", "+91-9000000001", "hi"),
        ("CUST-02", "Priya Nair", "+91-9000000002", "en"),
        ("CUST-03", "Rohit Gupta", "+91-9000000003", "hinglish"),
        ("CUST-04", "Neha Verma", "+91-9000000004", "en"),
        ("CUST-05", "Manoj Tiwari", "+91-9000000005", "hi"),
        ("CUST-06", "Ananya Iyer", "+91-9000000006", "en"),
        ("CUST-07", "Deepak Joshi", "+91-9000000007", "hinglish"),
        ("CUST-08", "Kavita Mehta", "+91-9000000008", "en"),
        ("CUST-09", "Sandeep Kulkarni", "+91-9000000009", "hi"),
        ("CUST-10", "Pooja Reddy", "+91-9000000010", "en"),
        # 4 Waitlist customers
        ("WAIT-C1", "Arjun Malhotra", "+91-9000000011", "en"),
        ("WAIT-C2", "Sunita Devi", "+91-9000000012", "hi"),
        ("WAIT-C3", "Karan Kapoor", "+91-9000000013", "hinglish"),
        ("WAIT-C4", "Meera Krishnan", "+91-9000000014", "en"),
    ]

    # 10 visits booked for tomorrow across the 4 slots.
    # Note: 11:00-13:00 intentionally has 3 visits (VIS-04, VIS-05, VIS-06)
    # so once confirmed/pre-booked, 11:00-13:00 has 3/3 technicians busy (for Test Case 5)!
    visits = [
        ("VIS-001", "CUST-01", t_date, "09:00-11:00", "AC", "AC not cooling", "Near Shanti Nagar Mandir", "BOOKED", "NORMAL"),
        ("VIS-002", "CUST-02", t_date, "09:00-11:00", "Washing Machine", "Drum not spinning", "Opposite Green Park Metro Gate 2", "BOOKED", "NORMAL"),
        ("VIS-003", "CUST-03", t_date, "09:00-11:00", "Refrigerator", "Water leaking from tray", "Behind City Central Mall", "BOOKED", "NORMAL"),
        ("VIS-004", "CUST-04", t_date, "11:00-13:00", "AC", "Gas check and servicing", "Near Lotus Hospital", "BOOKED", "NORMAL"),
        ("VIS-005", "CUST-05", t_date, "11:00-13:00", "Microwave", "Heating element weak", "Sector 18 Petrol Pump", "BOOKED", "NORMAL"),
        ("VIS-006", "CUST-06", t_date, "11:00-13:00", "RO Purifier", "Low water flow", "Apollo Clinic Lane", "BOOKED", "NORMAL"),
        ("VIS-007", "CUST-07", t_date, "14:00-16:00", "Washing Machine", "Drain pipe clogged", "Near Central Library", "BOOKED", "NORMAL"),
        ("VIS-008", "CUST-08", t_date, "14:00-16:00", "Refrigerator", "Freezer frosting heavily", "Rosewood Apartments Gate 1", "BOOKED", "NORMAL"),
        ("VIS-009", "CUST-09", t_date, "16:00-18:00", "AC", "Water dripping inside room", "Near SBI Bank, Rajouri Garden", "BOOKED", "NORMAL"),
        ("VIS-010", "CUST-10", t_date, "16:00-18:00", "RO Purifier", "Filter alert blinking", "Sunshine Plaza Tower B", "BOOKED", "NORMAL"),
    ]

    # 4 waiting list customers
    waitlist = [
        ("WL-001", "WAIT-C1", t_date, "09:00-11:00", "AC", "Split AC making loud rattling noise", "Near City Park Gate 3", 1, "WAITING"),
        ("WL-002", "WAIT-C2", t_date, "11:00-13:00", "Washing Machine", "Spin cycle stuck", "Ganga Market Chowk", 2, "WAITING"),
        ("WL-003", "WAIT-C3", t_date, "14:00-16:00", "Refrigerator", "Cooling stopped since morning", "Metro Pillar 19", 3, "WAITING"),
        ("WL-004", "WAIT-C4", t_date, "16:00-18:00", "Microwave", "Turntable not rotating", "Silver Oak Enclave", 4, "WAITING"),
    ]

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "TRUNCATE TABLE final_schedule, call_responses, waiting_list, visits, technicians, customers RESTART IDENTITY CASCADE;"
            )
            cur.executemany(
                "INSERT INTO technicians (technician_id, name, specialty, phone, active) VALUES (%s, %s, %s, %s, %s);",
                technicians,
            )
            cur.executemany(
                "INSERT INTO customers (customer_id, name, phone, preferred_language) VALUES (%s, %s, %s, %s);",
                customers,
            )
            cur.executemany(
                """
                INSERT INTO visits (visit_id, customer_id, visit_date, original_slot, appliance_type, issue_summary, address_landmark, status, urgency)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                visits,
            )
            cur.executemany(
                """
                INSERT INTO waiting_list (wait_id, customer_id, requested_date, preferred_slot, appliance_type, issue_summary, address_landmark, priority, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                waitlist,
            )
        conn.commit()

    return {
        "visit_date": str(t_date),
        "technicians": len(technicians),
        "visits": len(visits),
        "waiting_list": len(waitlist),
        "customers": len(customers),
    }


def seed_full_slot_for_conflict_demo(slot: str = "11:00-13:00") -> None:
    """Ensure all 3 technicians are booked in `slot` for tomorrow so Case 5 reliably hits a full-slot conflict."""
    t_date = tomorrow_date()
    pairs = [
        ("TECH-01", "VIS-004", "CUST-04"),
        ("TECH-02", "VIS-005", "CUST-05"),
        ("TECH-03", "VIS-006", "CUST-06"),
    ]
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            for tech_id, vis_id, cust_id in pairs:
                cur.execute(
                    """
                    INSERT INTO final_schedule (technician_id, visit_date, time_slot, visit_id, customer_id, source, decision_reason, status)
                    VALUES (%s, %s, %s, %s, %s, 'PRECONFIRMED_BOOKING', 'Customer confirmed pre-allocated morning slot.', 'CONFIRMED')
                    ON CONFLICT (technician_id, visit_date, time_slot) DO NOTHING;
                    """,
                    (tech_id, t_date, slot, vis_id, cust_id),
                )
                cur.execute(
                    "UPDATE visits SET status = 'CONFIRMED', updated_at = NOW() WHERE visit_id = %s;",
                    (vis_id,),
                )
        conn.commit()


def get_visit_context(visit_id: str) -> Optional[Dict[str, Any]]:
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.*, c.name AS customer_name, c.phone AS customer_phone,
                       c.preferred_language, c.do_not_call
                FROM visits v
                JOIN customers c ON c.customer_id = v.customer_id
                WHERE v.visit_id = %s;
                """,
                (visit_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None


def log_call_response(
    visit_id: Optional[str],
    customer_id: str,
    attempt_number: int,
    dtmf_key: Optional[str],
    outcome: str,
    raw_reply: Optional[str],
    agent_message: str,
) -> int:
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO call_responses (visit_id, customer_id, attempt_number, dtmf_key, outcome, raw_reply, agent_message)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING response_id;
                """,
                (visit_id, customer_id, attempt_number, dtmf_key, outcome, raw_reply, agent_message),
            )
            row = cur.fetchone()
        conn.commit()
    return int(row["response_id"])


def set_customer_do_not_call(customer_id: str, visit_id: Optional[str] = None) -> None:
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE customers SET do_not_call = TRUE WHERE customer_id = %s;",
                (customer_id,),
            )
            if visit_id:
                cur.execute(
                    "DELETE FROM final_schedule WHERE visit_id = %s;",
                    (visit_id,),
                )
                cur.execute(
                    "UPDATE visits SET status = 'DO_NOT_CALL', updated_at = NOW() WHERE visit_id = %s;",
                    (visit_id,),
                )
        conn.commit()


def update_visit_details_and_status(
    visit_id: str,
    status: str,
    appliance_problem: Optional[str] = None,
    address_landmark: Optional[str] = None,
    urgency: Optional[str] = None,
    notes: Optional[str] = None,
) -> None:
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE visits
                SET status = %s,
                    issue_summary = COALESCE(%s, issue_summary),
                    address_landmark = COALESCE(%s, address_landmark),
                    urgency = COALESCE(%s, urgency),
                    notes = COALESCE(%s, notes),
                    updated_at = NOW()
                WHERE visit_id = %s;
                """,
                (status, appliance_problem, address_landmark, urgency, notes, visit_id),
            )
        conn.commit()


def release_visit_slot_if_booked(visit_id: str) -> Optional[Tuple[str, date, str]]:
    """If a visit already held a technician slot in final_schedule, release it and return (tech_id, visit_date, time_slot)."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM final_schedule
                WHERE visit_id = %s
                RETURNING technician_id, visit_date, time_slot;
                """,
                (visit_id,),
            )
            row = cur.fetchone()
        conn.commit()
    if row:
        return row["technician_id"], row["visit_date"], row["time_slot"]
    return None


def find_available_technician_for_slot(
    visit_date: date,
    time_slot: str,
    appliance_type: str = "",
) -> Optional[Dict[str, Any]]:
    """Find an active technician not already scheduled in (visit_date, time_slot)."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.*
                FROM technicians t
                WHERE t.active = TRUE
                  AND NOT EXISTS (
                      SELECT 1
                      FROM final_schedule fs
                      WHERE fs.technician_id = t.technician_id
                        AND fs.visit_date = %s
                        AND fs.time_slot = %s
                  )
                ORDER BY
                    CASE WHEN LOWER(t.specialty) LIKE %s THEN 0 ELSE 1 END,
                    (SELECT COUNT(*) FROM final_schedule fs2 WHERE fs2.technician_id = t.technician_id AND fs2.visit_date = %s) ASC,
                    t.technician_id ASC
                LIMIT 1;
                """,
                (visit_date, time_slot, f"%{appliance_type.lower()}%", visit_date),
            )
            row = cur.fetchone()
            return dict(row) if row else None


def find_alternative_open_slots(visit_date: date) -> List[str]:
    open_slots: List[str] = []
    for slot in VALID_TIME_SLOTS:
        if find_available_technician_for_slot(visit_date, slot) is not None:
            open_slots.append(slot)
    return open_slots


def book_technician_slot_atomic(
    technician_id: str,
    visit_date: date,
    time_slot: str,
    visit_id: str,
    customer_id: str,
    source: str,
    decision_reason: str,
) -> Dict[str, Any]:
    """Book a technician slot using DB UNIQUE constraint (technician_id, visit_date, time_slot).
    Raises psycopg.errors.UniqueViolation if already booked (guaranteeing zero double-booking).
    """
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            # First remove any previous slot held by this same visit_id (e.g. reschedule)
            cur.execute("DELETE FROM final_schedule WHERE visit_id = %s;", (visit_id,))
            cur.execute(
                """
                INSERT INTO final_schedule (technician_id, visit_date, time_slot, visit_id, customer_id, source, decision_reason, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'CONFIRMED')
                RETURNING schedule_id, technician_id, visit_date, time_slot;
                """,
                (technician_id, visit_date, time_slot, visit_id, customer_id, source, decision_reason),
            )
            row = cur.fetchone()
        conn.commit()
    return dict(row)


def promote_from_waiting_list(
    freed_date: date,
    freed_slot: str,
    preferred_technician_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Fill a freed slot from the waiting_list (matching slot first, else highest priority waiting customer)."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            # Lock the best waiting list candidate row
            cur.execute(
                """
                SELECT w.*, c.name AS customer_name, c.phone AS customer_phone
                FROM waiting_list w
                JOIN customers c ON c.customer_id = w.customer_id
                WHERE w.requested_date = %s
                  AND w.status = 'WAITING'
                  AND c.do_not_call = FALSE
                ORDER BY
                    CASE WHEN w.preferred_slot = %s THEN 0 ELSE 1 END,
                    w.priority ASC,
                    w.created_at ASC
                LIMIT 1
                FOR UPDATE OF w SKIP LOCKED;
                """,
                (freed_date, freed_slot),
            )
            wl = cur.fetchone()
            if not wl:
                return None

            # Pick technician (prefer the freed technician if free in freed_slot)
            cur.execute(
                """
                SELECT t.*
                FROM technicians t
                WHERE t.active = TRUE
                  AND NOT EXISTS (
                      SELECT 1 FROM final_schedule fs
                      WHERE fs.technician_id = t.technician_id
                        AND fs.visit_date = %s
                        AND fs.time_slot = %s
                  )
                ORDER BY
                    CASE WHEN t.technician_id = %s THEN 0 ELSE 1 END,
                    t.technician_id ASC
                LIMIT 1;
                """,
                (freed_date, freed_slot, preferred_technician_id or ""),
            )
            tech = cur.fetchone()
            if not tech:
                return None

            new_visit_id = f"VIS-{wl['wait_id']}"
            reason = f"Promoted {wl['wait_id']} ({wl['customer_name']}) from waiting list to fill freed {freed_slot} slot."

            cur.execute(
                """
                INSERT INTO visits (visit_id, customer_id, visit_date, original_slot, appliance_type, issue_summary, address_landmark, status, urgency, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'CONFIRMED', 'NORMAL', %s)
                ON CONFLICT (visit_id) DO UPDATE SET status = 'CONFIRMED', notes = EXCLUDED.notes, updated_at = NOW();
                """,
                (
                    new_visit_id,
                    wl["customer_id"],
                    freed_date,
                    freed_slot,
                    wl["appliance_type"],
                    wl["issue_summary"],
                    wl["address_landmark"],
                    reason,
                ),
            )
            cur.execute(
                """
                INSERT INTO final_schedule (technician_id, visit_date, time_slot, visit_id, customer_id, source, decision_reason, status)
                VALUES (%s, %s, %s, %s, %s, 'WAITING_LIST', %s, 'CONFIRMED');
                """,
                (
                    tech["technician_id"],
                    freed_date,
                    freed_slot,
                    new_visit_id,
                    wl["customer_id"],
                    reason,
                ),
            )
            cur.execute(
                """
                UPDATE waiting_list
                SET status = 'PROMOTED', assigned_visit_id = %s
                WHERE wait_id = %s;
                """,
                (new_visit_id, wl["wait_id"]),
            )
        conn.commit()

    return {
        "wait_id": wl["wait_id"],
        "promoted_visit_id": new_visit_id,
        "customer_id": wl["customer_id"],
        "customer_name": wl["customer_name"],
        "technician_id": tech["technician_id"],
        "technician_name": tech["name"],
        "time_slot": freed_slot,
        "reason": reason,
    }


def get_tomorrows_schedule_by_technician() -> List[Dict[str, Any]]:
    t_date = tomorrow_date()
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    t.technician_id,
                    t.name AS technician_name,
                    t.specialty,
                    fs.visit_date::text AS visit_date,
                    fs.time_slot,
                    fs.status AS schedule_status,
                    fs.source AS booking_source,
                    c.customer_id,
                    c.name AS customer_name,
                    c.phone AS customer_phone,
                    v.visit_id,
                    v.appliance_type,
                    v.issue_summary,
                    v.address_landmark,
                    fs.decision_reason
                FROM final_schedule fs
                JOIN technicians t ON t.technician_id = fs.technician_id
                JOIN customers c ON c.customer_id = fs.customer_id
                LEFT JOIN visits v ON v.visit_id = fs.visit_id
                WHERE fs.visit_date = %s
                ORDER BY t.technician_id ASC, fs.time_slot ASC;
                """,
                (t_date,),
            )
            return [dict(r) for r in cur.fetchall()]


def get_dashboard_snapshot() -> Dict[str, Any]:
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.*, c.name AS customer_name, c.phone AS customer_phone,
                       c.preferred_language, c.do_not_call
                FROM visits v
                JOIN customers c ON c.customer_id = v.customer_id
                ORDER BY v.visit_id ASC;
                """
            )
            visits = [dict(r) for r in cur.fetchall()]

            cur.execute("SELECT * FROM technicians ORDER BY technician_id ASC;")
            technicians = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT w.*, c.name AS customer_name, c.phone AS customer_phone
                FROM waiting_list w
                JOIN customers c ON c.customer_id = w.customer_id
                ORDER BY w.priority ASC;
                """
            )
            waiting_list = [dict(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT * FROM call_responses ORDER BY response_id DESC LIMIT 50;"
            )
            call_responses = [dict(r) for r in cur.fetchall()]

    return {
        "technicians": technicians,
        "visits": visits,
        "waiting_list": waiting_list,
        "call_responses": call_responses,
        "final_schedule": get_tomorrows_schedule_by_technician(),
    }
